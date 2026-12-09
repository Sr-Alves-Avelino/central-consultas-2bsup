"""Build and compare validated local catalogues, without network or credentials.

Only a complete snapshot with a matching manifest can authorize removals.
The generated plan is an offline preview, not a remote D1 write budget.
"""
from __future__ import annotations

import argparse
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

SCHEMA = Path(__file__).resolve().parents[1] / "db/schema.sql"
ATA_FIELDS = ("uasg", "unit_name", "ata", "purchase", "year", "objeto", "start", "end")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def date(value):
    return dt.date.fromisoformat(str(value)[:10]).isoformat()


def normalize(raw, as_of):
    pncp = str(raw.get("numeroControlePncpAta", ""))
    uasg = str(raw.get("codigoUnidadeGerenciadora", ""))
    if not re.fullmatch(r"\d{14}-1-\d+/\d{4}-\d+", pncp):
        raise ValueError("Identificador PNCP inválido")
    if not re.fullmatch(r"\d{6}", uasg):
        raise ValueError("UASG inválida")
    if raw.get("esferaId") != "F" or raw.get("aceitaAdesao") is not True or raw.get("_excluded"):
        raise ValueError("Registro fora do recorte federal validado")
    start, end = date(raw["dataVigenciaInicial"]), date(raw["dataVigenciaFinal"])
    if not start <= as_of <= end:
        raise ValueError("Registro fora da vigência na data da extração")
    supplier = str(raw.get("niFornecedor") or "")
    description = str(raw.get("descricaoItem") or "")
    if not supplier or not description.strip():
        raise ValueError("Fornecedor ou descrição ausente")
    try:
        price = Decimal(str(raw["valorUnitario"]))
    except (InvalidOperation, KeyError) as exc:
        raise ValueError("Preço inválido") from exc
    if not price.is_finite() or price < 0:
        raise ValueError("Preço inválido")
    item, code = int(raw["numeroItem"]), int(raw.get("codigoItem") or 0)
    if item < 1 or code < 0:
        raise ValueError("Número de item ou código inválido")
    # Decimal in text preserves the source precision rather than rounding money.
    return {
        "pncp": pncp, "uasg": uasg,
        "unit_name": str(raw.get("nomeUnidadeGerenciadora", "")),
        "ata": str(raw.get("numeroAtaRegistroPreco", "")),
        "purchase": str(raw.get("numeroCompra", "")),
        "year": str(raw.get("anoCompra", "")),
        "objeto": str(raw.get("objeto", "")), "start": start, "end": end,
        "supplier": supplier, "name": str(raw.get("nomeRazaoSocialFornecedor", "")),
        "item": item, "code": code, "kind": str(raw.get("tipoItem", "")),
        "description": description, "price": format(price.normalize(), "f"),
    }


def build(source: Path, manifest_path: Path, destination: Path, as_of: str):
    """Atomic local build. A bad source never overwrites an existing catalogue."""
    date(as_of)
    if destination.exists():
        raise ValueError("O destino já existe; use outro nome para preservar a versão anterior")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("scope") != "federal" or type(manifest.get("expected")) is not int or manifest["expected"] < 1:
        raise ValueError("Manifesto federal ausente ou inválido")
    if not re.fullmatch(r"[a-f0-9]{64}", str(manifest.get("sha256", ""))):
        raise ValueError("Hash inválido no manifesto")
    if date(manifest["sourceAt"]) > as_of:
        raise ValueError("Data da fonte posterior à extração")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=destination.parent, suffix=".sqlite")
    os.close(fd)
    db = sqlite3.connect(temp)
    try:
        db.executescript(SCHEMA.read_text())
        atas, suppliers = {}, {}
        digest, count = hashlib.sha256(), 0
        with source.open("rb") as incoming:
            for line in incoming:
                digest.update(line)
                raw = json.loads(line, parse_float=Decimal)
                row = normalize(raw, as_of)
                pncp, document, name = row["pncp"], row["supplier"], row["name"]
                values = tuple(row[k] for k in ATA_FIELDS)
                if pncp not in atas:
                    aid = db.execute("INSERT INTO atas(pncp," + ",".join(ATA_FIELDS) + ") VALUES(" + ",".join("?" * 9) + ")", (pncp, *values)).lastrowid
                    atas[pncp] = (aid, values)
                elif atas[pncp][1] != values:
                    raise ValueError("Dados de ata conflitantes dentro da mesma extração")
                identity = document, name
                if identity not in suppliers:
                    suppliers[identity] = db.execute("INSERT INTO suppliers(document,name) VALUES(?,?)", identity).lastrowid
                db.execute("INSERT INTO items(ata_id,item,supplier_id,code,kind,description,price) VALUES(?,?,?,?,?,?,?)", (atas[pncp][0], row["item"], suppliers[identity], row["code"], row["kind"], row["description"], row["price"]))
                count += 1
                if count % 10000 == 0:
                    db.commit()
        if digest.hexdigest() != manifest["sha256"] or count != manifest["expected"]:
            raise ValueError("Hash ou total divergente: extração incompleta")
        for key, value in {"manifest": manifest, "as_of": as_of, "complete": True, "count": count, "format": 1}.items():
            db.execute("INSERT INTO metadata VALUES(?,?)", (key, canonical(value)))
        db.commit()
        for table in ("item_fts", "ata_fts"):
            db.execute(f"INSERT INTO {table}({table}) VALUES('optimize')")
        db.commit()
        db.execute("VACUUM")
        db.close()
        os.replace(temp, destination)
        return {"items": count, "atas": len(atas), "supplierNames": len(suppliers), "bytes": destination.stat().st_size}
    finally:
        db.close()
        Path(temp).unlink(missing_ok=True)


def metadata(db):
    return {k: json.loads(v) for k, v in db.execute("SELECT key,value FROM metadata")}


def records(db):
    """Natural keys are stable even when numeric IDs differ across snapshots."""
    sql = """SELECT a.pncp,i.item,s.document,i.code,i.kind,i.description,i.price,s.name
             FROM items i JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id"""
    result = {}
    for row in db.execute(sql):
        key, value = row[:3], row[3:]
        if key in result:
            raise ValueError("Mais de um nome para o mesmo item/fornecedor; conferir a fonte")
        result[key] = value
    return result


def compare(previous: Path | None, current: Path, output: Path, allow_removals=False):
    """Produce item and ata changes; zero output operations for identical input."""
    if output.exists():
        raise ValueError("O plano de destino já existe")
    new = sqlite3.connect(current.resolve().as_uri() + "?mode=ro", uri=True)
    old = sqlite3.connect(previous.resolve().as_uri() + "?mode=ro", uri=True) if previous else None
    try:
        meta = metadata(new)
        if meta.get("complete") is not True or meta.get("format") != 1:
            raise ValueError("Catálogo novo não validado")
        if old:
            before = metadata(old)
            if before.get("format") != 1 or before.get("complete") is not True:
                raise ValueError("Catálogo anterior não validado")
            if meta["as_of"] < before["as_of"] or meta["manifest"]["sourceAt"] < before["manifest"]["sourceAt"]:
                raise ValueError("Catálogo novo é mais antigo que o anterior")
        new_items, old_items = records(new), records(old) if old else {}
        new_atas = dict((r[0], r[1:]) for r in new.execute("SELECT pncp," + ",".join(ATA_FIELDS) + " FROM atas"))
        old_atas = dict((r[0], r[1:]) for r in old.execute("SELECT pncp," + ",".join(ATA_FIELDS) + " FROM atas")) if old else {}
        operations = []
        for key, value in sorted(new_atas.items()):
            if old_atas.get(key) != value:
                operations.append({"entity": "ata", "action": "upsert", "key": key, "value": dict(zip(ATA_FIELDS, value))})
        for key, value in sorted(new_items.items()):
            if old_items.get(key) != value:
                operations.append({"entity": "item", "action": "upsert", "key": key, "value": dict(zip(("code", "kind", "description", "price", "name"), value))})
        missing = old_items.keys() - new_items.keys()
        if allow_removals:
            operations.extend({"entity": "item", "action": "delete", "key": key} for key in sorted(missing))
            operations.extend({"entity": "ata", "action": "delete", "key": key} for key in sorted(old_atas.keys() - new_atas.keys()))
        summary = {"mode": "offline-preview", "operations": len(operations), "itemUpserts": sum(o["entity"] == "item" and o["action"] == "upsert" for o in operations), "itemDeletes": len(missing) if allow_removals else 0, "removalsHeld": len(missing) if not allow_removals else 0, "unchangedItems": sum(old_items.get(k) == v for k, v in new_items.items()), "sourceManifest": meta["manifest"], "asOf": meta["as_of"], "d1Writes": "not-measured"}
        # Exclusive create prevents accidentally replacing a queued plan.
        with output.open("x") as out:
            out.write(canonical({"summary": summary}) + "\n")
            for operation in operations:
                out.write(canonical(operation) + "\n")
        return summary
    finally:
        new.close()
        if old:
            old.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build")
    builder.add_argument("--source", type=Path, required=True)
    builder.add_argument("--manifest", type=Path, required=True)
    builder.add_argument("--output", type=Path, required=True)
    builder.add_argument("--as-of", required=True)
    planner = commands.add_parser("compare")
    planner.add_argument("--previous", type=Path)
    planner.add_argument("--current", type=Path, required=True)
    planner.add_argument("--output", type=Path, required=True)
    planner.add_argument("--allow-removals", action="store_true")
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "build":
        args["destination"] = args.pop("output")
        args["manifest_path"] = args.pop("manifest")
    print(canonical((build if command == "build" else compare)(**args)))


if __name__ == "__main__":
    main()
