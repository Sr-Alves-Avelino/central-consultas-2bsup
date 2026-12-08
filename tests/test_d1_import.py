"""SQL integration tests. SQLite counts here are NOT D1 billing measurements."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from catalog import build
from d1_import import CONTROL, JOURNAL, ata_statements, guarded_batch, inspect, item_statements, measured, query, run
import test_catalog


class LocalD1:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript((Path(__file__).resolve().parents[1] / "db/schema.sql").read_text())
        self.lose_response = False
        self.lose_ack = False

    def batch(self, statements):
        out = []
        with self.db:
            for s in statements:
                if self.lose_ack and s["sql"].startswith("UPDATE import_batches"):
                    raise RuntimeError("simulated acknowledgement failure")
                before = self.db.total_changes
                cursor = self.db.execute(s["sql"], s["params"])
                out.append({"success": True, "results": [dict(r) for r in cursor.fetchall()],
                            "meta": {"rows_written": self.db.total_changes - before}})
        if self.lose_response and any(s["sql"].startswith("INSERT INTO import_batches") for s in statements):
            self.lose_response = False
            raise RuntimeError("simulated lost response after commit")
        return out

    def rows(self, sql, *params):
        return self.batch([query(sql, *params)])[0]["results"]


class ImportTests(unittest.TestCase):
    def setUp(self):
        # Reuse the fixture builder, not its inherited test cases.
        self.fixture = test_catalog.CatalogTests()
        self.fixture.setUp()
        self.path = self.fixture.snapshot("source", [self.fixture.row, {**self.fixture.row, "numeroItem": "2"}])
        self.source, self.meta, self.digest = inspect(self.path)
        self.client = LocalD1()

    def tearDown(self):
        self.source.close()
        self.client.db.close()
        self.fixture.tearDown()

    def finish(self):
        return run(self.client, self.source, self.meta, self.digest, batch_size=1, max_batches=20)

    def test_batches_resume_and_only_publish_after_last_batch(self):
        result = run(self.client, self.source, self.meta, self.digest)
        self.assertEqual(result["checkpoint"]["phase"], "atas")
        self.assertFalse(self.client.rows("SELECT * FROM metadata WHERE key='ready'"))
        self.assertTrue(self.finish()["complete"])
        self.assertEqual(self.client.rows("SELECT count(*) n FROM items")[0]["n"], 2)
        self.assertEqual(json.loads(self.client.rows("SELECT value FROM metadata WHERE key='complete'")[0]["value"]), False)
        self.assertEqual(json.loads(self.client.rows("SELECT value FROM metadata WHERE key='ready'")[0]["value"]), True)

    def test_repeated_finished_catalogue_has_no_data_writes(self):
        self.finish()
        before = self.client.db.total_changes
        self.assertEqual(self.finish()["batches"], 0)
        self.assertEqual(self.client.db.total_changes, before)

    def test_unknown_response_keeps_checkpoint_and_stops_daily_work(self):
        self.client.lose_response = True
        with self.assertRaisesRegex(RuntimeError, "lost response"):
            self.finish()
        self.assertEqual(self.client.rows("SELECT cursor FROM import_progress")[0]["cursor"], 1)
        self.assertEqual(self.finish()["batches"], 0)
        self.client.db.execute("UPDATE import_batches SET day='2000-01-01'")
        self.client.db.commit()
        self.assertTrue(self.finish()["complete"])
        self.assertEqual(self.client.rows("SELECT count(*) n FROM atas")[0]["n"], 1)

    def test_lost_accounting_acknowledgement_does_not_repeat_data(self):
        self.client.lose_ack = True
        with self.assertRaises(RuntimeError):
            self.finish()
        self.client.lose_ack = False
        self.assertEqual(self.finish()["batches"], 0)
        self.assertEqual(self.client.rows("SELECT count(*) n FROM atas")[0]["n"], 1)

    def test_failed_batch_rolls_back_checkpoint_and_data(self):
        self.client.batch([query(CONTROL), query(JOURNAL), query("INSERT INTO import_progress VALUES(1,?,'2026-12-08','atas',0)", self.digest)])
        row = self.source.execute("SELECT * FROM atas").fetchone()
        bad = guarded_batch(self.digest, "atas", 0, "atas", 1, ata_statements(row) + [query("INSERT INTO missing_table VALUES(1)")], "2026-12-08")
        with self.assertRaises(sqlite3.OperationalError):
            self.client.batch(bad)
        self.assertEqual(self.client.rows("SELECT cursor FROM import_progress")[0]["cursor"], 0)
        self.assertFalse(self.client.rows("SELECT * FROM atas"))

    def test_stale_writer_cannot_advance_or_insert(self):
        self.finish()
        with self.assertRaises(sqlite3.IntegrityError):
            self.client.batch(guarded_batch(self.digest, "atas", 0, "atas", 1, [query("INSERT INTO metadata VALUES('bad','true')")], "2026-12-08"))
        self.assertFalse(self.client.rows("SELECT * FROM metadata WHERE key='bad'"))

    def test_changed_file_rejected_against_checkpoint(self):
        self.finish()
        with self.assertRaisesRegex(ValueError, "Outro catálogo"):
            run(self.client, self.source, self.meta, "other")

    def test_existing_untracked_data_not_adopted(self):
        row = self.source.execute("SELECT * FROM atas").fetchone()
        self.client.batch(ata_statements(row))
        with self.assertRaisesRegex(ValueError, "sem checkpoint"):
            self.finish()

    def test_budget_pause_does_not_advance(self):
        run(self.client, self.source, self.meta, self.digest)
        state = self.client.rows("SELECT * FROM import_progress")
        result = run(self.client, self.source, self.meta, self.digest, budget=5000, headroom=5000)
        self.assertEqual(result["batches"], 0)
        self.assertEqual(self.client.rows("SELECT * FROM import_progress"), state)

    def test_supplier_rename_updates_item_without_duplication(self):
        self.finish()
        row = dict(self.source.execute("SELECT i.*,a.pncp,s.document,s.name FROM items i JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id LIMIT 1").fetchone())
        row.update(name="Fornecedor corrigido", description="Caneta azul", price="0.12345678901234567890")
        self.client.batch(item_statements(row))
        self.assertEqual(self.client.rows("SELECT count(*) n FROM items")[0]["n"], 2)
        result = self.client.rows("SELECT i.price,s.name FROM items i JOIN suppliers s ON s.id=i.supplier_id WHERE item=1")[0]
        self.assertEqual(result, {"price": row["price"], "name": row["name"]})
        self.assertEqual(self.client.rows("SELECT count(*) n FROM item_fts WHERE item_fts MATCH 'caneta'")[0]["n"], 1)
        before = self.client.db.total_changes
        self.client.batch(item_statements(row))
        self.assertEqual(self.client.db.total_changes, before)

    def test_missing_billing_measurement_halts(self):
        with self.assertRaisesRegex(RuntimeError, "Medição"):
            measured([{"success": True, "meta": {"changes": 100}}])

    def test_invalid_count_is_rejected_before_remote_work(self):
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE metadata SET value='999' WHERE key='count'")
        with self.assertRaisesRegex(ValueError, "Contagem"):
            inspect(self.path)


if __name__ == "__main__":
    unittest.main()
