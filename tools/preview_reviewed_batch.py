"""Simulate recovery of reviewed atas and compare item identities to D1."""
import argparse
from datetime import date
from collections import Counter
from decimal import Decimal
import json
import os
from pathlib import Path
import time

from d1_import import D1, ROOT
from d1_progressive import Meter
from inspect_pending_atas import ReadOnly
from recover_reviewed_ata import recover_live
from refresh_federal import NEW_START, verified_initial_items
from refresh_own import SourceError, today
from verify_reviewed_catalogue import stored_items


def compare(client, evidence):
    publication = date.fromisoformat(evidence['publication']).isoformat()
    if not NEW_START <= publication <= today():
        return dict(status='outside_publication_window', items=[])
    source_rows = evidence['rawRows']
    try:
        verified = verified_initial_items(source_rows)
    except SourceError as error:
        if error.code == 'item_adhesion_unconfirmed':
            return dict(status='adhesion_unconfirmed', items=[])
        raise
    if not verified:
        return dict(status='adhesion_restricted', items=[])
    provenance = {(row['item'], row['document']): row for row in verified}
    raw = [row for row in source_rows if (row['numeroItem'], row['niFornecedor']) in provenance
           and row['aceitaAdesao'] is not False]

    stored = stored_items(client, evidence['pncp'])
    existing = {(int(row['item']), row['document']): row for row in stored}
    item_numbers = {number for number, _ in existing}
    if len(existing) != len(stored):
        return dict(status='duplicate_identity_in_d1', items=[])

    items = []
    for row in raw:
        number, document = row['numeroItem'], row['niFornecedor']
        previous = existing.get((number, document))
        issues = []
        if previous is None and number in item_numbers:
            issues.append('supplier_differs')
        if previous:
            if Decimal(str(previous['price'])) != Decimal(row['valorUnitario']):
                issues.append('unit_price_differs')
            if previous['code'] and row['codigoItem'] and previous['code'] != row['codigoItem']:
                issues.append('catalogue_code_differs')
        items.append(dict(item=number, document=document, inD1=previous is not None,
                          withoutCode=not row['codigoItem'] and not (previous and previous['code']),
                          adhesionInferred='adhesionInferredFromItem' in provenance[(number, document)],
                          issues=issues))

    missing = set(existing) - {(row['item'], row['document']) for row in items}
    if missing or any(row['issues'] for row in items):
        status = 'divergence_requires_review'
    elif all(row['inD1'] for row in items):
        status = 'already_in_catalogue'
    else:
        status = 'candidate_for_inclusion'
    return dict(status=status, items=items, extraStoredItems=len(missing))


def preview(client, manifests, recover=recover_live):
    seen = set()
    for manifest in manifests:
        ident = manifest['pncp']
        if ident in seen:
            raise ValueError(f'Mais de um manifesto para {ident}')
        seen.add(ident)

    for manifest in manifests:
        ident = manifest['pncp']
        try:
            yield dict(pncp=ident, **compare(client, recover(manifest)))
        except SourceError as error:
            yield dict(pncp=ident, status='source_error', errorCode=error.code,
                       retryAt=error.retry_at, items=[])
            if error.retry_at or error.code == 'http_429':
                return
        except (ValueError, KeyError, TypeError, ArithmeticError) as error:
            yield dict(pncp=ident, status='validation_pending', error=str(error), items=[])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    manifests = []
    for path in sorted((ROOT / 'docs/recuperacao-individual').glob('*-manifest.json')):
        manifest = json.loads(path.read_text())
        if manifest.get('reviewedCompleteItemList') is True:
            manifests.append(manifest)

    config = json.loads((ROOT / 'wrangler.json').read_text())
    binding = next(entry for entry in config['d1_databases'] if entry['binding'] == 'DB')
    meter = Meter(D1(config['account_id'], binding['database_id'], os.environ['CLOUDFLARE_API_TOKEN']))
    cases = list(preview(ReadOnly(meter), manifests))
    statuses = Counter(case['status'] for case in cases)
    candidates = [row for case in cases if case['status'] == 'candidate_for_inclusion'
                  for row in case['items'] if not row['inD1']]
    summary = dict(reviewedManifests=len(manifests), examined=len(cases),
                   notExamined=len(manifests) - len(cases), statuses=dict(statuses),
                   candidateItems=len(candidates), candidateItemsWithoutCode=sum(row['withoutCode'] for row in candidates),
                   candidateItemsWithInferredAdhesion=sum(row['adhesionInferred'] for row in candidates),
                   d1RowsRead=meter.reads, remoteWrites=0, seconds=round(time.monotonic() - started, 2))
    args.report.write_text(json.dumps(dict(**summary, cases=cases), ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False))
    if summary_path := os.getenv('GITHUB_STEP_SUMMARY'):
        with open(summary_path, 'a') as output:
            output.write('## Simulação do lote revisado\n\n```json\n')
            output.write(json.dumps(summary, ensure_ascii=False, indent=2))
            output.write('\n```\n')


if __name__ == '__main__':
    main()
