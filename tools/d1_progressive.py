"""Continue a fixed catalogue in bounded batches, publishing truthful partial coverage."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import time

from catalog import canonical
from d1_import import (CONTROL, JOURNAL, ROOT, D1, ata_statements, guarded_batch,
                       inspect, item_statements, measured, query)

READS = "CREATE TABLE IF NOT EXISTS import_read_usage(day TEXT PRIMARY KEY, reads INTEGER NOT NULL)"


class Meter:
    def __init__(self, client):
        self.client, self.reads, self.size = client, 0, 0

    def batch(self, statements):
        result = self.client.batch(statements)
        for row in result:
            meta = row.get('meta', {})
            n = meta.get('rows_read')
            if type(n) is not int or n < 0:
                raise RuntimeError('Medição de leituras ausente; carga interrompida')
            self.reads += n
            self.size = max(self.size, meta.get('size_after', 0))
        return result

    def rows(self, sql, *params):
        return self.batch([query(sql, *params)])[0]['results']


def coverage(meta, digest, count, cursor, finished):
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return {'ready': count > 0, 'complete': False, 'initialLoadComplete': finished,
            'count': count, 'expectedCount': meta['count'],
            'sourceAt': meta['manifest']['sourceAt'], 'manifest': meta['manifest'],
            'revision': f'{digest}:records:{cursor}', 'checkedAt': now,
            'lastAttemptAt': now, 'pending': meta['count'] - count,
            'message': ('Carga inicial concluída; atualização das fontes ainda pendente.' if finished else
                        f'Carga inicial em andamento: {count} de {meta["count"]} itens importados. '
                        'A consulta abrange somente os itens já carregados.')}


def run_progressive(client, source, meta, digest, max_batches=1000, budget=20000,
                    read_budget=1000000, seconds=600):
    if not 1 <= max_batches <= 1000 or not 5000 <= budget <= 60000:
        raise ValueError('Limites inválidos')
    client = Meter(client)
    client.batch([query(CONTROL), query(JOURNAL), query(READS),
                  query('CREATE INDEX IF NOT EXISTS import_batches_day ON import_batches(day)')])
    state = client.rows('SELECT * FROM import_progress WHERE id=1')
    if not state or state[0]['catalog'] != digest:
        raise ValueError('A continuação exige o checkpoint do mesmo catálogo')
    state = state[0]
    if state['phase'] == 'done':
        return {'complete': True, 'checkpoint': state, 'batches': 0}
    if state['phase'] not in ('atas', 'items', 'records'):
        raise ValueError('Fase desconhecida')
    # Preserve earlier ata writes. Transition and first item batch are atomic.
    cursor = state['cursor'] if state['phase'] in ('items', 'records') else 0
    deadline, done, written, reason = time.monotonic() + seconds, 0, 0, 'max_batches'
    for _ in range(max_batches):
        if time.monotonic() >= deadline:
            reason = 'time'; break
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        usage = client.rows('SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM import_batches WHERE day=?', day)[0]
        reads = client.rows('SELECT reads FROM import_read_usage WHERE day=?', day)
        prior_reads = reads[0]['reads'] if reads else 0
        if usage['uncertain'] or usage['spent'] + 5000 > budget:
            reason = 'write_budget_or_uncertain'; break
        if prior_reads + client.reads + 10000 > read_budget:
            reason = 'read_budget'; break
        if client.size > 450_000_000:
            reason = 'storage'; break
        rows = source.execute('''SELECT i.*, a.pncp, a.uasg, a.unit_name, a.ata, a.purchase,
          a.year, a.objeto, a.start, a.end, s.document, s.name FROM items i
          JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id
          WHERE i.id>? ORDER BY i.id LIMIT 10''', (cursor,)).fetchall()
        finished = not rows
        next_cursor = rows[-1]['id'] if rows else cursor
        count = source.execute('SELECT count(*) FROM items WHERE id<=?', (next_cursor,)).fetchone()[0]
        statements, seen = [], set()
        for row in rows:
            if row['pncp'] not in seen:
                statements += ata_statements(row); seen.add(row['pncp'])
            statements += item_statements(row)
        if finished:
            actual = client.rows('SELECT count(*) n FROM items')[0]['n']
            actual_atas = client.rows('SELECT count(*) n FROM atas')[0]['n']
            expected_atas = source.execute('SELECT count(*) FROM atas').fetchone()[0]
            if actual != meta['count'] or actual_atas != expected_atas:
                raise ValueError('Contagens remotas divergentes; conclusão bloqueada')
        for key, value in coverage(meta, digest, count, next_cursor, finished).items():
            statements.append(query('''INSERT INTO metadata(key,value) VALUES(?,?)
              ON CONFLICT(key) DO UPDATE SET value=excluded.value
              WHERE metadata.value IS NOT excluded.value''', key, canonical(value)))
        batch = guarded_batch(digest, state['phase'], state['cursor'],
                              'done' if finished else 'records', next_cursor, statements, day)
        if len(canonical(batch).encode()) > 500000:
            raise ValueError('Lote excede tamanho permitido; nenhuma descrição será truncada')
        result = client.batch(batch)
        cost = measured(result)
        read_cost = client.reads
        client.batch([query('''UPDATE import_batches SET rows_written=?
          WHERE catalog=? AND phase=? AND cursor=? AND rows_written IS NULL''',
          cost + 10, digest, state['phase'], state['cursor']),
          query('''INSERT INTO import_read_usage(day,reads) VALUES(?,?)
          ON CONFLICT(day) DO UPDATE SET reads=reads+excluded.reads''', day, read_cost + 100)])
        client.reads = 0
        done += 1; written += cost; cursor = next_cursor
        state = client.rows('SELECT * FROM import_progress WHERE id=1')[0]
        print(canonical({'batch': done, 'items': count, 'total': meta['count'],
                         'rowsWritten': cost, 'size': client.size}), flush=True)
        if finished:
            reason = 'complete'; break
    current = {r['key']: json.loads(r['value']) for r in client.rows('SELECT key,value FROM metadata')}
    return {'complete': state['phase'] == 'done', 'checkpoint': state, 'batches': done,
            'rowsWrittenMeasured': written, 'reason': reason,
            'items': current.get('count', 0), 'expected': meta['count'],
            'size': client.size, 'coverageCurrent': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, required=True)
    parser.add_argument('--max-batches', type=int, default=1000)
    parser.add_argument('--daily-budget', type=int, default=20000)
    args = parser.parse_args()
    source, meta, digest = inspect(args.catalog)
    config = json.loads((ROOT / 'wrangler.json').read_text())
    binding = next(d for d in config['d1_databases'] if d['binding'] == 'DB')
    try:
        client = D1(config['account_id'], binding['database_id'], os.environ.get('CLOUDFLARE_API_TOKEN', ''))
        print(canonical(run_progressive(client, source, meta, digest,
                                        max_batches=args.max_batches, budget=args.daily_budget)))
    finally:
        source.close()


if __name__ == '__main__':
    main()
