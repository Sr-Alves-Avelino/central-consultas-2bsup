import json
import unittest
from d1_import import query
from refresh_own import load
from refresh_federal import NEW_STATE
from reconcile_federal_accounting import reconcile
import test_consolidate_new_atas as fixtures

class ReconcileAccountingTests(unittest.TestCase):
    setUp=fixtures.ConsolidateNewAtasTests.setUp
    tearDown=fixtures.ConsolidateNewAtasTests.tearDown
    fetch=fixtures.ConsolidateNewAtasTests.fetch
    compras=fixtures.ConsolidateNewAtasTests.compras
    collect=fixtures.ConsolidateNewAtasTests.collect

    def uncertain(self):
        self.collect(max_steps=1)
        self.client.batch([query('UPDATE federal_refresh_batches SET rows_written=NULL,rows_read=NULL')])

    def test_only_control_batch_reserves_budget_without_replaying_or_moving_cursor(self):
        self.uncertain()
        before=load(self.client,NEW_STATE)
        preview=reconcile(self.client)
        self.assertFalse(preview['actualMeasurementRecovered'])
        self.assertEqual(preview['reconciled'],0)
        self.assertTrue(self.client.rows('SELECT step FROM federal_refresh_batches WHERE rows_written IS NULL'))
        result=reconcile(self.client,apply=True)
        self.assertEqual(result['reconciled'],1)
        self.assertEqual(load(self.client,NEW_STATE),before)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],0)
        self.assertEqual(reconcile(self.client,apply=True)['reconciled'],0)

    def test_catalogue_change_or_wrong_cursor_refuses_reconciliation(self):
        self.uncertain()
        before=load(self.client,NEW_STATE)
        for change in ({'changed':1},{'includedAtas':1},{'includedItems':1},{'missingOnly':False},{'step':999}):
            state={**before,**change}
            self.client.batch([query('UPDATE snapshots SET payload=? WHERE id=?',json.dumps(state),NEW_STATE)])
            with self.assertRaises(RuntimeError):reconcile(self.client,apply=True)
        self.assertTrue(self.client.rows('SELECT step FROM federal_refresh_batches WHERE rows_written IS NULL'))

if __name__=='__main__':unittest.main()
