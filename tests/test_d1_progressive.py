import json
import sqlite3
import unittest

from test_d1_import import LocalD1
import test_catalog
from d1_import import inspect, run
from d1_progressive import run_progressive


class MeteredLocal(LocalD1):
    def batch(self, statements):
        result = super().batch(statements)
        for row in result:
            row['meta'].update(rows_read=5, size_after=100000)
        return result


class ProgressiveTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_catalog.CatalogTests()
        self.fixture.setUp()
        self.path = self.fixture.snapshot('progressive', [
            {**self.fixture.row, 'numeroItem': str(i)} for i in range(1, 26)])
        self.source, self.meta, self.digest = inspect(self.path)
        self.client = MeteredLocal()
        run(self.client, self.source, self.meta, self.digest)

    def tearDown(self):
        self.source.close(); self.client.db.close(); self.fixture.tearDown()

    def go(self, **kwargs):
        return run_progressive(self.client, self.source, self.meta, self.digest, **kwargs)

    def metadata(self):
        return {r['key']: json.loads(r['value']) for r in self.client.rows('SELECT * FROM metadata')}

    def test_publish_items_with_parents_then_resume_to_verified_completion(self):
        result = self.go(max_batches=1)
        self.assertEqual(result['checkpoint']['phase'], 'records')
        self.assertEqual(self.metadata()['count'], 10)
        self.assertEqual(self.metadata()['expectedCount'], 25)
        self.assertTrue(self.metadata()['ready'])
        self.assertFalse(self.metadata()['initialLoadComplete'])
        self.assertEqual(self.client.rows('PRAGMA foreign_key_check'), [])
        revision = self.metadata()['revision']
        self.assertTrue(self.go()['complete'])
        self.assertEqual(self.metadata()['count'], 25)
        self.assertEqual(self.metadata()['pending'], 0)
        self.assertTrue(self.metadata()['initialLoadComplete'])
        self.assertFalse(self.metadata()['complete'])
        self.assertNotEqual(self.metadata()['revision'], revision)
        self.assertEqual(self.go()['batches'], 0)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'], 25)

    def test_legacy_importer_cannot_misinterpret_new_phase(self):
        self.go(max_batches=1)
        with self.assertRaisesRegex(ValueError, 'progressiva'):
            run(self.client, self.source, self.meta, self.digest)

    def test_lost_response_keeps_data_and_partial_coverage_atomic(self):
        self.client.lose_response = True
        with self.assertRaises(RuntimeError):
            self.go(max_batches=1)
        self.assertEqual(self.metadata()['count'], 10)
        self.assertEqual(self.go()['batches'], 0)
        self.client.db.execute("UPDATE import_batches SET day='2000-01-01'")
        self.client.db.commit()
        self.assertTrue(self.go()['complete'])
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'], 25)

    def test_foreign_catalogue_rejected(self):
        with self.assertRaisesRegex(ValueError, 'mesmo catálogo'):
            run_progressive(self.client, self.source, self.meta, 'other')

    def test_read_budget_pauses_without_publishing(self):
        result = self.go(read_budget=10000)
        self.assertEqual(result['batches'], 0)
        self.assertEqual(result['reason'], 'read_budget')
        self.assertFalse(self.metadata())

    def test_budget_includes_earlier_pilot_writes(self):
        self.go(max_batches=1)
        before = self.metadata()['count']
        result = self.go(budget=5000)
        self.assertEqual(result['batches'], 0)
        self.assertEqual(self.metadata()['count'], before)

    def test_missing_rows_block_completion(self):
        self.go(max_batches=3)
        self.client.db.execute('DELETE FROM items WHERE item=25')
        self.client.db.commit()
        with self.assertRaisesRegex(ValueError, 'divergentes'):
            self.go()
        self.assertFalse(self.metadata()['initialLoadComplete'])

    def test_paid_large_batch_preserves_completion_and_resume(self):
        first = self.go(plan='paid', batch_size=100, max_batches=1, budget=5000000)
        self.assertEqual(first['items'], 25)
        self.assertFalse(first['complete'])
        self.assertEqual(self.client.rows('PRAGMA foreign_key_check'), [])
        self.assertTrue(self.go(plan='paid', batch_size=250, budget=5000000)['complete'])
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'], 25)

    def test_paid_budget_counts_previous_days(self):
        self.client.db.execute("UPDATE import_batches SET day='2000-01-01',rows_written=18000")
        self.client.db.commit()
        result = self.go(plan='paid', batch_size=25, budget=20000)
        self.assertEqual(result['batches'], 0)
        self.assertFalse(self.metadata())

    def test_paid_uncertain_response_does_not_reset_with_day(self):
        self.client.lose_response = True
        with self.assertRaises(RuntimeError):
            self.go(plan='paid', batch_size=25, budget=5000000)
        self.client.db.execute("UPDATE import_batches SET day='2000-01-01'")
        self.client.db.commit()
        self.assertEqual(self.go(plan='paid', budget=5000000)['batches'], 0)
        self.assertEqual(self.metadata()['count'], 25)

    def test_free_profile_rejects_paid_parameters(self):
        with self.assertRaises(ValueError):
            self.go(batch_size=100)
        with self.assertRaises(ValueError):
            self.go(budget=5000000)

    def test_oversized_batch_shrinks_without_truncating(self):
        description = 'Câmera completa ' * 1500
        path = self.fixture.snapshot('large', [
            {**self.fixture.row, 'numeroItem': str(i), 'descricaoItem': description}
            for i in range(1, 26)])
        source, meta, digest = inspect(path)
        client = MeteredLocal()
        try:
            run(client, source, meta, digest)
            first = run_progressive(client, source, meta, digest, plan='paid', batch_size=25,
                                    max_batches=1, budget=5000000)
            self.assertGreater(first['items'], 0)
            self.assertLess(first['items'], 25)
            self.assertTrue(run_progressive(client, source, meta, digest, plan='paid',
                                            batch_size=25, budget=5000000)['complete'])
            self.assertTrue(all(r['description'] == description for r in client.rows('SELECT description FROM items')))
            self.assertEqual(client.rows('SELECT count(*) n FROM items')[0]['n'], 25)
        finally:
            client.db.close(); source.close()


if __name__ == '__main__':
    unittest.main()
