"""Bounded recovery of item rows from the signed price section of an ata."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

MONEY = re.compile(r'(?:R\$ *)?(\d+(?:\.\d{3})*,\d{2,4})')
QUANTITY = re.compile(r'\d+(?:\.\d{3})*(?:,0{1,2}|\.0{1,2})?')
START = re.compile(r'^2\s*\.\s*1\s*\.?\s*O preço registrado\b', re.I)
END = re.compile(r'^2\s*\.\s*2\s*\.?\s*A listagem\b', re.I)
MAX_PAGES = 8


def decimal_value(text):
    return Decimal(text.replace('.', '').replace(',', '.'))


def geometric_lines(words):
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
        yield top, [value for _, value in cells]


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


def signed_rows(pdf, expected_total):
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
    ends = [(page, top) for page, top, cells in lines if END.match(' '.join(cells))]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        return [], None
    start, end = starts[0], ends[0]
    coordinate_rows = [(page, *row) for page, top, cells in lines
                       if start < (page, top) < end and (row := item_values(cells))]
    grid_rows = grid_item_rows(pdf, start, end)

    candidates = {}
    for method, rows in [('poppler_coordinates', coordinate_rows), ('pdfplumber_grid', grid_rows)]:
        if (1 <= len(rows) <= 20 and len({row[1] for row in rows}) == len(rows)
                and sum(row[4] for row in rows) == expected_total):
            key = tuple(sorted(row[1:] for row in rows))
            candidates.setdefault(key, (rows, method))
    return next(iter(candidates.values())) if len(candidates) == 1 else ([], None)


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
