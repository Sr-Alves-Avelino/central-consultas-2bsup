"""Bounded recovery using exact identities and complete official responses."""
import datetime as dt
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from catalog import canonical
from refresh_own import ID, SourceError, validate_page

_CACHE = {}


def complete_rows(fetch, path, params, max_pages=20):
    rows, hashes, totals = [], set(), None
    for page in range(1, max_pages+1):
        data=fetch(path, dict(params, pagina=page, tamanhoPagina=100))
        part=validate_page(data, page)
        current=(data['totalRegistros'],data['totalPaginas'])
        if totals is not None and current!=totals:
            raise SourceError('Totais mudaram durante recuperação; resposta não utilizada.')
        totals=current
        fingerprint=hashlib.sha256(canonical(part).encode()).hexdigest()
        if part and fingerprint in hashes:
            raise SourceError('Página repetida durante recuperação; resposta não utilizada.')
        hashes.add(fingerprint);rows.extend(part)
        if page>=max(1,data['totalPaginas']):
            if len(rows)!=data['totalRegistros']:
                raise SourceError('Recuperação paginada incompleta; dados preservados.')
            return rows
    raise SourceError('Recuperação excede limite de páginas; dados preservados.')


def ata_number(value):
    match=re.fullmatch(r'0*(\d+)/(\d{4})',str(value or ''))
    return (int(match[1]),match[2]) if match else None


def same_contract(item, ata):
    try:
        return (str(item['codigoUnidadeGerenciadora'])==str(ata['codigoUnidadeGerenciadora'])
          and ata_number(item.get('numeroAtaRegistroPreco')) is not None
          and ata_number(item['numeroAtaRegistroPreco'])==ata_number(ata.get('numeroAtaRegistroPreco'))
          and bool(item.get('idCompra')) and str(item['idCompra'])==str(ata.get('idCompra'))
          and all(dt.date.fromisoformat(str(item[field])[:10])==dt.date.fromisoformat(str(ata[field])[:10])
                  for field in ('dataVigenciaInicial','dataVigenciaFinal')))
    except (KeyError,ValueError,TypeError):
        return False


def metadata_for_item(item, fetch):
    try:
        start=dt.date.fromisoformat(str(item['dataVigenciaInicial'])[:10]).isoformat()
        manager=str(item['codigoUnidadeGerenciadora'])
    except (KeyError,ValueError,TypeError):
        raise SourceError('Identidade e vigência insuficientes para cruzamento.') from None
    if not re.fullmatch(r'\d{6}',manager):raise SourceError('UASG inválida para cruzamento.')
    params=dict(codigoUnidadeGerenciadora=manager,dataVigenciaInicialMin=start,dataVigenciaInicialMax=start)
    cache_key=(fetch,canonical(params))
    cached=_CACHE.get(cache_key)
    if cached and time.monotonic()-cached[0]<60:
        rows=cached[1]
    else:
        rows=complete_rows(fetch,'1_consultarARP',params)
        if len(_CACHE)>=128:_CACHE.clear()
        _CACHE[cache_key]=(time.monotonic(),rows)
    matches=[row for row in rows if same_contract(item,row)]
    if len(matches)!=1 or not ID.fullmatch(str(matches[0].get('numeroControlePncpAta',''))):
        raise SourceError('Cruzamento sem ata PNCP única; pendência preservada.')
    return matches[0]


def recover_identity(item, fetch):
    metadata=metadata_for_item(item,fetch)
    existing=item.get('numeroControlePncpAta')
    if existing and existing!=metadata['numeroControlePncpAta']:
        raise SourceError('Identificador PNCP contradiz cruzamento oficial.')
    return dict(item,numeroControlePncpAta=metadata['numeroControlePncpAta'],
        identityRecovery={'source':'Compras.gov/1_consultarARP',
          'criteria':['UASG','idCompra','ata','vigenciaInicial','vigenciaFinal']})


def recover_items(raw, fetch):
    if not ID.fullmatch(str(raw.get('numeroControlePncpAta',''))):
        raise SourceError('Metadados sem identificador para recuperação de itens.')
    start=str(raw.get('dataVigenciaInicial',''))[:10]
    try:dt.date.fromisoformat(start)
    except ValueError:raise SourceError('Vigência ausente para recuperar itens.') from None
    if not raw.get('numeroCompra') or not raw.get('idCompra'):
        raise SourceError('Pregão ausente para recuperar itens.')
    params=dict(codigoUnidadeGerenciadora=str(raw['codigoUnidadeGerenciadora']),
      dataVigenciaInicialMin=start,dataVigenciaInicialMax=start,numeroCompra=raw['numeroCompra'])
    rows=complete_rows(fetch,'2_consultarARPItem',params)
    matched=[row for row in rows if same_contract(row,raw)]
    output={}
    for row in matched:
        if row.get('numeroControlePncpAta') not in (None,'',raw['numeroControlePncpAta']):
            raise SourceError('Item contradiz identificador da ata no cruzamento.')
        if not str(row.get('numeroItem','')).isdigit():
            raise SourceError('Número do item continua ausente após cruzamento.')
        candidate=dict(row,numeroControlePncpAta=raw['numeroControlePncpAta'])
        key=(str(int(row['numeroItem'])),str(row.get('niFornecedor','')))
        if key in output and output[key]!=candidate:
            raise SourceError('Itens conflitantes no cruzamento; ata preservada.')
        output[key]=candidate
    try:expected=int(raw['quantidadeItens'])
    except (KeyError,TypeError,ValueError):
        raise SourceError('Quantidade de itens ausente ou inválida nos metadados; completude não comprovada.',code='item_count_missing',stage='compras_items',details={'field':'quantidadeItens'}) from None
    if expected<0 or len(output)!=expected:
        raise SourceError('Cruzamento de itens não comprovou quantidade completa.',code='items_count_mismatch',stage='compras_items',details={'expected':expected,'matched':len(output),'endpoint':'2_consultarARPItem'})
    return list(output.values())


def reference(path, params):
    url='https://dadosabertos.compras.gov.br/modulo-uasg/'+path+'?'+urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url,timeout=25) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise SourceError('Cadastro do órgão excede limite.')
            return json.loads(raw)
    except urllib.error.HTTPError as error:
        retry_at=None
        value=error.headers.get('Retry-After','') if error.headers else ''
        try:
            if value.isdigit():
                retry_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=int(value))).isoformat()
            elif value:
                from email.utils import parsedate_to_datetime
                retry_at=parsedate_to_datetime(value).astimezone(dt.timezone.utc).isoformat()
        except (ValueError,TypeError,OverflowError):pass
        raise SourceError(f'Cadastro oficial do órgão HTTP {error.code}.',retry_at) from None
    except (OSError,ValueError):
        raise SourceError('Cadastro oficial do órgão indisponível; classificação preservada.') from None


def registry_sphere(cnpj, fetch=reference):
    spheres=set()
    for active in ('true','false'):
        rows=complete_rows(fetch,'2_consultarOrgao',dict(cnpjCpfOrgao=cnpj,statusOrgao=active))
        for row in rows:
            if str(row.get('cnpjCpfOrgao'))!=cnpj:
                raise SourceError('Cadastro do órgão retornou outro CNPJ.',code='registry_cnpj_mismatch',stage='organization',details={'field':'cnpjCpfOrgao','endpoint':'2_consultarOrgao'})
            sphere={'FEDERAL':'F','ESTADUAL':'E','MUNICIPAL':'M','DISTRITAL':'D',
                    'F':'F','E':'E','M':'M','D':'D','N':'N','NÃO SE APLICA':'N','NAO SE APLICA':'N'}.get(str(row.get('esfera','')).strip().upper())
            if sphere:spheres.add(sphere)
        if spheres:break
    if len(spheres)>1:raise SourceError('Cadastro do órgão possui esferas conflitantes.',code='registry_sphere_conflict',stage='organization',details={'field':'esfera','recognizedSpheres':sorted(spheres)})
    return next(iter(spheres),None)


def retry_details(error, attempts=1, moment=None):
    moment=moment or dt.datetime.now(dt.timezone.utc)
    text=str(error)
    transport=any(token in text for token in ('HTTP 429','HTTP 5','indisponível','timeout'))
    category='transport' if transport else 'incomplete_source'
    seconds=min(900 if transport else 21600,(60 if transport else 1800)*2**min(max(attempts-1,0),8))
    deadline=moment+dt.timedelta(seconds=seconds)
    if error.retry_at:
        try:deadline=max(deadline,dt.datetime.fromisoformat(error.retry_at))
        except ValueError:pass
    return dict(category=category,attempts=attempts,retryAt=deadline.isoformat(),
        errorCode=error.code or 'legacy_source_error',stage=error.stage,details=error.details)


def supplier_from_units(item, rows, target):
    """Recover a missing document only from unambiguous, fully fetched units."""
    candidates=[]
    for row in rows:
        if str(row.get('codigoUnidade'))!=target or str(row.get('tipoUnidade','')).upper()!='PARTICIPANTE' or row.get('dataHoraExclusao'):
            continue
        if (str(row.get('unidadeGerenciadora'))!=str(item.get('codigoUnidadeGerenciadora'))
            or ata_number(row.get('numeroAta'))!=ata_number(item.get('numeroAtaRegistroPreco'))
            or not str(row.get('numeroItem','')).isdigit()
            or int(row['numeroItem'])!=int(item['numeroItem'])
            or str(row.get('descricaoItem','')).strip()!=str(item.get('descricaoItem','')).strip()):
            raise SourceError('Unidade não confirmou identidade e descrição para recuperar fornecedor.')
        text=str(row.get('fornecedor',''))
        raw,separator,name=text.partition(' - ')
        doc=re.sub(r'[.\-/\s]','',raw)
        if not separator or not re.fullmatch(r'\d{11}|\d{14}',doc) or not name.strip():
            raise SourceError('Documento de fornecedor ausente na unidade participante.')
        candidates.append((doc,name.strip()))
    if len(set(candidates))!=1:
        raise SourceError('Fornecedor não é único na unidade participante; pendência preservada.')
    doc,name=candidates[0]
    return dict(item,niFornecedor=doc,nomeRazaoSocialFornecedor=name,
        supplierRecovery={'source':'Compras.gov/3_consultarUnidadesItem','target':target})


def validate_item(item):
    from decimal import Decimal, InvalidOperation
    try:
        value=Decimal(str(item['valorUnitario']))
        valid=value.is_finite() and value>=0
    except (KeyError,InvalidOperation,ValueError,TypeError):
        valid=False
    if (not valid or not str(item.get('numeroItem','')).isdigit()
        or int(item['numeroItem'])<1 or not str(item.get('descricaoItem') or '').strip()):
        raise SourceError('Descrição, número ou preço do item incompleto; confirmação anterior preservada.')
