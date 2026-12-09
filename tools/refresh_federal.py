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
import urllib.error
import urllib.parse
import urllib.request

from catalog import canonical, normalize
from d1_import import D1, ROOT, ata_statements, item_statements, measured, query
from d1_progressive import Meter
from refresh_own import ID, SourceError, flag, load, now, official, snapshot, today, validate_page
from refresh_participants import usage

STATE='refresh-federal-v1'
JOURNAL='''CREATE TABLE IF NOT EXISTS federal_refresh_batches(
 cycle TEXT NOT NULL,step INTEGER NOT NULL,day TEXT NOT NULL,
 rows_written INTEGER,rows_read INTEGER,PRIMARY KEY(cycle,step))'''
PENDING='federal-retry:'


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
            raise SourceError(f'PNCP respondeu HTTP {error.code}.',retry_at) from None
        except (OSError,ValueError):
            raise SourceError('PNCP indisponível ou resposta inválida; dados preservados.') from None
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
        dataFinal=s['day'].replace('-',''),pagina=s['page'],tamanhoPagina=100))
    if data is None:
        if s['page']!=1:raise SourceError('Página PNCP vazia antes da conclusão.')
        data=dict(data=[],totalRegistros=0,totalPaginas=0,numeroPagina=1)
    if (not isinstance(data,dict) or not isinstance(data.get('data'),list)
        or type(data.get('totalRegistros')) is not int or data['totalRegistros']<0
        or type(data.get('totalPaginas')) is not int or data['totalPaginas']<0
        or data.get('numeroPagina')!=s['page']):
        raise SourceError('Página incremental PNCP incompleta ou incorreta.')
    if s['expected'] is not None and (s['expected']!=data['totalRegistros'] or s['pages']!=data['totalPaginas']):
        raise SourceError('Totais PNCP mudaram entre páginas; recorte precisa ser reiniciado.')
    rows=data['data']
    if not rows and data['totalRegistros']:raise SourceError('Página PNCP vazia com registros pendentes.')
    fingerprint=hashlib.sha256(canonical(rows).encode()).hexdigest()
    if fingerprint in s['pageHashes'] and rows:raise SourceError('PNCP repetiu uma página de alterações.')
    ids=[]
    for row in rows:
        ident=row.get('numeroControlePNCPAta')
        if not ID.fullmatch(str(ident)):raise SourceError('Alteração PNCP sem identificador válido.')
        ids.append(ident)
    s.update(queue=list(dict.fromkeys(ids)),index=0,expected=data['totalRegistros'],pages=data['totalPaginas'],
             seen=s['seen']+len(rows),pageHashes=s['pageHashes']+[fingerprint],phase='atas')
    return s


def next_page(s):
    if s['page']<max(1,s['pages']):
        s.update(page=s['page']+1,phase='scan',queue=[],index=0)
        return
    if s['seen']!=s['expected']:raise SourceError('Total PNCP divergente; conclusão bloqueada.')
    s['scannedThrough']=s['day']
    if s['day']<s['until']:
        s.update(day=(dt.date.fromisoformat(s['day'])+dt.timedelta(days=1)).isoformat(),
                 page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0,phase='scan')
    else:s.update(phase='verify',queue=[],index=0)


def normalized_ata(ident, raw, items, permission, day):
    """The whole response is validated before generating any catalogue mutations."""
    if raw.get('numeroControlePncpAta')!=ident or not re.fullmatch(r'\d{6}',str(raw.get('codigoUnidadeGerenciadora',''))):
        raise SourceError('Metadados Compras.gov.br não correspondem à ata.')
    result={}
    for item in items:
        if item.get('numeroControlePncpAta')!=ident:
            raise SourceError('Compras.gov.br retornou item de outra ata.')
        if str(item.get('codigoUnidadeGerenciadora'))!=str(raw['codigoUnidadeGerenciadora']):
            raise SourceError('UASG do item divergente da ata.')
        if item.get('aceitaAdesao') is not None and type(item['aceitaAdesao']) is not bool:
            raise SourceError('Permissão do item em formato inválido; ata preservada.')
        if flag(item.get('itemExcluido')) or item.get('dataHoraExclusao') or item.get('aceitaAdesao') is False:
            continue
        merged=dict(raw,**item)
        merged.update(objeto=raw.get('objeto') or permission.get('objetoCompra',''),
            dataVigenciaInicial=permission['dataVigenciaInicio'],dataVigenciaFinal=permission['dataVigenciaFim'],
            esferaId='F',aceitaAdesao=True)
        try:row=normalize(merged,day)
        except (ValueError,KeyError,TypeError) as error:
            raise SourceError('Item incompleto ou inválido; ata anterior preservada.') from error
        row['document']=row.pop('supplier')
        key=(row['item'],row['document'])
        if key in result and result[key]!=row:
            raise SourceError('Item/fornecedor duplicado com dados conflitantes.')
        result[key]=row
    return [result[k] for k in sorted(result)]


def prepare_ata(client, ident, fetch=pncp, compras=official):
    match=ID.fullmatch(ident)
    if not match:raise SourceError('Identificador de ata inválido.')
    cnpj,seq,year,ata_seq=re.fullmatch(r'(\d{14})-1-(\d+)/(\d{4})-(\d+)',ident).groups()
    org=load(client,'federal-org:'+cnpj)
    nonfederal_cache=(org and org.get('sphere') in ('E','M','D')
        and (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(org['checkedAt'])).total_seconds()<7*86400)
    # Only a recent official non-federal classification can skip detail calls.
    # Federal permission and vigência are always read afresh for each ata.
    permission=(dict(numeroControlePNCP=ident,orgaoEntidade={'esferaId':org['sphere']})
        if nonfederal_cache else fetch(f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}/atas/{int(ata_seq)}'))
    if not isinstance(permission,dict):raise SourceError('Ata sem resposta PNCP completa.')
    if permission.get('numeroControlePNCP')!=ident:
        raise SourceError('Identificador PNCP divergente; ata preservada.')
    sphere=(permission.get('orgaoEntidade') or {}).get('esferaId')
    if sphere not in ('F','E','M','D'):
        purchase=fetch(f'consulta/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}')
        sphere=(purchase.get('orgaoEntidade') or {}).get('esferaId') if isinstance(purchase,dict) else None
    if sphere not in ('F','E','M','D'):raise SourceError('Esfera do órgão não confirmada; ata preservada.')
    day=today()
    cancelled=flag(permission.get('cancelado')) or bool(permission.get('dataCancelamento'))
    eligible=sphere=='F' and not cancelled
    if eligible:
        if type(permission.get('possibilidadeAdesao')) is not bool:
            raise SourceError('Permissão de adesão ausente; ata preservada.')
        try:
            start=dt.date.fromisoformat(str(permission['dataVigenciaInicio'])[:10]).isoformat()
            end=dt.date.fromisoformat(str(permission['dataVigenciaFim'])[:10]).isoformat()
        except (KeyError,ValueError):raise SourceError('Vigência PNCP incompleta; ata preservada.') from None
        if start>end:raise SourceError('Vigência PNCP contraditória; ata preservada.')
        eligible=permission['possibilidadeAdesao'] and start<=day<=end
    rows=[]
    if eligible:
        data=compras('1.1_consultarARP_Id',dict(numeroControlePncpAta=ident))
        atas=validate_page(data)
        if data['totalPaginas']>1 or len(atas)!=data['totalRegistros'] or len(atas)!=1:
            raise SourceError('Metadados de ata incompletos no Compras.gov.br.')
        raw=atas[0]
        if flag(raw.get('ataExcluido')) or raw.get('dataHoraExclusao'):
            raise SourceError('Fontes divergem sobre exclusão da ata; dados preservados.')
        data=compras('2.1_consultarARPItem_Id',dict(numeroControlePncpAta=ident))
        items=validate_page(data)
        if data['totalPaginas']>1 or len(items)!=data['totalRegistros']:
            raise SourceError('Lista de itens incompleta; ata preservada.')
        if not items and int(raw.get('quantidadeItens') or 0)>0:
            raise SourceError('Ata informa itens mas a resposta está vazia; dados preservados.')
        rows=normalized_ata(ident,raw,items,permission,day)
    digest=hashlib.sha256(canonical([sphere,eligible,rows]).encode()).hexdigest()
    previous=client.rows('SELECT fingerprint FROM federal_ata_checks WHERE pncp=?',ident)
    old_count=client.rows('SELECT count(*) n FROM items WHERE ata_id=(SELECT id FROM atas WHERE pncp=?)',ident)[0]['n']
    writes=[]
    if not previous or previous[0]['fingerprint']!=digest or len(rows)!=old_count:
        if rows:
            writes+=ata_statements(rows[0])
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
    if sphere!='F' and not nonfederal_cache:
        writes.append(snapshot('federal-org:'+cnpj,dict(sphere=sphere,checkedAt=now(),source='PNCP/orgaoEntidade.esferaId'),now()))
    if len(writes)>850 or len(canonical(writes).encode())>480000:
        raise SourceError('Ata excede o lote atômico; fracionamento exige conferência. Dados preservados.')
    changed=bool(rows or old_count) and (not previous or previous[0]['fingerprint']!=digest or len(rows)!=old_count)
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


def run(client, fetch=pncp, compras=official, max_steps=30000,seconds=18000,plan='free',state_key=STATE,since=None,verify_saved=True):
    if plan not in ('free','paid') or not 1<=max_steps<=50000 or not 1<=seconds<=18000:
        raise ValueError('Limites inválidos')
    client=Meter(client)
    client.batch([query(JOURNAL),query('CREATE INDEX IF NOT EXISTS federal_refresh_day ON federal_refresh_batches(day)'),
        query('''CREATE TABLE IF NOT EXISTS federal_ata_checks(pncp TEXT PRIMARY KEY,
          fingerprint TEXT NOT NULL,checked_at TEXT NOT NULL,eligible INTEGER NOT NULL CHECK(eligible IN(0,1)))''')])
    meta=metadata(client)
    if meta.get('initialLoadComplete') is not True:raise ValueError('Carga inicial não concluída.')
    s=load(client,state_key)
    if not s:s=new_state(meta,client.rows('SELECT COALESCE(MAX(id),0) n FROM atas')[0]['n'],since,verify_saved)
    elif s['status']=='complete':
        recent_due=(s.get('recentOnly') and s.get('completedAt')
            and (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(s['completedAt'])).total_seconds()>=3600)
        if s['until']==today() and not recent_due:return dict(status='complete',checked=s['checked'],coverageCurrent=False)
        s=copy.deepcopy(s)
        s.update(cycle=now(),startedAt=now(),step=0,day=max(s['baseline'],since or (dt.date.fromisoformat(s['until'])-dt.timedelta(days=2)).isoformat()),
            until=today(),phase='scan',page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0,
            verifyCursor=0,verifyUntil=client.rows('SELECT COALESCE(MAX(id),0) n FROM atas')[0]['n'],status='running',retryAt=None)
    # Both lanes share the global catalogue; refresh counters on every resume.
    s['count']=int(meta['count']);s['catalogRevision']=meta.get('revision',s['catalogRevision'])
    s['recentThrough']=meta.get('recentThrough')
    pending_prefix=PENDING if state_key==STATE else 'federal-recent-retry:'
    deadline=time.monotonic()+seconds
    # Reserve daily capacity for own atas and GCALC instead of starving them.
    budget=12000 if plan=='free' else 5000000
    completed_steps=0
    while completed_steps<max_steps:
        if s['status']=='complete':return dict(status='complete',checked=s['checked'],coverageCurrent=False)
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
        writes=[];ident=None;pending_id=None
        try:
            if s['phase']=='scan':next_s=scan_page(s,fetch)
            elif s['phase']=='atas':
                if s['index']<len(s['queue']):ident=s['queue'][s['index']]
                else:next_page(next_s)
            elif s['phase']=='verify':
                row=(client.rows('SELECT id,pncp FROM atas WHERE id>? AND id<=? AND end>=? ORDER BY id LIMIT 1',s['verifyCursor'],s['verifyUntil'],today()) if s.get('verifySaved',True) else [])
                if row:ident=row[0]['pncp'];next_s['verifyCursor']=row[0]['id']
                else:next_s['phase']='pending'
            elif s['phase']=='pending':
                row=client.rows("SELECT id,payload FROM snapshots WHERE id>=? AND id<? ORDER BY json_extract(payload,'$.retryAt'),id LIMIT 1",pending_prefix,pending_prefix+'\uffff')
                if row:
                    entry=json.loads(row[0]['payload'])
                    if dt.datetime.fromisoformat(entry['retryAt'])>dt.datetime.now(dt.timezone.utc):
                        return dict(status='paused',reason='pending_atas',retryAt=entry['retryAt'])
                    ident=entry['pncp'];pending_id=row[0]['id']
                else:next_s.update(status='complete',completedAt=now())
            else:raise ValueError('Fase federal desconhecida')
            if ident:
                data,delta,changed=prepare_ata(client,ident,fetch,compras)
                writes+=data
                next_s.update(count=s['count']+delta,checked=s['checked']+1,changed=s['changed']+int(changed))
                if changed:next_s['catalogRevision']=f"federal:{s['cycle']}:{s['step']+1}"
                writes.append(query('DELETE FROM snapshots WHERE id=?',pending_prefix+ident))
                if s['phase']=='atas':next_s['index']+=1
            next_s.update(retryAt=None,error=None,attempts=0)
        except SourceError as error:
            next_s=copy.deepcopy(s)
            attempts=s.get('attempts',0)+1
            retry=error.retry_at or (dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=60)).isoformat()
            next_s.update(attempts=attempts,retryAt=retry,error=str(error))
            writes=[]
            if ident and attempts>=2 and 'HTTP 429' not in str(error) and not error.retry_at:
                writes.append(snapshot(pending_prefix+ident,dict(pncp=ident,error=str(error),
                    retryAt=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5)).isoformat()),now()))
                if s['phase']=='atas':next_s['index']+=1
                elif s['phase']=='verify':next_s['verifyCursor']=row[0]['id']
                next_s.update(retryAt=None,attempts=0)
            elif s['phase']=='scan' and attempts>=2 and 'Totais PNCP mudaram' in str(error):
                # Re-read this day's pages. Per-ata writes are idempotent.
                next_s.update(page=1,pages=None,expected=None,seen=0,pageHashes=[],queue=[],index=0)
        pending=client.rows('SELECT count(*) n FROM snapshots WHERE id>=? AND id<?',pending_prefix,pending_prefix+'\uffff')[0]['n']
        for w in writes:
            if w['params'] and isinstance(w['params'][0],str) and w['params'][0].startswith(pending_prefix):
                exists=bool(client.rows('SELECT id FROM snapshots WHERE id=?',w['params'][0]))
                pending+=(0 if exists else 1) if w['sql'].startswith('INSERT') else (-1 if exists else 0)
        next_s.update(step=s['step']+1,pending=pending,lastAttemptAt=now())
        writes+=meta_writes(coverage(next_s,pending))+[snapshot(state_key,next_s,now()),
            query('INSERT INTO federal_refresh_batches(cycle,step,day) VALUES(?,?,?)',s['cycle'],s['step'],day)]
        if len(canonical(writes).encode())>500000:raise ValueError('Ata excede 500 KB; preservada sem truncamento.')
        result=client.batch(writes)
        cost=measured(result);reads=client.reads
        client.batch([query('UPDATE federal_refresh_batches SET rows_written=?,rows_read=? WHERE cycle=? AND step=? AND rows_written IS NULL',cost+10,reads+100,s['cycle'],s['step'])])
        client.reads=0;s=next_s
        completed_steps+=1
        print(canonical(dict(status=s['status'],phase=s['phase'],day=s['day'],page=s['page'],
            checked=s['checked'],changed=s['changed'],items=s['count'],pending=pending,error=s.get('error'))),flush=True)
    return dict(status=s['status'],reason='max_steps',checked=s['checked'],coverageCurrent=False)


def run_recent_first(client,fetch=pncp,compras=official,**kwargs):
    started=time.monotonic()
    # Source backoff applies to both lanes; switching priorities must not bypass it.
    for key in (STATE,'refresh-federal-recent-v1'):
        state=load(client,key)
        if state and state.get('retryAt') and dt.datetime.fromisoformat(state['retryAt'])>dt.datetime.now(dt.timezone.utc):
            return dict(status='paused',reason='source_retry',retryAt=state['retryAt'],lane='recent')
    since=(dt.date.fromisoformat(today())-dt.timedelta(days=1)).isoformat()
    recent=run(client,fetch,compras,state_key='refresh-federal-recent-v1',since=since,verify_saved=False,**kwargs)
    if recent['status']!='complete' and recent.get('reason')!='pending_atas':
        return dict(recent,lane='recent')
    remaining=int(kwargs.get('seconds',18000)-(time.monotonic()-started))
    if remaining<180:return dict(recent,lane='recent',reason='time')
    return dict(run(client,fetch,compras,**dict(kwargs,seconds=remaining)),lane='history')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--plan',choices=('free','paid'),default='free')
    parser.add_argument('--max-steps',type=int,default=30000)
    parser.add_argument('--seconds',type=int,default=18000)
    parser.add_argument('--recent-first',action='store_true')
    args=parser.parse_args()
    if not args.apply:
        print(canonical(dict(mode='inspection-only',remoteWrites=0)));return
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    runner=run_recent_first if args.recent_first else run
    print(canonical(runner(client,plan=args.plan,max_steps=args.max_steps,seconds=args.seconds)))


if __name__=='__main__':main()
