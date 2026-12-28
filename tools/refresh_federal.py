"""Recover PNCP changes and reconcile the federal catalogue with official sources.

No writes without --apply. Data, coverage and cursor share each D1 transaction.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import re
import time
from decimal import Decimal, InvalidOperation
import urllib.error
import urllib.parse
import urllib.request

from catalog import canonical, normalize
from d1_import import (CODE_ENRICHES, ITEM_MATCH, D1, ROOT, ata_statements,
                       code_conflict_statement, item_statements, measured, query)
from d1_progressive import Meter
from refresh_own import ID, SourceError, flag, load, now, official, snapshot, today, validate_page
from refresh_participants import usage
from source_recovery import complete_rows, recover_items, registry_sphere, retry_details

STATE='refresh-federal-v1'
JOURNAL='''CREATE TABLE IF NOT EXISTS federal_refresh_batches(
 cycle TEXT NOT NULL,step INTEGER NOT NULL,day TEXT NOT NULL,
 rows_written INTEGER,rows_read INTEGER,PRIMARY KEY(cycle,step))'''
PENDING='federal-retry:'
NEW_STATE='new-atas-20261010-20261209-v1'
NEW_PENDING='new-ata-retry:'
NEW_DISCOVERY_STEPS_PER_RECHECK=3
NEW_START='2026-10-10'
NEW_END='2026-12-09'
RECENT_STATE = 'refresh-federal-recent-v1'
RECENT_PENDING = 'federal-recent-retry:'
SAVED_RECENT_STATE = 'refresh-federal-saved-recent-v1'
SAVED_VERIFY_STATE = 'refresh-federal-saved-verify-v1'
SAVED_PENDING = 'federal-saved-retry:'

ADHESION_CONFLICTS = json.loads(
    (ROOT / 'docs/recuperacao-individual/adhesion-conflicts.json').read_text(encoding='utf-8'))


def pncp(path, params=None):
    url='https://pncp.gov.br/api/'+path
    if params:url+='?'+urllib.parse.urlencode(params)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    for _ in range(4):
        try:
            with urllib.request.build_opener(NoRedirect).open(url,timeout=45) as response:
                if response.status==204:return None
                raw=response.read(20_000_001)
                if len(raw)>20_000_000:raise SourceError('PNCP excedeu 20 MB; dados preservados.')
                return json.loads(raw,parse_float=str)
        except urllib.error.HTTPError as error:
            if error.code in (301,302,303,307,308):
                destination=urllib.parse.urljoin(url,error.headers.get('Location',''))
                parsed=urllib.parse.urlparse(destination)
                if parsed.scheme!='https' or parsed.hostname not in ('pncp.gov.br','www.pncp.gov.br') or destination==url:
                    raise SourceError('Redirecionamento PNCP inválido; dados preservados.') from None
                url=destination
                continue
            retry=error.headers.get('Retry-After','')
            retry_at=None
            if retry.isdigit():retry_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=int(retry))).isoformat()
            elif retry:
                from email.utils import parsedate_to_datetime
                try:retry_at=parsedate_to_datetime(retry).isoformat()
                except (TypeError,ValueError):pass
            raise SourceError(f'PNCP respondeu HTTP {error.code}.',retry_at,code=f'http_{error.code}',stage='pncp_request',details={'httpStatus':error.code}) from None
        except ValueError:
            raise SourceError('PNCP retornou conteúdo que não é JSON válido; dados preservados.',code='invalid_json',stage='pncp_request') from None
        except OSError:
            raise SourceError('PNCP indisponível por falha de transporte; dados preservados.',code='transport_unavailable',stage='pncp_request') from None
    raise SourceError('Limite de redirecionamentos do PNCP; dados preservados.')


def metadata(client):
    return {r['key']:json.loads(r['value']) for r in client.rows('SELECT key,value FROM metadata')}


def meta_writes(payload):
    return [query('''INSERT INTO metadata(key,value) VALUES(?,?) ON CONFLICT(key)
      DO UPDATE SET value=excluded.value WHERE metadata.value IS NOT excluded.value''',k,canonical(v)) for k,v in payload.items()]


def new_state(meta, highest, since=None,verify_saved=True):
    baseline=dt.date.fromisoformat(str(meta.get('sourceAt') or meta['manifest']['sourceAt'])[:10]).isoformat()
    return dict(version=1,cycle=now(),startedAt=now(),baseline=baseline,day=max(baseline,since or baseline),until=today(),recentOnly=since is not None,verifySaved=verify_saved,
        phase='scan',page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0,
        verifyCursor=0,verifyUntil=highest,step=0,checked=0,changed=0,scannedThrough=None,
        retryAt=None,attempts=0,count=int(meta['count']),pending=0,status='running',catalogRevision=meta.get('revision','initial'))


def scan_page(state, fetch):
    s=copy.deepcopy(state)
    data=fetch('consulta/v1/atas/atualizacao',dict(dataInicial=s['day'].replace('-',''),
        dataFinal=s['day'].replace('-',''),pagina=s['page'],tamanhoPagina=s.get('pageSize',100)))
    if data is None:
        if s['page']!=1:raise SourceError('Página PNCP vazia antes da conclusão.')
        data=dict(data=[],totalRegistros=0,totalPaginas=0,numeroPagina=1)
    if (not isinstance(data,dict) or not isinstance(data.get('data'),list)
        or type(data.get('totalRegistros')) is not int or data['totalRegistros']<0
        or type(data.get('totalPaginas')) is not int or data['totalPaginas']<0
        or data.get('numeroPagina')!=s['page']):
        raise SourceError('Página incremental PNCP incompleta ou incorreta.')
    if s['expected'] is not None and (s['expected']!=data['totalRegistros'] or s['pages']!=data['totalPaginas']):
        raise SourceError('Totais PNCP mudaram entre páginas; dia permanece não concluído.',code='pncp_totals_changed',stage='discovery_pagination',details={'page':s['page'],'expectedTotal':s['expected'],'receivedTotal':data['totalRegistros'],'expectedPages':s['pages'],'receivedPages':data['totalPaginas']})
    rows=data['data']
    if not rows and data['totalRegistros']:raise SourceError('Página PNCP vazia com registros pendentes.')
    fingerprint=hashlib.sha256(canonical(rows).encode()).hexdigest()
    if fingerprint in s['pageHashes'] and rows:raise SourceError('PNCP repetiu uma página de alterações.')
    ids=[]
    for row in rows:
        if not isinstance(row,dict):raise SourceError('Alteração PNCP em formato inválido.')
        ident=row.get('numeroControlePNCPAta')
        if not ID.fullmatch(str(ident)):raise SourceError('Alteração PNCP sem identificador válido.')
        ids.append(ident)
    s.update(queue=list(dict.fromkeys(ids)),index=0,expected=data['totalRegistros'],pages=data['totalPaginas'],
             seen=s['seen']+len(rows),pageHashes=s['pageHashes']+[fingerprint],phase='atas')
    if s.get('missingOnly'):
        s['queueMeta']={r['numeroControlePNCPAta']:{'publishedAt':r.get('dataPublicacaoPncp'),'sourceUpdatedAt':r.get('dataAtualizacaoGlobal')} for r in rows}
    return s



def restart_scan_day(s, day):
    s.update(day=day,page=1,pages=None,expected=None,seen=0,pageHashes=[],
        queue=[],queueMeta={},index=0,phase='scan',retryAt=None,attempts=0)


def defer_unstable_day(s, error):
    """Retain a coverage gap rather than starving every earlier day."""
    deferred=s.setdefault('deferredDays',{})
    deferred[s['day']]=dict(errorCode=error.code,stage=error.stage,
        details=error.details,lastAttemptAt=now())
    if not s.get('retryDeferred') and s['day']>s['from']:
        restart_scan_day(s,(dt.date.fromisoformat(s['day'])-dt.timedelta(days=1)).isoformat())
    else:
        s['retryDeferred']=True
        restart_scan_day(s,max(deferred))
        # If only unstable days remain, wait instead of continuously restarting.
        s['retryAt']=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=60)).isoformat()


def next_page(s):
    if s['page']<max(1,s['pages']):
        s.update(page=s['page']+1,phase='scan',queue=[],index=0)
        return
    if s['seen']!=s['expected']:raise SourceError('Total PNCP divergente; conclusão bloqueada.')
    s['scannedThrough']=s['day']
    if s.get('missingOnly'):
        s['completedDays']=s.get('completedDays',0)+1
        s.setdefault('deferredDays',{}).pop(s['day'],None)
        if not s.get('retryDeferred') and s['day']>s['from']:
            restart_scan_day(s,(dt.date.fromisoformat(s['day'])-dt.timedelta(days=1)).isoformat())
        elif s['deferredDays']:
            s['retryDeferred']=True
            restart_scan_day(s,max(s['deferredDays']))
        else:s.update(phase='pending',queue=[],queueMeta={},index=0,scanComplete=True)
        return
    if s['day']<s['until']:
        s.update(day=(dt.date.fromisoformat(s['day'])+dt.timedelta(days=1)).isoformat(),
                 page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0,phase='scan')
    else:s.update(phase='verify',queue=[],index=0)


def normalized_ata(ident, raw, items, permission, day):
    """The whole response is validated before generating any catalogue mutations."""
    if raw.get('numeroControlePncpAta')!=ident or not re.fullmatch(r'\d{6}',str(raw.get('codigoUnidadeGerenciadora',''))):
        raise SourceError('Metadados Compras.gov.br não correspondem à ata ou UASG inválida.',code='compras_identity_or_uasg_invalid',stage='normalize_ata',details={'fields':['numeroControlePncpAta','codigoUnidadeGerenciadora']})
    result={}
    for item in items:
        if item.get('numeroControlePncpAta')!=ident:
            raise SourceError('Compras.gov.br retornou item de outra ata.',code='item_ata_mismatch',stage='normalize_item',details={'field':'numeroControlePncpAta'})
        if str(item.get('codigoUnidadeGerenciadora'))!=str(raw['codigoUnidadeGerenciadora']):
            raise SourceError('UASG do item divergente da ata.',code='item_uasg_mismatch',stage='normalize_item',details={'field':'codigoUnidadeGerenciadora'})
        if item.get('aceitaAdesao') is not None and type(item['aceitaAdesao']) is not bool:
            raise SourceError('Permissão do item em formato inválido; ata preservada.',code='item_adhesion_invalid_type',stage='normalize_item',details={'field':'aceitaAdesao','responseType':type(item.get('aceitaAdesao')).__name__})
        if flag(item.get('itemExcluido')) or item.get('dataHoraExclusao') or item.get('aceitaAdesao') is False:
            continue
        merged=dict(raw,**item)
        merged.update(objeto=raw.get('objeto') or permission.get('objetoCompra',''),
            dataVigenciaInicial=permission['dataVigenciaInicio'],dataVigenciaFinal=permission['dataVigenciaFim'],
            esferaId='F',aceitaAdesao=True)
        try:row=normalize(merged,day)
        except (ValueError,KeyError,TypeError) as error:
            raise SourceError('Item incompleto ou inválido; ata anterior preservada.',code='item_field_invalid',stage='normalize_item',details={'missingFields':[f for f in ('numeroItem','niFornecedor','descricaoItem','valorUnitario') if item.get(f) is None or item.get(f)==''],'validation':str(error) if str(error) in ('Preço inválido','Fornecedor ou descrição ausente','Número de item ou código inválido','UASG inválida','Identificador PNCP inválido','Registro fora da vigência na data da extração') else type(error).__name__}) from error
        row['document']=row.pop('supplier')
        key=(row['item'],row['document'])
        if key in result and result[key]!=row:
            raise SourceError('Item/fornecedor duplicado com dados conflitantes.',code='item_supplier_conflict',stage='normalize_item')
        result[key]=row
    return [result[k] for k in sorted(result)]


def bulk_item_writes(ident, rows):
    """One atomic JSON staging row avoids hundreds of D1 SQL statements.

    The staging row is inserted and removed in the same transaction, together
    with all catalogue changes. No incomplete replacement is publicly visible.
    """
    stage='federal-atomic:'+ident
    source="json_each((SELECT payload FROM snapshots WHERE id=?),'$.rows') r"
    fields=('item','document','name','code','kind','description','price')
    incoming=','.join("json_extract(r.value,'$."+field+"') AS "+field for field in fields)
    return [snapshot(stage,dict(rows=rows),now()),
      query("INSERT INTO suppliers(document,name) SELECT DISTINCT json_extract(r.value,'$.document'),json_extract(r.value,'$.name') FROM "+source+" WHERE 1 ON CONFLICT(document,name) DO NOTHING",stage),
      code_conflict_statement("SELECT "+incoming+" FROM "+source,stage,ident),
      query("WITH incoming AS MATERIALIZED (SELECT "+incoming+" FROM "+source+") UPDATE items SET supplier_id=s.id,code=CASE WHEN "+CODE_ENRICHES+" THEN r.code ELSE items.code END,kind=r.kind,description=r.description,price=r.price FROM incoming r JOIN suppliers s ON s.document=r.document AND s.name=r.name WHERE "+ITEM_MATCH+" AND (items.supplier_id IS NOT s.id OR ("+CODE_ENRICHES+") OR items.kind IS NOT r.kind OR items.description IS NOT r.description OR items.price IS NOT r.price)",stage,ident),
      query("WITH incoming AS MATERIALIZED (SELECT "+incoming+" FROM "+source+") INSERT INTO items(ata_id,supplier_id,item,code,kind,description,price) SELECT a.id,s.id,r.item,r.code,r.kind,r.description,r.price FROM incoming r JOIN suppliers s ON s.document=r.document AND s.name=r.name JOIN atas a ON a.pncp=? WHERE NOT EXISTS(SELECT 1 FROM items i JOIN suppliers old ON old.id=i.supplier_id WHERE i.ata_id=a.id AND i.item=r.item AND old.document=r.document)",stage,ident),
      query('DELETE FROM snapshots WHERE id=?',stage)]


def verified_initial_items(items):
    """Keep item-level adhesion evidence and registered quantities separate."""
    active = [item for item in items if not flag(item.get('itemExcluido')) and not item.get('dataHoraExclusao')]
    restricted = {int(item['numeroItem']) for item in active
                  if item.get('aceitaAdesao') is False and str(item.get('numeroItem')).isdigit()}
    anchors = sorted({int(item['numeroItem']) for item in active
                      if item.get('aceitaAdesao') is True and int(item['numeroItem']) not in restricted})
    evidence={}
    for item in items:
        if flag(item.get('itemExcluido')) or item.get('dataHoraExclusao') or item.get('aceitaAdesao') is False:
            continue
        number=item.get('numeroItem')
        inferred = item.get('aceitaAdesao') is None and bool(anchors) and int(number) not in restricted
        if item.get('aceitaAdesao') is not True and not inferred:
            raise SourceError('Permissão de adesão do item ainda não confirmada.',
                code='item_adhesion_unconfirmed',stage='initial_item_evidence',details={'item':number})
        amount=item.get('quantidadeRegistrada')
        unit=item.get('unidadeMedida')
        try:
            quantity=Decimal(str(amount))
            valid=quantity.is_finite() and quantity>=0
        except InvalidOperation:
            valid=False
        if not valid or not isinstance(unit,str) or not unit.strip():
            raise SourceError('Quantidade registrada ou unidade do item ainda não confirmada.',
                code='item_registered_quantity_unconfirmed',stage='initial_item_evidence',details={'item':number})
        key=(int(number),str(item['niFornecedor']))
        value=dict(item=key[0],document=key[1],registeredQuantity=str(quantity),unit=unit.strip(),
                   adhesion=True,observations=item.get('informacaoComplementar'))
        if inferred:
            value['adhesionInferredFromItem'] = anchors[0]
        if key in evidence and evidence[key]!=value:
            raise SourceError('Evidência divergente para o mesmo item e fornecedor.',
                code='item_evidence_conflict',stage='initial_item_evidence',details={'item':number})
        evidence[key]=value
    return [evidence[key] for key in sorted(evidence)]


def prepare_ata(client, ident, fetch=pncp, compras=official, publication_window=None,
                item_evidence_source='Compras.gov.br/modulo-arp'):
    def fail(code, stage, message, **details):
        raise SourceError(message, code=code, stage=stage, details=details)
    def traced(source, label):
        def request(path, params=None):
            try:
                return source(path, params)
            except SourceError as error:
                if not error.code:error.code='source_request_failed'
                if not error.stage:error.stage=label
                error.details={'endpoint':path,**error.details}
                raise
        return request
    fetch=traced(fetch,'pncp_request')
    compras=traced(compras,'compras_request')
    match=ID.fullmatch(ident)
    if not match:fail('invalid_ata_identifier','identity','Identificador de ata inválido.',field='numeroControlePNCP')
    cnpj,seq,year,ata_seq=re.fullmatch(r'(\d{14})-1-(\d+)/(\d{4})-(\d+)',ident).groups()
    org=load(client,'federal-org:'+cnpj)
    nonfederal_cache=(org and org.get('sphere') in ('E','M','D','N')
        and (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(org['checkedAt'])).total_seconds()<7*86400)
    # Only a recent official non-federal classification can skip detail calls.
    # Federal permission and vigência are always read afresh for each ata.
    permission=(dict(numeroControlePNCP=ident,orgaoEntidade={'esferaId':org['sphere']})
        if nonfederal_cache else fetch(f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}/atas/{int(ata_seq)}'))
    if not isinstance(permission,dict):fail('pncp_ata_empty','pncp_ata','PNCP não retornou objeto de detalhe da ata.',responseType=type(permission).__name__)
    if permission.get('numeroControlePNCP')!=ident:
        fail('pncp_ata_identity_mismatch','pncp_ata','Identificador do detalhe PNCP não corresponde à ata consultada.',field='numeroControlePNCP',present=permission.get('numeroControlePNCP') is not None)
    explicitly_ineligible=(flag(permission.get('cancelado')) or bool(permission.get('dataCancelamento')) or permission.get('possibilidadeAdesao') is False)
    try:
        early_start=dt.date.fromisoformat(str(permission['dataVigenciaInicio'])[:10]).isoformat()
        early_end=dt.date.fromisoformat(str(permission['dataVigenciaFim'])[:10]).isoformat()
        explicitly_ineligible=explicitly_ineligible or (early_start<=early_end and not early_start<=today()<=early_end)
    except (KeyError,ValueError):
        pass  # Malformed dates must still fail explicitly for otherwise eligible atas.
    org_data=permission.get('orgaoEntidade')
    sphere=org_data.get('esferaId') if isinstance(org_data,dict) else None
    sphere_details=dict(ataHasOrg=isinstance(org_data,dict),ataHasSphere=isinstance(org_data,dict) and 'esferaId' in org_data)
    if not explicitly_ineligible and sphere not in ('F','E','M','D','N'):
        purchase=fetch(f'consulta/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}')
        org_data=purchase.get('orgaoEntidade') if isinstance(purchase,dict) else None
        sphere=org_data.get('esferaId') if isinstance(org_data,dict) else None
        sphere_details.update(purchaseHasOrg=isinstance(org_data,dict),purchaseHasSphere=isinstance(org_data,dict) and 'esferaId' in org_data)
    sphere_source='PNCP/orgaoEntidade.esferaId'
    if not explicitly_ineligible and sphere not in ('F','E','M','D','N'):
        sphere=registry_sphere(cnpj)
        sphere_source='Compras.gov/2_consultarOrgao.esfera'
    if not explicitly_ineligible and sphere not in ('F','E','M','D','N'):fail('sphere_unresolved','organization','Esfera não confirmada no detalhe da ata, na compra PNCP nem no cadastro Compras.',field='orgaoEntidade.esferaId',registryResult='no_recognized_sphere',**sphere_details)
    day=today()
    cancelled=flag(permission.get('cancelado')) or bool(permission.get('dataCancelamento'))
    eligible=sphere=='F' and not cancelled and not explicitly_ineligible
    if eligible:
        if type(permission.get('possibilidadeAdesao')) is not bool:
            fail('adhesion_permission_missing','eligibility','Permissão de adesão ausente ou não booleana no detalhe PNCP.',field='possibilidadeAdesao',responseType=type(permission.get('possibilidadeAdesao')).__name__)
        try:
            start=dt.date.fromisoformat(str(permission['dataVigenciaInicio'])[:10]).isoformat()
            end=dt.date.fromisoformat(str(permission['dataVigenciaFim'])[:10]).isoformat()
        except (KeyError,ValueError):fail('validity_missing_or_invalid','eligibility','Datas de vigência ausentes ou inválidas no detalhe PNCP.',fields=['dataVigenciaInicio','dataVigenciaFim'])
        if start>end:fail('validity_inverted','eligibility','Vigência contraditória: início posterior ao fim no detalhe PNCP.')
        eligible=permission['possibilidadeAdesao'] and start<=day<=end
    if eligible and publication_window:
        try:published=dt.date.fromisoformat(str(permission['dataPublicacaoPncp'])[:10]).isoformat()
        except (KeyError,ValueError):fail('publication_missing_or_invalid','publication','Data de publicação ausente ou inválida no detalhe PNCP; inclusão no bloco não comprovada.',field='dataPublicacaoPncp')
        eligible=publication_window[0]<=published<=publication_window[1]
    if eligible and ident in ADHESION_CONFLICTS:
        fail('adhesion_document_conflict', 'eligibility',
             'A cláusula revisada limita a adesão indicada pelo PNCP.',
             review=ADHESION_CONFLICTS[ident])
    rows=[]
    items=[]
    evidence=None
    if eligible:
        data=compras('1.1_consultarARP_Id',dict(numeroControlePncpAta=ident))
        atas=validate_page(data)
        if not atas and data['totalRegistros']==0:
            unit=permission.get('unidadeOrgao')
            manager=str(unit.get('codigoUnidade','')) if isinstance(unit,dict) else ''
            if not re.fullmatch(r'\d{6}',manager):
                fail('compras_ata_empty_invalid_uasg','compras_ata','Consulta por identificador retornou zero atas; busca alternativa bloqueada por UASG ausente ou fora do formato de seis dígitos.',endpoint='1.1_consultarARP_Id',field='unidadeOrgao.codigoUnidade',fieldPresent=bool(manager),fieldLength=len(manager))
            listing=complete_rows(compras,'1_consultarARP',dict(codigoUnidadeGerenciadora=manager,
                dataVigenciaInicialMin=start,dataVigenciaInicialMax=start))
            atas=[a for a in listing if a.get('numeroControlePncpAta')==ident]
        if len(atas)!=1:
            fail('compras_ata_not_found' if not atas else 'compras_ata_ambiguous','compras_ata',
                'Nenhuma ata correspondente encontrada no Compras após consulta por identificador e busca alternativa.' if not atas else 'Compras retornou múltiplas atas para o mesmo identificador; associação bloqueada.',
                endpoint='1.1_consultarARP_Id + 1_consultarARP',matchingAtas=len(atas),directReturned=len(data['resultado']),directTotal=data['totalRegistros'])
        if data['resultado'] and (data['totalPaginas']>1 or len(data['resultado'])!=data['totalRegistros']):
            fail('compras_ata_partial_page','compras_ata','Consulta por identificador retornou página parcial de metadados.',endpoint='1.1_consultarARP_Id',returned=len(data['resultado']),total=data['totalRegistros'],pages=data['totalPaginas'])
        raw=atas[0]
        if flag(raw.get('ataExcluido')) or raw.get('dataHoraExclusao'):
            fail('ata_exclusion_conflict','compras_ata','PNCP indica ata elegível, mas Compras indica exclusão da ata.',fields=['ataExcluido','dataHoraExclusao'])
        data=compras('2.1_consultarARPItem_Id',dict(numeroControlePncpAta=ident))
        items=validate_page(data)
        if data['totalPaginas']>1 or len(items)!=data['totalRegistros'] or (not items and raw.get('quantidadeItens')!=0):
            items=recover_items(raw,compras)
        if not items and raw.get('quantidadeItens')!=0:
            fail('items_empty_without_zero_confirmation','compras_items','Consulta de itens vazia sem quantidade de itens igual a zero nos metadados.',field='quantidadeItens',endpoint='2.1_consultarARPItem_Id')
        rows=normalized_ata(ident,raw,items,permission,day)
    digest=hashlib.sha256(canonical([sphere,eligible,rows]).encode()).hexdigest()
    previous=client.rows('SELECT fingerprint FROM federal_ata_checks WHERE pncp=?',ident)
    old_count=client.rows('SELECT count(*) n FROM items WHERE ata_id=(SELECT id FROM atas WHERE pncp=?)',ident)[0]['n']
    inference_key = 'ata-adhesion-inferred:' + ident
    prior_inference = load(client, inference_key) or {}
    has_unconfirmed = any(item.get('aceitaAdesao') is None and not flag(item.get('itemExcluido'))
                          and not item.get('dataHoraExclusao') for item in items)
    if eligible and (publication_window or not old_count or has_unconfirmed
                     or prior_inference or item_evidence_source == 'PNCP/ata documental revisada'):
        declared=raw.get('quantidadeItens')
        if str(declared).isdigit() and len({int(i['numeroItem']) for i in items if str(i.get('numeroItem')).isdigit()})!=int(declared):
            fail('items_count_mismatch','compras_items',
                'Contagem de itens não coincide com o total declarado para a ata.',
                declaredItems=int(declared))
        evidence=verified_initial_items(items)
    writes=[]
    inferred_items = [[item['item'], item['document']] for item in (evidence or [])
                      if 'adhesionInferredFromItem' in item]
    inference_changed = prior_inference.get('items', []) != inferred_items
    if inferred_items and inference_changed:
        writes.append(snapshot(inference_key, {'items': inferred_items}, now()))
    elif not inferred_items and prior_inference:
        writes.append(query('DELETE FROM snapshots WHERE id=?', inference_key))
    if eligible and old_count and not items:
        fail('items_empty_existing_catalogue','compras_items',
            'A fonte retornou zero itens para uma ata com registros; catálogo preservado.',
            existingItems=old_count)
    if not previous or previous[0]['fingerprint']!=digest or len(rows)!=old_count:
        if rows:
            writes+=ata_statements(rows[0])
            if len(rows)>200:
                writes+=bulk_item_writes(ident,rows)
            else:
                for row in rows:writes+=item_statements(row)
            identities=canonical([[row['item'],row['document']] for row in rows])
            # Only a complete, validated per-ata source response authorizes removal.
            writes.append(query('''DELETE FROM items WHERE ata_id=(SELECT id FROM atas WHERE pncp=?)
              AND NOT EXISTS(SELECT 1 FROM json_each(?) wanted WHERE
               json_extract(wanted.value,'$[0]')=items.item AND json_extract(wanted.value,'$[1]')=
               (SELECT document FROM suppliers WHERE id=items.supplier_id))''',ident,identities))
        elif old_count:
            writes.append(query('DELETE FROM items WHERE ata_id=(SELECT id FROM atas WHERE pncp=?)',ident))
    writes.append(query('''INSERT INTO federal_ata_checks(pncp,fingerprint,checked_at,eligible)
      VALUES(?,?,?,?) ON CONFLICT(pncp) DO UPDATE SET fingerprint=excluded.fingerprint,
      checked_at=excluded.checked_at,eligible=excluded.eligible''',ident,digest,now(),int(eligible)))
    if evidence:
        key='new-ata-item-evidence:'+ident
        payload=dict(pncp=ident,source=item_evidence_source,items=evidence)
        if load(client,key)!=payload:
            writes.append(snapshot(key,payload,now()))
    if sphere in ('E','M','D','N') and not nonfederal_cache:
        writes.append(snapshot('federal-org:'+cnpj,dict(sphere=sphere,checkedAt=now(),source=sphere_source),now()))
    if len(writes)>850 or len(canonical(writes).encode())>480000:
        raise SourceError('Ata excede o lote atômico; fracionamento exige conferência. Dados preservados.')
    changed=inference_changed or (bool(rows or old_count)
        and (not previous or previous[0]['fingerprint']!=digest or len(rows)!=old_count))
    return writes,len(rows)-old_count,changed


def coverage(s, pending):
    # Sources do not promise that item-only changes enter PNCP's ata update feed.
    # Keep global coverage explicitly partial; the rolling verification is separate.
    result=dict(complete=False,initialLoadComplete=True,count=s['count'],pending=pending,
        checkedAt=now(),lastAttemptAt=now(),
        revision=s['catalogRevision'],
        message=f"Rotina automática federal {'concluída no recorte' if s['status']=='complete' else 'em andamento'}. Alterações PNCP percorridas até {s.get('scannedThrough') or 'ainda não concluídas'}; cobertura integral das fontes não garantida. {pending} atas pendentes de nova tentativa.")
    if s.get('recentOnly'):
        result['recentThrough']=s.get('scannedThrough')
        result['message']=f"Prioridade às alterações recentes do PNCP: percorridas até {s.get('scannedThrough') or 'ainda não concluídas'}. Histórico anterior ainda em recuperação. {pending} atas pendentes."
    else:
        result['syncThrough']=s.get('scannedThrough')
        if s.get('recentThrough'):result['message']+=f" Alterações recentes priorizadas até {s['recentThrough']}."
    return result


def new_block_summary(state):
    return {key:state.get(key) for key in ('from','until','day','page','phase','completedDays','scanComplete','includedAtas','includedItems','skippedKnown','skippedOutsidePublication','pending','lastAttemptAt','deferredDays')}


def filter_new_candidates(client,state):
    candidates=[]
    for ident in state['queue']:
        published=str(state['queueMeta'][ident].get('publishedAt') or '')[:10]
        # Unknown dates are kept for authoritative detail validation, not guessed.
        try:date=dt.date.fromisoformat(published).isoformat()
        except ValueError:date=None
        if date and not state['from']<=date<=state['until']:
            state['skippedOutsidePublication']+=1
        else:candidates.append(ident)
    known=client.rows("SELECT a.pncp FROM atas a WHERE a.pncp IN(SELECT value FROM json_each(?)) AND EXISTS(SELECT 1 FROM items i WHERE i.ata_id=a.id)",canonical(candidates)) if candidates else []
    known={row['pncp'] for row in known}
    state['skippedKnown']+=len(known)
    state['queue']=[ident for ident in candidates if ident not in known]
    state['queueMeta']={ident:state['queueMeta'][ident] for ident in state['queue']}


def reviewed_new_ata_ids():
    ids = []
    for path in (ROOT/'docs/recuperacao-individual').glob('*-manifest.json'):
        manifest = json.loads(path.read_text())
        if manifest.get('reviewedCompleteItemList') is True:
            ids.append(manifest['pncp'])
    return canonical(ids)


def next_new_pending(client, prefix, reviewed_ids, due_only):
    return client.rows("""SELECT id,payload FROM snapshots
        WHERE id>=? AND id<?
          AND (?=0 OR json_extract(payload,'$.retryAt')<=?)
          AND (COALESCE(json_extract(payload,'$.errorCode'),'')!='document_item_review_required'
               OR json_extract(payload,'$.pncp') IN (SELECT value FROM json_each(?))
               OR (json_extract(payload,'$.details.primaryError')='item_adhesion_unconfirmed'
                   AND json_extract(payload,'$.details.adhesionPolicyChecked') IS NULL))
        ORDER BY json_extract(payload,'$.retryAt'),id LIMIT 1""",
        prefix, prefix+'\uffff', int(due_only), now(), reviewed_ids)


def run_new_atas(client, **kwargs):
    return run(client,state_key=NEW_STATE,pending_prefix=NEW_PENDING,missing_only=True,verify_saved=False,**kwargs)


def run(client, fetch=pncp, compras=official, max_steps=30000,seconds=18000,plan='free',state_key=STATE,since=None,verify_saved=True,pending_only=False,pending_prefix=None,missing_only=False):
    if plan not in ('free','paid') or not 1<=max_steps<=50000 or not 1<=seconds<=18000:
        raise ValueError('Limites inválidos')
    client=Meter(client)
    client.batch([query(JOURNAL),query('CREATE INDEX IF NOT EXISTS federal_refresh_day ON federal_refresh_batches(day)'),
        query('''CREATE TABLE IF NOT EXISTS federal_ata_checks(pncp TEXT PRIMARY KEY,
          fingerprint TEXT NOT NULL,checked_at TEXT NOT NULL,eligible INTEGER NOT NULL CHECK(eligible IN(0,1)))''')])
    recent_lane = state_key == RECENT_STATE
    maintain_saved = state_key in (SAVED_RECENT_STATE, SAVED_VERIFY_STATE) or pending_prefix == SAVED_PENDING
    # A repair lane must not let a later scheduled run bypass Retry-After.
    for key in (STATE, NEW_STATE, SAVED_RECENT_STATE, SAVED_VERIFY_STATE,
                RECENT_STATE, 'refresh-federal-repair-recent-v1', 'refresh-federal-repair-history-v1'):
        if key==state_key:continue
        other=load(client,key)
        if (other and other.get('retryAt') and any(code in str(other.get('error','')) for code in ('HTTP 429','HTTP 5'))
            and dt.datetime.fromisoformat(other['retryAt'])>dt.datetime.now(dt.timezone.utc)):
            return dict(status='paused',reason='source_retry',retryAt=other['retryAt'])
    meta=metadata(client)
    if meta.get('initialLoadComplete') is not True:raise ValueError('Carga inicial não concluída.')
    s=load(client,state_key)
    if not s:
        s=new_state(meta,client.rows('SELECT COALESCE(MAX(id),0) n FROM atas')[0]['n'],since,verify_saved)
        if pending_only:s['phase']='pending'
        if missing_only:
            s.update(missingOnly=True,phase='scan',day=NEW_END,until=NEW_END,**{'from':NEW_START},pageSize=500,completedDays=0,scanComplete=False,includedAtas=0,includedItems=0,skippedKnown=0,skippedOutsidePublication=0)
    elif s['status']=='complete':
        if missing_only:return dict(status='complete',blockComplete=True,**new_block_summary(s))
        recent_due=(s.get('recentOnly') and s.get('completedAt')
            and (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(s['completedAt'])).total_seconds()>=3600)
        if s['until']==today() and not recent_due and not pending_only:return dict(status='complete',checked=s['checked'],coverageCurrent=False)
        s=copy.deepcopy(s)
        overlap = (dt.date.fromisoformat(s['until'])-dt.timedelta(days=2)).isoformat()
        start = min(since, overlap) if recent_lane and since else since or overlap
        s.update(cycle=now(),startedAt=now(),step=0,day=max(s['baseline'],start),
            until=today(),phase='scan',page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0,
            verifyCursor=0,verifyUntil=client.rows('SELECT COALESCE(MAX(id),0) n FROM atas')[0]['n'],status='running',retryAt=None)
    if recent_lane and s['phase'] in ('scan','atas') and s['until'] < today():
        s['until'] = today()
    if state_key == SAVED_VERIFY_STATE and s['phase'] == 'scan':
        s['phase'] = 'verify'
    if pending_only:s['phase']='pending'
    # Both lanes share the global catalogue; refresh counters on every resume.
    s['count']=int(meta['count']);s['catalogRevision']=meta.get('revision',s['catalogRevision'])
    s['recentThrough']=meta.get('recentThrough')
    pending_prefix=pending_prefix or (NEW_PENDING if missing_only else PENDING if state_key==STATE else RECENT_PENDING)
    deadline=time.monotonic()+seconds
    # Reserve daily capacity for own atas and GCALC instead of starving them.
    budget=12000 if plan=='free' else 5000000
    completed_steps=0
    reviewed_ids = reviewed_new_ata_ids() if missing_only or recent_lane else '[]'
    while completed_steps<max_steps:
        if s['status']=='complete':return dict(status='complete',checked=s['checked'],coverageCurrent=False,**({'blockComplete':True,**new_block_summary(s)} if missing_only else {}))
        if time.monotonic()+150>=deadline:return dict(status='paused',reason='time')
        if client.rows('SELECT step FROM federal_refresh_batches WHERE rows_written IS NULL OR rows_read IS NULL LIMIT 1'):
            raise RuntimeError('Medição federal pendente; não repetir automaticamente.')
        day=dt.datetime.now(dt.timezone.utc).date().isoformat()
        if usage(client,day)+(25000 if plan=='paid' else 5000)>budget:
            return dict(status='paused',reason='daily_write_budget')
        read_usage=client.rows('SELECT COALESCE(SUM(rows_read),0) n FROM federal_refresh_batches WHERE day=?',day)[0]['n']
        if read_usage+client.reads+10000>(1000000 if plan=='free' else 100000000):
            return dict(status='paused',reason='daily_read_budget')
        if client.size>450000000:return dict(status='paused',reason='storage')
        if s.get('retryAt'):
            delay=(dt.datetime.fromisoformat(s['retryAt'])-dt.datetime.now(dt.timezone.utc)).total_seconds()
            if delay>0:
                if delay>300 or time.monotonic()+delay+150>=deadline:return dict(status='paused',reason='source_retry',retryAt=s['retryAt'])
                time.sleep(min(delay,30));continue
        next_s=copy.deepcopy(s)
        writes=[];ident=None;pending_id=None;repairing=False
        # Persist the quota with the cursor so short rounds do not starve discovery.
        due = (next_new_pending(client, pending_prefix, reviewed_ids, due_only=True)
               if (missing_only or recent_lane) and s['phase'] != 'pending' and not s.get('discoveryStepsBeforeRetry', 0)
               else [])
        try:
            if due:
                entry=json.loads(due[0]['payload'])
                ident=entry['pncp'];pending_id=due[0]['id'];repairing=True
            elif s['phase']=='scan':
                next_s=scan_page(s,fetch)
                if missing_only:
                    filter_new_candidates(client,next_s)
            elif s['phase']=='atas':
                if s['index']<len(s['queue']):
                    ident=s['queue'][s['index']]
                    deferred=load(client,pending_prefix+ident) if recent_lane else None
                    if deferred and dt.datetime.fromisoformat(deferred['retryAt'])>dt.datetime.now(dt.timezone.utc):
                        ident=None
                        next_s['index']+=1
                else:next_page(next_s)
            elif s['phase']=='verify':
                row=(client.rows('SELECT id,pncp FROM atas WHERE id>? AND id<=? AND end>=? ORDER BY id LIMIT 1',s['verifyCursor'],s['verifyUntil'],today()) if s.get('verifySaved',True) else [])
                if row:ident=row[0]['pncp'];next_s['verifyCursor']=row[0]['id']
                else:next_s['phase']='pending'
            elif s['phase']=='pending' and recent_lane:
                # Repairs resume alongside discovery without holding tomorrow's window.
                next_s.update(status='complete',completedAt=now())
            elif s['phase']=='pending':
                row = (next_new_pending(client, pending_prefix, reviewed_ids, due_only=False) if missing_only else
                       client.rows("SELECT id,payload FROM snapshots WHERE id>=? AND id<? ORDER BY json_extract(payload,'$.retryAt'),id LIMIT 1",pending_prefix,pending_prefix+'\uffff'))
                if row:
                    entry=json.loads(row[0]['payload'])
                    if dt.datetime.fromisoformat(entry['retryAt'])>dt.datetime.now(dt.timezone.utc):
                        return dict(status='paused',reason='pending_atas',retryAt=entry['retryAt'])
                    ident=entry['pncp'];pending_id=row[0]['id']
                elif missing_only and client.rows('SELECT id FROM snapshots WHERE id>=? AND id<? LIMIT 1',
                                                  pending_prefix, pending_prefix+'\uffff'):
                    return dict(status='paused', reason='document_review_required')
                else:next_s.update(status='complete',completedAt=now())
            else:raise ValueError('Fase federal desconhecida')
            if ident:
                known=bool(client.rows('SELECT 1 FROM atas a WHERE a.pncp=? AND EXISTS(SELECT 1 FROM items i WHERE i.ata_id=a.id) LIMIT 1',ident)) if missing_only else False
                saved = client.rows('SELECT 1 FROM atas WHERE pncp=? LIMIT 1', ident) if maintain_saved else True
                if not saved:
                    data,delta,changed=[],0,False
                elif known:
                    data,delta,changed=[],0,False
                    next_s['skippedKnown']=next_s.get('skippedKnown',0)+1
                else:
                    operation=prepare_ata
                    if fetch is pncp and compras is official:
                        from reload_pilot import prepare_with_fallback
                        operation=prepare_with_fallback
                    data,delta,changed=operation(client,ident,fetch,compras,publication_window=(NEW_START,NEW_END)) if missing_only else operation(client,ident,fetch,compras)
                if missing_only and len(canonical(data).encode())+len(canonical(next_s).encode())>470000:
                    raise SourceError('Ata excede payload do bloco; pendência preservada sem truncamento.')
                if missing_only and delta>0:
                    next_s['includedAtas']=next_s.get('includedAtas',0)+1
                    next_s['includedItems']=next_s.get('includedItems',0)+delta
                if missing_only:
                    origin=s.get('queueMeta',{}).get(ident) or (load(client,'new-ata-candidate:'+ident) or {})
                    writes.append(snapshot('new-ata-candidate:'+ident,dict(origin,status='already_loaded' if known else 'included' if delta>0 else 'outside_current_scope',checkedAt=now()),now()))
                writes+=data
                next_s.update(count=s['count']+delta,checked=s['checked']+int(bool(saved)),changed=s['changed']+int(changed))
                if changed:next_s['catalogRevision']=f"federal:{s['cycle']}:{s['step']+1}"
                writes.append(query('DELETE FROM snapshots WHERE id=?',pending_prefix+ident))
                if s['phase']=='atas' and not repairing:next_s['index']+=1
            next_s.update(retryAt=None,error=None,errorCode=None,errorStage=None,errorDetails={},attempts=0)
        except SourceError as error:
            next_s=copy.deepcopy(s)
            attempts=s.get('attempts',0)+1
            retry=error.retry_at or (dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=60)).isoformat()
            next_s.update(attempts=attempts,retryAt=retry,error=str(error),errorCode=error.code or 'legacy_source_error',errorStage=error.stage,errorDetails=error.details)
            writes=[]
            if ident and (attempts>=2 or retry_details(error)['category']=='incomplete_source') and 'HTTP 429' not in str(error) and not error.retry_at:
                previous_pending=load(client,pending_prefix+ident) or {}
                details=retry_details(error,int(previous_pending.get('attempts',0))+1)
                if missing_only:
                    origin=s.get('queueMeta',{}).get(ident) or (load(client,'new-ata-candidate:'+ident) or {})
                    writes.append(snapshot('new-ata-candidate:'+ident,dict(origin,status='pending',checkedAt=now()),now()))
                writes.append(snapshot(pending_prefix+ident,dict(pncp=ident,error=str(error),**details),now()))
                if s['phase']=='atas' and not repairing:next_s['index']+=1
                elif s['phase']=='verify' and not repairing:next_s['verifyCursor']=row[0]['id']
                next_s.update(retryAt=None,attempts=0)
            elif s['phase']=='scan' and not repairing and error.code=='pncp_totals_changed' and missing_only:
                defer_unstable_day(next_s,error)
            elif s['phase']=='scan' and attempts>=2 and error.code=='pncp_totals_changed':
                # Maintenance retains its existing contiguous coverage rule.
                next_s.update(page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0)
        pending=client.rows('SELECT count(*) n FROM snapshots WHERE id>=? AND id<?',pending_prefix,pending_prefix+'\uffff')[0]['n']
        pending_before=pending
        for w in writes:
            if w['params'] and isinstance(w['params'][0],str) and w['params'][0].startswith(pending_prefix):
                exists=bool(client.rows('SELECT id FROM snapshots WHERE id=?',w['params'][0]))
                pending+=(0 if exists else 1) if w['sql'].startswith('INSERT') else (-1 if exists else 0)
        next_s.update(step=s['step']+1,pending=pending,lastAttemptAt=now())
        if (missing_only or recent_lane) and s['phase'] != 'pending':
            next_s['discoveryStepsBeforeRetry'] = (NEW_DISCOVERY_STEPS_PER_RECHECK if repairing
                                                 else max(0, s.get('discoveryStepsBeforeRetry', 0) - 1))
        global_pending=(client.rows("SELECT count(*) n FROM snapshots WHERE (id>=? AND id<?) OR (id>=? AND id<?)",PENDING,PENDING+'\uffff','federal-recent-retry:','federal-recent-retry:\uffff')[0]['n']
            +pending-pending_before) if pending_only else pending
        public_update=(dict(count=next_s['count'],revision=next_s['catalogRevision'],pending=global_pending,lastAttemptAt=now()) if pending_only else coverage(next_s,pending))
        if recent_lane:
            summary = {key:next_s.get(key) for key in
                       ('status','day','page','index','scannedThrough','checked','changed','pending','lastAttemptAt')}
            public_update = dict(count=next_s['count'], revision=next_s['catalogRevision'],
                                 recentDiscovery=summary,
                                 recentThrough=max(meta.get('recentThrough') or '', next_s.get('scannedThrough') or '') or None)
            meta['recentThrough'] = public_update['recentThrough']
        if maintain_saved:
            lane = ('savedRepair' if pending_only else
                    'savedRecent' if state_key == SAVED_RECENT_STATE else 'savedVerification')
            public_update = dict(count=next_s['count'], revision=next_s['catalogRevision'],
                                 **{lane: {key: next_s.get(key) for key in
                                           ('status', 'checked', 'changed', 'scannedThrough',
                                            'verifyCursor', 'verifyUntil', 'lastAttemptAt', 'pending')}})
        if missing_only:
            public_update=dict(count=next_s['count'],revision=next_s['catalogRevision'],newAtasBlock=new_block_summary(next_s),pending=pending,complete=False,lastAttemptAt=now(),message=f"Consolidação de atas novas de 10/10 a 09/12: {next_s.get('includedAtas',0)} atas incluídas; {next_s.get('completedDays',0)} de 61 dias percorridos; {pending} pendências de inclusão. A reconferência dos registros existentes tem execução própria.")
        writes+=meta_writes(public_update)+[snapshot(state_key,next_s,now()),
            query('INSERT INTO federal_refresh_batches(cycle,step,day) VALUES(?,?,?)',s['cycle'],s['step'],day)]
        if len(canonical(writes).encode())>500000:raise ValueError('Ata excede 500 KB; preservada sem truncamento.')
        result=client.batch(writes)
        cost=measured(result);reads=client.reads
        client.batch([query('UPDATE federal_refresh_batches SET rows_written=?,rows_read=? WHERE cycle=? AND step=? AND rows_written IS NULL',cost+10,reads+100,s['cycle'],s['step'])])
        client.reads=0;s=next_s
        completed_steps+=1
        print(canonical(dict(status=s['status'],phase=s['phase'],day=s['day'],page=s['page'],
            cursorIndex=s['index'],cursorSize=len(s['queue']),recheckedPending=repairing,
            checked=s['checked'],changed=s['changed'],items=s['count'],pending=pending,error=s.get('error'),errorCode=s.get('errorCode'),stage=s.get('errorStage'))),flush=True)
    return dict(status=s['status'],reason='max_steps',checked=s['checked'],coverageCurrent=False)


def recover_pending(client, fetch=pncp, compras=official, seconds=600, max_steps=40, plan='free'):
    started=time.monotonic();results=[]
    for key in (STATE, NEW_STATE, SAVED_RECENT_STATE, SAVED_VERIFY_STATE,
                RECENT_STATE, 'refresh-federal-repair-recent-v1', 'refresh-federal-repair-history-v1'):
        state=load(client,key)
        if state and state.get('retryAt') and dt.datetime.fromisoformat(state['retryAt'])>dt.datetime.now(dt.timezone.utc):
            return [dict(status='paused',reason='source_retry',retryAt=state['retryAt'])]
    for label,prefix in (('saved', SAVED_PENDING), ('recent',RECENT_PENDING), ('history',PENDING)):
        remaining=int(seconds-(time.monotonic()-started))
        if remaining<180:break
        if label == 'saved' and not client.rows('SELECT id FROM snapshots WHERE id>=? AND id<? LIMIT 1',
                                                prefix, prefix+'\uffff'):
            continue
        result=run(client,fetch,compras,seconds=remaining,max_steps=max_steps,plan=plan,
            state_key='refresh-federal-repair-'+label+'-v1',pending_only=True,pending_prefix=prefix)
        results.append(dict(lane=label,**result))
        if result.get('reason') in ('source_retry','daily_read_budget','daily_write_budget','storage'):break
    return results


def run_recent_first(client,fetch=pncp,compras=official,**kwargs):
    started=time.monotonic()
    # Source backoff applies to both lanes; switching priorities must not bypass it.
    for key in (STATE,RECENT_STATE):
        state=load(client,key)
        if state and state.get('retryAt') and dt.datetime.fromisoformat(state['retryAt'])>dt.datetime.now(dt.timezone.utc):
            return dict(status='paused',reason='source_retry',retryAt=state['retryAt'],lane='recent')
    since=(dt.date.fromisoformat(today())-dt.timedelta(days=1)).isoformat()
    recent=run(client,fetch,compras,state_key=RECENT_STATE,since=since,verify_saved=False,**kwargs)
    if recent['status']!='complete' and recent.get('reason')!='pending_atas':
        return dict(recent,lane='recent')
    remaining=int(kwargs.get('seconds',18000)-(time.monotonic()-started))
    if remaining<180:return dict(recent,lane='recent',reason='time')
    return dict(run(client,fetch,compras,**dict(kwargs,seconds=remaining)),lane='history')


def run_daily_recent(client, **kwargs):
    since = (dt.date.fromisoformat(today()) - dt.timedelta(days=2)).isoformat()
    return run(client, state_key=RECENT_STATE, since=since, verify_saved=False, **kwargs)


def refresh_saved(client, recent, **kwargs):
    today_date = dt.date.fromisoformat(today())
    since = (today_date - dt.timedelta(days=2)).isoformat() if recent else None
    return run(client, state_key=SAVED_RECENT_STATE if recent else SAVED_VERIFY_STATE,
               pending_prefix=SAVED_PENDING, since=since, verify_saved=not recent, **kwargs)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--plan',choices=('free','paid'),default='free')
    parser.add_argument('--max-steps',type=int,default=30000)
    parser.add_argument('--seconds',type=int,default=18000)
    selection=parser.add_mutually_exclusive_group()
    selection.add_argument('--recent-first',action='store_true')
    selection.add_argument('--daily-recent',action='store_true')
    selection.add_argument('--saved-recent', action='store_true')
    selection.add_argument('--saved-verify', action='store_true')
    selection.add_argument('--pending-only',action='store_true')
    selection.add_argument('--missing-only',action='store_true')
    parser.add_argument('--github-output',action='store_true')
    parser.add_argument('--require-checkpoint', action='store_true')
    args=parser.parse_args()
    if args.require_checkpoint and not args.missing_only:
        parser.error('--require-checkpoint exige --missing-only')
    if args.missing_only:
        from discovery_control import discovery_control
        control=discovery_control()
        if control['paused']:
            if args.github_output:
                with open(os.environ['GITHUB_OUTPUT'],'a') as output:output.write('block_complete=false\n')
            print(canonical(dict(status='paused_by_user',reason=control.get('reason'),remoteWrites=0)))
            return
    if not args.apply:
        print(canonical(dict(mode='inspection-only',remoteWrites=0)));return
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    if args.require_checkpoint and not load(client, NEW_STATE):
        raise SystemExit('Checkpoint da carga histórica ausente. Retomada interrompida.')
    runner=run_new_atas if args.missing_only else recover_pending if args.pending_only else run_recent_first if args.recent_first else run
    limits = dict(plan=args.plan, max_steps=args.max_steps, seconds=args.seconds)
    if args.daily_recent:
        result = run_daily_recent(client, **limits)
    elif args.saved_recent or args.saved_verify:
        result = refresh_saved(client, recent=args.saved_recent, **limits)
    else:
        result = runner(client, **limits)
    print(canonical(result))
    if args.github_output:
        state=load(client,NEW_STATE) or {}
        with open(os.environ['GITHUB_OUTPUT'],'a') as output:output.write('block_complete='+str(state.get('status')=='complete' and not state.get('pending')).lower()+'\n')


if __name__=='__main__':main()
