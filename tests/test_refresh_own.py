import copy
import json
import unittest
from unittest.mock import patch

from test_d1_import import LocalD1
from d1_import import JOURNAL, query
from refresh_own import STATE, SourceError, advance, load, new_state, run, snapshot

DAY = '2026-12-08'
ATA = dict(numeroControlePncpAta='12345678000199-1-000001/2026-000001',
           codigoUnidadeGerenciadora='160494', dataVigenciaInicial='2026-12-01',
           dataVigenciaFinal='2027-01-01', numeroAtaRegistroPreco='1/2026')
ITEM = dict(numeroControlePncpAta=ATA['numeroControlePncpAta'], numeroItem=1,
            niFornecedor='12345678000199', descricaoItem='Descrição completa',
            valorUnitario='123.4567890123456789')


def page(rows, **extra):
    return dict(resultado=rows, totalRegistros=len(rows), totalPaginas=1 if rows else 0, **extra)


class OwnRefreshTests(unittest.TestCase):
    def setUp(self):
        self.client = LocalD1()
        self.client.batch([query(JOURNAL)])
        self.clock = patch('refresh_own.today', return_value=DAY)
        self.clock.start()

    def tearDown(self):
        self.clock.stop()
        self.client.db.close()

    def source(self, path, params):
        if path == '2.1_consultarARPItem_Id':
            return page([ITEM])
        return page([ATA] if params['dataVigenciaFinalMin'] == DAY else [])

    def test_resume_only_publishes_complete_list_after_all_details(self):
        self.assertEqual(run(self.client, self.source, max_steps=2)['reason'], 'max_steps')
        self.assertIsNone(load(self.client, 'own'))
        self.assertEqual(load(self.client, STATE)['phase'], 'items')
        self.assertEqual(run(self.client, self.source)['status'], 'complete')
        own = load(self.client, 'own')
        self.assertEqual(own['count'], 1)
        self.assertTrue(own['complete'])
        detail = load(self.client, 'own-detail:' + ATA['numeroControlePncpAta'])
        self.assertEqual(detail['rows'][0]['valorUnitario'], ITEM['valorUnitario'])
        self.assertEqual(run(self.client, lambda *_: self.fail('Should not fetch again'))['status'], 'complete')

    def test_all_pages_required_and_repeated_page_rejected(self):
        s = new_state(DAY)
        s, _ = advance(s, lambda *_: dict(page([ATA]), totalRegistros=2, totalPaginas=2), 'stamp')
        self.assertEqual(s['page'], 2)
        with self.assertRaisesRegex(SourceError, 'duplicada'):
            advance(s, lambda *_: dict(page([ATA]), totalRegistros=2, totalPaginas=2), 'stamp')
        with self.assertRaisesRegex(SourceError, 'contagem'):
            advance(s, lambda *_: dict(page([]), totalRegistros=0, totalPaginas=0), 'stamp')

    def test_wrong_manager_and_missing_rows_never_complete(self):
        for data in (page([{**ATA, 'codigoUnidadeGerenciadora': '160488'}]),
                     dict(page([ATA]), totalRegistros=2)):
            with self.assertRaises(SourceError):
                advance(new_state(DAY), lambda *_: data, 'stamp')

    def test_failed_source_preserves_old_rows_and_details(self):
        self.client.batch([snapshot('own', dict(rows=[ATA], count=1, complete=True), 'old'),
                           snapshot('own-detail:' + ATA['numeroControlePncpAta'], {'rows': [ITEM]}, 'old')])
        def fail(*_):
            raise SourceError('HTTP 429', '2099-01-01T00:00:00+00:00')
        result = run(self.client, fail)
        self.assertEqual(result['reason'], 'source_retry')
        self.assertEqual(load(self.client, 'own')['rows'], [ATA])
        self.assertFalse(load(self.client, 'own')['complete'])
        self.assertEqual(load(self.client, 'own-detail:' + ATA['numeroControlePncpAta'])['rows'], [ITEM])

    def test_incomplete_items_and_other_ata_are_rejected(self):
        s = new_state(DAY)
        s.update(phase='items', rows=[ATA])
        for data in (dict(page([ITEM]), totalRegistros=2),
                     page([{**ITEM, 'numeroControlePncpAta': 'other'}]),
                     page([ITEM, ITEM])):
            with self.assertRaises(SourceError):
                advance(s, lambda *_: data, 'stamp')

    def test_expired_future_and_deleted_atas_excluded(self):
        rows = [ATA, {**ATA, 'numeroControlePncpAta': ATA['numeroControlePncpAta'][:-1] + '2',
                      'dataVigenciaInicial': '2027-01-01'},
                {**ATA, 'numeroControlePncpAta': ATA['numeroControlePncpAta'][:-1] + '3', 'ataExcluido': 'true'}]
        s, _ = advance(new_state(DAY), lambda *_: page(rows), 'stamp')
        self.assertEqual(s['rows'], [ATA])

    def test_daily_free_budget_counts_initial_catalog_writes(self):
        self.client.batch([query("INSERT INTO import_batches VALUES('hash','records',0,?,19999)",
                                 __import__('datetime').datetime.now(__import__('datetime').timezone.utc).date().isoformat())])
        result = run(self.client, lambda *_: self.fail('Budget must stop before source'))
        self.assertEqual(result['reason'], 'daily_write_budget')

    def test_lost_response_blocks_replay_even_next_day(self):
        original = self.client.batch
        def lost(statements):
            result = original(statements)
            if any(s['sql'].startswith('INSERT INTO own_refresh_batches') for s in statements):
                raise RuntimeError('Lost response')
            return result
        self.client.batch = lost
        with self.assertRaisesRegex(RuntimeError, 'Lost'):
            run(self.client, self.source)
        self.client.batch = original
        self.client.batch([query("UPDATE own_refresh_batches SET day='2000-01-01'")])
        with self.assertRaisesRegex(RuntimeError, 'medição'):
            run(self.client, lambda *_: self.fail('Must not retry uncertain batch'))

    def test_paid_budget_is_explicit(self):
        with self.assertRaises(ValueError):
            run(self.client, self.source, budget=5000000)
        self.assertEqual(run(self.client, self.source, budget=5000000, plan='paid')['status'], 'complete')

    def test_force_recheck_only_restarts_completed_cycle(self):
        run(self.client,self.source,max_steps=1)
        cycle=load(self.client,STATE)['cycle']
        run(self.client,self.source,max_steps=1,restart_completed=True)
        self.assertEqual(load(self.client,STATE)['cycle'],cycle)
        run(self.client,self.source)
        run(self.client,self.source,max_steps=1,restart_completed=True)
        self.assertNotEqual(load(self.client,STATE)['cycle'],cycle)
        self.assertEqual(load(self.client,'own')['count'],1)

    def test_preflight_blocks_unmeasured_batch_from_another_day(self):
        from check_updates import check
        self.client.batch([query("INSERT INTO import_batches VALUES('old','records',0,'2000-01-01',NULL)")])
        with self.assertRaisesRegex(RuntimeError,'Retomada bloqueada'):check(self.client)


if __name__ == '__main__':
    unittest.main()
