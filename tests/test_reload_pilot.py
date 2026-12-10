import copy
import unittest
from unittest.mock import patch
from d1_import import query
from refresh_federal import prepare_ata,NEW_STATE
from refresh_own import load,SourceError
from reload_pilot import apply_prepared,prepare_with_fallback
import test_consolidate_new_atas as fixtures
from test_consolidate_new_atas import NEW_ID

class ReloadPilotTests(unittest.TestCase):
    setUp=fixtures.ConsolidateNewAtasTests.setUp
    tearDown=fixtures.ConsolidateNewAtasTests.tearDown
    fetch=fixtures.ConsolidateNewAtasTests.fetch
    compras=fixtures.ConsolidateNewAtasTests.compras
    collect=fixtures.ConsolidateNewAtasTests.collect

    def test_atomic_pilot_counts_prices_and_repetition_without_duplicates(self):
        self.collect(max_steps=1)
        prepared=prepare_ata(self.client,NEW_ID,self.fetch,self.compras)
        result=apply_prepared(self.client,NEW_ID,prepared,plan='paid')
        self.assertEqual(result['insertedItems'],1)
        self.assertEqual(load(self.client,NEW_STATE)['includedItems'],1)
        again=prepare_ata(self.client,NEW_ID,self.fetch,self.compras)
        self.assertEqual(apply_prepared(self.client,NEW_ID,again,plan='paid')['status'],'already_current')
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],1)

    def test_primary_api_success_does_not_need_document_fallback(self):
        self.collect(max_steps=1)
        with patch('reload_pilot.recover_live',side_effect=AssertionError('Must not use documents')):
            result=prepare_with_fallback(self.client,NEW_ID,self.fetch,self.compras)
        self.assertEqual(result[1],1)

    def test_uncertain_ledger_prevents_any_pilot_mutation(self):
        self.collect(max_steps=1)
        self.client.batch([query('UPDATE federal_refresh_batches SET rows_written=NULL')])
        with self.assertRaises(RuntimeError):apply_prepared(self.client,NEW_ID,([],1,True),plan='paid')
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],0)

if __name__=='__main__':unittest.main()
