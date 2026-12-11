import copy
import json
import unittest
from unittest.mock import patch

from test_d1_progressive import MeteredLocal
from d1_import import JOURNAL, query
from refresh_own import SourceError, load
from refresh_federal import (NEW_STATE, NEW_PENDING, NEW_START, NEW_END,
    filter_new_candidates, metadata, run_new_atas, defer_unstable_day, next_page, new_block_summary)
from test_refresh_federal import ATA, ITEM, ID, PERMISSION, page

NEW_ID='12345678000199-1-000002/2026-000001'
OLD_ID='12345678000199-1-000003/2026-000001'


class ConsolidateNewAtasTests(unittest.TestCase):
    def setUp(self):
        self.client=MeteredLocal()
        self.client.batch([query(JOURNAL)])
        for k,v in dict(initialLoadComplete=True,count=0,ready=True,sourceAt='2026-10-10',syncThrough='2026-10-10').items():
            self.client.batch([query('INSERT INTO metadata VALUES(?,?)',k,json.dumps(v))])
        self.calls=[]
        self.feed=[dict(numeroControlePNCPAta=NEW_ID,dataPublicacaoPncp='2026-11-15')]
        self.fail=False
        self.patches=[patch('refresh_federal.today',return_value=NEW_END),
                      patch('refresh_federal.registry_sphere',return_value=None)]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in self.patches:p.stop()
        self.client.db.close()

    def fetch(self,path,params=None):
        self.calls.append((path,params))
        if path=='consulta/v1/atas/atualizacao':
            if params['dataInicial']!='20261209':return None
            return dict(data=self.feed,totalRegistros=len(self.feed),totalPaginas=1,numeroPagina=1)
        ident=NEW_ID if '/compras/2026/2/atas/' in path else ID
        return dict(PERMISSION,numeroControlePNCP=ident,dataPublicacaoPncp='2026-11-15')

    def compras(self,path,params):
        if self.fail:raise SourceError('Metadados incompletos para inclusão.')
        ident=params['numeroControlePncpAta']
        return page([{**ATA,'numeroControlePncpAta':ident,'quantidadeItens':1}] if path.startswith('1.1') else [{**ITEM,'numeroControlePncpAta':ident,'aceitaAdesao':True,'quantidadeRegistrada':'12','unidadeMedida':'UN'}])

    def test_manual_resume_requires_existing_checkpoint_for_the_original_block(self):
        with self.assertRaisesRegex(ValueError,'Checkpoint original'):
            self.collect(require_checkpoint=True)
        self.assertFalse(self.calls)
        self.assertIsNone(load(self.client,NEW_STATE))
        self.collect(max_steps=1)
        checkpoint=load(self.client,NEW_STATE)
        self.collect(require_checkpoint=True,max_steps=1)
        self.assertGreater(load(self.client,NEW_STATE)['step'],checkpoint['step'])

    def test_fixed_block_scans_backwards_and_only_includes_new_eligible_ata(self):
        result=self.collect()
        self.assertEqual(result['status'],'complete')
        state=load(self.client,NEW_STATE)
        self.assertEqual(state['completedDays'],61)
        self.assertTrue(state['scanComplete'])
        self.assertEqual((state['includedAtas'],state['includedItems']),(1,1))
        calls=[p for path,p in self.calls if path=='consulta/v1/atas/atualizacao']
        self.assertEqual(calls[0]['dataInicial'],'20261209')
        self.assertEqual(calls[-1]['dataInicial'],'20261010')
        self.assertTrue(all(p['tamanhoPagina']==500 for p in calls))
        self.assertEqual(metadata(self.client)['syncThrough'],'2026-10-10')
        self.assertEqual(metadata(self.client)['sourceAt'],'2026-10-10')
        # Publication inside the block can have an earlier start of vigência.
        self.assertEqual(self.client.rows('SELECT start FROM atas')[0]['start'],'2026-01-01')

    def test_unknown_item_permission_is_queued_and_does_not_block_other_atas(self):
        self.feed.append(dict(numeroControlePNCPAta=ID,dataPublicacaoPncp='2026-11-15'))
        original=self.compras
        def without_permission(path,params):
            page=original(path,params)
            if path.startswith('2.1') and params['numeroControlePncpAta']==NEW_ID:
                page['resultado'][0].pop('aceitaAdesao')
            return page
        self.compras=without_permission
        self.collect()
        pending=load(self.client,NEW_PENDING+NEW_ID)
        self.assertEqual(pending['errorCode'],'item_adhesion_unconfirmed')
        self.assertEqual(self.client.rows('SELECT pncp FROM atas'),[{'pncp':ID}])
        evidence=load(self.client,'new-ata-item-evidence:'+ID)
        self.assertEqual(evidence['items'][0]['registeredQuantity'],'12')
        self.assertEqual(evidence['items'][0]['unit'],'UN')

    def collect(self,**kwargs):
        return run_new_atas(self.client,fetch=self.fetch,compras=self.compras,**kwargs)

    def test_resume_avoids_restart_and_finished_block_never_restarts(self):
        self.collect(max_steps=1)
        self.assertEqual(load(self.client,NEW_STATE)['phase'],'atas')
        self.collect()
        count=len(self.calls)
        self.assertTrue(self.collect()['blockComplete'])
        self.assertEqual(len(self.calls),count)

    def test_old_publication_is_skipped_before_any_detail_request(self):
        self.feed=[dict(numeroControlePNCPAta=OLD_ID,dataPublicacaoPncp='2024-12-10')]
        self.collect()
        self.assertTrue(all(path=='consulta/v1/atas/atualizacao' for path,_ in self.calls))
        self.assertEqual(load(self.client,NEW_STATE)['skippedOutsidePublication'],1)
        self.assertFalse(self.client.rows('SELECT * FROM atas'))

    def test_existing_ata_is_never_rechecked_or_modified(self):
        self.collect()
        self.calls=[]
        # Simulate another page advertising an update to the now-existing ata.
        state=load(self.client,NEW_STATE)
        candidate=dict(queue=[NEW_ID],queueMeta={NEW_ID:{'publishedAt':'2026-11-15'}},
                       skippedKnown=0,skippedOutsidePublication=0,**{'from':NEW_START,'until':NEW_END})
        before=self.client.rows('SELECT * FROM items')
        filter_new_candidates(self.client,candidate)
        self.assertEqual(candidate['queue'],[])
        self.assertEqual(candidate['skippedKnown'],1)
        self.assertEqual(before,self.client.rows('SELECT * FROM items'))
        self.assertEqual(self.calls,[])

    def test_missing_publication_is_not_guessed_and_does_not_claim_complete(self):
        original=self.fetch
        def source(path,params=None):
            data=original(path,params)
            if isinstance(data,dict) and 'numeroControlePNCP' in data:data.pop('dataPublicacaoPncp')
            return data
        result=run_new_atas(self.client,fetch=source,compras=self.compras)
        self.assertEqual(result['reason'],'pending_atas')
        state=load(self.client,NEW_STATE)
        self.assertTrue(state['scanComplete'])
        self.assertEqual(state['pending'],1)
        self.assertNotEqual(state['status'],'complete')
        self.assertIsNotNone(load(self.client,NEW_PENDING+NEW_ID))
        self.assertIsNotNone(load(self.client,'new-ata-candidate:'+NEW_ID))

    def test_incomplete_new_ata_does_not_block_scanning_other_dates(self):
        self.fail=True
        self.collect()
        state=load(self.client,NEW_STATE)
        self.assertEqual(state['completedDays'],61)
        self.assertEqual(state['includedAtas'],0)
        self.assertEqual(state['pending'],1)
        self.assertEqual(metadata(self.client)['newAtasBlock']['pending'],1)
        self.assertFalse(self.client.rows('SELECT * FROM items'))


    def test_official_n_is_excluded_and_next_federal_candidate_is_inserted(self):
        nonfederal='99999999000199-1-000003/2026-000001'
        self.feed.append(dict(numeroControlePNCPAta=nonfederal,dataPublicacaoPncp='2026-11-15'))
        original=self.fetch
        def source(path,params=None):
            data=original(path,params)
            if '/orgaos/99999999000199/' in path:
                data['orgaoEntidade']={'esferaId':'N'}
                data['numeroControlePNCP']=nonfederal
            return data
        result=run_new_atas(self.client,fetch=source,compras=self.compras)
        self.assertEqual(result['status'],'complete')
        state=load(self.client,NEW_STATE)
        self.assertEqual(state['includedAtas'],1)
        self.assertEqual(state['pending'],0)
        self.assertEqual(self.client.rows('SELECT pncp FROM atas'),[{'pncp':NEW_ID}])

    def test_pending_stores_exact_code_stage_and_field_for_later_diagnosis(self):
        def source(*_):
            raise SourceError('Ausência de correspondência na consulta por identificador.',
                code='compras_ata_not_found',stage='compras_ata',
                details={'endpoint':'1.1_consultarARP_Id','matchingAtas':0})
        run_new_atas(self.client,fetch=self.fetch,compras=source)
        entry=load(self.client,NEW_PENDING+NEW_ID)
        self.assertEqual(entry['errorCode'],'compras_ata_not_found')
        self.assertEqual(entry['stage'],'compras_ata')
        self.assertEqual(entry['details']['matchingAtas'],0)
        self.assertEqual(load(self.client,NEW_STATE)['completedDays'],61)


    def test_due_inclusion_failure_is_repaired_without_advancing_scan_cursor(self):
        self.collect(max_steps=1)
        before=load(self.client,NEW_STATE)
        self.client.batch([query('INSERT INTO snapshots(id,payload,checked_at) VALUES(?,?,?)',
            NEW_PENDING+ID,json.dumps(dict(pncp=ID,error='Esfera não confirmada',retryAt='2020-01-01T00:00:00+00:00')),'2020-01-01')])
        original=self.fetch
        def source(path,params=None):
            data=original(path,params)
            if '/compras/2026/1/atas/' in path:data['orgaoEntidade']={'esferaId':'N'}
            return data
        run_new_atas(self.client,fetch=source,compras=self.compras,max_steps=1)
        after=load(self.client,NEW_STATE)
        for field in ('phase','day','page','index','queue','completedDays'):
            self.assertEqual(after[field],before[field])
        self.assertIsNone(load(self.client,NEW_PENDING+ID))
        self.assertEqual(after['pending'],0)

    def test_failed_repair_reschedules_itself_without_skipping_next_discovery(self):
        self.collect(max_steps=1)
        before=load(self.client,NEW_STATE)
        self.client.batch([query('INSERT INTO snapshots(id,payload,checked_at) VALUES(?,?,?)',
            NEW_PENDING+ID,json.dumps(dict(pncp=ID,error='Metadados incompletos',retryAt='2020-01-01T00:00:00+00:00')),'2020-01-01')])
        def unavailable(*_):raise SourceError('Ata não encontrada',code='compras_ata_not_found',stage='compras_ata')
        run_new_atas(self.client,fetch=self.fetch,compras=unavailable,max_steps=1)
        after=load(self.client,NEW_STATE)
        self.assertEqual(after['index'],before['index'])
        entry=load(self.client,NEW_PENDING+ID)
        self.assertEqual(entry['errorCode'],'compras_ata_not_found')
        self.assertGreater(entry['retryAt'],'2020-01-01')
        self.collect(max_steps=1)
        self.assertEqual(load(self.client,NEW_STATE)['includedAtas'],1)


    def test_due_backlog_leaves_a_step_for_discovery_in_the_same_round(self):
        self.collect(max_steps=1)
        for ident in (ID,OLD_ID):
            self.client.batch([query('INSERT INTO snapshots(id,payload,checked_at) VALUES(?,?,?)',
                NEW_PENDING+ident,json.dumps(dict(pncp=ident,retryAt='2020-01-01T00:00:00+00:00')),
                '2020-01-01')])

        def compras(path, params):
            if params['numeroControlePncpAta']!=NEW_ID:
                raise SourceError('Ata sem revisão integral.',code='document_item_review_required')
            return self.compras(path,params)

        run_new_atas(self.client,fetch=self.fetch,compras=compras,max_steps=2)
        state=load(self.client,NEW_STATE)
        self.assertEqual(state['index'],1)
        self.assertEqual(state['includedAtas'],1)
        self.assertEqual(load(self.client,NEW_PENDING+ID)['errorCode'],'document_item_review_required')
        self.assertEqual(load(self.client,NEW_PENDING+OLD_ID)['retryAt'],'2020-01-01T00:00:00+00:00')

    def test_retry_quota_survives_round_boundary(self):
        self.collect(max_steps=1)
        for ident in (ID,OLD_ID):
            self.client.batch([query('INSERT INTO snapshots(id,payload,checked_at) VALUES(?,?,?)',
                NEW_PENDING+ident,json.dumps(dict(pncp=ident,retryAt='2020-01-01T00:00:00+00:00')),
                '2020-01-01')])

        def compras(path,params):
            if params['numeroControlePncpAta']!=NEW_ID:
                raise SourceError('Ata sem revisão integral.',code='document_item_review_required')
            return self.compras(path,params)

        def fetch(path,params=None):
            result=self.fetch(path,params)
            if '/compras/2026/3/atas/' in path:
                result['numeroControlePNCP']=OLD_ID
            return result

        for remaining in (3,2,1,0):
            run_new_atas(self.client,fetch=fetch,compras=compras,max_steps=1)
            state=load(self.client,NEW_STATE)
            self.assertEqual(state['discoveryStepsBeforeRetry'],remaining)
            self.assertEqual(load(self.client,NEW_PENDING+OLD_ID)['retryAt'],'2020-01-01T00:00:00+00:00')
        run_new_atas(self.client,fetch=fetch,compras=compras,max_steps=1)
        self.assertEqual(load(self.client,NEW_PENDING+OLD_ID)['errorCode'],'document_item_review_required')

    def test_unstable_day_is_deferred_without_claiming_it_complete(self):
        self.collect(max_steps=1)
        state=load(self.client,NEW_STATE)
        error=SourceError('Totais mudaram',code='pncp_totals_changed',stage='discovery_pagination',details={'expectedTotal':2,'receivedTotal':3})
        defer_unstable_day(state,error)
        self.assertEqual(state['day'],'2026-12-08')
        self.assertEqual(state['completedDays'],0)
        self.assertFalse(state['scanComplete'])
        self.assertIn(NEW_END,new_block_summary(state)['deferredDays'])
        # Concluding the last stable day revisits the gap before scanComplete.
        state.update(day=NEW_START,phase='atas',page=1,pages=1,seen=1,expected=1)
        next_page(state)
        self.assertEqual(state['day'],NEW_END)
        self.assertTrue(state['retryDeferred'])
        self.assertFalse(state['scanComplete'])
        state.update(phase='atas',page=1,pages=1,seen=1,expected=1)
        next_page(state)
        self.assertTrue(state['scanComplete'])
        self.assertEqual(state['deferredDays'],{})

    def test_live_day_change_does_not_starve_earlier_days_or_duplicate_items(self):
        original=self.fetch
        changed=[False]
        calls=[]
        def source(path,params=None):
            if path=='consulta/v1/atas/atualizacao':
                calls.append(params['dataInicial'])
                if params['dataInicial']!='20261209':return None
                page_number=params['pagina']
                total=2
                if page_number==2 and not changed[0]:total=3;changed[0]=True
                return dict(data=[dict(numeroControlePNCPAta=NEW_ID if page_number==1 else ID,dataPublicacaoPncp='2026-11-15')],numeroPagina=page_number,totalPaginas=2,totalRegistros=total)
            return original(path,params)
        result=run_new_atas(self.client,fetch=source,compras=self.compras)
        self.assertEqual(result['status'],'complete')
        state=load(self.client,NEW_STATE)
        self.assertEqual(state['completedDays'],61)
        self.assertTrue(state['scanComplete'])
        self.assertEqual(state['deferredDays'],{})
        self.assertEqual(state['includedAtas'],2)
        self.assertIn('20261208',calls)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)


if __name__=='__main__':unittest.main()
