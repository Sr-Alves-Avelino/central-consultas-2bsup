"""Publish the three individually reviewed atas approved on 2026-12-15."""
import argparse
from decimal import Decimal
import json
import os

from check_updates import check
from d1_import import D1, ROOT
from refresh_federal import NEW_END, NEW_START
from reload_pilot import apply_prepared, prepare_with_fallback

BATCH = {
    'maraba-ata-384': (
        '00394452000103-1-022501/2026-000003', '13430441000175',
        ((19, 437626, '21.78', 100, 'Teste'),
         (23, 427286, '199.90', 50, 'Pacote com 100 conjuntos')),
    ),
    'ufersa-ata-148': (
        '24529265000140-1-000108/2026-000001', '29301147000101',
        ((3, 633339, '24989.22', 1, 'Unidade'),),
    ),
    'ufersa-ata-149': (
        '24529265000140-1-000108/2026-000002', '07131781000100',
        ((4, 628537, '480', 40, 'Unidade'),),
    ),
}
PUBLICATION_WINDOW = (NEW_START, NEW_END)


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
        stored = client.rows('''SELECT i.item,i.code,i.price,s.document
          FROM items i JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id
          WHERE a.pncp=? ORDER BY i.item''', ident)
        if stored:
            rows = [(int(row['item']), int(row['code']), Decimal(str(row['price'])), row['document'])
                    for row in stored]
            wanted = [(number, code, Decimal(price), supplier)
                      for number, code, price, _, _ in items]
            if rows != wanted or delta or changed:
                raise ValueError(f'D1 divergiu para {ident}: {stored}')
            print(json.dumps(dict(status='already_verified', pncp=ident, verifiedRows=stored)), flush=True)
            continue
        if delta != len(expected) or not changed:
            raise ValueError(f'Consulta atual divergiu do lote autorizado: {ident}')
        batch.append((ident, prepared, expected))
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    config = json.loads((ROOT / 'wrangler.json').read_text())
    database = next(entry for entry in config['d1_databases'] if entry['binding'] == 'DB')
    client = D1(config['account_id'], database['database_id'], os.environ['CLOUDFLARE_API_TOKEN'])
    check(client)
    batch = prepare_batch(client)
    print(json.dumps(dict(status='validated_preview', atas=len(batch),
                          items=sum(len(expected) for _, _, expected in batch), remoteWrites=0)),
          flush=True)
    if not args.apply:
        return
    for ident, prepared, expected in batch:
        result = apply_prepared(client, ident, prepared, 'paid', expected=expected)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        _, delta, changed = prepare_with_fallback(client, ident, publication_window=PUBLICATION_WINDOW)
        if delta or changed:
            raise RuntimeError(f'Reconsulta divergiu para {ident}. Confira o D1 antes de repetir.')
        print(json.dumps(dict(pncp=ident, repeatCheck='idempotent', itemDelta=delta)), flush=True)


if __name__ == '__main__':
    main()
