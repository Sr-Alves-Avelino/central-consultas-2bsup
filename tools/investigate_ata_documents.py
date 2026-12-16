"""Read only: investigate a fixed list of failed atas, never discover new ones.

Download official ata documents to private scratch. Publish only metadata and
fingerprints in the case report; signatures, contacts and personal IDs are omitted.
"""
import argparse
import concurrent.futures
import hashlib
import json
import re
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from refresh_federal import pncp
from refresh_own import SourceError, now


def investigate(ident, destination, stop):
    if stop.is_set():return dict(pncp=ident,status='not_attempted_source_retry')
    match=re.fullmatch(r'(\d{14})-1-(\d+)/(\d{4})-(\d+)',ident)
    if not match:return dict(pncp=ident,status='invalid_identifier')
    cnpj,seq,year,ata=match.groups()
    case=destination/ident.replace('/','_');case.mkdir(parents=True,exist_ok=True)
    result=dict(pncp=ident,checkedAt=now(),documents=[],remoteWrites=0)
    base=f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}/atas/{int(ata)}'
    stage='ata_metadata'
    try:
        metadata=pncp(base)
        if not isinstance(metadata,dict) or metadata.get('numeroControlePNCP')!=ident:
            raise SourceError('Detalhe da ata não corresponde ao identificador consultado.',code='case_identity_mismatch')
        (case/'ata.json').write_text(json.dumps(metadata,ensure_ascii=False))
        result.update(ata=metadata.get('numeroAtaRegistroPreco'),year=metadata.get('anoAta'),
            uasg=(metadata.get('unidadeOrgao') or {}).get('codigoUnidade'),
            source=metadata.get('usuarioNome'),publication=metadata.get('dataPublicacaoPncp'),
            permission=metadata.get('possibilidadeAdesao'),
            metadataUrl='https://pncp.gov.br/api/'+base)
        stage='document_list'
        docs=pncp(base+'/arquivos')
        if not isinstance(docs,list):
            raise SourceError('Listagem de documentos em formato inesperado.',code='document_list_schema_invalid')
        (case/'documents.json').write_text(json.dumps(docs,ensure_ascii=False))
        primary=[d for d in docs if d.get('tipoDocumentoId')==11]
        if not primary:
            alternate = [doc for doc in docs if doc.get('tipoDocumentoId') == 16
                         and re.match(r'^ata[ _-]+de[ _-]+registro[ _-]+de[ _-]+pre[çc]os\b|'
                                      r'^ata_de_registro_de_pre[çc]os_', str(doc.get('titulo', '')), re.I)]
            if len(alternate) == 1:
                primary = alternate
        result['primaryDocuments']=len(primary)
        if len(primary)>10:raise SourceError('Mais de dez documentos principais; revisão individual necessária.',code='document_versions_need_review')
        for doc in primary:
            stage='document_download'
            lower_url = doc.get('url')
            upper_url = doc.get('URL')
            if lower_url and upper_url and lower_url != upper_url:
                raise SourceError('A listagem informa dois endereços diferentes para o documento.',
                                  code='document_url_conflict')
            url = lower_url or upper_url
            if not isinstance(url, str) or not url:
                raise SourceError('A listagem não informa o endereço do documento.', code='document_url_missing')
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme!='https' or parsed.hostname not in ('pncp.gov.br','www.pncp.gov.br'):
                raise SourceError('URL do documento fora do PNCP.',code='document_host_invalid')
            with urllib.request.urlopen(url,timeout=35) as response:content=response.read(15_000_001)
            if len(content)>15_000_000:raise SourceError('Documento excede limite individual; não foi truncado.',code='document_too_large')
            if not content.startswith(b'%PDF'):raise SourceError('Arquivo oficial não é PDF.',code='document_not_pdf')
            pdf=case/('document-'+str(doc['sequencialDocumento'])+'.pdf');pdf.write_bytes(content)
            evidence = dict(url=url, sequence=doc['sequencialDocumento'],
                            sha256=hashlib.sha256(content).hexdigest(), bytes=len(content),
                            textAccessible=False)
            result['documents'].append(evidence)
            stage='document_text_extraction'
            textfile=pdf.with_suffix('.txt')
            subprocess.run(['pdftotext','-layout',str(pdf),str(textfile)],check=True,capture_output=True,timeout=45)
            text=textfile.read_text()
            if doc.get('tipoDocumentoId') == 16:
                identity = re.search(r'ATA DE REGISTRO DE PREÇOS\s+N[º°o.]?\s*(\d+)\s*/\s*(\d{4})',
                                     text[:6000], re.I)
                expected = str(metadata.get('numeroAtaRegistroPreco') or '').lstrip('0')
                if not identity or identity[1].lstrip('0') != expected or identity[2] != str(metadata.get('anoAta')):
                    raise SourceError('Anexo alternativo sem número e ano da ata confirmados no texto.',
                                      code='alternate_document_identity_unconfirmed')
                evidence['originalDocumentType'] = 16
            evidence.update(pages=text.count('\f'), textCharacters=len(text), textAccessible=len(text.strip())>100,
                            priceTablePresent=bool(re.search(r'PRE[ÇC]OS.*(?:ESPECIFICA|QUANTITATIVOS)',text,re.I)))
        result['status']='official_document_accessible' if any(d['textAccessible'] for d in result['documents']) else 'needs_document_or_ocr_review'
        if result['status'] == 'needs_document_or_ocr_review':
            result.update(stage='document_text_extraction' if primary else 'document_list',
                          errorCode='pdf_text_insufficient' if primary else 'primary_document_missing')
        result['itemsValidatedForImport']=False
    except SourceError as error:
        result.update(status='source_error',stage=stage,errorCode=error.code or 'pncp_source_failure',message=str(error),retryAt=error.retry_at)
        if error.retry_at or 'HTTP 429' in str(error):stop.set()
    except urllib.error.HTTPError as error:
        result.update(status='document_access_error',stage=stage,errorCode=f'http_{error.code}',
            message=f'Download do documento retornou HTTP {error.code}.')
        if error.code==429 or (error.headers and error.headers.get('Retry-After')):stop.set()
    except subprocess.TimeoutExpired:
        result.update(status='needs_document_or_ocr_review', stage=stage, errorCode='pdf_text_extraction_timeout',
                      message='A extração do PDF excedeu o tempo previsto.')
    except subprocess.CalledProcessError:
        result.update(status='needs_document_or_ocr_review',stage=stage,errorCode='pdf_text_extraction_failed',
            message='PDF obtido; extração de texto falhou e exige análise do arquivo.')
    except Exception as error:
        result.update(status='document_access_error',stage=stage,errorCode='document_processing_failed',
            message='Falha na etapa '+stage,errorType=type(error).__name__)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue',required=True,type=Path)
    parser.add_argument('--destination',required=True,type=Path)
    parser.add_argument('--report',required=True,type=Path)
    args=parser.parse_args()
    queue=json.loads(args.queue.read_text())
    ids=list(dict.fromkeys(row['pncp'] for row in queue['cases']))
    args.destination.mkdir(parents=True,exist_ok=True)
    results=[];stop=threading.Event()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures=[executor.submit(investigate,ident,args.destination,stop) for ident in ids]
        for future in concurrent.futures.as_completed(futures):
            case=future.result();results.append(case)
            print(json.dumps({k:v for k,v in case.items() if k!='documents'},ensure_ascii=False),flush=True)
            args.report.write_text(json.dumps(dict(totalCases=len(ids),examined=len(results),remoteWrites=0,
                discovery='paused',checkedAt=now(),cases=sorted(results,key=lambda x:x['pncp'])),ensure_ascii=False,indent=2))
    print(json.dumps(dict(total=len(ids),examined=len(results),accessible=sum(x['status']=='official_document_accessible' for x in results)),ensure_ascii=False),flush=True)

if __name__=='__main__':main()
