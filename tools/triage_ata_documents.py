"""Triage federal ata documents without writing to D1 or creating import manifests."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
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
from pdf_table_geometry import signed_rows, ocr_pages
from recover_reviewed_ata import recover_live, supplier_name, verified_catalogue_code
from refresh_federal import NEW_END, NEW_PENDING, NEW_START, pncp
from refresh_own import ID, SourceError, today

DOCS = ROOT / 'docs/recuperacao-individual'
READER_VERSION = hashlib.sha256(Path(__file__).read_bytes() + Path(__file__).with_name('pdf_table_geometry.py').read_bytes()).hexdigest()
REUSABLE_TABLE_ISSUES = {
    'no_item_rows_recognized', 'repeated_item_numbers',
    'table_exceeds_supported_item_count', 'unreconciled_document_total',
}
POSITIVE = re.compile(
    r'poderão aderir à ata de registro de preços na condição de não participantes'
    r'|poderá utilizar-se desta ata de registro de preços qualquer órgão ou entidade que não tenha participado',
    re.I)
NEGATIVE = re.compile(
    r'não (?:será admitida|será permitida|se admite) a adesão'
    r'|(?:é|fica) vedada a adesão'
    r'|somente será permitida a adesão posterior'
    r'|vinculad[oa]s ao Ministério da Educação que não participaram do procedimento de IRP poderão aderir',
    re.I)
CNPJ = re.compile(r'\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b')
MONEY = r'(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2,4}'
ITEM_ROW = re.compile(
    rf'^\s*(?P<item>\d{{1,5}})\s{{2,}}.*?\s{{2,}}(?P<quantity>\d+(?:\.\d{{3}})*)\s{{2,}}'
    rf'(?:R\$\s*)?(?P<price>{MONEY})(?:\s{{2,}}(?:R\$\s*)?(?P<total>{MONEY}))?\s*$',
    re.M)
HEADING = re.compile(r'relação de itens da ata|preço unit\.|valor unit|valor total|unitário\s+registrado|valor[ \t]*\n[^\n]{0,120}unitário', re.I)
NAMED_BRAND_ROW = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}.*? {{2,}}(?P<quantity>\d+(?:\.\d{{3}})*) {{2,}}'
    rf'[A-ZÀ-Ü][^\n]*? {{2,}}R\$ *(?P<price>{MONEY}) {{2,}}R\$ *(?P<total>{MONEY}) *$', re.M)
ITEM_PERMISSION_ROW = re.compile(
    rf'^ *(?P<cnpj>\d{{2}}\.\d{{3}}\.\d{{3}}/\d{{4}}-(?:\d{{2}})?) {{2,}}.*? {{2,}}'
    rf'(?P<item>\d{{5}}) {{2,}}.*? {{2,}}(?P<quantity>\d+(?:\.\d{{3}})*) {{2,}}'
    rf'(?P<price>{MONEY}) {{2,}}(?P<total>{MONEY}) {{2,}}\d+ {{2,}}\d+ {{2,}}(?P<permission>Sim|Não) *$', re.M | re.I)
FRAGMENTED_PERMISSION_HEADER = re.compile(
    r'Quantid[^\n]*\bAceit *\n[^\n]*\n[^\n]*adesão +a *\n'
    r'[^\n]*Valor total[^\n]*\n[^\n]*adesã *\n[^\n]*\n[^\n]* +o *$', re.M | re.I)
FRAGMENTED_PERMISSION_ROW = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}(?P<quantity>\d+(?:\.\d{{3}})*) +'
    rf'(?P<price>{MONEY}) +(?P<total>{MONEY}) +\d+(?:\.\d{{3}})* +\d+(?:\.\d{{3}})* +'
    r'(?P<permission>Sim|Não) *$', re.M | re.I)
FRAGMENTED_SUPPLIER = re.compile(
    rf'^ *FORNECEDOR: +(?P<name>[^\n]+)\n *CNPJ: *(?P<document>{CNPJ.pattern}) *$', re.I | re.M)
SPLIT_CNPJ = re.compile(r'(?m)^ *(\d{2}\.\d{3}\.\d{3}/\d{4}-) *[^\n]*\n *(\d{2})(?= +\S)')
SPLIT_DESCRIPTION_ROW = re.compile(
    rf'^ +(?P<description>[^\d\n][^\n]+?) {{2,}}(?P<quantity>\d+(?:\.\d{{3}})*) {{2,}}'
    rf'R\$ *(?P<price>{MONEY}) {{2,}}R\$ *(?P<total>{MONEY}) *\n'
    rf' *(?P<item>\d{{1,5}}) {{2,}}[^\n]+$',re.M)
ATA_TOTAL = re.compile(rf'^ *TOTAL DA ATA[ .…:]* *R\$ *({MONEY}) *$',re.M | re.I)
QUANTITY = r'\d+(?:\.\d{3})*'
PRICE_BEFORE_QUANTITY = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}[^\n]+? +R\$ *(?P<price>{MONEY}) +'
    rf'(?P<quantity>{QUANTITY}) +R\$ *(?P<total>{MONEY}) *$')
MAXIMUM_QUANTITY_ROW = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}[^\n]+? +(?P<quantity>{QUANTITY}) +'
    rf'(?P<minimum>{QUANTITY}) +R\$ *(?P<price>{MONEY}) *$')
QUANTITY_BEFORE_DESCRIPTION = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}[A-ZÀ-Ü][A-ZÀ-Ü.]* +'
    rf'(?P<decimal_quantity>\d+(?:\.\d{{1,2}})?) {{2,}}.*?'
    rf'(?P<price>{MONEY}) {{2,}}(?P<total>{MONEY}) *$')
WRAPPED_UNIT_PRICE_HEADER = re.compile(
    r'Valor *\n[^\n]*Especificação +Marca/Modelo +Unidade +Quantidade *\n *Unitário', re.I)
WRAPPED_UNIT_PRICE_ROW = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}[^\n]+? {{2,}}[A-ZÀ-Ü][\wÀ-Ü./()-]* {{2,}}'
    rf'(?P<quantity>{QUANTITY}) {{2,}}R\$ *(?P<price>{MONEY}) *$', re.I)
REGISTERED_SECTION = re.compile(r'(?<![^\n\f]) *2\.1\. +O preço registrado', re.M | re.I)
RESERVE_SECTION = re.compile(r'(?<![^\n\f]) *2\.2\. +A listagem do cadastro de reserva', re.M | re.I)
SUPPLIER_LABEL = re.compile(r'^ *CNPJ: *([\d./-]+) *$', re.M | re.I)
WRAPPED_ROW_MARKER = re.compile(r'^ *\d{1,5}(?: {2,}| *$)|R\$')
LOCALITY_QUANTITY_HEADER = re.compile(
    r'^ *(?P<quantity>Quantidade) *\n'
    r'^ *(?P<item>Item do TR) +Especificação +Marca +Unidade +Localidade +(?P<price>Valor Unitário) *$', re.M | re.I)
LOCALITY_SUPPLIER = re.compile(
    rf'(?<![^\n\f]) *Fornecedor: +(?P<name>[^\n]+?), +inscrita no CNPJ sob Nº +(?P<document>{CNPJ.pattern})',
    re.I | re.M)
BRAND_TOTAL_HEADER = re.compile(
    r'Marca +Valor *\n *Item +Unid\. +Especificações +Quant +Valor Total *\n *Modelo +Unitário', re.I)
DOCUMENT_TOTAL = re.compile(
    rf'(?<![^\n\f]) *(?:Total:|Total da ata[ .…:]*|Valor total do fornecedor[ :.]*)'
    rf' *R\$ *({MONEY}) *$', re.M | re.I)
ALTERNATIVE_ATA_TOTAL = re.compile(
    rf'(?<![^\n\f]) *Valor total(?: registrado nesta ata| da ata)? *:? *R\$ *'
    rf'({MONEY})(?: +\([^\n()]+\))?[ \u200b]*$', re.M | re.I)
DECIMAL_INTEGER_HEADER = re.compile(
    r'^ *Item +(?:Descrição +)?(?:Marca/Modelo +)?Un +Qnt +Valor Unitário +Valor Total *$'
    r'|^ +Descrição +Valor *\n^ *Item +Marca/Modelo +Un +Qnt +Valor Total *\n'
    r'^ +(?:Detalha +)?Unitário', re.M | re.I)
DECIMAL_INTEGER_ROW = re.compile(
    rf'^ *(?P<item>\d{{1,5}}) {{2,}}.*? {{2,}}(?P<decimal_quantity>\d+\.0{{1,2}}) +'
    rf'R\$ *(?P<price>{MONEY}) +R\$ *(?P<total>{MONEY}) *$')
MANAGING_BODY_SECTION = re.compile(r'(?<![^\n\f]) *3\. *ÓRGÃO(?:\(S\))? GERENCIADOR', re.M | re.I)
BARE_TOTAL = re.compile(rf'^ *TOTAL {{2,}}R\$ *({MONEY}) *$', re.M | re.I)
GROUPED_TABLE_HEADER = re.compile(
    r'Descrição/identificação +Marca/ Fabricante +Unid +Qtd +Valor +Valor Total *\n'
    r' *unitário *\n *Modelo/Versão', re.I)
GROUPED_SUPPLIER = re.compile(rf'^ *CNPJ: *(?P<document>{CNPJ.pattern}) +- +(?P<name>[^\n]+)$', re.M)
GROUPED_TOTAL = re.compile(rf'^ *Valor Total do Fornecedor +({MONEY}) *$', re.M | re.I)
GROUPED_ITEM = re.compile(r'(?<![^\n\f]) {4,7}(\d{1,5})(?: +[^\n]*)?$', re.M)
GROUPED_VALUES = re.compile(
    rf'^.*? +(?P<quantity>{QUANTITY}) +R\$ *(?:(?P<price>{MONEY}) +R\$ *\n'
    rf'[^\n]*? +(?P<total>{MONEY})|R\$ *\n[^\n]*? +(?P<next_price>{MONEY}) +(?P<next_total>{MONEY})) *$',
    re.M)
MAXIMUM_SPLIT_HEADER = re.compile(
    r'^ +(?P<item>Item) *\n^ +Marca/ +Quantidade +Valor *\n'
    r'^ +do +Descrição +Unidade +Valor Total *\n'
    r'^ +Modelo +Máxima +Unitário *\n^ +TR *$', re.M | re.I)
MAXIMUM_SPLIT_PRICES = re.compile(rf'R\$ *({MONEY}) +R\$ *({MONEY}) *$')


REQUESTING_UNIT_HEADER = re.compile(
    r'^ +UNIDADE +(?P<quantity>QUANTIDADE) +VALOR +VALOR *\n'
    r'^ +(?P<item>ITEM) +DESCRIÇÃO +DE *\n'
    r'^ +REQUISITANTE +TOTAL +UNITÁRIO +TOTAL *\n'
    r'^ +FORNECIMENTO *$', re.M | re.I)
REQUESTING_UNIT_PRICES = re.compile(rf'R\$ +({MONEY}) +R\$ +({MONEY}) *$', re.M)


TABLE_LAYOUTS = (
    (DECIMAL_INTEGER_HEADER, DECIMAL_INTEGER_ROW),
    (WRAPPED_UNIT_PRICE_HEADER, WRAPPED_UNIT_PRICE_ROW),
    (re.compile(r'QT Total[^\n]*\n[^\n]*Unitário[^\n]*Valor', re.I), PRICE_BEFORE_QUANTITY),
    (re.compile(r'Quant\. +Quant\. *Valor[^\n]*\n(?: *Item *\n)?[^\n]*máxima +mínima +unitário', re.I),
     MAXIMUM_QUANTITY_ROW),
    (re.compile(r'ITEM +UNID\. +QTD\. +ESPECIFICAÇÃO', re.I), QUANTITY_BEFORE_DESCRIPTION),
)





def clause_pages(text, pattern):
    # Join the end of one PDF page to the start of the next before matching.
    pages = [' '.join(p.split()) for p in text.split('\f')]
    return [n for n, page in enumerate(pages, 1) if
            pattern.search(page) or (n < len(pages) and
            any(match.start() < len(page[-180:]) < match.end()
                for match in pattern.finditer(page[-180:] + ' ' + pages[n][:180])))]


def item_permission_rows(text):
    if not re.search(r'Aceita\s*\n[^\n]*adesão',text,re.I):
        return []
    rows=[]
    for page, content in enumerate(text.split('\f'),1):
        for match in ITEM_PERMISSION_ROW.finditer(content):
            cnpj=match['cnpj']
            if cnpj.endswith('-'):
                split=SPLIT_CNPJ.match(content,match.start())
                if not split:
                    continue
                cnpj+=split[2]
            rows.append((page,match,re.sub(r'\D','',cnpj)))
    return rows


def item_rows(text):
    rows = []
    structured=item_permission_rows(text)
    layouts = [pattern for heading,pattern in TABLE_LAYOUTS if heading.search(text)]
    if not structured and not layouts and not HEADING.search(text):
        return rows
    matches=([(page,match) for page,match,_ in structured] if structured else
        [(page,match) for page,content in enumerate(text.split('\f'),1)
         for line in content.splitlines()
         if (match:=ITEM_ROW.fullmatch(line) or NAMED_BRAND_ROW.fullmatch(line))])
    if not structured and len(layouts)==1:
        specialized=[(page,match) for page,content in enumerate(text.split('\f'),1)
                     for line in content.splitlines() if (match:=layouts[0].fullmatch(line))]
        if specialized:
            # Preserve extra lines recognized by the standard layout to avoid
            # mistaking a partly recognized table for a single-item document.
            specialized_lines={(page,match.group(0)) for page,match in specialized}
            matches=specialized+[(page,match) for page,match in matches
                                 if (page,match.group(0)) not in specialized_lines]
    if not matches:
        totals=ATA_TOTAL.findall(text)
        fragments=[(page,match) for page,content in enumerate(text.split('\f'),1)
                   if HEADING.search(content) for match in SPLIT_DESCRIPTION_ROW.finditer(content)]
        if len(fragments)==1 and len(totals)==1:
            _,candidate=fragments[0]
            if Decimal(candidate['total'].replace('.', '').replace(',', '.')) == Decimal(totals[0].replace('.', '').replace(',', '.')):
                matches=fragments
    for page,match in matches:
        item = int(match['item'])
        fields=match.groupdict()
        quantity = (Decimal(fields['decimal_quantity']) if fields.get('decimal_quantity')
                    else Decimal(fields['quantity'].replace('.', '')))
        if fields.get('minimum') and Decimal(fields['minimum'].replace('.', ''))>quantity:
            continue
        price = Decimal(match['price'].replace('.', '').replace(',', '.'))
        total = (Decimal(match['total'].replace('.', '').replace(',', '.'))
                 if fields.get('total') else None)
        rows.append((page,item,quantity,price,total))
    return rows


def document_totals(text):
    """Avoid interpreting a total from an annex or a proposal as the signed total."""
    registered = list(REGISTERED_SECTION.finditer(text))
    if section := signed_price_section(text):
        totals = signed_section_totals(section)
        if totals:
            return totals
    return DOCUMENT_TOTAL.findall(text)


def signed_price_section(text):
    registered = list(REGISTERED_SECTION.finditer(text))
    if len(registered) != 1:
        return None
    start = registered[0].end()
    ends = [match.start() for pattern in (RESERVE_SECTION, MANAGING_BODY_SECTION)
            if (match := pattern.search(text, start))]
    return text[start:min(ends)] if ends else None


def signed_section_totals(section):
    return (DOCUMENT_TOTAL.findall(section) + ALTERNATIVE_ATA_TOTAL.findall(section)
            + re.findall(rf'(?<![^\n\f]) *TOTAL +R\$ *({MONEY}) *$', section, re.M | re.I))


def maximum_split_rows(text, header):
    end = RESERVE_SECTION.search(text, header.end())
    if not end:
        return []
    table = text[header.end():end.start()]
    if len(document_totals(text)) != 1:
        return []
    item_column = header.start('item') - header.start()
    item_prefix = re.compile(rf'^ {{{max(1, item_column - 2)},{item_column + 5}}}(\d{{1,5}})(?: {{2,}}| *$)')
    rows = []
    for page, part in enumerate(table.split('\f'), text.count('\f', 0, header.end()) + 1):
        lines = part.splitlines()
        numbers = {index: int(match[1]) for index, line in enumerate(lines)
                   if (match := item_prefix.match(line))}
        used = set()
        for index, line in enumerate(lines):
            prices = MAXIMUM_SPLIT_PRICES.search(line)
            if not prices:
                continue
            source_index = index if index in numbers else index + 1
            if source_index not in numbers or source_index in used:
                return []
            price, total = (Decimal(value.replace('.', '').replace(',', '.')) for value in prices.groups())
            if price <= 0 or total <= 0 or total % price:
                return []
            quantity = total // price
            quantity_line = line[:prices.start()] if source_index == index else lines[source_index]
            if not (printed := re.search(rf' +({QUANTITY}) *$', quantity_line)):
                return []
            if Decimal(printed[1].replace('.', '')) != quantity:
                return []
            rows.append((page, numbers[source_index], quantity, price, total))
            used.add(source_index)
        if used != set(numbers):
            return []
    return rows


def requesting_unit_rows(text, header):
    """Read each signed row across page breaks, stopping before reserve tables."""
    end = RESERVE_SECTION.search(text, header.end())
    if not end:
        return []
    table = text[header.end():end.start()]
    item_column = header.start('item') - text.rfind('\n', 0, header.start('item')) - 1
    quantity_column = header.start('quantity') - header.start()
    items = list(re.finditer(rf'(?<![^\n\f]) {{{item_column},{item_column + 3}}}(\d{{1,5}})(?= {{2,}}| *$)',
                            table, re.M))
    rows = []
    for index, item in enumerate(items):
        finish = items[index + 1].start() if index + 1 < len(items) else len(table)
        segment = table[item.end():finish]
        prices = list(REQUESTING_UNIT_PRICES.finditer(segment))
        if len(prices) != 1 or segment.count('R$') != 2:
            return []
        price, total = (Decimal(value.replace('.', '').replace(',', '.')) for value in prices[0].groups())
        if price <= 0 or total <= 0 or total % price:
            return []
        quantity = total // price
        # The calculated quantity must also appear in the printed quantity column.
        lines = (' ' * (item.end() - item.start()) + segment[:prices[0].start()]).splitlines()
        quantities = [match[1] for line in lines for match in re.finditer(
            rf'(?<!\S)({QUANTITY})(?= {{2,}}| *$)', line)
            if quantity_column - 3 <= match.start() <= quantity_column + 13]
        if not quantities or any(Decimal(value.replace('.', '')) != quantity for value in quantities):
            return []
        page = text.count('\f', 0, header.end() + item.start()) + 1
        rows.append((page, int(item[1]), quantity, price, total))
    if table.count('R$') != len(rows) * 2:
        return []
    return rows


def wrapped_table_supplier(text, rows):
    """Identify the signed supplier and reject unparsed priced or numbered lines."""
    header = WRAPPED_UNIT_PRICE_HEADER.search(text)
    if not header or WRAPPED_UNIT_PRICE_HEADER.search(text, header.end()):
        return None
    sections = list(REGISTERED_SECTION.finditer(text, 0, header.start()))
    reserve = RESERVE_SECTION.search(text, header.end())
    if len(sections) != 1 or not reserve:
        return None
    suppliers = SUPPLIER_LABEL.findall(text, sections[0].end(), header.start())
    if len(suppliers) != 1 or not CNPJ.fullmatch(suppliers[0]):
        return None
    table = text[header.end():reserve.start()]
    lines = [line for line in table.splitlines() if WRAPPED_ROW_MARKER.search(line)]
    if len(lines) != len(rows) or not all(WRAPPED_UNIT_PRICE_ROW.fullmatch(line) for line in lines):
        return None
    if [int(line.split()[0]) for line in lines] != [row[1] for row in rows]:
        return None
    return re.sub(r'\D', '', suppliers[0])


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
    return matches[0] if len(matches) == 1 else None


def fragmented_permission_evidence(text, purchase, base, fetch, stop):
    evidence = []
    requests_left = 20
    for page, content in enumerate(text.split('\f'), 1):
        header = FRAGMENTED_PERMISSION_HEADER.search(content)
        if not header:
            continue
        suppliers = list(FRAGMENTED_SUPPLIER.finditer(content, 0, header.start()))
        supplier = suppliers[0] if len(suppliers) == 1 else None
        for match in FRAGMENTED_PERMISSION_ROW.finditer(content, header.end()):
            item = int(match['item'])
            quantity = int(match['quantity'].replace('.', ''))
            price = Decimal(match['price'].replace('.', '').replace(',', '.'))
            total = Decimal(match['total'].replace('.', '').replace(',', '.'))
            row = dict(item=item, itemPage=page, acceptsAdhesion=match['permission'].lower() == 'sim',
                       registeredQuantity=quantity, unitPrice=str(price), lineTotal=str(total))
            if quantity <= 0 or price <= 0 or quantity * price != total:
                row['homologation'] = 'document_values_inconsistent'
            elif supplier is None:
                row['homologation'] = 'supplier_not_identified'
            elif stop.is_set():
                row['homologation'] = 'not_attempted_source_retry'
            elif not requests_left:
                row['homologation'] = 'not_attempted_item_limit'
            else:
                requests_left -= 1
                document = re.sub(r'\D', '', supplier['document'])
                results = fetch(f'{base}/{item}/resultados')
                confirmed = isinstance(results, list) and exact_result(
                    results, item, quantity, price, total, purchase, {document}, supplier_name(supplier['name']))
                row['homologation'] = 'matched' if confirmed else 'unconfirmed'
            evidence.append(row)
    return evidence


def grouped_table_evidence(text, header, purchase, base, fetch, stop):
    reserve = RESERVE_SECTION.search(text, header.end())
    registered = list(REGISTERED_SECTION.finditer(text, 0, header.start()))
    if not reserve or len(registered) != 1:
        return dict(status='item_table_review_required', tableIssue='grouped_table_boundary_unconfirmed')
    suppliers = list(GROUPED_SUPPLIER.finditer(text, registered[0].end(), header.start()))
    totals = list(GROUPED_TOTAL.finditer(text, header.end(), reserve.start()))
    if len(suppliers) != 1 or len(totals) != 1:
        return dict(status='item_table_review_required', tableIssue='grouped_supplier_or_total_unconfirmed')
    supplier, total = suppliers[0], totals[0]
    values = list(GROUPED_VALUES.finditer(text, header.end(), total.start()))
    items = list(GROUPED_ITEM.finditer(text, header.end(), total.start()))
    if not 1 <= len(values) == len(items) <= 20 or len({item[1] for item in items}) != len(items):
        return dict(status='item_table_review_required', tableIssue='grouped_item_boundaries_unconfirmed')
    rows = []
    for index, (value, item) in enumerate(zip(values, items)):
        next_start = values[index + 1].start() if index + 1 < len(values) else total.start()
        if not value.end() < item.start() < next_start:
            return dict(status='item_table_review_required', tableIssue='grouped_item_boundaries_unconfirmed')
        quantity = int(value['quantity'].replace('.', ''))
        price = Decimal((value['price'] or value['next_price']).replace('.', '').replace(',', '.'))
        line_total = Decimal((value['total'] or value['next_total']).replace('.', '').replace(',', '.'))
        if quantity <= 0 or price <= 0 or quantity * price != line_total:
            return dict(status='document_values_review_required')
        rows.append((int(item[1]), text.count('\f', 0, item.start()) + 1, quantity, price, line_total))
    if sum(row[4] for row in rows) != Decimal(total[1].replace('.', '').replace(',', '.')):
        return dict(status='item_table_review_required', tableIssue='unreconciled_document_total')
    document = re.sub(r'\D', '', supplier['document'])
    matched = []
    for item, page, quantity, price, line_total in rows:
        if stop.is_set():
            return dict(status='not_attempted_source_retry')
        results = fetch(f'{base}/{item}/resultados')
        if not isinstance(results, list) or not exact_result(
            results, item, quantity, price, line_total, purchase, {document}, supplier_name(supplier['name'])
        ):
            return dict(status='homologation_review_required', item=item, itemPage=page)
        matched.append(dict(item=item, itemPage=page, registeredQuantity=quantity, unitPrice=str(price)))
    return dict(status='cross_checked_candidate', matchedItems=matched, documentTotal=total[1])


def locality_table_evidence(text, header, purchase, base, fetch, stop):
    section = RESERVE_SECTION.search(text, header.end())
    if (not section or '\f' in text[header.end():section.start()]
        or LOCALITY_QUANTITY_HEADER.search(text, header.end(), section.start())):
        return dict(status='locality_table_review_required', tableIssue='table_boundary_unconfirmed')
    page_start = text.rfind('\f', 0, header.start()) + 1
    suppliers = list(LOCALITY_SUPPLIER.finditer(text, page_start, header.start()))
    if len(suppliers) != 1:
        return dict(status='locality_table_review_required', tableIssue='supplier_not_identified')
    supplier = suppliers[0]
    quantity_column = header.start('quantity') - header.start()
    price_column = header.start('price') - text.rfind('\n', header.start(), header.start('price')) - 1
    item_column_end = header.end('item') - text.rfind('\n', header.start(), header.start('item')) - 1
    lines = text[header.end():section.start()].splitlines()
    quantities = [line[quantity_column:price_column].strip() for line in lines]
    quantities = [value for value in quantities if value]
    items = [line[:item_column_end].strip() for line in lines
             if re.match(r'^ *\d', line[:item_column_end])]
    prices = [line[price_column:].strip() for line in lines if line[price_column:].strip()]
    if (not 2 <= len(quantities) <= 50 or not all(re.fullmatch(QUANTITY, value) for value in quantities)
        or len(items) != 1 or not re.fullmatch(r'\d{1,5}', items[0])
        or len(prices) != 1 or not (price_match := re.fullmatch(rf'R\$ *({MONEY})', prices[0]))):
        return dict(status='locality_table_review_required', tableIssue='unrecognized_table_cells')
    allocations = [int(value.replace('.', '')) for value in quantities]
    price = Decimal(price_match[1].replace('.', '').replace(',', '.'))
    item = int(items[0])
    if not all(allocations) or price <= 0:
        return dict(status='locality_table_review_required', tableIssue='inconsistent_values')
    evidence = dict(item=item, itemPage=text.count('\f', 0, header.start()) + 1,
                    allocationQuantities=allocations, registeredQuantity=sum(allocations), unitPrice=str(price))
    if stop.is_set():
        return dict(status='not_attempted_source_retry', **evidence)
    document = re.sub(r'\D', '', supplier['document'])
    results = fetch(f'{base}/{item}/resultados')
    confirmed = isinstance(results, list) and exact_result(
        results, item, sum(allocations), price, sum(allocations) * price,
        purchase, {document}, supplier_name(supplier['name']))
    return dict(status='locality_table_review_required',
                homologation='matched' if confirmed else 'unconfirmed', **evidence)


def classify(report, scratch, stop, reviewed, fetch=pncp, date=None, previous=None):
    if report['status'] != 'official_document_accessible':
        docs = report.get('documents', [])
        if report['status'] == 'needs_document_or_ocr_review' and len(docs) == 1 and not stop.is_set():
            doc = docs[0]
            if doc.get('pages', 0) > 0:
                pages = ocr_pages(scratch / f"document-{doc['sequence']}.pdf", doc['pages'])
                if pages:
                    text = '\f'.join(pages)
                    return dict(status='needs_document_or_ocr_review', ocrPages=len(pages),
                                ocrRecognizedRows=len(item_rows(text)),
                                ocrAdhesionPages=clause_pages(text, POSITIVE),
                                documentSHA256=doc['sha256'])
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
    if (previous and previous.get('tableIssue') in REUSABLE_TABLE_ISSUES
            and previous.get('documentSHA256') == doc['sha256']
            and ident not in reviewed):
        return {**{key: value for key, value in previous.items() if key not in ('pncp', 'documents')},
                'reusedDocumentReview': True}
    purchase = ident.rsplit('-', 1)[0]
    cnpj, seq_year = purchase.split('-1-')
    seq, year = seq_year.split('/')
    base = f'pncp/v1/orgaos/{cnpj}/compras/{year}/{int(seq)}/itens'
    # This format can also list reserve suppliers later in the PDF.
    # Report the explicit permissions without inferring that this is the complete signed table.
    if FRAGMENTED_PERMISSION_HEADER.search(text):
        permissions = fragmented_permission_evidence(text, purchase, base, fetch, stop)
        return dict(status='item_permission_review_required', itemPermissions=permissions,
                    adhesionPages=positive, documentSHA256=doc['sha256'])
    if grouped_header := GROUPED_TABLE_HEADER.search(text):
        result = grouped_table_evidence(text, grouped_header, purchase, base, fetch, stop)
        return dict(**result, adhesionPages=positive, documentSHA256=doc['sha256'])
    if locality_header := LOCALITY_QUANTITY_HEADER.search(text):
        result = locality_table_evidence(text, locality_header, purchase, base, fetch, stop)
        return dict(**result, adhesionPages=positive, documentSHA256=doc['sha256'])
    structured=item_permission_rows(text)
    if any(match['permission'].lower()!='sim' for _,match,_ in structured):
        return dict(status='item_permission_review_required')
    requesting_header = REQUESTING_UNIT_HEADER.search(text)
    maximum_header = MAXIMUM_SPLIT_HEADER.search(text)
    if requesting_header:
        rows = requesting_unit_rows(text, requesting_header)
    elif maximum_header:
        rows = maximum_split_rows(text, maximum_header)
    else:
        rows = item_rows(text)
    extraction = None
    geometric_supplier = None
    table_diagnostics = []
    if not structured and (section := signed_price_section(text)):
        totals = signed_section_totals(section)
        amount = Decimal(totals[0].replace('.', '').replace(',', '.')) if len(totals) == 1 else None
        suppliers = set(CNPJ.findall(section))
        current_total = sum(row[4] for row in rows if row[4] is not None)
        if not rows or current_total != amount or any(row[4] is None for row in rows):
            if len(suppliers) != 1:
                table_diagnostics.append(dict(field='supplier', reason='signed_supplier_not_identified'))
            if amount is None:
                table_diagnostics.append(dict(field='documentTotal', reason='unique_total_not_identified'))
            if len(suppliers) == 1:
                geometry, extraction = signed_rows(scratch / f"document-{doc['sequence']}.pdf",
                                                   amount, table_diagnostics)
                if geometry:
                    geometric_supplier = re.sub(r'\D', '', suppliers.pop())
                    rows = geometry
    evidence = dict(adhesionPages=positive, documentSHA256=doc['sha256'])
    if extraction:
        evidence['tableExtraction'] = extraction
    elif table_diagnostics:
        evidence['tableDiagnostics'] = table_diagnostics[:30]
    numbers = {row[1] for row in rows}
    if not 1 <= len(rows) <= 20 or len(numbers) != len(rows):
        if not rows:
            issue = 'no_item_rows_recognized'
        elif len(numbers) != len(rows):
            issue = 'repeated_item_numbers'
        else:
            issue = 'table_exceeds_supported_item_count'
        return dict(status='item_table_review_required', tableIssue=issue,
                    recognizedRows=len(rows), **evidence)
    if any(q <= 0 or price <= 0 or (total is not None and q * price != total)
           for _, _, q, price, total in rows):
        return dict(status='document_values_review_required', **evidence)
    brand_table = BRAND_TOTAL_HEADER.search(text)
    wrapped_header = WRAPPED_UNIT_PRICE_HEADER.search(text)
    totals = document_totals(text)
    wrapped_supplier = wrapped_table_supplier(text, rows) if wrapped_header and not totals and not structured else None
    if wrapped_supplier:
        evidence['documentTotal'] = None
    elif not requesting_header and (len(rows) > 1 or totals or wrapped_header or brand_table or maximum_header):
        if brand_table and not totals and (section := MANAGING_BODY_SECTION.search(text, brand_table.end())):
            totals += BARE_TOTAL.findall(text, brand_table.end(), section.start())
        if (len(totals) != 1 or any(row[4] is None for row in rows)
            or sum(row[4] for row in rows) != Decimal(totals[0].replace('.', '').replace(',', '.'))):
            return dict(status='item_table_review_required', recognizedRows=len(rows),
                        tableIssue='unreconciled_document_total', **evidence)
        evidence['documentTotal']=totals[0]
    documents = {re.sub(r'\D', '', match) for match in CNPJ.findall(text)}
    documents.update(cnpj for _,_,cnpj in structured)
    if signed_header := requesting_header or maximum_header:
        registered = list(REGISTERED_SECTION.finditer(text, 0, signed_header.start()))
        if len(registered) != 1:
            return dict(status='item_table_review_required', tableIssue='signed_supplier_not_identified', **evidence)
        supplier_documents = CNPJ.findall(text, registered[0].end(), signed_header.start())
        if len(supplier_documents) != 1:
            return dict(status='item_table_review_required', tableIssue='signed_supplier_not_identified', **evidence)
        documents = {re.sub(r'\D', '', supplier_documents[0])}
    if geometric_supplier or wrapped_supplier:
        documents = {geometric_supplier or wrapped_supplier}
    supplier_by_item={int(match['item']):cnpj for _,match,cnpj in structured}
    matched = []
    suppliers = set()
    normalized_text = supplier_name(text)
    for page, item, quantity, price, _ in rows:
        if stop.is_set():
            return dict(status='not_attempted_source_retry')
        details = fetch(f'{base}/{item}')
        if stop.is_set():
            return dict(status='not_attempted_source_retry')
        results = fetch(f'{base}/{item}/resultados')
        match = (exact_result(results, item, quantity, price, quantity * price, purchase,
                              {supplier_by_item[item]} if structured else documents, normalized_text) if isinstance(results, list) else None)
        if (not isinstance(details, dict) or details.get('numeroItem') != item
            or details.get('temResultado') is not True or match is None):
            return dict(status='homologation_review_required', item=item, itemPage=page, **evidence)
        suppliers.add(match['niFornecedor'])
        matched.append(dict(item=item,itemPage=page,pncpCatalogueCode=verified_catalogue_code(details) or None))
    if len(suppliers)!=1:
        return dict(status='item_table_review_required', recognizedRows=len(rows),
                    tableIssue='multiple_suppliers', **evidence)
    if len(matched)==1:
        evidence.update(matched[0])
    else:
        evidence['matchedItems']=matched
    if wrapped_supplier or requesting_header:
        return dict(status='cross_checked_without_document_total', **evidence)
    manifest = reviewed.get(ident)
    if (manifest and manifest['ataDocument']['sha256'] == doc['sha256']
        and {item['number'] for item in manifest['items']} == numbers
        and all(item.get('acceptsAdhesion') is True for item in manifest['items'])):
        if stop.is_set():
            return dict(status='not_attempted_source_retry')
        result = recover_live(manifest, fetch)
        codes = {row['item']:row['code'] or None for row in result['normalizedRows']}
        if len(matched)==1:
            evidence['verifiedCatalogueCode']=codes[matched[0]['item']]
        else:
            for row in matched:
                row['verifiedCatalogueCode']=codes[row['item']]
        return dict(status='reviewed_case_reproduced', **evidence)
    # Extraction identifies candidates and still requires review of the signed scope.
    return dict(status='cross_checked_candidate', **evidence)


def review_case(ident, destination, stop, reviewed, previous=None):
    report = investigate(ident, destination, stop)
    scratch = destination / ident.replace('/', '_')
    try:
        result = classify(report, scratch, stop, reviewed, previous=previous)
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
    parser.add_argument('--previous-report', type=Path)
    parser.add_argument('--control-only',action='store_true')
    parser.add_argument('--ata',action='append',default=[])
    args = parser.parse_args()
    previous = {}
    if args.previous_report and args.previous_report.is_file():
        prior = json.loads(args.previous_report.read_text())
        if prior.get('readerVersion') == READER_VERSION:
            previous = {row['pncp']: row for row in prior['cases']}
    reviewed = {}
    for path in DOCS.glob('*-manifest.json'):
        value = json.loads(path.read_text())
        if value.get('reviewedCompleteItemList') is True:
            reviewed[value['pncp']] = value
    controls = ('00509968000148-1-003652/2026-000001', '11806275000133-1-000068/2026-000002',
                '00394544000185-1-002228/2026-000002')
    if args.ata:
        if args.control_only or not all(ID.fullmatch(ident) for ident in args.ata):
            parser.error('Identificadores PNCP inválidos ou combinados com --control-only')
        ids, read = list(dict.fromkeys(args.ata)), 0
    elif args.control_only:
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
                       statuses=dict(counts), readerVersion=READER_VERSION,
                       reusedDocumentReviews=sum(row.get('reusedDocumentReview', False) for row in results),
                       tableIssues=dict(Counter(row['tableIssue'] for row in results if 'tableIssue' in row)))
        args.report.write_text(json.dumps({**summary, 'cases':sorted(results,key=lambda row:row['pncp'])},
                                         ensure_ascii=False,indent=2))
        return summary

    with TemporaryDirectory(prefix='ata-triage-') as temp, ThreadPoolExecutor(max_workers=2) as executor:
        for offset in range(0, len(ids), 2):
            if stop.is_set() or time.monotonic()-started>2100:
                break
            futures = [executor.submit(review_case, ident, Path(temp), stop, reviewed, previous.get(ident))
                       for ident in ids[offset:offset+2]]
            for future in futures:
                results.append(future.result())
            summary = report()
            if offset%20==0:
                print(json.dumps(summary,ensure_ascii=False),flush=True)
    print(json.dumps(report(),ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
