"""Inspect an official unit-level adhesion balance without writing to D1."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import re

from refresh_own import ID, SourceError, now, official, validate_page
from refresh_participants import supplier_matches

ENDPOINT = '3_consultarUnidadesItem'
MAX_PAGES = 5


def ata_identity(value):
    match = re.fullmatch(r'0*(\d{1,10})/(\d{4})', str(value))
    return (int(match[1]), match[2]) if match else None


def inspect_balance(ata, manager, item, unit, supplier, fetch=official):
    params = dict(numeroAta=ata, unidadeGerenciadora=manager, numeroItem=str(item), tamanhoPagina=100)
    matches = []
    expected = None
    seen = []
    page = 1
    while page <= MAX_PAGES:
        data = fetch(ENDPOINT, dict(params, pagina=page))
        records = validate_page(data, page)
        counts = (data['totalRegistros'], data['totalPaginas'])
        if expected is not None and counts != expected:
            return dict(status='pagination_changed')
        expected = counts
        if records and any(records == previous for previous in seen):
            return dict(status='repeated_page')
        seen.append(records)
        matches.extend(row for row in records
                       if ata_identity(row.get('numeroAta')) == ata_identity(ata)
                       and str(row.get('unidadeGerenciadora')) == manager
                       and str(row.get('numeroItem', '')).isdigit()
                       and int(row['numeroItem']) == item
                       and str(row.get('codigoUnidade')) == unit
                       and supplier_matches(row, {'niFornecedor': supplier})
                       and not row.get('dataHoraExclusao'))
        if page >= max(1, counts[1]):
            break
        page += 1
    if page > MAX_PAGES or sum(map(len, seen)) != expected[0]:
        return dict(status='incomplete_response')
    if len(matches) != 1:
        return dict(status='no_matching_unit' if not matches else 'ambiguous_unit', matches=len(matches))
    match = matches[0]
    if match.get('aceitaAdesao') is not True:
        return dict(status='item_adhesion_unconfirmed')
    try:
        balance = Decimal(str(match.get('saldoAdesoes')))
    except InvalidOperation:
        return dict(status='balance_unconfirmed')
    if not balance.is_finite() or balance < 0:
        return dict(status='balance_unconfirmed')
    return dict(status='confirmed', adhesionBalance=str(balance), unit=unit, checkedAt=now(),
                sourceUpdatedAt=match.get('dataHoraAtualizacao'), source='Compras.gov.br/' + ENDPOINT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pncp', required=True)
    parser.add_argument('--ata', required=True)
    parser.add_argument('--manager', required=True)
    parser.add_argument('--item', type=int, required=True)
    parser.add_argument('--unit', required=True)
    parser.add_argument('--supplier', required=True)
    args = parser.parse_args()
    if (not ID.fullmatch(args.pncp) or not ata_identity(args.ata) or args.item < 1 or
            any(not re.fullmatch(r'\d{6}', code) for code in (args.manager, args.unit))
            or not re.fullmatch(r'\d{11}|\d{14}', args.supplier)):
        parser.error('Identificação da ata, item, unidades ou fornecedor inválida.')
    try:
        catalogue = official('1.1_consultarARP_Id', {'numeroControlePncpAta': args.pncp})
        rows = validate_page(catalogue)
        identity_verified = (len(rows) == catalogue['totalRegistros'] == catalogue['totalPaginas'] == 1
                             and rows[0].get('numeroControlePncpAta') == args.pncp
                             and str(rows[0].get('codigoUnidadeGerenciadora')) == args.manager
                             and ata_identity(rows[0].get('numeroAtaRegistroPreco')) == ata_identity(args.ata))
        outcome = (inspect_balance(args.ata, args.manager, args.item, args.unit, args.supplier)
                   if identity_verified else dict(status='ata_identity_unconfirmed'))
    except SourceError as error:
        outcome = dict(status='source_error', errorCode=error.code, retryAt=error.retry_at)
    print(json.dumps(dict(pncp=args.pncp, item=args.item, **outcome, remoteWrites=0), ensure_ascii=False))


if __name__ == '__main__':
    main()
