"""Triage federal ata documents without writing to D1 or creating import manifests."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
import time

from d1_import import D1, ROOT
from d1_progressive import Meter
from inspect_pending_atas import ReadOnly
from investigate_ata_documents import investigate
from recover_reviewed_ata import recover_live, supplier_name, verified_catalogue_code
from refresh_federal import NEW_END, NEW_PENDING, NEW_START, pncp
from refresh_own import ID, SourceError, today

DOCS = ROOT / 'docs/recuperacao-individual'
POSITIVE = re.compile(
    r'poderão aderir à ata de registro de preços na condição de não participantes'
    r'|poderá utilizar-se desta ata de registro de preços qualquer órgão ou entidade que não tenha participado',
    re.I)
NEGATIVE = re.compile(
    r'não (?:será admitida|será permitida|se admite) a adesão'
    r'|(?:é|fica) vedada a adesão'
    r'|somente será permitida a adesão posterior', re.I)
CNPJ = re.compile(r'\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b')
MONEY = r'(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}'
ITEM_ROW = re.compile(
    rf'^\s*(?P<item>\d{{1,5}})\s{{2,}}.*?\s{{2,}}(?P<quantity>\d+(?:\.\d{{3}})*)\s{{2,}}'
    rf'(?:R\$\s*)?(?P<price>{MONEY})(?:\s{{2,}}(?:R\$\s*)?(?P<total>{MONEY}))?\s*$',
    re.M)
HEADING = re.compile(r'relação de itens da ata|preço unit\.|valor unitário|unitário\s+registrado', re.I)


def clause_pages(text, pattern):
    # Join the end of one PDF page to the start of the next before matching.
    pages = [' '.join(p.split()) for p in text.split('\f')]
    return [n for n, page in enumerate(pages, 1) if
            pattern.search(page) or (n < len(pages) and
            any(match.start() < len(page[-180:]) < match.end()
                for match in pattern.finditer(page[-180:] + ' ' + pages[n][:180])))]


def item_rows(text):
    rows = []
    for page, content in enumerate(text.split('\f'), 1):
        if not HEADING.search(content):
            continue
        for match in ITEM_ROW.finditer(content):
            item = int(match['item'])
            quantity = Decimal(match['quantity'].replace('.', ''))
            price = Decimal(match['price'].replace('.', '').replace(',', '.'))
            total = (Decimal(match['total'].replace('.', '').replace(',', '.'))
                     if match['total'] else None)
            rows.append((page, item, quantity, price, total))
    return rows


def exact_result(results, item, quantity, price, total, purchase, documents, text):
    matches = []
    for row in results:
        doc = row.get('niFornecedor')
        name = row.get('nomeRazaoSocialFornecedor') or ''
        if (row.get('numeroItem') != item or row.get('numeroControlePNCPCompra') != purchase
            or row.get('situacaoCompraItemResultadoId') != 1 or row.get('dataCancelamento')
            or doc not in documents or not name.strip() or supplier_name(name) not in text):
            continue
        try:
            observed = tuple(Decimal(str(row[k])) for k in (
                'quantidadeHomologada', 'valorUnitarioHomologado', 'valorTotalHomologado'))
        except (InvalidOperation, KeyError):
            continue
        if all(x.is_finite() for x in observed) and observed == (quantity, price, total):
            matches.append(row)
    return len(matches) == 1


def classify(report, scratch, stop, reviewed, fetch=pncp, date=None):
    if report['status'] != 'official_document_accessible':
        return dict(status=report['status'], errorCode=report.get('errorCode'))
    ident = report['pncp']
    metadata = json.loads((scratch / 'ata.json').read_text())
    day = date or today()
    publication = str(metadata.get('dataPublicacaoPncp') or '')[:10]
    start = str(metadata.get('dataVigenciaInicio') or '')[:10]
    end = str(metadata.get('dataVigenciaFim') or '')[:10]
    try:
        for value in (publication, start, end):
            dt.date.fromisoformat(value)
    except ValueError:
        return dict(status='metadata_review_required')
    sphere = (metadata.get('orgaoEntidade') or {}).get('esferaId')
    if sphere not in ('F', 'E', 'M', 'D', 'N') or start > end:
        return dict(status='metadata_review_required')
    if (sphere != 'F' or metadata.get('cancelado') or metadata.get('dataCancelamento')
        or not NEW_START <= publication <= NEW_END or not start <= day <= end):
        return dict(status='outside_scope')
    docs = report['documents']
    texts = [(doc, (scratch / f"document-{doc['sequence']}.txt").read_text())
             for doc in docs if doc['textAccessible']]
    restrictions = [dict(document=doc['sequence'], pages=pages) for doc, text in texts
                    if (pages := clause_pages(text, NEGATIVE))]
    if restrictions:
        return dict(status=('permission_conflict_or_restriction'
                            if metadata.get('possibilidadeAdesao') is True else 'document_restricts_adhesion'),
                    clausePages=restrictions)
    if metadata.get('possibilidadeAdesao') is not True:
        return dict(status='metadata_permission_review_required')
    if len(docs) != 1 or len(texts) != 1:
        return dict(status='document_versions_review_required')
    doc, text = texts[0]
    positive = clause_pages(text, POSITIVE)
    if not positive:
        return dict(status='adhesion_clause_review_required')
    rows = item_rows(text)
    if len(rows) != 1:
        return dict(status='item_table_review_required', recognizedRows=len(rows), adhesionPages=positive)
    page, item, quantity, price, total = rows[0]
    evidence = dict(item=item, itemPage=page, adhesionPages=positive, documentSHA256=doc['sha256'])
    if quantity <= 0 or price <= 0 or (total is not None and quantity * price != total):
        return dict(status='document_values_review_required', **evidence)
    documents = {re.sub(r'\D', '', match) for match in CNPJ.findall(text)}
    purchase = ident.rsplit('-', 1)[0]
    cnpj, seq_year = purchase.split('-1-')
    seq, year = seq_year.split('/')
    base = f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}/itens/{item}'
    if stop.is_set():
        return dict(status='not_attempted_source_retry')
    details = fetch(base)
    if stop.is_set():
        return dict(status='not_attempted_source_retry')
    results = fetch(base + '/resultados')
    if (not isinstance(details, dict) or details.get('numeroItem') != item or details.get('temResultado') is not True
        or not isinstance(results, list) or not exact_result(results, item, quantity, price, quantity * price,
                                                              purchase, documents, supplier_name(text))):
        return dict(status='homologation_review_required', **evidence)
    code = verified_catalogue_code(details)
    manifest = reviewed.get(ident)
    if (manifest and manifest['ataDocument']['sha256'] == doc['sha256']
        and len(manifest['items']) == 1 and manifest['items'][0]['number'] == item
        and manifest['items'][0].get('acceptsAdhesion') is True):
        if stop.is_set():
            return dict(status='not_attempted_source_retry')
        result = recover_live(manifest, fetch)
        normalized, = result['normalizedRows']
        return dict(status='reviewed_case_reproduced', pncpCatalogueCode=code or None,
                    verifiedCatalogueCode=normalized['code'] or None, **evidence)
    # Extraction only identifies candidates. It cannot certify the whole signed table.
    return dict(status='cross_checked_candidate', pncpCatalogueCode=code or None, **evidence)


def review_case(ident, destination, stop, reviewed):
    report = investigate(ident, destination, stop)
    scratch = destination / ident.replace('/', '_')
    try:
        result = classify(report, scratch, stop, reviewed)
    except SourceError as error:
        if error.retry_at or error.code == 'http_429':
            stop.set()
        result = dict(status='source_error', errorCode=error.code, retryAt=error.retry_at)
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
        result = dict(status='document_data_review_required')
    return dict(pncp=ident, documents=report.get('documents', []), **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--control-only',action='store_true')
    args = parser.parse_args()
    reviewed = {}
    for path in DOCS.glob('*-manifest.json'):
        value = json.loads(path.read_text())
        if value.get('reviewedCompleteItemList') is True:
            reviewed[value['pncp']] = value
    controls = ('00509968000148-1-003652/2026-000001', '11806275000133-1-000068/2026-000002',
                '00394544000185-1-002228/2026-000002')
    if args.control_only:
        ids, read = list(controls), 0
    else:
        config = json.loads((ROOT/'wrangler.json').read_text())
        binding = next(d for d in config['d1_databases'] if d['binding']=='DB')
        meter = Meter(D1(config['account_id'], binding['database_id'], os.environ['CLOUDFLARE_API_TOKEN']))
        rows = ReadOnly(meter).rows("SELECT id FROM snapshots WHERE id>=? AND id<? ORDER BY id",
                                    NEW_PENDING, NEW_PENDING+'\uffff')
        ids = [row['id'][len(NEW_PENDING):] for row in rows]
        if any(not ID.fullmatch(ident) for ident in ids):
            raise ValueError('Identidade inválida na fila.')
        read = meter.reads
    results = []
    stop = threading.Event()
    started = time.monotonic()

    def report():
        counts = Counter(row['status'] for row in results)
        summary = dict(total=len(ids), examined=len(results)-counts['not_attempted_source_retry'],
                       pendingRun=len(ids)-len(results)+counts['not_attempted_source_retry'],
                       remoteWrites=0, d1RowsRead=read, seconds=round(time.monotonic()-started,2),
                       statuses=dict(counts))
        args.report.write_text(json.dumps({**summary, 'cases':sorted(results,key=lambda row:row['pncp'])},
                                         ensure_ascii=False,indent=2))
        return summary

    with TemporaryDirectory(prefix='ata-triage-') as temp, ThreadPoolExecutor(max_workers=2) as executor:
        for offset in range(0, len(ids), 2):
            if stop.is_set() or time.monotonic()-started>2100:
                break
            futures = [executor.submit(review_case, ident, Path(temp), stop, reviewed)
                       for ident in ids[offset:offset+2]]
            for future in futures:
                results.append(future.result())
            summary = report()
            if offset%20==0:
                print(json.dumps(summary,ensure_ascii=False),flush=True)
    print(json.dumps(report(),ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
