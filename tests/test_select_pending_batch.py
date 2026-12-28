import sqlite3
import unittest

from select_pending_batch import select


class PendingBatchTests(unittest.TestCase):
    def test_prioritizes_complete_evidence_and_skips_existing_atas(self):
        first = '00394452000103-1-020265/2026-000003'
        second = '00394452000103-1-021912/2026-000005'
        third = '00394502000144-1-011225/2026-000001'
        with sqlite3.connect(':memory:') as database:
            self.addCleanup(database.close)
            database.executescript('CREATE TABLE atas(id INTEGER, pncp TEXT); CREATE TABLE items(ata_id INTEGER);')
            database.execute('INSERT INTO atas VALUES (1,?)', (first,))
            database.execute('INSERT INTO items VALUES (1)')
            database.row_factory = sqlite3.Row

            class ReadOnly:
                def rows(self, sql, *args):
                    return list(database.execute(sql, args))

            base = dict(status='cross_checked_candidate', documentSHA256='example', item=14, itemPage=1)
            report = select(ReadOnly(), [dict(base, pncp=first, documentTotal='10'),
                                         dict(base, pncp=second),
                                         dict(base, pncp=third, documentTotal='20')], 1)
            self.assertEqual(report['alreadyInCatalogue'], 1)
            self.assertEqual(report['remaining'], 1)
            self.assertEqual(report['cases'][0]['pncp'], third)
            self.assertEqual(report['recognizedItems'], 1)
            recent = select(ReadOnly(), [dict(base, pncp=second, queue='recent'),
                                         dict(base, pncp=third, documentTotal='20')], 1)
            self.assertEqual(recent['selectedRecent'], 1)
            self.assertEqual(recent['cases'][0]['pncp'], second)
