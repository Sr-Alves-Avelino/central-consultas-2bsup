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

    def test_single_item_reservation_respects_shared_daily_cap(self):
        self.collect(max_steps=1)
        prepared=prepare_ata(self.client,NEW_ID,self.fetch,self.compras)
        item=self.compras('2.1_consultarARPItem_Id',{'numeroControlePncpAta':NEW_ID})['resultado'][0]
        expected=dict(item=int(item['numeroItem']),code=item['codigoItem'],price=item['valorUnitario'])
        with patch('reload_pilot.usage',return_value=11745):
            with self.assertRaisesRegex(RuntimeError,'Orçamento compartilhado'):
                apply_prepared(self.client,NEW_ID,prepared,expected=[expected])
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],0)
        with patch('reload_pilot.usage',return_value=11744):
            result=apply_prepared(self.client,NEW_ID,prepared,expected=[expected])
        self.assertEqual(result['insertedItems'],1)
        self.assertEqual(result['verifiedRows'],[expected])

    def test_guarded_resume_compares_prices_numerically_without_reinsertion(self):
        self.collect(max_steps=1)
        item = self.compras('2.1_consultarARPItem_Id', {'numeroControlePncpAta': NEW_ID})['resultado'][0]
        expected = dict(item=int(item['numeroItem']), code=item['codigoItem'],
                        price=str(item["valorUnitario"]) + ("0" if "." in str(item["valorUnitario"]) else ".00"))
        prepared = prepare_ata(self.client, NEW_ID, self.fetch, self.compras)
        first = apply_prepared(self.client, NEW_ID, prepared, plan='paid', expected=[expected])
        self.assertEqual(first['insertedItems'], 1)
        prepared = prepare_ata(self.client, NEW_ID, self.fetch, self.compras)
        resumed = apply_prepared(self.client, NEW_ID, prepared, plan='paid', expected=[expected])
        self.assertEqual((resumed['status'], resumed['insertedItems']), ('already_current', 0))
        with self.assertRaisesRegex(RuntimeError, 'Conferência do item reprovada'):
            apply_prepared(self.client, NEW_ID, prepared, plan='paid', expected=[dict(expected, price='0')])
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'], 1)

    def test_uncertain_ledger_prevents_any_pilot_mutation(self):
        self.collect(max_steps=1)
        self.client.batch([query('UPDATE federal_refresh_batches SET rows_written=NULL')])
        with self.assertRaises(RuntimeError):apply_prepared(self.client,NEW_ID,([],1,True),plan='paid')
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],0)

if __name__=='__main__':unittest.main()
