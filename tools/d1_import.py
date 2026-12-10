"""Resumable, upsert-only catalogue import. Default is a local inspection.

Remote writes require --apply and a token in CLOUDFLARE_API_TOKEN. A pilot is
one small batch by default. All writers must share one workflow concurrency
group. No deletion, full-coverage claim, or collection is performed here.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import urllib.error
import urllib.request
from catalog import ATA_FIELDS, canonical, metadata

ROOT = Path(__file__).resolve().parents[1]
CONTROL = """CREATE TABLE IF NOT EXISTS import_progress (
 id INTEGER PRIMARY KEY CHECK(id=1), catalog TEXT NOT NULL,
 as_of TEXT NOT NULL, phase TEXT NOT NULL, cursor INTEGER NOT NULL CHECK(cursor>=0)
)"""
JOURNAL = """CREATE TABLE IF NOT EXISTS import_batches (
 catalog TEXT NOT NULL, phase TEXT NOT NULL, cursor INTEGER NOT NULL,
 day TEXT NOT NULL, rows_written INTEGER,
 PRIMARY KEY(catalog,phase,cursor)
)"""


def query(sql, *params):
    return {"sql": sql, "params": list(params)}


def measured(results):
    counts = [r.get("meta", {}).get("rows_written") for r in results]
    if any(type(n) is not int or n < 0 for n in counts):
        raise RuntimeError("Medição D1 indisponível; interrompido sem repetir o lote")
    return sum(counts)


class D1:
    def __init__(self, account, database, token):
        if not re.fullmatch(r"[a-f0-9]{32}", account) or not re.fullmatch(r"[a-f0-9-]{36}", database):
            raise ValueError("Identificadores Cloudflare inválidos")
        if not token:
            raise ValueError("CLOUDFLARE_API_TOKEN não configurado")
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
        self.token = token

    def batch(self, statements):
        # No redirects: never forward the credential to another host.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        request = urllib.request.Request(self.url, data=canonical({"batch": statements}).encode(), headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=35) as response:
                payload = json.load(response)
        except (OSError, ValueError):
            # Do not echo a token, request body, or untrusted API response.
            raise RuntimeError("Falha na API D1; consulte o checkpoint antes de retomar. Nenhuma repetição automática.") from None
        results = payload.get("result")
        if payload.get("success") is not True or not isinstance(results, list) or len(results) != len(statements) or any(r.get("success") is not True for r in results):
            raise RuntimeError("Lote D1 não confirmado; consulte o checkpoint antes de retomar")
        return results

    def rows(self, sql, *params):
        return self.batch([query(sql, *params)])[0].get("results", [])


def inspect(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        meta = metadata(db)
        if meta.get("format") != 1 or meta.get("complete") is not True or meta.get("manifest", {}).get("scope") != "federal":
            raise ValueError("Catálogo local não validado")
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Catálogo local inconsistente")
        count = db.execute("SELECT count(*) FROM items").fetchone()[0]
        if count != meta.get("count") or count != meta["manifest"].get("expected"):
            raise ValueError("Contagem local divergente do manifesto")
        if db.execute("""SELECT 1 FROM items i JOIN suppliers s ON s.id=i.supplier_id
          GROUP BY i.ata_id,i.item,s.document HAVING count(*)>1 LIMIT 1""").fetchone():
            raise ValueError("Identidade de item/fornecedor duplicada no catálogo")
        return db, meta, digest.hexdigest()
    except Exception:
        db.close()
        raise


def ata_statements(row):
    fields = ("pncp", *ATA_FIELDS)
    updates = ",".join(f"{f}=excluded.{f}" for f in ATA_FIELDS)
    differs = " OR ".join(f"atas.{f} IS NOT excluded.{f}" for f in ATA_FIELDS)
    return [query(f"INSERT INTO atas({','.join(fields)}) VALUES({','.join('?' for _ in fields)}) ON CONFLICT(pncp) DO UPDATE SET {updates} WHERE {differs}", *(row[f] for f in fields))]


ITEM_MATCH = """items.ata_id=(SELECT id FROM atas WHERE pncp=?)
 AND items.item=r.item AND items.supplier_id IN(SELECT id FROM suppliers WHERE document=r.document)"""
CODE_ENRICHES = "items.code=0 AND r.code>0"


def code_conflict_statement(incoming, *params):
    # Reuse the existing snapshots table. Keep the first observation for each
    # item, supplier document and pair of codes, even if the supplier is renamed.
    return query(f"""WITH incoming AS ({incoming})
      INSERT INTO snapshots(id,payload,checked_at)
      SELECT 'catalog-code-conflict:' || json_array(a.pncp,r.item,r.document,items.code,r.code),
        json_object('pncp',a.pncp,'item',r.item,'document',r.document,
                    'storedCode',items.code,'incomingCode',r.code),
        strftime('%Y-%m-%dT%H:%M:%fZ','now')
      FROM incoming r JOIN items ON {ITEM_MATCH}
      JOIN atas a ON a.id=items.ata_id
      WHERE items.code>0 AND r.code>0 AND items.code<>r.code
      ON CONFLICT(id) DO NOTHING""", *params)


def item_statements(r):
    # Supplier names are versioned. Match an existing item by supplier document
    # so a name correction changes its FK instead of duplicating the item.
    values = (r["item"], r["code"], r["kind"], r["description"], r["price"])
    return [
        query("INSERT INTO suppliers(document,name) VALUES(?,?) ON CONFLICT(document,name) DO NOTHING", r["document"], r["name"]),
        code_conflict_statement("SELECT ? AS item,? AS document,? AS code",
                                r["item"], r["document"], r["code"], r["pncp"]),
        query(f"""WITH incoming(item,code,kind,description,price,document,name) AS (VALUES(?,?,?,?,?,?,?))
         UPDATE items SET supplier_id=s.id,
         code=CASE WHEN {CODE_ENRICHES} THEN r.code ELSE items.code END,
         kind=r.kind,description=r.description,price=r.price
         FROM incoming r JOIN suppliers s ON s.document=r.document AND s.name=r.name
         WHERE {ITEM_MATCH}
         AND (items.supplier_id IS NOT s.id OR ({CODE_ENRICHES})
              OR items.kind IS NOT r.kind OR items.description IS NOT r.description OR items.price IS NOT r.price)""",
              *values, r["document"], r["name"], r["pncp"]),
        query("""INSERT INTO items(ata_id,supplier_id,item,code,kind,description,price)
         SELECT a.id,s.id,?,?,?,?,? FROM atas a,suppliers s
         WHERE a.pncp=? AND s.document=? AND s.name=?
         AND NOT EXISTS(SELECT 1 FROM items i JOIN suppliers old ON old.id=i.supplier_id
          WHERE i.ata_id=a.id AND i.item=? AND old.document=?)""",
              *values, r["pncp"], r["document"], r["name"], r["item"], r["document"]),
    ]


def next_batch(db, phase, cursor, size):
    if phase == "atas":
        rows = db.execute("SELECT * FROM atas WHERE id>? ORDER BY id LIMIT ?", (cursor, size)).fetchall()
        return rows, [s for r in rows for s in ata_statements(r)]
    if phase == "items":
        rows = db.execute("""SELECT i.*,a.pncp,s.document,s.name FROM items i
          JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id
          WHERE i.id>? ORDER BY i.id LIMIT ?""", (cursor, size)).fetchall()
        return rows, [s for r in rows for s in item_statements(r)]
    return [], []


def guarded_batch(catalog, phase, cursor, next_phase, next_cursor, statements, day):
    # CHECK(cursor>=0) aborts stale/concurrent writers. The guard, data and
    # journal share the same D1 transaction; lost responses cannot skip rows.
    return [query("""UPDATE import_progress SET phase=?,cursor=CASE
      WHEN catalog=? AND phase=? AND cursor=? THEN ? ELSE -1 END WHERE id=1""",
      next_phase, catalog, phase, cursor, next_cursor),
      *statements,
      query("INSERT INTO import_batches(catalog,phase,cursor,day) VALUES(?,?,?,?)", catalog, phase, cursor, day)]


def run(client, db, meta, catalog, batch_size=10, max_batches=1, budget=20000, headroom=5000):
    if not 1 <= batch_size <= 10 or not 1 <= max_batches <= 1000 or not 0 < headroom <= budget <= 80000:
        raise ValueError("Tamanho, quantidade de lotes ou orçamento inválido")
    # Schema preparation is separate; never execute arbitrary local SQL remotely.
    client.batch([query(CONTROL), query(JOURNAL)])
    state = client.rows("SELECT * FROM import_progress WHERE id=1")
    if not state:
        if client.rows("SELECT id FROM items LIMIT 1") or client.rows("SELECT id FROM atas LIMIT 1"):
            raise ValueError("Banco já contém dados sem checkpoint; exige reconciliação antes da carga")
        client.batch([query("INSERT INTO import_progress VALUES(1,?,?,'atas',0)", catalog, meta["as_of"])])
    elif state[0]["catalog"] != catalog:
        raise ValueError("Outro catálogo está associado ao checkpoint; troca de fonte exige reconciliação")
    elif state[0]["phase"] == "records":
        raise ValueError("Carga progressiva ativa; use d1_progressive.py para continuar")
    done, writes = 0, 0
    for _ in range(max_batches):
        state = client.rows("SELECT * FROM import_progress WHERE id=1")[0]
        if state["phase"] == "done":
            break
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        usage = client.rows("SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM import_batches WHERE day=?", day)[0]
        if usage["uncertain"] or usage["spent"] + headroom > budget:
            break
        phase, cursor = state["phase"], state["cursor"]
        rows, statements = next_batch(db, phase, cursor, batch_size)
        next_phase = phase if rows else "items" if phase == "atas" else "done"
        next_cursor = rows[-1]["id"] if rows else 0
        # Partial records stay unavailable to search until all source items land.
        if next_phase == "done":
            payload = {"ready": True, "complete": False, "count": meta["count"],
                       "manifest": meta["manifest"], "sourceAt": meta["manifest"]["sourceAt"],
                       "revision": catalog, "message": "Carga inicial importada. Reconciliação e atualização das fontes ainda pendentes."}
            statements += [query("INSERT INTO metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", k, canonical(v)) for k, v in payload.items()]
        # Limit request size; very long descriptions are not truncated.
        batch = guarded_batch(catalog, phase, cursor, next_phase, next_cursor, statements, day)
        if len(canonical(batch).encode()) > 500000:
            raise ValueError("Lote muito grande; reduza --batch-size sem truncar descrições")
        results = client.batch(batch)
        count = measured(results)
        # +10 is headroom for this journal acknowledgement. It is not an exact
        # account-wide usage meter. Unknown acknowledgements halt today's work.
        client.batch([query("UPDATE import_batches SET rows_written=? WHERE catalog=? AND phase=? AND cursor=? AND rows_written IS NULL", count + 10, catalog, phase, cursor)])
        writes += count
        done += 1
    state = client.rows("SELECT * FROM import_progress WHERE id=1")[0]
    return {"batches": done, "rowsWrittenMeasured": writes, "checkpoint": state,
            "complete": state["phase"] == "done", "coverageCurrent": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "wrangler.json")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--max-batches", type=int, default=1)
    parser.add_argument("--daily-budget", type=int, default=20000)
    parser.add_argument("--batch-headroom", type=int, default=5000)
    args = parser.parse_args()
    db, meta, digest = inspect(args.catalog)
    try:
        if not args.apply:
            print(canonical({"mode": "inspection-only", "items": meta["count"], "catalogSha256": digest, "sourceAt": meta["manifest"]["sourceAt"], "asOf": meta["as_of"], "remoteWrites": 0}))
            return
        config = json.loads(args.config.read_text())
        binding = next(d for d in config["d1_databases"] if d["binding"] == "DB")
        client = D1(config["account_id"], binding["database_id"], os.environ.get("CLOUDFLARE_API_TOKEN", ""))
        print(canonical(run(client, db, meta, digest, args.batch_size, args.max_batches, args.daily_budget, args.batch_headroom)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
