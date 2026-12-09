"""Enrich supplier CNPJs from Compras.gov. Remote writes require --apply.

An isolated, singleton writer owns only supplier_locations and its journal.
Its free daily allocation (1,500 writes) fits within the main collectors' 5,000
write headroom. It never changes their cursors or waits for the initial load.
"""
import argparse
import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from d1_import import D1, ROOT, measured, query
from refresh_own import SourceError

SOURCE = 'https://dadosabertos.compras.gov.br/modulo-fornecedor/1_consultarFornecedor'
STATES = set('AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split())
PAID_UNTIL = dt.datetime(2026, 12, 10, 2, 59, tzinfo=dt.timezone.utc)
SCHEMA = [
    '''CREATE TABLE IF NOT EXISTS supplier_locations(
      document TEXT PRIMARY KEY, uf TEXT, municipality TEXT, source TEXT NOT NULL,
      checked_at TEXT, source_updated_at TEXT, last_attempt_at TEXT NOT NULL,
      next_attempt_at TEXT NOT NULL, status TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 1, last_error TEXT,
      CHECK(uf IS NULL OR uf IN ('AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO')),
      CHECK(status IN ('confirmed','pending','not_found')))''',
    '''CREATE TABLE IF NOT EXISTS supplier_location_batches(
      id TEXT PRIMARY KEY, day TEXT NOT NULL, rows_written INTEGER,
      retry_at TEXT, attempted INTEGER NOT NULL)''',
]


def instant():
    return dt.datetime.now(dt.timezone.utc)


def document(value):
    value = re.sub(r'[.\-/\s]', '', str(value or ''))
    # This first integration handles the numeric CNPJs currently in the cache.
    # CPF and alphanumeric CNPJs are counted as unsupported, never guessed.
    if not re.fullmatch(r'[0-9]{14}', value) or len(set(value)) == 1:
        return None
    for length in (12, 13):
        weights = ([5, 4, 3, 2] if length == 12 else [6, 5, 4, 3, 2]) + [9, 8, 7, 6, 5, 4, 3, 2]
        remainder = sum(int(n) * weight for n, weight in zip(value[:length], weights)) % 11
        if int(value[length]) != (0 if remainder < 2 else 11 - remainder):
            return None
    return value


def request_supplier(cnpj, active):
    params = urllib.parse.urlencode(dict(cnpj=cnpj, ativo=str(active).lower(), pagina=1, tamanhoPagina=10))
    try:
        with urllib.request.urlopen(SOURCE + '?' + params, timeout=25) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise SourceError('Resposta de fornecedor excede o limite.')
            return json.loads(raw)
    except urllib.error.HTTPError as error:
        retry_at = None
        retry = error.headers.get('Retry-After', '') if error.headers else ''
        if retry.isdigit():
            retry_at = (instant() + dt.timedelta(seconds=min(int(retry), 604800))).isoformat()
        elif retry:
            from email.utils import parsedate_to_datetime
            try:
                retry_at = parsedate_to_datetime(retry).astimezone(dt.timezone.utc).isoformat()
            except (ValueError, TypeError, OverflowError):
                pass
        raise SourceError(f'Compras.gov fornecedor HTTP {error.code}.', retry_at) from None
    except (OSError, ValueError):
        raise SourceError('Compras.gov fornecedor indisponível ou resposta inválida.') from None


def lookup(cnpj, fetch=request_supplier):
    if document(cnpj) != cnpj:
        raise ValueError('CNPJ inválido para este coletor')
    for active in (True, False):
        data = fetch(cnpj, active)
        rows = data.get('resultado') if isinstance(data, dict) else None
        if (not isinstance(rows, list) or type(data.get('totalRegistros')) is not int
                or data['totalRegistros'] != len(rows)
                or type(data.get('totalPaginas')) is not int or data['totalPaginas'] > 1):
            raise SourceError('Cadastro de fornecedor incompleto ou paginado.')
        if not rows:
            continue
        # Reject a source ignoring the CNPJ filter or returning contradictory UFs.
        if any(not isinstance(row, dict) or document(row.get('cnpj')) != cnpj
               or row.get('ufSigla') not in STATES for row in rows):
            raise SourceError('Fornecedor sem UF válida ou CNPJ divergente.')
        locations = {(row['ufSigla'], row.get('nomeMunicipio')) for row in rows}
        if len(locations) != 1:
            raise SourceError('Cadastro de fornecedor retornou localizações conflitantes.')
        uf, municipality = next(iter(locations))
        return dict(status='confirmed', uf=uf, municipality=municipality)
    return dict(status='not_found', uf=None, municipality=None)


def candidates(client, stamp):
    # Only read identifiers; never retain emails, phones or partners.
    rows = client.rows('''SELECT json_extract(j.value,'$.niFornecedor') document,0 priority
      FROM snapshots s,json_each(s.payload,'$.rows') j
      WHERE s.id>='own-detail:' AND s.id<'own-detail;'
      UNION ALL SELECT json_extract(payload,'$.niFornecedor'),1 FROM snapshots
      WHERE id>='participation:' AND id<'participation;'
      UNION ALL SELECT document,2 FROM suppliers''')
    existing = {r['document']: r for r in client.rows('SELECT document,next_attempt_at,last_attempt_at,uf FROM supplier_locations')}
    priorities, unsupported = {}, set()
    for row in rows:
        cnpj = document(row['document'])
        if not cnpj:
            unsupported.add(str(row['document'] or ''))
            continue
        priorities[cnpj] = min(priorities.get(cnpj, 2), row['priority'])
    ready = [cnpj for cnpj in priorities if cnpj not in existing or existing[cnpj]['next_attempt_at'] <= stamp]
    ready.sort(key=lambda cnpj: (priorities[cnpj], existing.get(cnpj, {}).get('last_attempt_at', ''), cnpj))
    return ready, dict(knownCnpjs=len(priorities), unsupportedDocuments=len(unsupported),
                       due=len(ready), confirmedStored=sum(bool(r['uf']) for r in existing.values()))


def location_write(cnpj, result, stamp, retry_at=None):
    moment = dt.datetime.fromisoformat(stamp)
    delta = dt.timedelta(days=30 if result['status'] == 'confirmed' else 7 if result['status'] == 'not_found' else 0, hours=1 if result['status'] == 'pending' else 0)
    next_at = max(moment + delta, dt.datetime.fromisoformat(retry_at)) if retry_at else moment + delta
    return query('''INSERT INTO supplier_locations(document,uf,municipality,source,checked_at,
      source_updated_at,last_attempt_at,next_attempt_at,status,last_error)
      VALUES(?,?,?,?,?,NULL,?,?,?,?) ON CONFLICT(document) DO UPDATE SET
      uf=COALESCE(excluded.uf,supplier_locations.uf),
      municipality=CASE WHEN excluded.uf IS NOT NULL THEN excluded.municipality ELSE supplier_locations.municipality END,
      source=excluded.source,
      checked_at=COALESCE(excluded.checked_at,supplier_locations.checked_at),
      last_attempt_at=excluded.last_attempt_at,next_attempt_at=excluded.next_attempt_at,
      status=excluded.status,attempts=supplier_locations.attempts+1,last_error=excluded.last_error''',
      cnpj, result.get('uf'), result.get('municipality'), SOURCE,
      stamp if result.get('uf') else None, stamp, next_at.isoformat(), result['status'], result.get('error'))


def run(client, fetch=request_supplier, max_suppliers=200, seconds=1500, pause=1, sleep=time.sleep):
    if not 1 <= max_suppliers <= 1000 or not 1 <= seconds <= 1800 or not 0 <= pause <= 10:
        raise ValueError('Limites de coleta inválidos')
    started = time.monotonic()
    client.batch([query(sql) for sql in SCHEMA])
    # Unknown acknowledgements halt all later runs rather than risking a replay.
    if client.rows('SELECT id FROM supplier_location_batches WHERE rows_written IS NULL LIMIT 1'):
        return dict(status='paused', reason='uncertain_write_measurement')
    cooldown = client.rows('SELECT max(retry_at) retry_at FROM supplier_location_batches')[0]['retry_at']
    if cooldown and cooldown > instant().isoformat():
        return dict(status='paused', reason='source_cooldown', retryAt=cooldown)
    ready, summary = candidates(client, instant().isoformat())
    done, confirmed, reason = 0, 0, 'batch_limit'
    while done < min(len(ready), max_suppliers):
        now = instant()
        budget = 20000 if now < PAID_UNTIL else 1500
        day = now.date().isoformat()  # D1 daily counters reset in UTC.
        spent = client.rows('SELECT COALESCE(sum(rows_written),0) n FROM supplier_location_batches WHERE day=?', day)[0]['n']
        # Worst case for ten upserts plus PKs, journal and acknowledgement.
        if spent + 100 > budget:
            reason = 'daily_write_budget'
            break
        writes, retry_at, batch_confirmed, attempted = [], None, 0, 0
        for cnpj in ready[done: min(done + 10, max_suppliers)]:
            if time.monotonic() - started >= seconds:
                reason = 'time_limit'
                break
            # The temporary paid allocation must not leak past its deadline.
            if instant().date().isoformat() != day or (budget > 1500 and instant() >= PAID_UNTIL):
                reason = 'budget_window_changed'
                break
            stamp = instant().isoformat()
            try:
                result = lookup(cnpj, fetch)
            except SourceError as error:
                retry_at = max(error.retry_at or stamp, (instant() + dt.timedelta(hours=1)).isoformat())
                result = dict(status='pending', error=str(error))
                reason = 'source_retry'
            writes.append(location_write(cnpj, result, stamp, retry_at))
            attempted += 1
            batch_confirmed += result['status'] == 'confirmed'
            if retry_at:
                break
            sleep(pause)
        if writes:
            ident = str(uuid.uuid4())
            results = client.batch([*writes, query('''INSERT INTO supplier_location_batches(id,day,retry_at,attempted)
                VALUES(?,?,?,?)''', ident, day, retry_at, attempted)])
            count = measured(results)
            # The extra 10 conservatively covers accounting/PK overhead.
            client.batch([query('UPDATE supplier_location_batches SET rows_written=? WHERE id=? AND rows_written IS NULL', count + 10, ident)])
            done += attempted
            confirmed += batch_confirmed
            print(json.dumps(dict(progress=True, attempted=done, confirmed=confirmed), ensure_ascii=False), flush=True)
        if retry_at or reason in ('time_limit', 'budget_window_changed'):
            break
    if done == len(ready) and reason == 'batch_limit':
        reason = 'current_queue_finished'
    return dict(status='finished' if reason == 'current_queue_finished' else 'paused', reason=reason,
                attempted=done, confirmed=confirmed, remainingDue=max(0, len(ready)-done), **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--max-suppliers', type=int, default=200)
    parser.add_argument('--seconds', type=int, default=1500)
    args = parser.parse_args()
    if not args.apply:
        print(json.dumps(dict(mode='inspection-only', remoteWrites=0, source=SOURCE)))
        return
    config = json.loads((ROOT / 'wrangler.json').read_text())
    binding = next(d for d in config['d1_databases'] if d['binding'] == 'DB')
    client = D1(config['account_id'], binding['database_id'], os.environ.get('CLOUDFLARE_API_TOKEN', ''))
    print(json.dumps(run(client, max_suppliers=args.max_suppliers, seconds=args.seconds), ensure_ascii=False))
    print(json.dumps(dict(coverage=client.rows('''SELECT count(*) total,
      sum(CASE WHEN uf IS NOT NULL THEN 1 ELSE 0 END) confirmed,
      sum(CASE WHEN status!='confirmed' THEN 1 ELSE 0 END) pending FROM supplier_locations''')[0]), ensure_ascii=False))


if __name__ == '__main__':
    main()
