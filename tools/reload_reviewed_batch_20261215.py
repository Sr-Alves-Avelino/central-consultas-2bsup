"""Publish the five individually reviewed atas approved on 2026-12-15."""
import argparse
from decimal import Decimal
import json
import os

from check_updates import check
from d1_import import D1, ROOT
from refresh_federal import NEW_END, NEW_START
from refresh_own import load
from reload_pilot import apply_prepared, prepare_with_fallback

BATCH = {
    'ata-160495-270': (
        '00394452000103-1-019410/2026-000014', '05912018000183',
        ((65, 0, '80.21', 480, 'Comprimido'),
         (88, 0, '35.01', 90, 'Frasco-ampola')),
    ),
    'ata-160495-273': (
        '00394452000103-1-019410/2026-000022', '28123417000160',
        ((17, 0, '255.77', 36, 'Frasco-ampola'),
         (33, 0, '315.59', 100, 'Frasco-ampola'),
         (67, 0, '45', 1020, 'Comprimido')),
    ),
    'ata-160495-284': (
        '00394452000103-1-021891/2026-000003', '05847630000110',
        ((19, 452012, '0.22', 22100, 'Unidade'),),
    ),
    'ata-160495-281': (
        '00394452000103-1-021891/2026-000004', '48791685000168',
        ((28, 452012, '1.64', 8000, 'Unidade'),
         (29, 452012, '2.98', 8000, 'Unidade')),
    ),
    'ata-160168-584': (
        '00394452000103-1-022501/2026-000005', '09686716000169',
        ((27, 339050, '6.50', 500, 'Teste'),),
    ),
}
PUBLICATION_WINDOW = (NEW_START, NEW_END)


def stored_items(client, ident):
    return client.rows("""SELECT i.item,i.code,i.price,s.document
      FROM items i JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id
      WHERE a.pncp=? ORDER BY i.item,s.document""", ident)


def verify_stored(client, ident, stored, evidence):
    raw = evidence['rawRows']
    actual = [(int(row['item']), int(row['code']), Decimal(str(row['price'])), row['document'])
              for row in stored]
    expected = [(row['numeroItem'], row['codigoItem'], Decimal(row['valorUnitario']),
                 row['niFornecedor']) for row in raw]
    if actual != expected:
        raise ValueError(f'Itens, preços, fornecedores ou códigos divergentes no D1: {ident}')
    item_evidence = load(client, 'new-ata-item-evidence:' + ident) or {}
    quantities = [(row['item'], row['document'], Decimal(row['registeredQuantity']),
                   row['unit'], row['adhesion'] is True) for row in item_evidence.get('items', [])]
    expected_quantities = [(row['numeroItem'], row['niFornecedor'], Decimal(row['quantidadeRegistrada']),
                            row['unidadeMedida'].strip(), True) for row in raw]
    if (item_evidence.get('pncp') != ident
            or item_evidence.get('source') != 'PNCP/ata documental revisada'
            or quantities != expected_quantities):
        raise ValueError(f'Quantidade, unidade ou permissão de adesão divergente no D1: {ident}')
    reviewed = load(client, 'reviewed-recovery:' + ident) or {}
    if (reviewed.get('ataDocument') != evidence['ataDocument']
            or reviewed.get('rawRows') != raw):
        raise ValueError(f'Evidência documental ou cláusula de adesão divergente no D1: {ident}')
    return dict(pncp=ident, verifiedItems=len(raw),
                itemsWithoutCode=sum(row['codigoItem'] == 0 for row in raw))


def prepare_batch(client):
    batch = []
    for name, (ident, supplier, items) in BATCH.items():
        path = ROOT / 'docs/recuperacao-individual' / f'{name}-2026-manifest.json'
        manifest = json.loads(path.read_text())
        if manifest['pncp'] != ident or manifest['reviewedCompleteItemList'] is not True:
            raise ValueError(f'Manifesto incompleto ou fora do lote autorizado: {ident}')
        expected = [dict(item=number, code=code, price=price)
                    for number, code, price, _, _ in items]
        prepared = prepare_with_fallback(client, ident, publication_window=PUBLICATION_WINDOW)
        writes, delta, changed = prepared
        evidence = [json.loads(statement['params'][1]) for statement in writes
                    if statement['params'] and statement['params'][0] == 'reviewed-recovery:' + ident]
        target = [(number, code, Decimal(price), quantity, unit, supplier, True)
                  for number, code, price, quantity, unit in items]
        if len(evidence) != 1:
            raise ValueError(f'Evidência documental ausente ou ambígua: {ident}')
        actual = [(row['numeroItem'], row['codigoItem'], Decimal(row['valorUnitario']),
                   Decimal(row['quantidadeRegistrada']), row['unidadeMedida'],
                   row['niFornecedor'], row['aceitaAdesao'] is True)
                  for row in evidence[0]['rawRows']]
        if actual != target:
            raise ValueError(f'Evidência oficial divergiu do lote autorizado: {ident}')
        stored = stored_items(client, ident)
        if stored:
            verified = verify_stored(client, ident, stored, evidence[0])
            if delta or changed:
                raise ValueError(f'As fontes atuais propõem alteração para uma ata já gravada: {ident}')
            print(json.dumps(dict(status='already_verified', **verified)), flush=True)
            continue
        if delta != len(expected) or not changed:
            raise ValueError(f'Consulta atual divergiu do lote autorizado: {ident}')
        batch.append((ident, prepared, expected, evidence[0]))
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--verify-existing', action='store_true')
    args = parser.parse_args()
    config = json.loads((ROOT / 'wrangler.json').read_text())
    database = next(entry for entry in config['d1_databases'] if entry['binding'] == 'DB')
    client = D1(config['account_id'], database['database_id'], os.environ['CLOUDFLARE_API_TOKEN'])
    check(client)
    batch = prepare_batch(client)
    print(json.dumps(dict(status='validated_preview', atas=len(batch),
                          items=sum(len(expected) for _, _, expected, _ in batch), remoteWrites=0)),
          flush=True)
    if args.verify_existing and batch:
        raise ValueError('A conferência encontrou itens do lote ainda ausentes no D1.')
    if not args.apply:
        return
    for ident, prepared, expected, evidence in batch:
        result = apply_prepared(client, ident, prepared, 'paid', expected=expected)
        verified = verify_stored(client, ident, stored_items(client, ident), evidence)
        print(json.dumps({**result, **verified}, ensure_ascii=False), flush=True)
        _, delta, changed = prepare_with_fallback(client, ident, publication_window=PUBLICATION_WINDOW)
        if delta or changed:
            raise RuntimeError(f'Reconsulta divergiu para {ident}. Confira o D1 antes de repetir.')
        print(json.dumps(dict(pncp=ident, repeatCheck='idempotent', itemDelta=delta)), flush=True)


if __name__ == '__main__':
    main()
