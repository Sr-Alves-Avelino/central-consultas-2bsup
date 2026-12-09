import datetime as dt
import json
import unittest
from unittest.mock import patch

from test_d1_import import LocalD1
from d1_import import query
from refresh_own import SourceError
from refresh_supplier_locations import (SOURCE, SCHEMA, candidates, document,
    location_write, lookup, run)

CNPJ = '11262969000157'
OTHER = '27423859000160'
THIRD = '60463504000170'
NOW = dt.datetime(2026, 12, 10, 12, tzinfo=dt.timezone.utc)


def page(rows):
    return dict(resultado=rows, totalRegistros=len(rows), totalPaginas=1 if rows else 0)


def supplier(cnpj=CNPJ, uf='SP', city='Indaiatuba'):
    return dict(cnpj=cnpj, ufSigla=uf, nomeMunicipio=city)


class SupplierLocationTests(unittest.TestCase):
    def setUp(self):
        self.client = LocalD1()
        self.client.batch([query(sql) for sql in SCHEMA])
        self.clock = patch('refresh_supplier_locations.instant', return_value=NOW)
        self.clock.start()

    def tearDown(self):
        self.clock.stop()
        self.client.db.close()

    def add(self, cnpj=CNPJ):
        self.client.batch([query('INSERT INTO suppliers(document,name) VALUES(?,?)', cnpj, 'Fornecedor')])

    def collect(self, fetch=None, **kwargs):
        return run(self.client, fetch or (lambda cnpj, active: page([supplier(cnpj)])),
                   pause=0, **kwargs)

    def test_full_document_and_check_digits_no_cpf_or_root_guess(self):
        self.assertEqual(document('11.262.969/0001-57'), CNPJ)
        for value in ('11262969', '12345678901', '00000000000000', '11262969000257', 'AB262969000157', None):
            self.assertIsNone(document(value))

    def test_active_required_and_inactive_fallback_only_for_empty_valid_page(self):
        calls = []
        def source(cnpj, active):
            calls.append((cnpj, active))
            return page([] if active else [supplier()])
        self.assertEqual(lookup(CNPJ, source)['uf'], 'SP')
        self.assertEqual(calls, [(CNPJ, True), (CNPJ, False)])
        self.assertEqual(lookup(CNPJ, lambda *_: page([]))['status'], 'not_found')

    def test_wrong_branch_invalid_state_and_conflicting_response_are_rejected(self):
        for data in (page([supplier(OTHER)]), page([supplier(uf='XX')]),
                     page([supplier(), supplier(uf='RJ')]),
                     dict(page([supplier()]), totalRegistros=2), {'resultado': []}):
            with self.subTest(data=data), self.assertRaises(SourceError):
                lookup(CNPJ, lambda *_: data)

    def test_all_modules_deduplicated_and_own_participant_before_federal(self):
        self.add(THIRD)
        self.add(CNPJ)
        self.client.batch([
            query('INSERT INTO snapshots VALUES(?,?,?)', 'own-detail:ata', json.dumps({'rows': [{'niFornecedor': CNPJ}]}), 'stamp'),
            query('INSERT INTO snapshots VALUES(?,?,?)', 'participation:item', json.dumps({'niFornecedor': OTHER}), 'stamp'),
            query('INSERT INTO suppliers(document,name) VALUES(?,?)', '12345678901', 'CPF'),
        ])
        ready, info = candidates(self.client, NOW.isoformat())
        self.assertEqual(ready, [CNPJ, OTHER, THIRD])
        self.assertEqual(info['unsupportedDocuments'], 1)
        self.assertEqual(self.collect()['confirmed'], 3)
        self.assertEqual(self.collect(lambda *_: self.fail('Fresh cache must not refetch'))['attempted'], 0)

    def test_failure_preserves_last_confirmed_uf_and_timestamp(self):
        self.add()
        old = (NOW-dt.timedelta(days=31)).isoformat()
        self.client.batch([location_write(CNPJ, dict(status='confirmed', uf='RJ', municipality='Rio'), old)])
        def fail(*_):
            raise SourceError('HTTP 429', (NOW+dt.timedelta(hours=3)).isoformat())
        result = self.collect(fail)
        self.assertEqual(result['reason'], 'source_retry')
        row = self.client.rows('SELECT * FROM supplier_locations')[0]
        self.assertEqual((row['uf'], row['checked_at'], row['status']), ('RJ', old, 'pending'))
        self.assertEqual(row['next_attempt_at'], (NOW+dt.timedelta(hours=3)).isoformat())
        self.assertIsNone(row['source_updated_at'])
        self.assertEqual(self.collect(lambda *_: self.fail('Cooldown'))['reason'], 'source_cooldown')

    def test_not_found_is_pending_without_inventing_uf_and_retries_later(self):
        self.add()
        self.collect(lambda *_: page([]))
        row = self.client.rows('SELECT * FROM supplier_locations')[0]
        self.assertEqual(row['status'], 'not_found')
        self.assertIsNone(row['uf'])
        self.assertEqual(row['source'], SOURCE)
        self.assertEqual(row['next_attempt_at'], (NOW+dt.timedelta(days=7)).isoformat())

    def test_daily_budget_stops_before_lookup(self):
        self.add()
        self.client.batch([query('INSERT INTO supplier_location_batches VALUES(?,?,?,NULL,0)', 'spent', NOW.date().isoformat(), 1450)])
        self.assertEqual(self.collect(lambda *_: self.fail('Budget exhausted'))['reason'], 'daily_write_budget')
        self.assertFalse(self.client.rows('SELECT * FROM supplier_locations'))

    def test_lost_response_persists_data_but_blocks_replay(self):
        self.add()
        original = self.client.batch
        def lost(statements):
            result = original(statements)
            if any(s['sql'].startswith('INSERT INTO supplier_location_batches') for s in statements):
                raise RuntimeError('Lost response after commit')
            return result
        with patch.object(self.client, 'batch', side_effect=lost), self.assertRaises(RuntimeError):
            self.collect()
        self.assertEqual(self.client.rows('SELECT uf FROM supplier_locations')[0]['uf'], 'SP')
        self.assertEqual(self.collect(lambda *_: self.fail('Uncertain replay'))['reason'], 'uncertain_write_measurement')

    def test_limit_is_resumable_and_cnpj_changes_refresh_without_duplicate(self):
        self.add()
        self.add(OTHER)
        self.assertEqual(self.collect(max_suppliers=1)['attempted'], 1)
        self.assertEqual(self.collect(max_suppliers=1)['attempted'], 1)
        later = NOW+dt.timedelta(days=31)
        with patch('refresh_supplier_locations.instant', return_value=later):
            self.collect(lambda cnpj, _: page([supplier(cnpj, uf='RJ', city='Rio')]))
        rows = self.client.rows('SELECT * FROM supplier_locations')
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row['uf']=='RJ' for row in rows))
        self.assertTrue(all(row['attempts']==2 for row in rows))


if __name__ == '__main__':
    unittest.main()
