import json
import sqlite3
from contextlib import contextmanager

from .storage import StorageFull, available, exclusive, journal_allowance

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, columns_json TEXT NOT NULL,
    size INTEGER NOT NULL, session TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
    spec_json TEXT NOT NULL, status TEXT NOT NULL, session TEXT NOT NULL,
    processed INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0,
    workers INTEGER, elapsed REAL NOT NULL DEFAULT 0, error TEXT, result_size INTEGER, available INTEGER DEFAULT 0
);
"""


class Catalog:
    def __init__(self, settings):
        self.settings = settings
        self.path = settings.storage_directory / "catalog.sqlite"
        with self.transaction(write=True) as db:
            db.executescript(SCHEMA)
            if "workers" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN workers INTEGER")

    @contextmanager
    def transaction(self, write=False):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            if not write:
                yield db
                return
            with exclusive(self.path.parent / ".quota.lock"), db:
                room = available(self.settings) - journal_allowance(self.path.parent)
                pages = db.execute("PRAGMA page_count").fetchone()[0]
                page_size = db.execute("PRAGMA page_size").fetchone()[0]
                if room < 0:
                    raise StorageFull("Insufficient space for the job catalog")
                maximum = max(1, pages + room // (3 * page_size))
                db.execute(f"PRAGMA max_page_count={maximum}")
                db.execute("PRAGMA foreign_keys=ON")
                yield db
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                raise StorageFull("Disk budget or free-space reserve reached") from error
            raise
        finally:
            db.close()

    def rows(self, query, args=()):
        with self.transaction() as db:
            return [decode(row) for row in db.execute(query, args)]

    def write(self, query, args=()):
        with self.transaction(write=True) as db:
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
