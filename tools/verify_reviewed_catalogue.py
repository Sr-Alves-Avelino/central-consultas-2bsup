"""Check documentary recoveries against the catalogue and stored evidence."""
import argparse
from decimal import Decimal
import json
import os

from d1_import import D1, ROOT
from inspect_pending_atas import ReadOnly
from refresh_own import SourceError, load
from refresh_federal import verified_initial_items


def stored_items(client, ident):
    return client.rows("""SELECT i.item,i.code,i.price,s.document
      FROM items i JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id
      WHERE a.pncp=? ORDER BY i.item,s.document""", ident)


def verify_stored(client, ident, stored, evidence):
    raw = evidence['rawRows']
    verified = verified_initial_items(raw)
    eligible = [row for row in raw if row['aceitaAdesao'] is not False]
    actual = [(int(row['item']), int(row['code']), Decimal(str(row['price'])), row['document'])
              for row in stored]
    expected = [(row['numeroItem'], row['codigoItem'], Decimal(row['valorUnitario']),
                 row['niFornecedor']) for row in eligible]
    if actual != expected:
        raise ValueError(f'Itens, preços, fornecedores ou códigos divergentes no D1: {ident}')
    item_evidence = load(client, 'new-ata-item-evidence:' + ident) or {}
    def quantities(rows):
        return [(row['item'], row['document'], Decimal(row['registeredQuantity']),
                 row['unit'], row['adhesion'] is True, row.get('adhesionInferredFromItem')) for row in rows]
    if (item_evidence.get('pncp') != ident
            or item_evidence.get('source') != 'PNCP/ata documental revisada'
            or quantities(item_evidence.get('items', [])) != quantities(verified)):
        raise ValueError(f'Quantidade, unidade ou permissão de adesão divergente no D1: {ident}')
    reviewed = load(client, 'reviewed-recovery:' + ident) or {}
    if (reviewed.get('ataDocument') != evidence['ataDocument']
            or reviewed.get('rawRows') != raw):
        raise ValueError(f'Evidência documental ou cláusula de adesão divergente no D1: {ident}')
    return dict(pncp=ident, verifiedItems=len(eligible),
                itemsWithoutCode=sum(row['codigoItem'] == 0 for row in eligible))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=25, choices=range(1, 101), metavar='1-100')
    args = parser.parse_args()
    config = json.loads((ROOT / 'wrangler.json').read_text())
    binding = next(entry for entry in config['d1_databases'] if entry['binding'] == 'DB')
    client = ReadOnly(D1(config['account_id'], binding['database_id'], os.environ['CLOUDFLARE_API_TOKEN']))
    rows = client.rows("""SELECT id,payload FROM snapshots WHERE id>=? AND id<?
                          ORDER BY checked_at DESC,id LIMIT ?""",
                       'reviewed-recovery:', 'reviewed-recovery;', args.limit)
    failures = 0
    for row in rows:
        ident = row['id'].removeprefix('reviewed-recovery:')
        evidence = json.loads(row['payload'])
        # Legacy records can predate durable item-level evidence.
        if (evidence.get('pncp') != ident or not evidence.get('rawRows')
                or not any(item.get('aceitaAdesao') is True for item in evidence['rawRows'])
                or not all(item.get('adhesionEvidence') for item in evidence['rawRows']
                           if item.get('aceitaAdesao') is not None)):
            print(json.dumps(dict(pncp=ident, status='legacy_evidence_requires_review')))
            continue
        stored = stored_items(client, ident)
        if not stored:
            print(json.dumps(dict(pncp=ident, status='no_current_catalogue_items')))
            continue
        try:
            verified = verify_stored(client, ident, stored, evidence)
        except (SourceError, ValueError, KeyError, TypeError, ArithmeticError) as error:
            failures += 1
            print(json.dumps(dict(pncp=ident, status='verification_failed', error=str(error))))
        else:
            print(json.dumps(dict(status='verified', **verified)))
    print(json.dumps(dict(examined=len(rows), failures=failures, remoteWrites=0)))
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
