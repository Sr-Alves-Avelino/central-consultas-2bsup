"""Publish the five individually reviewed atas approved on 2026-12-16."""
import argparse
from decimal import Decimal
import json
import os

from check_updates import check
from d1_import import D1, ROOT
from refresh_federal import NEW_END, NEW_START
from verify_reviewed_catalogue import stored_items, verify_stored
from reload_pilot import apply_prepared, prepare_with_fallback

BATCH = {'ata-160416-87': ('00394452000103-1-020430/2026-000005',
                   '39707683000157',
                   ((17, 0, '1.62', 15000, 'Unidade'),
                    (36, 0, '34.00', 200, 'Unidade'),
                    (64, 0, '7.35', 600, 'Rolo de 4,5 m'),
                    (107, 0, '0.66', 3000, 'Unidade'))),
 'ata-160399-334': ('00394452000103-1-021513/2026-000004',
                    '30809055000108',
                    ((38, 0, '2400.00', 38, 'Unidade'), (39, 0, '2400.00', 12, 'Unidade'))),
 'ata-781000-72': ('00394502000144-1-013791/2026-000002',
                   '34845729000180',
                   ((1, 633541, '1199.00', 120, 'Unidade'), (2, 633541, '1199.00', 30, 'Unidade'))),
 'ata-112408-416': ('03277610000125-1-000399/2026-000009',
                    '22773307000168',
                    ((17, 0, '65.00', 400, 'Unidade'),)),
 'ata-158719-16': ('18621825000199-1-000025/2026-000009',
                   '02944432000186',
                   ((4, 0, '5460.00', 3, 'Unidade'),))}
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
