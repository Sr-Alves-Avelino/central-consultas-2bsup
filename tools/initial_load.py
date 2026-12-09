"""Bound the explicitly authorized initial paid catch-up; no subscription changes."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
from d1_import import D1,ROOT
from refresh_federal import run_new_atas

UNTIL=dt.datetime(2026,12,10,2,59,tzinfo=dt.timezone.utc) # 09/12, 23h59 Brasília


def window(instant=None):
    instant=instant or dt.datetime.now(dt.timezone.utc)
    # Shorter rounds revisit recent publications during the initial catch-up.
    seconds=min(5400,int((UNTIL-instant).total_seconds())-180)
    return dict(active=seconds>=240,seconds=max(0,seconds),until=UNTIL.isoformat())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--github-output',action='store_true')
    args=parser.parse_args()
    limits=window()
    from discovery_control import discovery_control
    control=discovery_control()
    if control['paused']:limits.update(active=False,reason=control.get('reason'),status='paused_by_user')
    if args.github_output:
        with Path(os.environ['GITHUB_OUTPUT']).open('a') as out:
            out.write('active='+str(limits['active']).lower()+'\n')
    if not args.apply or not limits['active']:
        print(json.dumps(dict(limits,remoteWrites=0)));return
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    result=run_new_atas(client,plan='paid',seconds=limits['seconds'])
    print(json.dumps(dict(priority='include_missing_atas_20261010_20261209',result=result),ensure_ascii=False))


if __name__=='__main__':main()
