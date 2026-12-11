"""Bounded, serialized reload of exactly one ata with primary API and reviewed fallback."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
from decimal import Decimal
from d1_import import D1,ROOT,query,measured
from d1_progressive import Meter
from refresh_own import SourceError,load,snapshot,now
from refresh_federal import (prepare_ata,pncp,metadata,meta_writes,NEW_STATE,NEW_PENDING,NEW_START,NEW_END,new_block_summary)
from refresh_participants import usage
from recover_reviewed_ata import recover_live
from initial_load import window
from check_updates import check


def prepare_with_fallback(client,ident,fetch=pncp,compras=None,publication_window=None):
    from refresh_own import official
    compras=compras or official
    try:return prepare_ata(client,ident,fetch,compras,publication_window)
    except SourceError as error:
        if error.code not in ('compras_ata_not_found','compras_ata_empty_invalid_uasg','items_count_mismatch','items_empty_without_zero_confirmation','item_adhesion_unconfirmed','item_registered_quantity_unconfirmed'):raise
        matches=[]
        for path in (ROOT/'docs/recuperacao-individual').glob('*-manifest.json'):
            value=json.loads(path.read_text())
            if value.get('pncp')==ident and value.get('reviewedCompleteItemList') is True:matches.append(value)
        if len(matches)!=1:
            raise SourceError('API sem correspondência e documento ainda sem revisão integral dos itens.',code='document_item_review_required',stage='document_fallback',details={'primaryError':error.code,'reviewedManifests':len(matches)}) from None
        try:recovered=recover_live(matches[0],fetch)
        except (ValueError,KeyError,TypeError) as failure:
            raise SourceError(str(failure),code='reviewed_document_validation_failed',stage='document_fallback') from None
        rows=recovered['rawRows']
        unconfirmed=[row['numeroItem'] for row in rows if row['aceitaAdesao'] is None]
        if unconfirmed:
            raise SourceError('Ata documental sem permissão de adesão confirmada para todos os itens revisados.',
                code='item_adhesion_unconfirmed',stage='document_fallback',
                details={'items':unconfirmed,'reviewedItems':len(rows),
                         'itemsWithoutCode':sum(row['codigoItem']==0 for row in rows)})
        def reviewed_source(path,params):
            values=[dict(rows[0],quantidadeItens=len(rows))] if path=='1.1_consultarARP_Id' else rows
            return dict(resultado=values,totalRegistros=len(values),totalPaginas=1)
        writes,delta,changed=prepare_ata(client,ident,fetch,reviewed_source,publication_window,
            item_evidence_source='PNCP/ata documental revisada')
        evidence={k:v for k,v in recovered.items() if k not in ('normalizedRows','notPublished')}
        evidence.update(status='validated_document_fallback',primaryError=error.code)
        writes.append(snapshot('reviewed-recovery:'+ident,evidence,now()))
        return writes,delta,changed


def verify_pilot_rows(client, ident, count, expected=None):
    rows = client.rows('SELECT i.item,i.code,i.price FROM items i JOIN atas a ON a.id=i.ata_id WHERE a.pncp=? ORDER BY i.item', ident)
    if len(rows) != count:
        raise RuntimeError('Conferência de quantidade reprovada; não repetir.')
    if expected:
        def item_values(entries):
            return [(row['item'], row['code'], Decimal(row['price'])) for row in entries]

        if item_values(rows) != item_values(expected):
            raise RuntimeError('Conferência do item reprovada; não repetir.')
    return rows


def apply_prepared(client,ident,prepared,plan='free',expected=None):
    client=Meter(client);check(client)
    meta=metadata(client);state=load(client,NEW_STATE)
    if not meta.get('initialLoadComplete') or not state:raise ValueError('Carga inicial ou estado do bloco ausente.')
    writes,delta,changed=prepared
    before=client.rows('SELECT count(*) n FROM items WHERE ata_id=(SELECT id FROM atas WHERE pncp=?)',ident)[0]['n']
    if expected and before and delta == 0 and not changed:
        rows = verify_pilot_rows(client, ident, len(expected), expected)
        return dict(status='already_current', pncp=ident, items=before, insertedItems=0, verifiedRows=rows)
    if expected and (before!=0 or delta!=len(expected) or not changed):
        raise ValueError('Piloto individual exige a inclusão dos itens autorizados em ata ainda ausente.')
    if before and not changed:return dict(status='already_current',pncp=ident,items=before,insertedItems=0)
    if not 0<=before+delta<=20:raise ValueError('Piloto limitado a vinte itens por ata.')
    day=dt.datetime.now(dt.timezone.utc).date().isoformat()
    budget=5000000 if plan=='paid' else 12000
    spent=usage(client,day)
    reserve=(27000 if plan=='paid' else 7000)
    if expected:
        # The guarded batch touches only the authorised catalogue items, its evidence,
        # bounded metadata and the journal. Allow for indexes and accounting.
        reserve=256
    print(json.dumps(dict(day=day,sharedWritesUsed=spent,sharedWriteBudget=budget,
                          reservedPilotWrites=reserve)),flush=True)
    if spent+reserve>budget:
        raise RuntimeError('Orçamento compartilhado insuficiente para piloto.')
    used=client.rows('SELECT COALESCE(sum(rows_read),0) n FROM federal_refresh_batches WHERE day=?',day)[0]['n']
    if used+client.reads+10000>(100000000 if plan=='paid' else 1000000):raise RuntimeError('Orçamento de leituras insuficiente para piloto.')
    if client.size>450000000:raise RuntimeError('Limite de armazenamento atingido.')
    pending=client.rows('SELECT count(*) n FROM snapshots WHERE id>=? AND id<?',NEW_PENDING,NEW_PENDING+'\uffff')[0]['n']
    removed=bool(load(client,NEW_PENDING+ident));state=dict(state)
    state.update(count=int(meta['count'])+delta,pending=pending-int(removed),catalogRevision='reviewed:'+now(),lastIndividualRecoveryAt=now())
    if before==0 and delta>0:
        state['includedAtas']=state.get('includedAtas',0)+1
        state['includedItems']=state.get('includedItems',0)+delta
    cycle='reviewed-pilot:'+now()
    writes=list(writes)+[query('DELETE FROM snapshots WHERE id=?',NEW_PENDING+ident),snapshot(NEW_STATE,state,now())]
    writes+=meta_writes(dict(count=state['count'],revision=state['catalogRevision'],pending=state['pending'],newAtasBlock=new_block_summary(state),complete=False,
        message='Recuperação individual validada; cobertura do bloco ainda parcial.'))
    writes.append(query('INSERT INTO federal_refresh_batches(cycle,step,day) VALUES(?,?,?)',cycle,0,day))
    if len(json.dumps(writes).encode())>480000:raise ValueError('Piloto excede transação segura.')
    result=client.batch(writes);cost=measured(result);reads=client.reads
    client.batch([query('UPDATE federal_refresh_batches SET rows_written=?,rows_read=? WHERE cycle=? AND step=0 AND rows_written IS NULL',cost+10,reads+100,cycle)])
    rows = verify_pilot_rows(client, ident, before + delta, expected)
    return dict(status='published_and_verified',pncp=ident,items=len(rows),insertedItems=delta,rowsWritten=cost,verifiedRows=rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',required=True,type=Path)
    parser.add_argument('--apply',action='store_true')
    selection=parser.add_mutually_exclusive_group()
    selection.add_argument('--trt4-single-item',action='store_true')
    selection.add_argument('--unila-single-item',action='store_true')
    selection.add_argument('--triage-single-item',action='store_true')
    selection.add_argument('--unila-269',action='store_true')
    selection.add_argument('--unila-268',action='store_true')
    selection.add_argument('--layout-single-item',action='store_true')
    selection.add_argument('--column-layout-single-item',action='store_true')
    selection.add_argument('--consolidated-reviewed-batch',action='store_true')
    args=parser.parse_args();manifest=json.loads(args.manifest.read_text());ident=manifest['pncp']
    config=json.loads((ROOT/'wrangler.json').read_text());binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    expected=None
    publication_window=None
    units=None
    if args.trt4_single_item or args.unila_single_item or args.triage_single_item or args.unila_269 or args.layout_single_item or args.unila_268 or args.column_layout_single_item or args.consolidated_reviewed_batch:
        if args.unila_268:
            authorized='11806275000133-1-000048/2026-000001'
            supplier='35257760000163'
            values=((1,424933,'892'),(61,409642,'4.11'),(74,408267,'3.98'),
                    (77,408275,'4.8'),(78,630773,'96.82'),(81,408287,'21.5'),
                    (82,408288,'76.5'),(83,420833,'18.5'),(84,425783,'23.45'),
                    (86,633231,'19.59'),(87,633232,'10.38'))
            units=[(5,'Kit com 80 peças'),(100,'Caixa com 100 lamínulas'),
                   (150,'Unidade'),(150,'Unidade'),(50,'Unidade'),(30,'Unidade'),
                   (30,'Unidade'),(20,'Unidade'),(20,'Unidade'),(50,'Unidade'),(50,'Unidade')]
        elif args.unila_269:
            authorized='11806275000133-1-000048/2026-000002'
            supplier='24997187000108'
            values=((2,424933,'900'),(3,424933,'898.74'),(22,602662,'350'),(24,486664,'1000'))
            units=[(5,'Unidade'),(5,'Unidade'),(2,'Unidade'),(2,'Unidade')]
        elif args.column_layout_single_item or args.consolidated_reviewed_batch:
            approved={
                '00394502000144-1-012353/2026-000006':(37,415887,'1.8','40326381000118',15480,'Copo de 150 g'),
                '05440725000114-1-000069/2026-000002':(6,258352,'825','64911773000102',20,'Unidade'),
                '11402887000160-1-000121/2026-000006':(3,621104,'7200','17417928000179',14,'Unidade'),
            }
            if args.consolidated_reviewed_batch:
                approved = {
                    '00348003000110-1-001337/2026-000002': (3, 105570, '85000.00', '35582236000168', 4, 'Unidade'),
                    '00348003000110-1-001337/2026-000003': (12, 484132, '3374.37', '51219667000110', 15, 'Unidade'),
                    '00348003000110-1-001337/2026-000006': (6, 263849, '2508.51', '43375271000134', 1, 'Unidade'),
                    '00394452000103-1-020265/2026-000001': (79, 0, '6.10', '61853683000114', 550, 'Unidade'),
                    '00394452000103-1-020265/2026-000002': (6, 0, '3.48', '49017735000117', 250, 'Unidade'),
                    '00394452000103-1-020265/2026-000004': (49, 0, '65.00', '30809055000108', 56, 'Pacote com 100 unidades'),
                    '00394452000103-1-020265/2026-000008': (5, 0, '13.80', '14221429000113', 195, 'Unidade'),
                    '00394452000103-1-020265/2026-000009': (36, 0, '1.05', '40225662000184', 2250, 'Unidade'),
                    '00394452000103-1-021912/2026-000006': (5, 606828, '460.44', '04995470000193', 3, 'Unidade'),
                    '00394452000103-1-021988/2026-000003': (231, 465549, '5.99', '00855154000165', 97741, 'Quilograma'),
                    '00394452000103-1-022501/2026-000008': (24, 392369, '0.15', '02566043000164', 10000, 'Sachê'),
                }
            if ident not in approved:
                raise ValueError('Ata fora do lote autorizado.')
            number,code,price,supplier,quantity,unit=approved[ident]
            authorized=ident
            values=((number,code,price),)
            units=[(quantity,unit)]
        elif args.layout_single_item:
            approved={
                '00394452000103-1-022501/2026-000006':(2,471777,'5.32','50381955000104',1000,'Unidade'),
                '00394452000103-1-022501/2026-000007':(8,422392,'165','05895525000156',6,'Unidade'),
                '00394544000185-1-000041/2027-000006':(16,272796,'6.48','44734671002286',500,'Ampola 0,25 mL'),
                '25437484000161-1-000073/2026-000016':(6,483860,'63.89','54494740000150',300,'Unidade'),
            }
            if ident not in approved:
                raise ValueError('Ata fora do lote autorizado.')
            number,code,price,supplier,quantity,unit=approved[ident]
            authorized=ident
            values=((number,code,price),)
            units=[(quantity,unit)]
        elif args.triage_single_item:
            approved={
                '00394452000103-1-020265/2026-000007':(40,301139,'3.75','17013735000152',5500,'Pacote com 4 rolos'),
                '11806275000133-1-000067/2026-000003':(9,640889,'1510.18','49997888000178',50,'Unidade'),
                '11806275000133-1-000068/2026-000001':(1,625996,'7868.53','59095876000101',8,'Unidade'),
            }
            if ident not in approved:
                raise ValueError('Ata fora do lote autorizado.')
            number,code,price,supplier,quantity,unit=approved[ident]
            authorized=ident
            values=((number,code,price),)
            units=[(quantity,unit)]
        elif args.unila_single_item:
            authorized='11806275000133-1-000068/2026-000002'
            values=((3,402161,'550'),)
            supplier='37429301000145'
            units=[(40,'Unidade')]
        else:
            authorized='00509968000148-1-003652/2026-000001'
            values=((1,469793,'7905'),)
            supplier='12477490000281'
        expected=[dict(item=number,code=code,price=price) for number,code,price in values]
        if ident!=authorized or [i['number'] for i in manifest['items']]!=[row['item'] for row in expected]:
            raise ValueError('Ata ou itens diferentes da autorização do piloto.')
        publication_window=(NEW_START,NEW_END)
    check(client)
    prepared=prepare_with_fallback(client,ident,publication_window=publication_window)
    if expected:
        evidence=[json.loads(statement['params'][1]) for statement in prepared[0]
                  if statement['params'] and statement['params'][0]=='reviewed-recovery:'+ident]
        if len(evidence)!=1:
            raise ValueError('Evidência documental ausente ou ambígua.')
        rows=evidence[0]['rawRows']
        actual=[(r['numeroItem'],r['codigoItem'],Decimal(r['valorUnitario']),r['niFornecedor'],r['aceitaAdesao']) for r in rows]
        target=[(r['item'],r['code'],Decimal(r['price']),supplier,True) for r in expected]
        if actual!=target:
            raise ValueError('Evidência oficial diferente dos itens, códigos, fornecedor ou preços autorizados.')
        if units and [(Decimal(r['quantidadeRegistrada']),r['unidadeMedida']) for r in rows]!=units:
            raise ValueError('Quantidade registrada ou unidade divergiu da revisão.')

    if not args.apply:print(json.dumps(dict(status='validated_preview',itemDelta=prepared[1],remoteWrites=0)));return
    plan='paid' if expected or window()['active'] else 'free'
    result=apply_prepared(client,ident,prepared,plan,expected=expected)
    print(json.dumps(result,ensure_ascii=False),flush=True)
    again=prepare_with_fallback(client,ident,publication_window=publication_window)
    if again[1]!=0 or again[2]:raise RuntimeError('Reconsulta divergiu; conferir fonte antes de ampliar carga.')
    print(json.dumps(dict(repeatCheck='idempotent',itemDelta=again[1])),flush=True)

if __name__=='__main__':main()
