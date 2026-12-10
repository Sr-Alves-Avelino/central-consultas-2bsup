"""Offline regression tests for the line and staged D1 writers."""
import json
import sqlite3
import unittest
from pathlib import Path

from d1_import import item_statements
from refresh_federal import bulk_item_writes


class OptionalCatmat(unittest.TestCase):
    def test_insert_enrich_preserve_and_audit(self):
        ident = '12345678000199-1-000001/2026-000001'
        document = '12345678000199'
        for first, second in ((item_statements, bulk_writer), (bulk_writer, item_statements)):
            with self.subTest(writer=first.__name__):
                db = sqlite3.connect(':memory:')
                self.addCleanup(db.close)
                db.executescript((Path(__file__).resolve().parents[1]/'db/schema.sql').read_text())
                db.execute('INSERT INTO atas VALUES(?,?,?,?,?,?,?,?,?,?)',
                           (1, ident, '160494', 'Teste', '1/2026', '1', '2026', 'Teste', '2026-01-01', '2027-01-01'))

                def apply(writer, code, price='5.65', name='Fornecedor teste'):
                    row = dict(pncp=ident, item=20, document=document, name=name, code=code,
                               kind='Material', description='Copo inox', price=price)
                    with db:
                        for statement in writer(row):
                            db.execute(statement['sql'], statement['params'])
                    return db.execute('SELECT code,price FROM items').fetchall()

                self.assertEqual(apply(first, 0), [(0,'5.65')])
                self.assertEqual(apply(first, 422019), [(422019,'5.65')])
                self.assertEqual(apply(first, 0, '6.00'), [(422019,'6.00')])
                self.assertEqual(apply(first, 450643), [(422019,'5.65')])
                self.assertEqual(apply(second, 450643, name='Fornecedor atualizado'), [(422019,'5.65')])
                before = db.total_changes
                self.assertEqual(apply(item_statements, 450643, name='Fornecedor atualizado'), [(422019,'5.65')])
                self.assertEqual(db.total_changes, before)
                payload, = db.execute('SELECT payload FROM snapshots').fetchone()
                self.assertEqual(json.loads(payload), dict(pncp=ident, item=20, document=document,
                                                          storedCode=422019, incomingCode=450643))
                self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone()[0], 1)
                self.assertEqual(db.execute('SELECT count(*) FROM snapshots').fetchone()[0], 1)


def bulk_writer(row):
    return bulk_item_writes(row['pncp'], [row])


if __name__ == '__main__':
    unittest.main()
