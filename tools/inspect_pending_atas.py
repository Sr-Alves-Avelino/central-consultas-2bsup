"""Re-evaluate individual public ata identities without applying catalogue mutations.

Only identifiers, schema keys, field presence, enumerated sphere values and counts
are reported. Supplier documents, descriptions and prices are never emitted.
"""
import argparse
import json
import os
import time
from collections import Counter
from d1_import import D1, ROOT
from d1_progressive import Meter
from refresh_federal import prepare_ata, pncp, NEW_START, NEW_END, NEW_STATE
from refresh_own import official, SourceError, load
from reload_pilot import prepare_with_fallback


class ReadOnly:
    def __init__(self, client): self.client = client
    def rows(self, sql, *params):
        if not sql.lstrip().upper().startswith('SELECT '):
            raise ValueError('Inspection only accepts SELECT')
        return self.client.rows(sql, *params)


def shape(data, ident):
    if not isinstance(data, dict): return {'type':type(data).__name__}
    result={'keys':sorted(data)}
    for field in ('orgaoEntidade','orgao','unidadeOrgao'):
        value=data.get(field)
        if isinstance(value,dict):
            result[field+'Keys']=sorted(value)
            if 'esferaId' in value:
                result[field+'Sphere']=value['esferaId'] if value['esferaId'] in ('F','E','M','D','N') else 'unrecognized'
    for field in ('possibilidadeAdesao','cancelado'):
        if type(data.get(field)) is bool: result[field]=data[field]
    for field in ('dataVigenciaInicio','dataVigenciaFim'):
        value=str(data.get(field) or '')[:10]
        if len(value)==10: result[field]=value
    for field in ('totalRegistros','totalPaginas','numeroPagina'):
        if type(data.get(field)) is int: result[field]=data[field]
    for field in ('resultado','data'):
        if isinstance(data.get(field),list):
            rows=data[field];result['returnedRows']=len(rows)
            result['firstRowKeys']=sorted(rows[0]) if rows and isinstance(rows[0],dict) else []
            result['matchingIdentity']=sum(r.get('numeroControlePncpAta')==ident for r in rows if isinstance(r,dict))
    return result


def inspect_case(client, entry):
    ident=entry['pncp'];trace=[]
    def wrap(source, label):
        def fetch(path,params=None):
            started=time.monotonic()
            try:
                data=source(path,params)
                trace.append(dict(source=label,endpoint=path.split('?')[0],response=shape(data,ident),seconds=round(time.monotonic()-started,2)))
                return data
            except SourceError as error:
                trace.append(dict(source=label,endpoint=path.split('?')[0],errorCode=error.code or 'source_request_failed',message=str(error)))
                raise
        return fetch
    result=dict(pncp=ident,previousError=entry.get('error'),attempts=entry.get('attempts'),trace=trace)
    if entry.get('sample'):
        stored=client.rows("""SELECT i.item,s.document
          FROM atas a JOIN items i ON i.ata_id=a.id JOIN suppliers s ON s.id=i.supplier_id
          WHERE a.pncp=?""",ident)
        identities={(row['item'],row['document']) for row in stored}
        result.update(existingItems=len(stored),existingDuplicateItems=len(stored)-len(identities))
    try:
        operation=prepare_with_fallback if entry.get('sample') else prepare_ata
        writes,delta,changed=operation(client,ident,fetch=wrap(pncp,'PNCP'),compras=wrap(official,'Compras'),
            publication_window=(NEW_START,NEW_END) if entry['queue']=='new_atas' else None)
        result.update(status='ready_to_apply' if delta>0 else 'validated_no_new_items',itemDelta=delta,plannedStatements=len(writes))
        if delta==0 and not trace:
            result.update(status='excluded_from_federal_scope',reasonCode='cached_official_nonfederal',
                details={'source':'federal-org cache','classificationCheckedBy':'prepare_ata','cacheMaxAgeDays':7})
        if delta==0 and trace:
            detail=trace[0].get('response',{})
            sphere=detail.get('orgaoEntidadeSphere')
            if sphere in ('E','M','D','N'):
                result.update(status='excluded_from_federal_scope',reasonCode='sphere_'+sphere)
            elif detail.get('cancelado') is True:
                result.update(status='excluded_from_federal_scope',reasonCode='cancelled')
            elif detail.get('possibilidadeAdesao') is False:
                result.update(status='excluded_from_federal_scope',reasonCode='adhesion_denied')
    except SourceError as error:
        result.update(status='pending',errorCode=error.code or 'legacy_source_error',stage=error.stage,message=str(error),details=error.details,retryAt=error.retry_at)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=6)
    parser.add_argument('--sample',action='store_true',help='Conferir cinco atas do relatório oficial arquivado')
    parser.add_argument('--output',default='pending-atas-diagnosis.json')
    parser.add_argument('--queue',choices=('new_atas','all'),default='new_atas')
    args=parser.parse_args()
    if not 1<=args.limit<=1000:raise ValueError('Invalid case limit')
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    meter=Meter(D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN','')))
    client=ReadOnly(meter)
    rows=client.rows("""SELECT id,payload FROM snapshots
      WHERE (id>='new-ata-retry:' AND id<'new-ata-retry;')
      OR (id>='federal-retry:' AND id<'federal-retry;')
      OR (id>='federal-recent-retry:' AND id<'federal-recent-retry;') ORDER BY id""")
    if args.queue=='new_atas':rows=[r for r in rows if r['id'].startswith('new-ata-retry:')]
    groups={}
    for row in rows:
        e=json.loads(row['payload']);e['queue']='new_atas' if row['id'].startswith('new-ata-retry:') else 'federal'
        key=(e['queue'],e.get('errorCode') or e.get('error','unknown'))
        groups.setdefault(key,[]).append(e)
    # Round robin: a large category cannot hide smaller failure categories.
    selected=[]
    while groups and len(selected)<args.limit:
        for key in list(groups):
            selected.append(groups[key].pop(0))
            if not groups[key]:del groups[key]
            if len(selected)>=args.limit:break
    checkpoint=None
    if args.sample:
        path=ROOT/'docs/recuperacao-individual/access-report-75-atas-20261209.json'
        cases=json.loads(path.read_text())['cases']
        selected=[dict(pncp=cases[i]['pncp'],queue='new_atas',sample=True) for i in (0,17,34,51,68)]
        state=load(client,NEW_STATE) or {}
        checkpoint={key:state.get(key) for key in ('status','phase','day','page','completedDays',
                                                    'includedAtas','includedItems','pending','retryAt')}
    results=[]
    started=time.monotonic()
    def write_report():
        report=dict(remoteWrites=0,d1RowsRead=meter.reads,seconds=round(time.monotonic()-started,2),
            checkpoint=checkpoint,totalPending=len(rows),examined=len(results),
            completeInventory=not args.sample and len(results)==len(rows),cases=results)
        with open(args.output,'w') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    write_report()
    for entry in selected:
        before=meter.reads
        case_started=time.monotonic()
        result=inspect_case(client,entry)
        result.update(d1RowsRead=meter.reads-before,seconds=round(time.monotonic()-case_started,2))
        results.append(result)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        write_report()
        if result.get('retryAt') or 'HTTP 429' in result.get('message',''):
            print(json.dumps({'inspectionStopped':'source_retry','remaining':len(rows)-len(results)}),flush=True)
            break
    print(json.dumps(dict(remoteWrites=0,d1RowsRead=meter.reads,seconds=round(time.monotonic()-started,2),
        checkpoint=checkpoint,totalPending=len(rows),examined=len(results),
        statuses=dict(Counter(r['status'] for r in results)))),flush=True)

if __name__=='__main__':main()
