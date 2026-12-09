"""Export only public ata identities and generated failure codes for case work."""
import json
import os
from d1_import import D1,ROOT
config=json.loads((ROOT/'wrangler.json').read_text())
binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
rows=client.rows("SELECT payload FROM snapshots WHERE id>='new-ata-retry:' AND id<'new-ata-retry;' ORDER BY id")
cases=[]
for row in rows:
    value=json.loads(row['payload'])
    cases.append({key:value.get(key) for key in ('pncp','errorCode','stage','error','attempts','retryAt')})
report=dict(remoteWrites=0,total=len(cases),cases=cases)
with open('pending-case-identities.json','w') as f:json.dump(report,f,ensure_ascii=False,indent=2)
print(json.dumps(report,ensure_ascii=False),flush=True)
