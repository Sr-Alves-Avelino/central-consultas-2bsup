"""Conservative PDF table fallback; never authorizes publication."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

def header(value):
    return ' '.join(unicodedata.normalize('NFKD', value or '').encode('ascii','ignore').decode().lower().split())

def columns(cells):
    aliases = {
        'item': r'(?:n[.º° ]*|numero )?item(?: do tr)?',
        'quantity': r'(?:qtd\.?|quant\.?|quantidade)(?: registrada)?',
        'price': r'(?:valor|preco|v\.?)\s*unit(?:ario|\.)?',
        'total': r'(?:valor|preco|v\.?)\s*total',
    }
    result = {}
    for key, pattern in aliases.items():
        hits = [i for i,c in enumerate(cells) if re.fullmatch(pattern,header(c))]
        if len(hits)!=1:
            return None
        result[key]=hits[0]
    return result if len(set(result.values()))==4 else None

def number(value):
    value = (value or '').replace('R$','').strip()
    if not re.fullmatch(r'(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,4})?',value):
        raise ValueError('ambiguous number')
    return Decimal(value.replace('.','').replace(',','.'))

def parse_table(table,page):
    mapping=None
    rows=[]
    for cells in table:
        if not cells:
            continue
        found=columns(cells)
        if found:
            mapping=found
            continue
        if mapping is None:
            continue
        try:
            raw=(cells[mapping['item']] or '').strip()
            if not re.fullmatch(r'\d{1,5}',raw):
                continue
            q,p,t=(number(cells[mapping[k]]) for k in ('quantity','price','total'))
            if int(raw)<=0 or min(q,p,t)<=0 or q*p!=t:
                return []
            rows.append((page,int(raw),q,p,t))
        except (IndexError,ValueError,InvalidOperation):
            return []
    return rows

def structural_rows(path):
    import pdfplumber
    rows=[]
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                rows.extend(parse_table(table,page.page_number))
    if len({r[1] for r in rows})!=len(rows):
        return []
    return rows
