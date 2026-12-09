import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from catalog import build, compare, normalize


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.row = {
            "numeroControlePncpAta": "00394452000103-1-000001/2026-000001",
            "codigoUnidadeGerenciadora": "160494", "esferaId": "F",
            "aceitaAdesao": True, "dataVigenciaInicial": "2026-01-01",
            "dataVigenciaFinal": "2027-01-01", "niFornecedor": "12345678000100",
            "nomeRazaoSocialFornecedor": "Fornecedor exemplo", "numeroItem": "1",
            "codigoItem": "123", "descricaoItem": "Papel branco A4",
            "valorUnitario": "12.1234567890123456789", "objeto": "Papelaria",
        }

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self, name, rows, bad_hash=False):
        source, manifest, db = [self.root / (name + suffix) for suffix in (".jsonl", ".json", ".sqlite")]
        content = "".join(json.dumps(r) + "\n" for r in rows).encode()
        source.write_bytes(content)
        manifest.write_text(json.dumps({"scope": "federal", "sourceAt": "2026-12-01", "expected": len(rows), "sha256": "0" * 64 if bad_hash else hashlib.sha256(content).hexdigest()}))
        build(source, manifest, db, "2026-12-08")
        return db

    def test_unchanged_has_no_operations(self):
        a = self.snapshot("a", [self.row])
        b = self.snapshot("b", [self.row])
        summary = compare(a, b, self.root / "plan.jsonl")
        self.assertEqual(summary["operations"], 0)
        self.assertEqual(summary["unchangedItems"], 1)

    def test_one_changed_item_does_not_replace_entire_ata(self):
        rows = [{**self.row, "numeroItem": str(i)} for i in range(1, 101)]
        a = self.snapshot("a", rows)
        rows[37] = {**rows[37], "valorUnitario": "15.5"}
        b = self.snapshot("b", rows)
        summary = compare(a, b, self.root / "plan.jsonl")
        self.assertEqual(summary["itemUpserts"], 1)
        self.assertEqual(summary["unchangedItems"], 99)

    def test_missing_items_not_deleted_by_default(self):
        a = self.snapshot("a", [self.row, {**self.row, "numeroItem": "2"}])
        b = self.snapshot("b", [self.row])
        held = compare(a, b, self.root / "held.jsonl")
        approved = compare(a, b, self.root / "approved.jsonl", allow_removals=True)
        self.assertEqual(held["itemDeletes"], 0)
        self.assertEqual(held["removalsHeld"], 1)
        self.assertEqual(approved["itemDeletes"], 1)

    def test_bad_hash_never_leaves_a_valid_catalogue(self):
        with self.assertRaisesRegex(ValueError, "Hash"):
            self.snapshot("a", [self.row], bad_hash=True)
        self.assertFalse((self.root / "a.sqlite").exists())

    def test_invalid_eligibility_rejected(self):
        for field, value in [("esferaId", "M"), ("aceitaAdesao", False), ("dataVigenciaFinal", "2026-11-01")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.snapshot(field, [{**self.row, field: value}])

    def test_null_supplier_and_description_are_missing_not_literal_none(self):
        for field in ('niFornecedor','descricaoItem'):
            with self.subTest(field=field),self.assertRaises(ValueError):
                normalize({**self.row,field:None},'2026-12-08')

    def test_precision_and_full_description_preserved(self):
        a = self.snapshot("a", [{**self.row, "descricaoItem": "çá" * 10000}])
        with sqlite3.connect(a) as db:
            self.assertEqual(db.execute("SELECT price,description FROM items").fetchone(), (self.row["valorUnitario"], "çá" * 10000))

    def test_fts_tracks_changes_and_deletes(self):
        a = self.snapshot("a", [self.row])
        with sqlite3.connect(a) as db:
            db.execute("UPDATE items SET description='Caneta azul'")
            self.assertEqual(db.execute("SELECT count(*) FROM item_fts WHERE item_fts MATCH 'papel'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM item_fts WHERE item_fts MATCH 'caneta'").fetchone()[0], 1)
            db.execute("DELETE FROM items")
            self.assertEqual(db.execute("SELECT count(*) FROM item_fts WHERE item_fts MATCH 'caneta'").fetchone()[0], 0)

    def test_duplicate_identity_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.snapshot("a", [self.row, self.row])

    def test_id_order_does_not_generate_changes(self):
        rows = [self.row, {**self.row, "numeroItem": "2", "niFornecedor": "98765432000100"}]
        a, b = self.snapshot("a", rows), self.snapshot("b", list(reversed(rows)))
        self.assertEqual(compare(a, b, self.root / "plan.jsonl")["operations"], 0)

    def test_command_line_build_and_compare(self):
        self.snapshot("input", [self.row])
        script = str(Path(__file__).resolve().parents[1] / "tools/catalog.py")
        result = subprocess.run([sys.executable, script, "build", "--source", str(self.root / "input.jsonl"), "--manifest", str(self.root / "input.json"), "--as-of", "2026-12-08", "--output", str(self.root / "cli.sqlite")], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["items"], 1)
        result = subprocess.run([sys.executable, script, "compare", "--previous", str(self.root / "input.sqlite"), "--current", str(self.root / "cli.sqlite"), "--output", str(self.root / "cli-plan.jsonl")], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["operations"], 0)


if __name__ == "__main__":
    unittest.main()
