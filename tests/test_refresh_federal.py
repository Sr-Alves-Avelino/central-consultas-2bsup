import copy
import datetime as dt
import json
import unittest
from unittest.mock import patch

from d1_import import JOURNAL as IMPORT_JOURNAL,query
from test_d1_progressive import MeteredLocal
from refresh_own import SourceError,load,snapshot
from refresh_federal import (JOURNAL,STATE,NEW_STATE,RECENT_STATE,RECENT_PENDING,coverage,metadata,new_state,next_page,
                             normalized_ata,prepare_ata,run,run_daily_recent,run_recent_first,scan_page)

DAY='2026-12-08'
ID='12345678000199-1-000001/2026-000001'
PERMISSION=dict(numeroControlePNCP=ID,orgaoEntidade={'esferaId':'F'},possibilidadeAdesao=True,
    dataVigenciaInicio='2026-01-01',dataVigenciaFim='2027-01-01')
ATA=dict(numeroControlePncpAta=ID,codigoUnidadeGerenciadora='160488',nomeUnidadeGerenciadora='Teste',
    numeroAtaRegistroPreco='1/2026',numeroCompra='90001',anoCompra='2026',objeto='Material',quantidadeItens=2)
ITEM=dict(numeroControlePncpAta=ID,codigoUnidadeGerenciadora='160488',numeroItem='00001',
    niFornecedor='12345678000199',nomeRazaoSocialFornecedor='Fornecedor',descricaoItem='Descrição integral',
    codigoItem=123,tipoItem='Material',valorUnitario='1.1234567890123456',
    aceitaAdesao=True,quantidadeRegistrada=10,unidadeMedida='Unidade')


def page(rows):return dict(resultado=rows,totalRegistros=len(rows),totalPaginas=1 if rows else 0)


class FederalRefreshTests(unittest.TestCase):
    def setUp(self):
        self.client=MeteredLocal()
        self.client.batch([query(IMPORT_JOURNAL)])
        for k,v in dict(initialLoadComplete=True,count=0,ready=True,sourceAt=DAY).items():
            self.client.batch([query('INSERT INTO metadata VALUES(?,?)',k,json.dumps(v))])
        self.clock=patch('refresh_federal.today',return_value=DAY);self.clock.start()
        self.registry=patch('refresh_federal.registry_sphere',return_value=None);self.registry.start()
        self.permission=copy.deepcopy(PERMISSION)
        self.items=[ITEM,{**ITEM,'numeroItem':'00002'}]

    def tearDown(self):self.registry.stop();self.clock.stop();self.client.db.close()

    def fetch(self,path,params=None):
        if path.startswith('consulta/'):
            return dict(data=[{'numeroControlePNCPAta':ID}],numeroPagina=1,totalRegistros=1,totalPaginas=1)
        return self.permission

    def compras(self,path,params):return page([ATA] if path.startswith('1.1') else self.items)

    def initialize(self):run(self.client,self.fetch,self.compras,max_steps=1)

    def apply_ata(self):
        writes,delta,changed=prepare_ata(self.client,ID,self.fetch,self.compras)
        self.client.batch(writes)
        return delta,changed

    def test_inferred_adhesion_is_recorded_and_removed_after_confirmation(self):
        self.initialize()
        self.items = [{**ITEM, 'aceitaAdesao': None}, {**ITEM, 'numeroItem': '00002'}]
        self.assertEqual(self.apply_ata()[0], 2)
        evidence = load(self.client, 'new-ata-item-evidence:' + ID)['items']
        self.assertEqual(evidence[0]['adhesionInferredFromItem'], 2)
        self.assertNotIn('adhesionInferredFromItem', evidence[1])
        self.assertEqual(load(self.client, 'ata-adhesion-inferred:' + ID)['items'], [[1, ITEM['niFornecedor']]])
        self.items[0]['aceitaAdesao'] = True
        self.assertEqual(self.apply_ata()[0], 0)
        self.assertIsNone(load(self.client, 'ata-adhesion-inferred:' + ID))

    def test_explicit_restriction_is_respected_and_cannot_anchor(self):
        self.initialize()
        self.items = [{**ITEM, 'aceitaAdesao': False},
                      {**ITEM, 'numeroItem': '00002', 'aceitaAdesao': None}]
        with self.assertRaisesRegex(SourceError, 'Permissão de adesão'):
            self.apply_ata()
        self.items[1]['aceitaAdesao'] = True
        self.assertEqual(self.apply_ata()[0], 1)
        self.assertEqual(self.client.rows('SELECT item FROM items'), [{'item': 2}])

    def test_daily_discovers_new_ata_with_historical_and_recent_pending(self):
        historical = dict(status='paused', day='2026-11-22', page=4, pending=764)
        blocked = '12345678000199-1-000002/2026-000001'
        deferred = dict(pncp=blocked, retryAt='2099-01-01T00:00:00+00:00')
        self.client.batch([
            snapshot(NEW_STATE, historical, DAY),
            snapshot(RECENT_PENDING + blocked, deferred, DAY),
            query('INSERT INTO metadata VALUES(?,?)', 'message', json.dumps('Resumo histórico')),
        ])

        def source(path, params=None):
            if path == 'consulta/v1/atas/atualizacao':
                rows = [{'numeroControlePNCPAta': ident} for ident in (blocked, ID)] if params['dataInicial'] == '20261208' else []
                return dict(data=rows, numeroPagina=1, totalRegistros=len(rows), totalPaginas=int(bool(rows)))
            self.assertTrue(path.endswith('/compras/2026/1/atas/1'))
            return self.permission

        result = run_daily_recent(self.client, fetch=source, compras=self.compras, max_steps=20)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(load(self.client, NEW_STATE), historical)
        self.assertEqual(load(self.client, RECENT_PENDING + blocked), deferred)
        self.assertEqual(load(self.client, RECENT_STATE)['pending'], 1)
        self.assertEqual(metadata(self.client)['message'], 'Resumo histórico')
        self.assertEqual(metadata(self.client)['recentThrough'], DAY)
        self.assertEqual(self.client.rows('SELECT item FROM items ORDER BY item'), [{'item':1}, {'item':2}])

    def test_purchase_sphere_uses_migrated_consulta_endpoint(self):
        self.initialize()
        self.permission['orgaoEntidade']={}
        calls=[]
        def source(path,params=None):
            calls.append(path)
            if path.startswith('consulta/v1/orgaos/'):
                return {'orgaoEntidade':{'esferaId':'F'}}
            return self.permission
        _,delta,_=prepare_ata(self.client,ID,source,self.compras)
        self.assertEqual(delta,2)
        self.assertTrue(any(p.startswith('consulta/v1/orgaos/') for p in calls))

    def test_resume_updates_items_atomically_and_keeps_truthful_coverage(self):
        self.initialize()
        self.assertEqual(load(self.client,STATE)['phase'],'atas')
        result=run(self.client,self.fetch,self.compras)
        self.assertEqual(result['status'],'complete')
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)
        self.assertEqual(self.client.rows('SELECT price FROM items LIMIT 1')[0]['price'],ITEM['valorUnitario'])
        meta=metadata(self.client)
        self.assertEqual(meta['syncThrough'],DAY)
        self.assertFalse(meta['complete'])
        self.assertEqual(meta['count'],2)

    def test_saved_verification_updates_price_and_preserves_historical_checkpoint(self):
        from refresh_federal import NEW_STATE, SAVED_VERIFY_STATE, refresh_saved
        from refresh_own import snapshot, now

        run(self.client, self.fetch, self.compras)
        historical = {'phase': 'atas', 'index': 7}
        self.client.batch([snapshot(NEW_STATE, historical, now())])
        self.items = [dict(item, valorUnitario='7.50') for item in self.items]
        refresh_saved(self.client, recent=False, fetch=self.fetch, compras=self.compras, max_steps=1)
        self.assertEqual(self.client.rows('SELECT price FROM items ORDER BY item'), [{'price': '7.5'}] * 2)
        self.assertEqual(load(self.client, NEW_STATE), historical)
        self.assertEqual(load(self.client, SAVED_VERIFY_STATE)['verifyCursor'], 1)

    def test_saved_recent_never_adds_new_ata_from_feed(self):
        from refresh_federal import refresh_saved

        refresh_saved(self.client, recent=True, fetch=self.fetch, compras=self.compras)
        self.assertEqual(self.client.rows('SELECT pncp FROM atas'), [])

    def test_unchanged_ata_does_not_rewrite_items_or_fts(self):
        self.initialize();self.apply_ata()
        writes,delta,changed=prepare_ata(self.client,ID,self.fetch,self.compras)
        self.assertFalse(changed);self.assertEqual(delta,0)
        self.assertEqual(len(writes),1)
        self.assertIn('federal_ata_checks',writes[0]['sql'])

    def test_removed_item_only_after_complete_source_evidence(self):
        self.initialize();self.apply_ata();self.items=self.items[:1]
        delta,_=self.apply_ata()
        self.assertEqual(delta,-1)
        self.assertEqual(self.client.rows('SELECT item FROM items'),[{'item':1}])
        self.assertEqual(self.client.rows("SELECT rowid FROM item_fts WHERE item_fts MATCH 'integral'"),[{'rowid':1}])

    def test_expired_cancelled_nonfederal_and_denied_ata_removed_from_cache(self):
        self.initialize()
        for update in ({'possibilidadeAdesao':False},{'cancelado':True},
                       {'dataVigenciaInicio':'2024-01-01','dataVigenciaFim':'2025-01-01'},
                       {'orgaoEntidade':{'esferaId':'M'}}):
            self.permission=copy.deepcopy(PERMISSION);self.apply_ata()
            self.permission.update(update)
            delta,_=self.apply_ata()
            self.assertEqual(delta,-2)
            self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],0)

    def test_incomplete_source_conflicts_or_missing_permission_preserve_data(self):
        self.initialize();self.apply_ata()
        cases=[lambda p,params:dict(page(self.items),totalRegistros=99),
               lambda p,params:page([ATA] if p.startswith('1.1') else [{**ITEM,'numeroControlePncpAta':'wrong'}])]
        for compras in cases:
            with self.assertRaises(SourceError):prepare_ata(self.client,ID,self.fetch,compras)
        self.permission.pop('possibilidadeAdesao')
        with self.assertRaises(SourceError):prepare_ata(self.client,ID,self.fetch,self.compras)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)

    def test_duplicate_catalog_metadata_accepted_but_conflicting_price_rejected(self):
        rows=normalized_ata(ID,ATA,[ITEM,{**ITEM,'codigoPdm':999}],PERMISSION,DAY)
        self.assertEqual(len(rows),1)
        with self.assertRaises(SourceError):normalized_ata(ID,ATA,[ITEM,{**ITEM,'valorUnitario':'99'}],PERMISSION,DAY)

    def test_wrong_or_repeated_pages_never_advance_coverage(self):
        s=new_state(dict(sourceAt=DAY,count=0),0)
        with self.assertRaises(SourceError):scan_page(s,lambda *_:dict(data=[],numeroPagina=2,totalRegistros=0,totalPaginas=0))
        data=dict(data=[{'numeroControlePNCPAta':ID}],numeroPagina=1,totalRegistros=2,totalPaginas=2)
        s=scan_page(s,lambda *_:data);s['index']=1;next_page(s)
        with self.assertRaises(SourceError):scan_page(s,lambda *_:{**data,'numeroPagina':2})
        self.assertIsNone(s['scannedThrough'])

    def test_budget_shared_with_participants_and_missing_measurement_blocks_replay(self):
        day=dt.datetime.now(dt.timezone.utc).date().isoformat()
        self.client.batch([query('CREATE TABLE participant_refresh_batches(day TEXT,rows_written INTEGER)'),
            query('INSERT INTO participant_refresh_batches VALUES(?,19999)',day)])
        self.assertEqual(run(self.client,self.fetch,self.compras)['reason'],'daily_write_budget')
        self.client.batch([query("INSERT INTO federal_refresh_batches VALUES('old',0,'2000-01-01',NULL,NULL)")])
        with self.assertRaisesRegex(RuntimeError,'Medição'):run(self.client,self.fetch,self.compras)

    def test_source_retry_after_preserves_saved_checkpoint(self):
        def fail(*_):raise SourceError('HTTP 429','2099-01-01T00:00:00+00:00')
        self.assertEqual(run(self.client,fail,self.compras)['reason'],'source_retry')
        self.assertEqual(load(self.client,STATE)['page'],1)
        self.assertFalse(metadata(self.client)['complete'])

    def test_nonfederal_cache_skips_repeat_calls_but_not_federal_permission(self):
        self.initialize()
        self.permission['orgaoEntidade']['esferaId']='M';self.apply_ata()
        writes,delta,_=prepare_ata(self.client,ID,lambda *_:self.fail('recent official classification should avoid source call'),self.compras)
        self.assertEqual(delta,0)
        self.assertEqual(len(writes),1)

    def test_oversized_ata_and_contradictory_dates_preserve_old_data(self):
        self.initialize();self.apply_ata()
        self.items=[{**ITEM,'numeroItem':str(i),'descricaoItem':'A'*300000} for i in range(1,4)]
        with self.assertRaisesRegex(SourceError,'lote atômico'):prepare_ata(self.client,ID,self.fetch,self.compras)
        self.permission['dataVigenciaFim']='2020-01-01'
        with self.assertRaisesRegex(SourceError,'contraditória'):prepare_ata(self.client,ID,self.fetch,self.compras)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)

    def test_large_ata_bulk_update_is_atomic_and_preserves_exact_prices(self):
        self.initialize();self.apply_ata()
        self.items=[{**ITEM,'numeroItem':str(i)} for i in range(1,350)]
        writes,delta,_=prepare_ata(self.client,ID,self.fetch,self.compras)
        self.assertLess(len(writes),15)
        self.client.batch(writes)
        self.assertEqual(delta,347)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],349)
        self.assertEqual(self.client.rows('SELECT DISTINCT price FROM items'),[{'price':ITEM['valorUnitario']}])
        self.assertFalse(self.client.rows("SELECT id FROM snapshots WHERE id LIKE 'federal-atomic:%'"))
        self.items=[{**row,'valorUnitario':'0.0000000000000001','descricaoItem':'Atualizado'} for row in self.items]
        self.apply_ata()
        self.assertEqual(self.client.rows('SELECT DISTINCT price FROM items'),[{'price':'0.0000000000000001'}])
        self.assertEqual(self.client.rows("SELECT count(*) n FROM item_fts WHERE item_fts MATCH 'Atualizado'")[0]['n'],349)
        self.items=self.items[:201]
        self.apply_ata()
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],201)

    def test_large_ata_failure_rolls_back_catalogue_and_staging(self):
        self.initialize();self.apply_ata()
        self.items=[{**ITEM,'numeroItem':str(i)} for i in range(1,350)]
        writes,_,_=prepare_ata(self.client,ID,self.fetch,self.compras)
        with self.assertRaises(Exception):
            self.client.batch(writes+[query('INSERT INTO nonexistent VALUES(1)')])
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)
        self.assertFalse(self.client.rows("SELECT id FROM snapshots WHERE id LIKE 'federal-atomic:%'"))

    def test_lost_d1_response_keeps_cursor_atomic_and_blocks_replay(self):
        original=self.client.batch
        def lost(statements):
            result=original(statements)
            if any(w['sql'].startswith('INSERT INTO federal_refresh_batches') for w in statements):
                raise RuntimeError('Lost response after commit')
            return result
        self.client.batch=lost
        with self.assertRaisesRegex(RuntimeError,'Lost'):run(self.client,self.fetch,self.compras,max_steps=1)
        self.client.batch=original
        self.assertEqual(load(self.client,STATE)['phase'],'atas')
        self.client.batch([query("UPDATE federal_refresh_batches SET day='2000-01-01'")])
        with self.assertRaisesRegex(RuntimeError,'Medição'):run(self.client,self.fetch,self.compras)

    def test_recent_lane_keeps_historical_checkpoint_and_global_count_consistent(self):
        self.initialize()
        old=load(self.client,STATE)
        run(self.client,self.fetch,self.compras,state_key='refresh-federal-recent-v1',since=DAY,verify_saved=False)
        self.assertEqual(load(self.client,STATE),old)
        meta=metadata(self.client)
        self.assertEqual(meta['recentThrough'],DAY)
        self.assertIsNone(meta.get('syncThrough'))
        result=run(self.client,self.fetch,self.compras)
        self.assertEqual(result['status'],'complete')
        self.assertEqual(metadata(self.client)['count'],2)

    def test_recent_first_selects_recent_days_before_existing_history(self):
        self.client.batch([query("UPDATE metadata SET value=? WHERE key='sourceAt'",json.dumps('2026-10-10'))])
        self.initialize()
        days=[]
        def source(path,params=None):
            if path.startswith('consulta/'):days.append(params['dataInicial'])
            return self.fetch(path,params)
        result=run_recent_first(self.client,source,self.compras,max_steps=1)
        self.assertEqual(result['lane'],'recent')
        self.assertEqual(days,['20261207'])
        self.assertEqual(load(self.client,STATE)['day'],'2026-10-10')

    def test_pending_repair_does_not_advance_historical_coverage_or_lose_total(self):
        self.initialize();old=load(self.client,STATE)
        self.client.batch([query('INSERT INTO snapshots VALUES(?,?,?)','federal-retry:'+ID,
            json.dumps(dict(pncp=ID,retryAt='2020-01-01T00:00:00+00:00')),'stamp'),
            query('INSERT INTO snapshots VALUES(?,?,?)','federal-recent-retry:other',
            json.dumps(dict(pncp='other',retryAt='2099-01-01T00:00:00+00:00')),'stamp')])
        result=run(self.client,self.fetch,self.compras,state_key='repair-test',pending_only=True,pending_prefix='federal-retry:')
        self.assertEqual(result['status'],'complete')
        self.assertEqual(load(self.client,STATE),old)
        self.assertEqual(metadata(self.client)['count'],2)
        self.assertEqual(metadata(self.client)['pending'],1)
        self.assertIsNone(metadata(self.client).get('syncThrough'))
        self.assertIsNone(load(self.client,'federal-retry:'+ID))

    def test_unknown_sphere_can_be_confirmed_by_exact_official_registry(self):
        self.initialize();self.permission['orgaoEntidade']={}
        with patch('refresh_federal.registry_sphere',return_value='F') as registry:
            writes,delta,_=prepare_ata(self.client,ID,self.fetch,self.compras)
            self.assertEqual(delta,2)
            registry.assert_called_once_with('12345678000199')
        with self.assertRaises(SourceError):prepare_ata(self.client,ID,self.fetch,self.compras)

    def test_missing_indexed_metadata_and_items_can_use_exact_complete_listing(self):
        self.initialize()
        permission={**self.permission,'unidadeOrgao':{'codigoUnidade':'160488'}}
        raw={**ATA,'idCompra':'16048805900012026','dataVigenciaInicial':'2026-01-01','dataVigenciaFinal':'2027-01-01'}
        rows=[{**row,**{k:raw[k] for k in ('idCompra','numeroAtaRegistroPreco','dataVigenciaInicial','dataVigenciaFinal')},'numeroControlePncpAta':None} for row in self.items]
        def compras(path,params):
            if path.startswith('1.1') or path.startswith('2.1'):return page([])
            return page([raw] if path=='1_consultarARP' else rows)
        writes,delta,_=prepare_ata(self.client,ID,lambda *_:permission,compras)
        self.client.batch(writes)
        self.assertEqual(delta,2)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)

    def test_initial_paid_window_expires_and_bounds_execution(self):
        from initial_load import window,UNTIL
        self.assertTrue(window(UNTIL-dt.timedelta(hours=8))['active'])
        self.assertEqual(window(UNTIL-dt.timedelta(hours=8))['seconds'],5400)
        self.assertFalse(window(UNTIL)['active'])
        self.assertFalse(window(UNTIL+dt.timedelta(days=365))['active'])

    def test_recent_priority_does_not_bypass_historical_source_backoff(self):
        self.initialize();state=load(self.client,STATE)
        state['retryAt']='2099-01-01T00:00:00+00:00'
        self.client.batch([query('UPDATE snapshots SET payload=? WHERE id=?',json.dumps(state),STATE)])
        result=run_recent_first(self.client,lambda *_:self.fail('must respect source backoff'),self.compras)
        self.assertEqual(result['reason'],'source_retry')


if __name__=='__main__':unittest.main()
