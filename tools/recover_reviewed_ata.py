"""Recover one explicitly reviewed ata from its PDF, TR and PNCP item results.

Read-only: never discovers other atas or writes to D1. A purchase item is not
assigned to an ata until a reviewed, fingerprinted ata document establishes it.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path
from catalog import normalize
from refresh_federal import pncp
from refresh_own import SourceError, now, today


def reviewed_documents(manifest, prefix, ata):
    fields=[('ataDocument',prefix+f'/atas/{int(ata)}/arquivos/')]
    needs_catalogue=any(entry.get('code') not in (None,0) for entry in manifest['items'])
    if needs_catalogue or manifest.get('catalogueDocument'):
        if not manifest.get('catalogueDocument'):
            raise ValueError('Documento de catálogo ausente para código informado.')
        fields.append(('catalogueDocument',prefix+'/arquivos/'))
    for field,expected in fields:
        url=urllib.parse.urlparse(manifest[field]['url'])
        if url.scheme!='https' or url.hostname!='pncp.gov.br' or not url.path.startswith(expected):
            raise ValueError('Documento não pertence à ata/compra confirmada: '+field)
        yield field


def supplier_name(value):
    letters=unicodedata.normalize('NFD',value.upper())
    name = ' '.join(''.join(c for c in letters if not unicodedata.combining(c)).split())
    return name.removesuffix('.') if name.endswith(' LTDA.') else name


def verified_catalogue_code(item):
    catalogue=item.get('catalogo')
    value=str(item.get('catalogoCodigoItem') or '')
    if isinstance(catalogue,dict) and catalogue.get('id')==1 and re.fullmatch(r'[0-9]{1,10}',value):
        return int(value)
    return 0


def validate_reviewed(manifest, permission, records, ata_bytes, tr_bytes, tr_text, as_of):
    ident=manifest['pncp']
    if manifest.get('reviewedCompleteItemList') is not True:
        raise ValueError('Revisão integral da lista de itens da ata não confirmada.')
    cnpj,seq,year,ata=re.fullmatch(r'(\d{14})-1-(\d+)/(\d{4})-(\d+)',ident).groups()
    prefix=f'/pncp-api/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}'
    for field in reviewed_documents(manifest, prefix, ata):
        data=ata_bytes if field=='ataDocument' else tr_bytes
        if hashlib.sha256(data).hexdigest()!=manifest[field]['sha256']:
            raise ValueError('Documento oficial alterado desde a revisão: '+field)
    if permission.get('numeroControlePNCP')!=ident:
        raise ValueError('Identidade do detalhe PNCP divergente.')
    if permission.get('possibilidadeAdesao') is not True or permission.get('cancelado') or permission.get('dataCancelamento'):
        raise ValueError('Ata não elegível para adesão no detalhe PNCP.')
    if (permission.get('orgaoEntidade') or {}).get('esferaId')!='F':
        raise ValueError('Esfera federal não confirmada.')
    if str((permission.get('unidadeOrgao') or {}).get('codigoUnidade'))!=manifest['uasg']:
        raise ValueError('UASG do detalhe PNCP divergente.')
    start=str(permission.get('dataVigenciaInicio',''))[:10];end=str(permission.get('dataVigenciaFim',''))[:10]
    if not dt.date.fromisoformat(start).isoformat()<=as_of<=dt.date.fromisoformat(end).isoformat():
        raise ValueError('Ata fora da vigência atual.')
    number,year=manifest['ata'].split('/')
    if int(permission['numeroAtaRegistroPreco'])!=int(number) or str(permission['anoAta'])!=year:
        raise ValueError('Número/ano da ata divergente.')
    document_ata = manifest['ataDocument'].get('number')
    if document_ata is not None and (not isinstance(document_ata,str)
            or not re.fullmatch(r'[1-9][0-9]{0,9}/[0-9]{4}',document_ata)):
        raise ValueError('Número alternativo do PDF inválido.')
    items=manifest['items'];numbers=[i['number'] for i in items]
    if not items or len(numbers)!=len(set(numbers)) or set(records)!=set(numbers):
        raise ValueError('Lista de itens vazia, duplicada ou sem resposta para cada item revisto.')
    rows=[];normalized=[];total=Decimal(0)
    purchase_id=ident.rsplit('-',1)[0]
    registered_supplier=supplier_name(manifest['supplierName'])
    reported_supplier=supplier_name(manifest.get('supplierResultName',manifest['supplierName']))
    if (reported_supplier!=registered_supplier and
        (not reported_supplier.endswith(' LT') or registered_supplier!=reported_supplier+'DA')):
        raise ValueError('Grafia abreviada do fornecedor não comprovada no manifesto.')
    for entry in items:
        n=entry['number'];item,results=records[n]
        if item.get('numeroItem')!=n or not item.get('temResultado'):
            raise ValueError(f'Identidade ou resultado ausente no item {n}.')
        matches=[r for r in results if r.get('numeroItem')==n and r.get('niFornecedor')==manifest['supplierDocument']
            and not r.get('dataCancelamento') and r.get('situacaoCompraItemResultadoId')==1
            and r.get('numeroControlePNCPCompra')==purchase_id]
        if len(matches)!=1:raise ValueError(f'Resultado ativo não é único para o fornecedor da ata no item {n}.')
        result=matches[0]
        if supplier_name(result.get('nomeRazaoSocialFornecedor') or '')!=reported_supplier:
            raise ValueError(f'Razão social divergente no item {n}.')
        price=Decimal(str(result['valorUnitarioHomologado']));quantity=Decimal(str(result['quantidadeHomologada']))
        line_total=Decimal(str(result['valorTotalHomologado']))
        if not all(x.is_finite() and x>=0 for x in (price,quantity,line_total)):
            raise ValueError(f'Valores comerciais inválidos no item {n}.')
        if (price!=Decimal(entry['price']) or quantity!=Decimal(entry['quantity']) or line_total!=Decimal(entry['total'])
            or price*quantity!=line_total):
            raise ValueError(f'Preço, quantidade ou total diverge entre ata e resultado no item {n}.')
        code=entry.get('code')
        if code is None:code=0
        if type(code) is not int or code<0 or (code>0 and not re.search(r'^\s*'+str(n)+r'\s+[^\n]*\b'+str(code)+r'\b',tr_text,re.M)):
            raise ValueError(f'CATMAT/CATSER não confirmado na linha do item {n} no TR.')
        catalogue_code=verified_catalogue_code(item)
        if code>0 and catalogue_code>0 and code!=catalogue_code:
            raise ValueError(f'Código divergente entre o TR e o catálogo oficial do item {n}: {code} e {catalogue_code}.')
        code_source='reviewed_catalogue_document' if code else 'PNCP/catalogoCodigoItem' if catalogue_code else None
        code=code or catalogue_code
        kinds={'M':'Material','S':'Servico'}
        kind=kinds.get(item.get('materialOuServico'))
        if kind is None:raise ValueError(f'Tipo de item não confirmado: {n}.')
        adhesion=entry.get('acceptsAdhesion')
        if adhesion is not None and type(adhesion) is not bool:
            raise ValueError(f'Permissão de adesão revisada inválida no item {n}.')
        adhesion_evidence=entry.get('adhesionEvidence')
        if adhesion is not None:
            if (not isinstance(adhesion_evidence,dict) or type(adhesion_evidence.get('page')) is not int
                or adhesion_evidence['page']<1 or not isinstance(adhesion_evidence.get('excerpt'),str)
                or not adhesion_evidence['excerpt'].strip()):
                raise ValueError(f'Página e trecho da ata obrigatórios para a permissão revisada do item {n}.')
        row=dict(numeroControlePncpAta=ident,codigoUnidadeGerenciadora=manifest['uasg'],
            nomeUnidadeGerenciadora=permission['unidadeOrgao'].get('nomeUnidade',''),
            numeroAtaRegistroPreco=manifest['ata'],numeroCompra=manifest['purchase'],anoCompra=manifest['purchaseYear'],
            objeto=permission.get('objetoCompra',''),dataVigenciaInicial=start,dataVigenciaFinal=end,
            esferaId='F',aceitaAdesao=True,numeroItem=n,codigoItem=code,tipoItem=kind,
            niFornecedor=manifest['supplierDocument'],nomeRazaoSocialFornecedor=manifest['supplierName'],
            descricaoItem=entry['description'],valorUnitario=str(price),quantidadeRegistrada=str(quantity),
            unidadeMedida=entry['unit'])
        normalized.append(normalize(row,as_of))
        row['aceitaAdesao']=adhesion
        row['catalogueCodeSource']=code_source
        if adhesion is not None:
            row['adhesionEvidence']=adhesion_evidence
        rows.append(row);total+=line_total
    if total!=Decimal(manifest['expectedTotal']):raise ValueError('Total geral não corresponde ao documento da ata.')
    return dict(status='recovered_and_cross_checked',pncp=ident,remoteWrites=0,items=len(rows),total=str(total),
        checkedAt=now(),ataDocument=manifest['ataDocument'],catalogueDocument=manifest.get('catalogueDocument'),
        membershipBasis='complete manually reviewed ata PDF; not all items of the purchase',
        quantityMeaning='quantidade registrada; saldo de adesão não confirmado',
        descriptionSource='ata PDF; generic catalogue descriptions not substituted',
        notPublished=True,requiresFreshEligibilityBeforePublish=True,
        publication=str(permission.get('dataPublicacaoPncp',''))[:10],rawRows=rows,normalizedRows=normalized,
        **({'documentAta':document_ata} if document_ata and document_ata!=manifest['ata'] else {}))



def recover_live(manifest, fetch=pncp):
    """Recover only explicitly reviewed item membership; never infer it from supplier."""
    ident=manifest['pncp']
    if manifest.get('reviewedCompleteItemList') is not True:raise ValueError('Lista integral da ata ainda não revisada.')
    cnpj,seq,year,ata=re.fullmatch(r'(\d{14})-1-(\d+)/(\d{4})-(\d+)',ident).groups()
    base=f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}'
    permission=fetch(base+f'/atas/{int(ata)}')
    documents={}
    prefix=f'/pncp-api/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}'
    for field in reviewed_documents(manifest,prefix,ata):
        try:
            with urllib.request.urlopen(manifest[field]['url'],timeout=45) as response:body=response.read(20_000_001)
        except urllib.error.HTTPError as error:
            retry=None
            value=error.headers.get('Retry-After','') if error.headers else ''
            if value.isdigit():retry=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=int(value))).isoformat()
            elif value:
                from email.utils import parsedate_to_datetime
                try:retry=parsedate_to_datetime(value).isoformat()
                except (ValueError,TypeError):pass
            raise SourceError(f'Documento PNCP respondeu HTTP {error.code}.',retry,code=f'http_{error.code}',stage='document_download',details={'document':field,'httpStatus':error.code}) from None
        except OSError:
            raise SourceError('Documento PNCP indisponível por falha de transporte.',code='document_transport_unavailable',stage='document_download',details={'document':field}) from None
        if len(body)>20_000_000 or not body.startswith(b'%PDF'):raise ValueError('Documento inválido ou acima do limite: '+field)
        if hashlib.sha256(body).hexdigest()!=manifest[field]['sha256']:raise ValueError('Documento alterado; exige nova revisão: '+field)
        documents[field]=body
    # These exact TR rows were reviewed against the fingerprinted original.
    # A changed PDF is rejected above; no PDF interpretation is needed each day.
    evidence=manifest.get('catalogueEvidenceRows')
    if not evidence and any(e.get('code') for e in manifest['items']):raise ValueError('Linhas do TR revisadas não disponíveis.')
    evidence=evidence or ''
    records={e['number']:(fetch(base+f"/itens/{e['number']}"),fetch(base+f"/itens/{e['number']}/resultados")) for e in manifest['items']}
    result=validate_reviewed(manifest,permission,records,documents['ataDocument'],documents.get('catalogueDocument',b''),evidence,today())
    result['retrievalMode']='live_official_sources_with_reviewed_documents'
    result['observationStatus']='structured_field_recorded; document_notes_require_separate_review'
    result['itemObservations']={str(n):{'value':item.get('informacaoComplementar'),'status':'informed' if item.get('informacaoComplementar') else 'not_informed_in_consulted_field'} for n,(item,_) in records.items()}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--cache',type=Path,help='Existing official responses and PDF text for reproducible offline validation')
    args=parser.parse_args();m=json.loads(args.manifest.read_text());ident=m['pncp']
    cnpj,seq,year,ata=re.fullmatch(r'(\d{14})-1-(\d+)/(\d{4})-(\d+)',ident).groups()
    base=f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}'
    if args.cache:
        key=ident.replace('/','_')
        files=m['cacheFiles']
        def cache_file(field):
            path=(args.cache/files[field]).resolve()
            if not path.is_relative_to(args.cache.resolve()):raise ValueError('Arquivo fora do cache autorizado.')
            return path
        permission=json.loads(cache_file('ataMetadata').read_text())
        ata_bytes=cache_file('ataPdf').read_bytes()
        tr_bytes=cache_file('cataloguePdf').read_bytes() if m.get('catalogueDocument') else b''
        tr_text=cache_file('catalogueText').read_text() if m.get('catalogueDocument') else ''
        records={e['number']:(json.loads((args.cache/(key+'-item-'+str(e['number'])+'.json')).read_text()),
            json.loads((args.cache/(key+'-results-'+str(e['number'])+'.json')).read_text())) for e in m['items']}
    else:
        result=recover_live(m)
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print(json.dumps({k:v for k,v in result.items() if k not in ('rawRows','normalizedRows')},ensure_ascii=False))
        return
    result=validate_reviewed(m,permission,records,ata_bytes,tr_bytes,tr_text,today())
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in ('rawRows','normalizedRows')},ensure_ascii=False))

if __name__=='__main__':main()
