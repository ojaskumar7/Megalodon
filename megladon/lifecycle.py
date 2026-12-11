import re
import shutil
from uuid import uuid4


class Files:
    """Manage file ownership while preserving the job catalog after expiry."""

    def __init__(self, root, catalog, threshold):
        self.root = root
        self.catalog = catalog
        self.threshold = threshold
        self.session = uuid4().hex

    def path(self, directory, identifier):
        return self.root / directory / (identifier + ".csv")

    def pinned(self, identifier):
        return bool(
            self.catalog.rows(
                "SELECT 1 FROM jobs WHERE dataset_id=? AND status IN ('queued','running') LIMIT 1",
                (identifier,),
            )
        )

    def expire(self, directory, identifier):
        table = "datasets" if directory == "datasets" else "jobs"
        self.catalog.write(f"UPDATE {table} SET available=0 WHERE id=?", (identifier,))
        self.path(directory, identifier).unlink(missing_ok=True)

    def clean(self, restart=False):
        for item in self.catalog.rows(
            "SELECT id FROM datasets WHERE available=1 AND size>? AND session!=?",
            (self.threshold, self.session),
        ):
            if restart or not self.pinned(item["id"]):
                self.expire("datasets", item["id"])
        for item in self.catalog.rows(
            "SELECT id FROM jobs WHERE available=1 AND result_size>? AND session!=?",
            (self.threshold, self.session),
        ):
            self.expire("results", item["id"])

    def end_session(self):
        self.session = uuid4().hex
        self.clean()

    def recover(self):
        self.catalog.write(
            "UPDATE jobs SET status='failed',error='Service interrupted' WHERE status='running'"
        )
        self.clean(restart=True)
        for directory, table in (("datasets", "datasets"), ("results", "jobs")):
            known = {
                row["id"] for row in self.catalog.rows(f"SELECT id FROM {table} WHERE available=1")
            }
            for identifier in known:
                if not self.path(directory, identifier).is_file():
                    self.expire(directory, identifier)
            for path in (self.root / directory).glob("*.csv"):
                if re.fullmatch("[0-9a-f]{32}", path.stem) and path.stem not in known:
                    path.unlink()
        self.catalog.write("""UPDATE jobs SET status='failed',error='Input expired during restart'
                              WHERE status='queued' AND dataset_id IN (SELECT id FROM datasets WHERE available=0)""")
        for directory in (self.root / "scratch").glob("job-*"):
            if directory.is_dir():
                shutil.rmtree(directory)
        for path in (self.root / "scratch").glob("download-*.csv"):
            path.unlink(missing_ok=True)
