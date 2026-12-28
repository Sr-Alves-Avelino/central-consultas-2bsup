"""Read-only check before resuming collectors after an interrupted execution."""
import json
import argparse
import os
from d1_import import D1,ROOT
from refresh_own import load
from refresh_federal import NEW_STATE, RECENT_STATE, SAVED_RECENT_STATE, SAVED_VERIFY_STATE, new_block_summary


def check(client,require_clear=False,daily_progress=False):
    pending=[]
    for table in ('import_batches','own_refresh_batches','participant_refresh_batches','federal_refresh_batches'):
        if client.rows("SELECT name FROM sqlite_master WHERE type='table' AND name=?",table):
            rows=client.rows(f'SELECT count(*) n FROM {table} WHERE rows_written IS NULL')
            if rows[0]['n']:pending.append(dict(table=table,batches=rows[0]['n']))
    if pending:
        raise RuntimeError('Há lote sem medição confirmada. Retomada bloqueada para reconciliação: '+json.dumps(pending))
    states={}
    for name in ('refresh-own-v1','refresh-participants-v1','refresh-federal-v1'):
        state=load(client,name)
        if state:states[name]={k:state.get(k) for k in ('status','phase','step','checked','count','found','index','lastAdvancedAt','error','retryAt')}
    if require_clear and (len(states)!=3 or any(s.get('error') or s.get('retryAt') for s in states.values())):
        raise RuntimeError('O teste encontrou módulo sem estado ou com falha da fonte; conferir os logs antes de considerar aprovado.')
    result=dict(status='safe-to-resume',states=states)
    if daily_progress:
        block=load(client,NEW_STATE)
        result['priorityBlock'] = ({**new_block_summary(block),
                                    'status':block.get('status'),
                                    'cursorIndex':block.get('index'),
                                    'retryAt':block.get('retryAt'),
                                    'errorCode':block.get('errorCode')} if block else None)
        for name in (RECENT_STATE, SAVED_RECENT_STATE, SAVED_VERIFY_STATE):
            state=load(client,name)
            if state:
                states[name]={k:state.get(k) for k in ('status','day','page','index','verifyCursor','scannedThrough','checked','changed','pending','retryAt','errorCode')}
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-clear',action='store_true')
    parser.add_argument('--daily-progress',action='store_true')
    args=parser.parse_args()
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    print(json.dumps(check(client,require_clear=args.require_clear,daily_progress=args.daily_progress),
                     ensure_ascii=False,indent=2 if args.daily_progress else None))
