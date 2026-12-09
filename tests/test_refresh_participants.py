import copy
import datetime as dt
import unittest
from unittest.mock import patch

from test_d1_import import LocalD1
from d1_import import JOURNAL as IMPORT_JOURNAL,query
from refresh_own import SourceError,load,snapshot
from refresh_participants import (STATE,JOURNAL,PREFIX,DEFERRED,advance,identity,
                                 new_state,run,supplier_matches)

DAY='2026-12-08'
ITEM=dict(numeroControlePncpAta='12345678000199-1-000001/2026-000001',
    numeroItem='00001',numeroAtaRegistroPreco='1/2026',codigoUnidadeGerenciadora='160488',
    dataVigenciaInicial='2026-12-01',dataVigenciaFinal='2027-12-01',
    niFornecedor='12345678000199',descricaoItem='Descrição completa',valorUnitario='1.123456789')
UNIT=dict(codigoUnidade='160494',tipoUnidade='PARTICIPANTE',
    fornecedor='12345678000199 - Empresa 2',quantidadeRegistrada='500.00000000',
    saldoRemanejamentoEmpenho='400.00000000')


def page(rows,**extra):
    return dict(resultado=rows,totalRegistros=len(rows),totalPaginas=1 if rows else 0,**extra)


class ParticipationRefreshTests(unittest.TestCase):
    def setUp(self):
        self.client=LocalD1()
        self.client.batch([query(IMPORT_JOURNAL)])
        self.patches=[patch('refresh_participants.today',return_value=DAY),
                      patch('refresh_participants.managers',return_value=['160488']),
                      patch('refresh_own.today',return_value=DAY)]
        for p in self.patches:p.start()

    def tearDown(self):
        for p in self.patches:p.stop()
        self.client.db.close()

    def source(self,path,params):
        if path=='3_consultarUnidadesItem':return page([UNIT,{**UNIT,'codigoPdm':'123'}])
        return page([ITEM] if params['dataVigenciaInicialMax']==DAY else [])

    def item_state(self):
        s=new_state();s.update(items=[ITEM],phase='units',pages=1,expected=1,seen=1)
        return s

    def test_resumption_confirms_only_once_and_preserves_decimal_and_description(self):
        run(self.client,self.source,max_steps=1)
        self.assertEqual(load(self.client,STATE)['phase'],'units')
        result=run(self.client,self.source)
        self.assertEqual(result['status'],'complete')
        rows=self.client.rows('SELECT payload FROM snapshots WHERE id=?',PREFIX+identity(ITEM))
        self.assertEqual(len(rows),1)
        record=load(self.client,PREFIX+identity(ITEM))
        self.assertEqual(record['valorUnitario'],ITEM['valorUnitario'])
        self.assertEqual(record['participation']['quantidadeRegistrada'],UNIT['quantidadeRegistrada'])
        self.assertTrue(load(self.client,'participants')['complete'])

    def test_units_all_pages_before_confirmation_or_removal(self):
        s=self.item_state()
        first=dict(page([UNIT]),totalRegistros=2,totalPaginas=2)
        s,writes=advance(s,lambda *_:first,'stamp')
        self.assertFalse(writes)
        self.assertEqual(s['unitPage'],2)
        second=dict(page([{**UNIT,'codigoUnidade':'160490'}]),totalRegistros=2,totalPaginas=2)
        s,writes=advance(s,lambda *_:second,'stamp')
        self.assertTrue(writes[0]['params'][0].startswith(PREFIX))

    def test_wrong_manager_deleted_units_and_wrong_supplier_never_confirm(self):
        for unit in ({**UNIT,'codigoUnidade':'160490'},{**UNIT,'tipoUnidade':'GERENCIADOR'},
                     {**UNIT,'dataHoraExclusao':'2026-12-01'},
                     {**UNIT,'fornecedor':'99999999000199 - Outra'}):
            _,writes=advance(self.item_state(),lambda *_:page([unit]),'stamp')
            self.assertTrue(writes[0]['sql'].startswith('DELETE'))
        self.assertTrue(supplier_matches(UNIT,ITEM))
        self.assertFalse(supplier_matches({**UNIT,'fornecedor':''},ITEM))

    def test_missing_supplier_or_conflicting_balances_preserve_confirmation(self):
        for units in ([{**UNIT,'fornecedor':''}],[UNIT,{**UNIT,'quantidadeRegistrada':'999'}]):
            with self.assertRaises(SourceError):
                advance(self.item_state(),lambda *_:page(units),'stamp')

    def test_duplicate_source_pages_and_out_of_scope_items_are_rejected(self):
        s=self.item_state()
        response=dict(page([UNIT]),totalRegistros=2,totalPaginas=2)
        s,_=advance(s,lambda *_:response,'stamp')
        with self.assertRaises(SourceError):advance(s,lambda *_:response,'stamp')
        with self.assertRaises(SourceError):
            advance(new_state(),lambda *_:page([{**ITEM,'codigoUnidadeGerenciadora':'160490'}]),'stamp')

    def test_missing_pncp_is_pending_without_blocking_valid_items(self):
        missing={**ITEM,'numeroControlePncpAta':None,'numeroItem':'00002'}
        s,writes=advance(new_state(),lambda *_:page([missing,ITEM]),'stamp')
        self.assertEqual(s['seen'],2)
        self.assertEqual(s['items'],[ITEM])
        pending=next(w for w in writes if w['params'][0].startswith(DEFERRED+'identity:'))
        import json
        deferred=json.loads(pending['params'][1])
        self.assertEqual(deferred['kind'],'identity')
        retry=new_state();retry['phase']='deferred'
        with self.assertRaises(SourceError):
            advance(retry,lambda *_:page([missing,ITEM]),'stamp',deferred)
        restored={**missing,'numeroControlePncpAta':ITEM['numeroControlePncpAta']}
        _,recovered=advance(retry,lambda *_:page([restored,ITEM]),'stamp',deferred)
        self.assertEqual(recovered[-1]['params'][0],pending['params'][0])
        self.assertTrue(recovered[-1]['sql'].startswith('DELETE'))

    def test_catalog_metadata_duplicates_do_not_duplicate_candidate(self):
        s,_=advance(new_state(),lambda *_:page([ITEM,{**ITEM,'codigoPdm':'123'}]),'stamp')
        self.assertEqual(len(s['items']),1)
        self.assertEqual(s['seen'],2)
        with self.assertRaises(SourceError):
            advance(new_state(),lambda *_:page([ITEM,{**ITEM,'valorUnitario':'999'}]),'stamp')

    def test_retry_after_pauses_without_erasing_previous_confirmation(self):
        previous=dict(ITEM,participation=UNIT,confirmedAt='old')
        self.client.batch([snapshot(PREFIX+identity(ITEM),previous,'old')])
        def fail(*_):raise SourceError('HTTP 429','2099-01-01T00:00:00+00:00')
        result=run(self.client,fail)
        self.assertEqual(result['reason'],'source_retry')
        self.assertEqual(load(self.client,PREFIX+identity(ITEM)),previous)

    def test_old_confirmation_rechecked_even_when_discovery_is_empty(self):
        self.client.batch([snapshot(PREFIX+identity(ITEM),dict(ITEM,participation=UNIT,scanStartedAt='old'),'old')])
        calls=[]
        def absent(path,params):
            calls.append(path)
            return page([])
        self.assertEqual(run(self.client,absent)['status'],'complete')
        self.assertIn('3_consultarUnidadesItem',calls)
        self.assertIsNone(load(self.client,PREFIX+identity(ITEM)))

    def test_free_budget_counts_all_writers(self):
        self.client.batch([query("CREATE TABLE own_refresh_batches(day TEXT,rows_written INTEGER)"),
            query('INSERT INTO own_refresh_batches VALUES(?,19999)',dt.datetime.now(dt.timezone.utc).date().isoformat())])
        result=run(self.client,lambda *_:self.fail('must stop before source'))
        self.assertEqual(result['reason'],'daily_write_budget')

    def test_unknown_d1_response_blocks_next_day(self):
        self.client.batch([query(JOURNAL),query("INSERT INTO participant_refresh_batches VALUES('old',0,'2000-01-01',NULL)")])
        with self.assertRaisesRegex(RuntimeError,'medição'):
            run(self.client,lambda *_:self.fail('must not replay'))

    def test_missing_item_number_is_isolated_without_blocking_valid_rows(self):
        missing={**ITEM,'numeroItem':None}
        s,writes=advance(new_state(),lambda *_:page([ITEM,missing]),'2026-12-08T12:00:00+00:00')
        self.assertEqual(s['items'],[ITEM])
        self.assertEqual(s['seen'],2)
        self.assertEqual(writes[0]['params'][0],DEFERRED+'discovery:'+ITEM['numeroControlePncpAta'])
        self.assertIn('"kind":"discovery"',writes[0]['params'][1])

    def test_missing_supplier_recovers_only_after_all_unit_pages_and_removes_old_pending(self):
        missing={**ITEM,'niFornecedor':None}
        old_key=DEFERRED+identity(missing)
        deferred=dict(item=missing,retryAt='2020-01-01T00:00:00+00:00')
        state=new_state();state.update(phase='deferred',manager=1)
        unit=dict(UNIT,numeroAta=ITEM['numeroAtaRegistroPreco'],numeroItem=1,
            unidadeGerenciadora='160488',descricaoItem=ITEM['descricaoItem'])
        def source(path,params):
            return dict(page([unit if params['pagina']==2 else {**unit,'codigoUnidade':'other'}]),totalRegistros=2,totalPaginas=2)
        state,writes=advance(state,source,'stamp',deferred)
        self.assertFalse(writes)
        self.assertEqual(state['unitPage'],2)
        state,writes=advance(state,source,'stamp',deferred)
        self.assertTrue(any(w['sql'].startswith('INSERT') and w['params'][0]==PREFIX+identity(ITEM) for w in writes))
        self.assertTrue(any(w['sql'].startswith('DELETE') and w['params'][0]==old_key for w in writes))

    def test_discovery_pending_recovers_real_item_numbers_before_unit_confirmation(self):
        s=new_state();s.update(phase='deferred',manager=1)
        pending=dict(kind='discovery',pncp=ITEM['numeroControlePncpAta'],item={**ITEM,'numeroItem':None})
        next_s,writes=advance(s,lambda *_:page([ITEM]),'2026-12-08T12:00:00+00:00',pending)
        self.assertEqual(next_s['checked'],0)
        self.assertEqual(writes[0]['params'][0],DEFERRED+identity(ITEM))
        self.assertTrue(writes[-1]['sql'].startswith('DELETE'))
        with self.assertRaises(SourceError):
            advance(s,lambda *_:page([{**ITEM,'numeroItem':None}]),'stamp',pending)


if __name__=='__main__':unittest.main()
