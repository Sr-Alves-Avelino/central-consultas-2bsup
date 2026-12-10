import json, os, urllib.request, urllib.parse, hashlib, collections, decimal
c=json.load(open('wrangler.json'))
url='https://api.cloudflare.com/client/v4/accounts/'+c['account_id']+'/d1/database/'+c['d1_databases'][0]['database_id']+'/query'
def query(sql,params=[]):
    assert sql.startswith('SELECT ')
    req=urllib.request.Request(url,data=json.dumps({'sql':sql,'params':params}).encode(),headers={'Authorization':'Bearer '+os.environ['CLOUDFLARE_API_TOKEN'],'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=60) as r: j=json.load(r)
    assert j['success'] and j['result'][0]['success']
    assert not j['result'][0]['meta']['rows_written']
    return j['result'][0]['results']
p={'pagina':1,'tamanhoPagina':500,'dataVigenciaInicialMin':'2026-08-01','dataVigenciaInicialMax':'2026-08-31'}
u='https://dadosabertos.compras.gov.br/modulo-arp/2_consultarARPItem?'+urllib.parse.urlencode(p)
with urllib.request.urlopen(urllib.request.Request(u,headers={'Accept':'application/json','User-Agent':'CentralConsultasAudit/1.0'}),timeout=90) as r: source=json.load(r)
rows=source['resultado']
def key(x): return (x['numeroControlePncpAta'],str(int(x['numeroItem'])),str(x['niFornecedor']),str(int(x['codigoItem'])))
digest=hashlib.sha256('\n'.join(sorted('|'.join(key(x)) for x in rows)).encode()).hexdigest()
print('SOURCE',len(rows),source.get('totalRegistros'),digest,flush=True)
assert digest=='8c86ff4bcadae00ad592394e1076d7e4160bf3a3b6a65df74ceb87a24d1873c2','API page differs from PDF; no comparison claimed'
counts=collections.Counter()
for x in rows:
    a,i,s,k=key(x)
    matches=query('SELECT i.code,i.price,s.document FROM atas a JOIN items i ON i.ata_id=a.id JOIN suppliers s ON s.id=i.supplier_id WHERE a.pncp=? AND i.item=?',[a,int(i)])
    exact=[m for m in matches if m['document']==s and int(m['code'])==int(k)]
    status='present' if exact else 'different' if matches else 'absent'
    if exact and not any(decimal.Decimal(str(m['price']))==decimal.Decimal(str(x['valorUnitario'])) for m in exact): status='price_difference'
    group='positive_adhesion' if float(x['maximoAdesao'])>0 else 'zero_adhesion'
    counts[group,status]+=1
    print('ITEM',json.dumps([a,i,s,k,group,status],ensure_ascii=False))
print('SUMMARY',json.dumps({'/'.join(k):v for k,v in counts.items()}))
