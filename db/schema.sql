PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS atas (
 id INTEGER PRIMARY KEY,
 pncp TEXT NOT NULL UNIQUE,
 uasg TEXT NOT NULL,
 unit_name TEXT NOT NULL,
 ata TEXT NOT NULL,
 purchase TEXT NOT NULL,
 year TEXT NOT NULL,
 objeto TEXT NOT NULL,
 start TEXT NOT NULL,
 end TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suppliers (
 id INTEGER PRIMARY KEY,
 document TEXT NOT NULL,
 name TEXT NOT NULL,
 UNIQUE(document,name)
);
CREATE TABLE IF NOT EXISTS items (
 id INTEGER PRIMARY KEY,
 ata_id INTEGER NOT NULL REFERENCES atas(id),
 item INTEGER NOT NULL,
 supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
 code INTEGER NOT NULL,
 kind TEXT NOT NULL,
 description TEXT NOT NULL,
 price TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS item_identity ON items(ata_id,item,supplier_id);
CREATE INDEX IF NOT EXISTS item_code ON items(code);
CREATE INDEX IF NOT EXISTS item_supplier ON items(supplier_id);
CREATE INDEX IF NOT EXISTS ata_uasg ON atas(uasg);
CREATE INDEX IF NOT EXISTS ata_end ON atas(end);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots (
 id TEXT PRIMARY KEY,
 payload TEXT NOT NULL,
 checked_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS item_fts USING fts5(description,content='items',content_rowid='id',tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE IF NOT EXISTS ata_fts USING fts5(objeto,content='atas',content_rowid='id',tokenize='unicode61 remove_diacritics 2');

CREATE TRIGGER IF NOT EXISTS item_insert AFTER INSERT ON items BEGIN
 INSERT INTO item_fts(rowid,description) VALUES(new.id,new.description);
END;
CREATE TRIGGER IF NOT EXISTS item_delete AFTER DELETE ON items BEGIN
 INSERT INTO item_fts(item_fts,rowid,description) VALUES('delete',old.id,old.description);
END;
CREATE TRIGGER IF NOT EXISTS item_update AFTER UPDATE OF description ON items WHEN old.description IS NOT new.description BEGIN
 INSERT INTO item_fts(item_fts,rowid,description) VALUES('delete',old.id,old.description);
 INSERT INTO item_fts(rowid,description) VALUES(new.id,new.description);
END;
CREATE TRIGGER IF NOT EXISTS ata_insert AFTER INSERT ON atas BEGIN
 INSERT INTO ata_fts(rowid,objeto) VALUES(new.id,new.objeto);
END;
CREATE TRIGGER IF NOT EXISTS ata_delete AFTER DELETE ON atas BEGIN
 INSERT INTO ata_fts(ata_fts,rowid,objeto) VALUES('delete',old.id,old.objeto);
END;
CREATE TRIGGER IF NOT EXISTS ata_update AFTER UPDATE OF objeto ON atas WHEN old.objeto IS NOT new.objeto BEGIN
 INSERT INTO ata_fts(ata_fts,rowid,objeto) VALUES('delete',old.id,old.objeto);
 INSERT INTO ata_fts(rowid,objeto) VALUES(new.id,new.objeto);
END;
