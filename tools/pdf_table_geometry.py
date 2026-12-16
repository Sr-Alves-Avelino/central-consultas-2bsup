"""Bounded recovery of item rows from the signed price section of an ata."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import re
import subprocess
import unicodedata
from tempfile import TemporaryDirectory

MONEY = re.compile(r'(?:R\$ *)?(\d+(?:\.\d{3})*,\d{2,4})')
QUANTITY = re.compile(r'\d+(?:\.\d{3})*(?:,0{1,2}|\.0{1,2})?')
START = re.compile(r'^2\s*\.\s*1\s*\.?\s*O preço registrado\b', re.I)
END = re.compile(r'^2\s*\.\s*2\s*\.?\s*A listagem\b', re.I)
MANAGEMENT = re.compile(r'^3\s*\.\s*[ÓO]RGÃO(?:\(S\))? GERENCIADOR', re.I)
TOTAL_LABEL = re.compile(r'^(?:valor +)?total(?: +(?:da ata|do fornecedor|registrado nesta ata))? *:? *(?:R\$ *)?[\d.,]+', re.I)
MAX_PAGES = 8


def decimal_value(text):
    return Decimal(text.replace('.', '').replace(',', '.'))


def geometric_lines(words, positioned=False):
    lines = []
    for left, top, right, text in sorted(words, key=lambda word: (word[1], word[0])):
        if not lines or top - lines[-1][0] > 3:
            lines.append((top, []))
        lines[-1][1].append((left, right, text))
    for top, entries in lines:
        cells = []
        for left, right, text in sorted(entries):
            if cells and left - cells[-1][0] < 7:
                cells[-1] = (right, cells[-1][1] + ' ' + text)
            else:
                cells.append((right, text))
        yield top, entries if positioned else [value for _, value in cells]


def item_values(cells):
    fields = [' '.join((value or '').split()) for value in cells]
    if not fields or not re.fullmatch(r'\d{1,5}', fields[0]):
        return None
    item = int(fields[0])
    if item < 1:
        return None
    matches = []
    for index in range(2, len(fields) - 1):
        price, total = map(MONEY.fullmatch, fields[index:index + 2])
        prior = [value for value in fields[1:index] if value]
        if not (price and total and prior and QUANTITY.fullmatch(prior[-1])):
            continue
        quantity_text = prior[-1]
        quantity = (Decimal(quantity_text) if re.search(r'\.0{1,2}$', quantity_text)
                    else decimal_value(quantity_text))
        unit_price, line_total = (decimal_value(value[1]) for value in (price, total))
        if quantity > 0 and unit_price > 0 and quantity * unit_price == line_total:
            matches.append((item, quantity, unit_price, line_total))
    return matches[0] if len(matches) == 1 else None


def header_columns(window):
    """Find named columns in up to four adjacent header lines."""
    labels = []
    for _, words in window:
        for left, right, word in words:
            label = unicodedata.normalize('NFKD', word.casefold()).encode('ascii', 'ignore').decode().strip('.:')
            labels.append(((left + right) / 2, label))
    items = [x for x, label in labels if label in ('item', 'itens', 'no', 'nº')]
    comprasnet = [x for x, label in labels if label == 'comprasnet']
    if len(comprasnet) == 1 and items:
        items = [min(items, key=lambda x: abs(x - comprasnet[0]))]
    prices = [x for x, label in labels if label in ('unitario', 'unitari', 'unitario(r$)')]
    totals = [x for x, label in labels if label == 'total']
    quantities = [x for x, label in labels if label in ('quantidade', 'quant', 'qtde', 'qtd', 'qnt')]
    if not (items and prices and totals and quantities):
        return None
    item = min(items)
    price = max(prices)
    total = max(totals)
    possible = [x for x in quantities if item + 32 < x < total - 10 and abs(x - price) > 12]
    if not possible or not item < price < total or total - price < 20:
        return None
    # When separate minimum and maximum columns are present, prefer the
    # quantity aligned with an explicit maximum label.
    maximum = [x for x, label in labels if label in ('maxima', 'maximo', 'max')]
    if len(possible) > 1:
        if len(maximum) != 1:
            return None
        quantity = min(possible, key=lambda x: abs(x - maximum[0]))
    else:
        quantity = possible[0]
    return item, quantity, price, total


def header_item_rows(pages, start, end, diagnostics):
    active = None
    lines = []
    for page_number in range(start[0], end[0] + 1):
        page = [(y, words) for y, words in geometric_lines(pages[page_number], positioned=True)
                if start < (page_number, y) < end]
        index = 0
        while index < len(page):
            y, words = page[index]
            if any(word.casefold().strip('.:') in ('item', 'itens', 'nº', 'n°') for _, _, word in words):
                columns = None
                for span in range(1, min(4, len(page) - index) + 1):
                    window = page[max(0, index - 1):index + span]
                    if window[-1][0] - y > 50:
                        break
                    if columns := header_columns(window):
                        active = columns
                        index += span
                        break
                if columns:
                    continue
            if active:
                lines.append((page_number, active, words))
            index += 1
    if not lines:
        diagnostics.append(dict(page=start[0], field='header', reason='columns_not_identified'))
        return []
    anchors = []
    data = {'quantity': [], 'unitPrice': [], 'lineTotal': []}
    for line, (page, columns, words) in enumerate(lines):
        if TOTAL_LABEL.match(' '.join(word for _, _, word in words)):
            break
        for left, right, text in words:
            center = (left + right) / 2
            index = min(range(4), key=lambda column: abs(center - columns[column]))
            distance = abs(center - columns[index])
            if index == 0 and distance < 19 and re.fullmatch(r'\d{1,5}', text):
                anchors.append((line, page, int(text)))
            elif index == 1 and distance < 25 and QUANTITY.fullmatch(text):
                value = Decimal(text) if re.search(r'\.0{1,2}$', text) else decimal_value(text)
                data['quantity'].append((line, page, value))
            elif index >= 2 and distance < 30 and (money := MONEY.fullmatch(text)):
                field = 'unitPrice' if index == 2 else 'lineTotal'
                data[field].append((line, page, decimal_value(money[1])))
    if not anchors:
        diagnostics.append(dict(page=lines[0][0], field='item', reason='numbers_not_identified'))
        return []
    items = [{field: [] for field in data} for _ in anchors]
    for field, cells in data.items():
        for line, page, value in cells:
            distances = [abs(line - anchor[0]) for anchor in anchors]
            nearest = min(distances)
            if distances.count(nearest) != 1:
                diagnostics.append(dict(page=page, field=field, reason='item_association_ambiguous'))
                continue
            items[distances.index(nearest)][field].append(value)
    rows = []
    for (_, page, item), fields in zip(anchors, items):
        for field, values in fields.items():
            if len(values) != 1:
                diagnostics.append(dict(page=page, item=item, field=field,
                                        reason='missing_cell' if not values else 'multiple_cells'))
        if all(len(values) == 1 for values in fields.values()):
            quantity, price, total = (fields[field][0] for field in data)
            if quantity <= 0 or price <= 0 or quantity * price != total:
                diagnostics.append(dict(page=page, item=item, field='lineTotal', reason='arithmetic_mismatch'))
            else:
                rows.append((page, item, quantity, price, total))
    return rows if not diagnostics else []


def signed_rows(pdf, expected_total, diagnostics=None):
    problems = [] if diagnostics is None else diagnostics
    if not pdf.is_file():
        return [], None
    try:
        data = subprocess.run(['pdftotext', '-f', '1', '-l', str(MAX_PAGES), '-tsv', str(pdf), '-'],
                              check=True, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return [], None
    pages = defaultdict(list)
    for word in csv.DictReader(data.splitlines(), delimiter='\t'):
        if word['level'] == '5' and word.get('text'):
            left, top, width = (float(word[key]) for key in ('left', 'top', 'width'))
            pages[int(word['page_num'])].append((left, top, left + width, word['text']))
    lines = [(page, top, cells) for page, words in pages.items() for top, cells in geometric_lines(words)]
    starts = [(page, top) for page, top, cells in lines if START.match(' '.join(cells))]
    ends = [(page, top) for page, top, cells in lines
            if END.match(' '.join(cells)) or MANAGEMENT.match(' '.join(cells))]
    if len(starts) != 1 or not ends or starts[0] >= min(ends):
        problems.append(dict(page=starts[0][0] if starts else 1, field='table', reason='section_boundary_unconfirmed'))
        return [], None
    start, end = starts[0], min(ends)
    coordinate_rows = [(page, *row) for page, top, cells in lines
                       if start < (page, top) < end and (row := item_values(cells))]
    grid_rows = grid_item_rows(pdf, start, end)
    header_problems = []
    header_rows = header_item_rows(pages, start, end, header_problems)
    problems.extend(header_problems)

    candidates = {}
    for method, rows in [('poppler_coordinates', coordinate_rows), ('poppler_header_blocks', header_rows), ('pdfplumber_grid', grid_rows)]:
        if (1 <= len(rows) <= 20 and len({row[1] for row in rows}) == len(rows)
                and sum(row[4] for row in rows) == expected_total):
            key = tuple(sorted(row[1:] for row in rows))
            candidates.setdefault(key, (rows, method))
    if len(candidates) == 1:
        return next(iter(candidates.values()))
    if len(candidates) > 1:
        problems.append(dict(page=start[0], field='table', reason='extractions_disagree'))
    elif header_rows:
        problems.append(dict(page=end[0], field='documentTotal', reason='sum_mismatch'))
    return [], None


def grid_item_rows(pdf, start, end):
    try:
        import pdfplumber
    except ImportError:
        return []
    rows = []
    with pdfplumber.open(pdf) as document:
        for page_number in range(start[0], end[0] + 1):
            page = document.pages[page_number - 1]
            top = start[1] + 3 if page_number == start[0] else 0
            bottom = end[1] if page_number == end[0] else page.height
            for table in page.crop((0, top, page.width, bottom)).extract_tables():
                rows.extend((page_number, *row) for cells in table if (row := item_values(cells)))
    return rows


def ocr_pages(pdf, page_count):
    """Read at most two pages for review and keep the recognised text in memory."""
    with TemporaryDirectory(prefix='ata-ocr-') as temp:
        prefix = str(Path(temp) / 'page')
        try:
            subprocess.run(['pdftoppm', '-f', '1', '-l', str(min(page_count, 2)),
                            '-scale-to', '1800', '-png', str(pdf), prefix],
                           check=True, capture_output=True, timeout=20)
            return [subprocess.run(['tesseract', str(image), 'stdout', '-l', 'por', '--psm', '3'],
                                   check=True, capture_output=True, text=True, timeout=12).stdout
                    for image in sorted(Path(temp).glob('page-*.png'))]
        except (OSError, subprocess.SubprocessError):
            return []
