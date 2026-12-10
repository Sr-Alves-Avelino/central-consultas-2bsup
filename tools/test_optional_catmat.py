"""Offline regression tests; never connects to Cloudflare."""
import sqlite3
import unittest
from pathlib import Path
from refresh_federal import bulk_item_writes

class OptionalCatmat(unittest.TestCase):
    def test_insert_enrich_preserve(self):
        db = sqlite3.connect(':memory:')
        db.executescript((Path(__file__).resolve().parents[1]/'db/schema.sql').read_text())
        ident = '12345678000199-1-000001/2026-000001'
        db.execute('INSERT INTO atas VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (1,ident,'160494','Teste','1/2026','1','2026','Teste','2026-01-01','2027-01-01'))
        def apply(code, price='5.65'):
            row=dict(item=20,document='12345678000199',name='Fornecedor teste',code=code,kind='Material',description='Copo inox',price=price)
            with db:
                for statement in bulk_item_writes(ident,[row]):
                    db.execute(statement['sql'],statement['params'])
            return db.execute('SELECT code,price FROM items').fetchall()
        self.assertEqual(apply(0),[(0,'5.65')])
        self.assertEqual(apply(422019),[(422019,'5.65')])
        self.assertEqual(apply(0,'6.00'),[(422019,'6.00')])
        self.assertEqual(apply(450643),[(422019,'5.65')])
        self.assertEqual(apply(422019),[(422019,'5.65')])
        self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone()[0],1)
        self.assertEqual(db.execute('SELECT count(*) FROM snapshots').fetchone()[0],0)
        db.close()

if __name__ == '__main__':
    unittest.main()
