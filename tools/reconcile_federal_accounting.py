"""Recover only proven control-only batches using conservative budget reservations.

A reservation is explicitly not a recovered measurement. Never replay catalogue
writes. Refuse any missing response that could involve item/catalogue mutations.
"""
import argparse
import datetime as dt
import json
import os
from d1_import import D1, ROOT, query
from refresh_own import load, now
from refresh_federal import NEW_STATE

AUDIT='''CREATE TABLE IF NOT EXISTS federal_accounting_reservations(
 cycle TEXT NOT NULL,step INTEGER NOT NULL,reserved_writes INTEGER NOT NULL,
 reserved_reads INTEGER NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,
 PRIMARY KEY(cycle,step))'''
TABLES=('import_batches','own_refresh_batches','participant_refresh_batches',
        'federal_refresh_batches','federal_ata_checks','snapshots','metadata')


def reconcile(client,apply=False):
    rows=client.rows('SELECT cycle,step,day,rows_written,rows_read FROM federal_refresh_batches WHERE rows_written IS NULL OR rows_read IS NULL')
    if not rows:return dict(status='clear',reconciled=0)
    if len(rows)!=1:raise RuntimeError('Mais de um lote incerto; exige análise específica.')
    entry=rows[0]
    raw=client.rows('SELECT payload FROM snapshots WHERE id=?',NEW_STATE)
    if len(raw)!=1:raise RuntimeError('Estado da inclusão não encontrado.')
    state=json.loads(raw[0]['payload'])
    if (not state.get('missingOnly') or state.get('changed')!=0
        or state.get('includedAtas')!=0 or state.get('includedItems')!=0
        or state.get('cycle')!=entry['cycle'] or state.get('step')!=entry['step']+1):
        raise RuntimeError('Lote não comprovado como exclusivamente de controle; não reconciliado.')
    # In missing-only mode a known ata is skipped before prepare_ata. With no
    # inclusions/changes anywhere in this cycle, no item/ata/supplier mutations
    # can have been committed. The remaining writes touch at most 16 indexed
    # control rows; 256 reserves both row/index operations and the audit itself.
    writes=max(256,entry.get('rows_written') or 0)
    # Every local source query in this path uses a primary key/item_identity or
    # scans one of these control tables. Budget 100 full scans of their combined
    # populations, plus a 100k margin; this is a reservation, not actual usage.
    population=0
    for table in TABLES:
        if client.rows("SELECT name FROM sqlite_master WHERE type='table' AND name=?",table):
            population+=client.rows('SELECT count(*) n FROM '+table)[0]['n']
    reads=max(100*(population+1000),entry.get('rows_read') or 0)
    result=dict(status='reservation_prepared',reconciled=0,cycle=entry['cycle'],step=entry['step'],
        day=entry['day'],reservedWrites=writes,reservedReads=reads,
        reason='control_only_response_lost_not_replayed',actualMeasurementRecovered=False)
    if not apply:return result
    stamp=now()
    guard='EXISTS(SELECT 1 FROM snapshots WHERE id=? AND payload=?)'
    # The state comparison prevents reconciling against a cursor another writer
    # advanced. Workflow concurrency serializes this action with all writers.
    statements=[query(AUDIT),
        query("INSERT INTO federal_accounting_reservations(cycle,step,reserved_writes,reserved_reads,reason,created_at) SELECT cycle,step,?,?,?,? FROM federal_refresh_batches WHERE cycle=? AND step=? AND (rows_written IS NULL OR rows_read IS NULL) AND "+guard,
            writes,reads,result['reason'],stamp,entry['cycle'],entry['step'],NEW_STATE,raw[0]['payload']),
        query('UPDATE federal_refresh_batches SET rows_written=?,rows_read=? WHERE cycle=? AND step=? AND (rows_written IS NULL OR rows_read IS NULL) AND '+guard,
            writes,reads,entry['cycle'],entry['step'],NEW_STATE,raw[0]['payload'])]
    response=client.batch(statements)
    if response[-1].get('meta',{}).get('changes') not in (None,1):
        raise RuntimeError('Estado mudou; conciliação não confirmada. Não repetir automaticamente.')
    remaining=client.rows('SELECT step FROM federal_refresh_batches WHERE rows_written IS NULL OR rows_read IS NULL')
    audit=client.rows('SELECT reason FROM federal_accounting_reservations WHERE cycle=? AND step=?',entry['cycle'],entry['step'])
    if remaining or not audit:raise RuntimeError('Conciliação não confirmada; não repetir automaticamente.')
    return dict(result,status='reconciled_with_reservation',reconciled=1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    print(json.dumps(reconcile(client,apply=args.apply)),flush=True)

if __name__=='__main__':main()
