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

def parse_table(table,page, inherited=None):
    mapping=inherited
    rows=[]
    pending=None
    def finish():
        if pending is None:
            return True
        try:
            item=int(pending['item'])
            q,p,t=(number(pending[k]) for k in ('quantity','price','total'))
            if item<=0 or min(q,p,t)<=0 or q*p!=t:
                return False
            rows.append((page,item,q,p,t))
            return True
        except (KeyError,ValueError,InvalidOperation):
            return False
    for cells in table:
        if not cells:
            continue
        found=columns(cells)
        if found:
            if not finish():
                return []
            pending=None
            mapping=found
            continue
        if mapping is None:
            continue
        if max(mapping.values())>=len(cells):
            return []
        values={k:(cells[i] or '').strip() for k,i in mapping.items()}
        raw=values['item']
        if re.fullmatch(r'\d{1,5}',raw):
            if not finish():
                return []
            pending=values
        elif not raw and pending is not None:
            for key in ('quantity','price','total'):
                value=values[key]
                if value:
                    if pending[key]:
                        return []
                    pending[key]=value
        elif any(values.values()):
            if not finish():
                return []
            pending=None
    return rows if finish() else []

def structural_rows(path):
    import pdfplumber
    rows=[]
    previous=None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            tables=page.find_tables()
            current=None
            for index, table in enumerate(tables):
                cells=table.extract()
                headings=[(columns(row),len(row)) for row in cells if row and columns(row)]
                bounds=tuple(round(x,1) for x in table.bbox[::2])
                inherited=None
                if not headings and index==0 and previous:
                    old_page,old_mapping,old_width,old_bounds=previous
                    if (old_page==page.page_number-1 and cells
                        and all(len(row)==old_width for row in cells)
                        and all(abs(a-b)<=2 for a,b in zip(bounds,old_bounds))):
                        inherited=old_mapping
                parsed=parse_table(cells,page.page_number,inherited)
                if (headings or inherited) and not parsed:
                    return []
                rows.extend(parsed)
                if parsed and headings:
                    mapping,width=headings[-1]
                    current=(page.page_number,mapping,width,bounds)
                elif parsed and inherited:
                    current=(page.page_number,inherited,old_width,bounds)
                else:
                    current=None
            previous=current
    if len({r[1] for r in rows})!=len(rows):
        return []
    return rows


def pymupdf_rows(path):
    """Independent text-aligned table detection; require explicit headers."""
    import pymupdf
    rows=[]
    with pymupdf.open(path) as pdf:
        for page in pdf:
            for table in page.find_tables(vertical_strategy='text', horizontal_strategy='text').tables:
                cells=table.extract()
                if not any(columns(row) for row in cells if row):
                    continue
                parsed=parse_table(cells,page.number+1)
                if not parsed:
                    return []
                rows.extend(parsed)
    return rows if len({row[1] for row in rows})==len(rows) else []
