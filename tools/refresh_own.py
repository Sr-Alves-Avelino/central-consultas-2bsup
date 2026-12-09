"""Daily, resumable collection of UASG 160494's current atas and all their items.

Source reads only; D1 writes require --apply. No public write route or deletion.
"""
import argparse
import copy
import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from zoneinfo import ZoneInfo

from catalog import canonical
from d1_import import D1, ROOT, measured, query

TARGET = '160494'
STATE = 'refresh-own-v1'
JOURNAL = '''CREATE TABLE IF NOT EXISTS own_refresh_batches(
 cycle TEXT NOT NULL, step INTEGER NOT NULL, day TEXT NOT NULL,
 rows_written INTEGER, PRIMARY KEY(cycle,step))'''
ID = re.compile(r'^\d{14}-1-\d+/\d{4}-\d+$')


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def today():
    return dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date().isoformat()


def flag(value):
    return value is True or value == 1 or str(value).lower() == 'true'


def active(row, day):
    start, end = str(row.get('dataVigenciaInicial', ''))[:10], str(row.get('dataVigenciaFinal', ''))[:10]
    return (bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', start))
            and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', end))
            and start <= day <= end and not flag(row.get('ataExcluido'))
            and not flag(row.get('itemExcluido')) and not row.get('dataHoraExclusao'))


class SourceError(RuntimeError):
    def __init__(self, message, retry_at=None, *, code=None, stage=None, details=None):
        super().__init__(message)
        self.retry_at = retry_at
        self.code = code
        self.stage = stage
        self.details = details or {}


def official(path, params):
    url = 'https://dadosabertos.compras.gov.br/modulo-arp/' + path + '?' + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=45) as response:
            raw = response.read(20_000_001)
            if len(raw) > 20_000_000:
                raise SourceError('Resposta da fonte excede 20 MB; dados preservados.')
            # Decimal values remain exact strings, rather than binary floats.
            return json.loads(raw, parse_float=str)
    except urllib.error.HTTPError as error:
        retry = error.headers.get('Retry-After', '')
        retry_at = None
        if retry.isdigit():
            retry_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(retry))).isoformat()
        elif retry:
            from email.utils import parsedate_to_datetime
            try:
                retry_at = parsedate_to_datetime(retry).isoformat()
            except (ValueError, TypeError):
                pass
        raise SourceError(f'Compras.gov.br respondeu HTTP {error.code}.', retry_at,code=f'http_{error.code}',stage='compras_request',details={'httpStatus':error.code,'endpoint':path}) from None
    except ValueError:
        raise SourceError('Compras.gov.br retornou conteúdo que não é JSON válido; dados preservados.',code='invalid_json',stage='compras_request',details={'endpoint':path}) from None
    except OSError:
        raise SourceError('Compras.gov.br indisponível por falha de transporte; dados preservados.',code='transport_unavailable',stage='compras_request',details={'endpoint':path}) from None


def validate_page(data, page=None):
    if (not isinstance(data, dict) or not isinstance(data.get('resultado'), list)
            or type(data.get('totalPaginas')) is not int or data['totalPaginas'] < 0
            or type(data.get('totalRegistros')) is not int or data['totalRegistros'] < 0
            or any(not isinstance(r, dict) for r in data['resultado'])):
        raise SourceError('Resposta incompleta da fonte: resultado e contadores de paginação inválidos.',code='page_schema_invalid',stage='pagination',details={'requiredFields':['resultado','totalRegistros','totalPaginas'],'receivedFields':sorted(data) if isinstance(data,dict) else [],'responseType':type(data).__name__})
    if page is not None and 'numeroPagina' in data and data['numeroPagina'] != page:
        raise SourceError('A fonte não retornou a página solicitada.',code='page_number_mismatch',stage='pagination',details={'requestedPage':page,'receivedPage':data['numeroPagina']})
    if page is not None and data['totalRegistros'] and (not data['resultado'] or page > data['totalPaginas']):
        raise SourceError('Página vazia ou paginação inconsistente.',code='page_empty_or_inconsistent',stage='pagination',details={'requestedPage':page,'returned':len(data['resultado']),'total':data['totalRegistros'],'pages':data['totalPaginas']})
    return data['resultado']


def snapshot(key, payload, timestamp):
    return query('''INSERT INTO snapshots(id,payload,checked_at) VALUES(?,?,?)
      ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,checked_at=excluded.checked_at''',
      key, canonical(payload), timestamp)


def load(client, key):
    rows = client.rows('SELECT payload FROM snapshots WHERE id=?', key)
    return json.loads(rows[0]['payload']) if rows else None


def new_state(day):
    return dict(version=1, day=day, cycle=now(), phase='atas', window=0, page=1,
                rows=[], seenIds=[], index=0, step=0, seen=0, expected=None, pages=None,
                retryAt=None, startedAt=now(), status='running')


def advance(state, fetch, timestamp):
    """One source call per step; pure until the returned transaction is committed."""
    s = copy.deepcopy(state)
    statements = []
    if s['phase'] == 'atas':
        base = dt.date.fromisoformat(s['day']) + dt.timedelta(days=365 * s['window'])
        end = base + dt.timedelta(days=364)
        data = fetch('1.2_consultarARP_FimVigencia', dict(codigoUnidadeGerenciadora=TARGET,
                     dataVigenciaFinalMin=base.isoformat(), dataVigenciaFinalMax=end.isoformat(),
                     pagina=s['page'], tamanhoPagina=100))
        rows = validate_page(data, s['page'])
        if s['expected'] is not None and (s['expected'] != data['totalRegistros'] or s['pages'] != data['totalPaginas']):
            raise SourceError('A contagem da fonte mudou durante a paginação; revisão necessária.')
        s['expected'], s['pages'] = data['totalRegistros'], data['totalPaginas']
        previous = set(s['seenIds'])
        page_ids = set()
        for row in rows:
            ident = str(row.get('numeroControlePncpAta', ''))
            if (str(row.get('codigoUnidadeGerenciadora')) != TARGET or not ID.fullmatch(ident)
                    or not base.isoformat() <= str(row.get('dataVigenciaFinal', ''))[:10] <= end.isoformat()
                    or ident in page_ids or ident in previous):
                raise SourceError('A fonte retornou ata duplicada ou fora do recorte solicitado.')
            page_ids.add(ident)
            if active(row, s['day']):
                s['rows'].append(row)
        s['seenIds'].extend(page_ids)
        s['seen'] += len(rows)
        if s['page'] < max(1, data['totalPaginas']):
            s['page'] += 1
        else:
            if s['seen'] != s['expected']:
                raise SourceError('Contagem de atas divergente; conclusão bloqueada.')
            s.update(window=s['window'] + 1, page=1, seen=0, expected=None, pages=None)
            if s['window'] == 2:
                s['phase'] = 'items'
                if not s['rows']:
                    s['status'] = 'complete'
    elif s['phase'] == 'items':
        ata = s['rows'][s['index']]
        ident = ata['numeroControlePncpAta']
        data = fetch('2.1_consultarARPItem_Id', {'numeroControlePncpAta': ident})
        rows = validate_page(data)
        if data['totalPaginas'] > 1 or len(rows) != data['totalRegistros'] or (not rows and ata.get('quantidadeItens') != 0):
            from source_recovery import recover_items
            rows = recover_items(ata, fetch)
        seen, kept = set(), []
        for row in rows:
            identity = (str(row.get('numeroItem')), str(row.get('niFornecedor', '')))
            if (row.get('numeroControlePncpAta') != ident or identity in seen
                    or not str(row.get('numeroItem', '')).isdigit()
                    or str(row.get('codigoUnidadeGerenciadora', TARGET)) != TARGET):
                raise SourceError('Item duplicado, inválido ou de outra ata.')
            seen.add(identity)
            if not flag(row.get('itemExcluido')) and not row.get('dataHoraExclusao'):
                # Validate before replacing the whole per-ata detail snapshot.
                from source_recovery import validate_item
                validate_item(row)
                kept.append(row)
        statements.append(snapshot('own-detail:' + ident, dict(rows=kept, checkedAt=timestamp,
            note='Itens e fornecedores do Compras.gov.br. Quantidade homologada não representa saldo disponível.'), timestamp))
        s['index'] += 1
        if s['index'] == len(s['rows']):
            s['status'] = 'complete'
    else:
        raise ValueError('Fase de coleta desconhecida')
    s.update(step=s['step'] + 1, retryAt=None, error=None, lastAttemptAt=timestamp)
    if s['status'] == 'complete':
        s['completedAt'] = timestamp
        current = s['day'] == today()
        statements.append(snapshot('own', dict(rows=s['rows'], count=len(s['rows']), ready=True,
            complete=current, lastCompletedAt=timestamp if current else None,
            lastAttemptAt=timestamp, checkedAt=timestamp,
            scan=dict(status='complete', phase='done', itemsChecked=s['index'], ataCount=len(s['rows'])),
            note=f"Atas vigentes da UASG {TARGET} em {s['day']}, com término nos próximos 730 dias. Todas as páginas do recorte e os itens foram conferidos.",
            message=None if current else 'Coleta concluída para um recorte anterior; atualização do dia pendente.'), timestamp))
    return s, statements


def run(client, fetch=official, max_steps=500, seconds=7200, budget=20000, plan='free', restart_completed=False):
    if (plan not in ('free', 'paid') or not 1 <= max_steps <= 2000
            or not 1 <= seconds <= 18000 or not 5000 <= budget <= (5000000 if plan == 'paid' else 60000)):
        raise ValueError('Limites inválidos')
    client.batch([query(JOURNAL), query('CREATE INDEX IF NOT EXISTS own_refresh_day ON own_refresh_batches(day)')])
    state = load(client, STATE)
    if not state or (state['status'] == 'complete' and (state['day'] != today() or restart_completed)):
        state = new_state(today())
    deadline = time.monotonic() + seconds
    for _ in range(max_steps):
        if state['status'] == 'complete':
            return dict(status='complete', atas=len(state['rows']), itemsChecked=state['index'])
        if state.get('retryAt') and dt.datetime.fromisoformat(state['retryAt']) > dt.datetime.now(dt.timezone.utc):
            return dict(status='paused', reason='source_retry', retryAt=state['retryAt'])
        if time.monotonic() >= deadline:
            return dict(status='paused', reason='time')
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        usage = client.rows('SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM own_refresh_batches WHERE day=?', day)[0]
        # Initial-load and unit-refresh share a conservative daily write budget.
        imports = client.rows('SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM import_batches WHERE day=?', day)[0]
        if client.rows("SELECT name FROM sqlite_master WHERE type='table' AND name='participant_refresh_batches'"):
            participants = client.rows('SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM participant_refresh_batches WHERE day=?',day)[0]
            imports['spent'] += participants['spent']
            imports['uncertain'] += participants['uncertain']
        if client.rows("SELECT name FROM sqlite_master WHERE type='table' AND name='federal_refresh_batches'"):
            federal = client.rows('SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM federal_refresh_batches WHERE day=?',day)[0]
            imports['spent'] += federal['spent']
            imports['uncertain'] += federal['uncertain']
        if usage['uncertain'] or client.rows('SELECT step FROM own_refresh_batches WHERE rows_written IS NULL LIMIT 1'):
            raise RuntimeError('Lote de atualização sem medição confirmada; não será repetido automaticamente.')
        if imports['uncertain'] or usage['spent'] + imports['spent'] + 5000 > budget:
            return dict(status='paused', reason='daily_write_budget')
        timestamp = now()
        try:
            next_state, statements = advance(state, fetch, timestamp)
        except SourceError as error:
            next_state = copy.deepcopy(state)
            next_state.update(step=state['step'] + 1, error=str(error), lastAttemptAt=timestamp,
                retryAt=error.retry_at or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5)).isoformat())
            statements = []
            prior = load(client, 'own')
            if prior:
                prior.update(complete=False, lastAttemptAt=timestamp,
                    message='A fonte não concluiu a atualização; os últimos dados salvos foram preservados.')
                statements.append(snapshot('own', prior, timestamp))
        statements += [snapshot(STATE, next_state, timestamp),
            query('INSERT INTO own_refresh_batches(cycle,step,day) VALUES(?,?,?)', state['cycle'], state['step'], day)]
        # Journal's unique key blocks stale writers atomically, with saved progress.
        if len(canonical(statements).encode()) > 500000:
            raise ValueError('Snapshot excede 500 KB; dados preservados sem truncamento.')
        result = client.batch(statements)
        cost = measured(result)
        if any(r.get('meta', {}).get('size_after', 0) > 450_000_000 for r in result):
            raise RuntimeError('Limite de armazenamento alcançado; lote não será repetido.')
        client.batch([query('UPDATE own_refresh_batches SET rows_written=? WHERE cycle=? AND step=? AND rows_written IS NULL', cost + 10, state['cycle'], state['step'])])
        state = next_state
        print(canonical(dict(status=state['status'], phase=state['phase'], atas=len(state['rows']),
              checked=state['index'], page=state['page'], rowsWritten=cost, error=state.get('error'))), flush=True)
    return dict(status='paused', reason='max_steps')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply', action='store_true')
    p.add_argument('--max-steps', type=int, default=500)
    p.add_argument('--seconds', type=int, default=7200)
    p.add_argument('--plan', choices=('free', 'paid'), default='free')
    p.add_argument('--restart-completed', action='store_true',help='Reconferir ciclo concluído, preservando qualquer ciclo ainda em andamento')
    args = p.parse_args()
    if not args.apply:
        print(canonical(dict(mode='inspection-only', uasg=TARGET, remoteWrites=0)))
        return
    config = json.loads((ROOT / 'wrangler.json').read_text())
    binding = next(d for d in config['d1_databases'] if d['binding'] == 'DB')
    client = D1(config['account_id'], binding['database_id'], os.environ.get('CLOUDFLARE_API_TOKEN', ''))
    print(canonical(run(client, max_steps=args.max_steps, seconds=args.seconds, plan=args.plan,
                        budget=5000000 if args.plan == 'paid' else 20000,restart_completed=args.restart_completed)))


if __name__ == '__main__':
    main()
