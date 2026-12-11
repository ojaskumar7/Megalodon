import json
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, columns_json TEXT NOT NULL,
    size INTEGER NOT NULL, session TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
    spec_json TEXT NOT NULL, status TEXT NOT NULL, session TEXT NOT NULL,
    processed INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0,
    elapsed REAL NOT NULL DEFAULT 0, error TEXT, result_size INTEGER, available INTEGER DEFAULT 0
);
"""


class Catalog:
    def __init__(self, root):
        self.path = root / "catalog.sqlite"
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def rows(self, query, args=()):
        with self.transaction() as db:
            return [decode(row) for row in db.execute(query, args)]

    def write(self, query, args=()):
        with self.transaction() as db:
            db.execute(query, args)


def decode(row):
    result = dict(row)
    for name in ("spec", "columns"):
        key = name + "_json"
        if key in result:
            result[name] = json.loads(result.pop(key))
    if "available" in result:
        result["available"] = bool(result["available"])
    return result
