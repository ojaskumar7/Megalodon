import json
import logging
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from .catalog import Catalog
from .csvio import header
from .engine import execute
from .lifecycle import Files
from .tasks import validate

log = logging.getLogger(__name__)


class Service:
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.storage_directory
        for directory in ("datasets", "results", "scratch"):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        self.catalog = Catalog(settings)
        self.files = Files(self.root, self.catalog, settings.persistent_file_bytes)
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.schedule, name="scheduler")
        self.files.recover()

    def start(self):
        self.thread.start()

    def close(self):
        self.stopping.set()
        self.wake.set()
        self.thread.join()

    def register(self, identifier, name, path, session):
        columns = header(path)
        with self.lock:
            if self.files.session != session:
                raise ValueError("Upload session has ended")
            self.catalog.write(
                "INSERT INTO datasets(id,name,columns_json,size,session) VALUES(?,?,?,?,?)",
                (identifier, name, json.dumps(columns), path.stat().st_size, session),
            )
        return self.dataset(identifier)

    def dataset(self, identifier):
        rows = self.catalog.rows("SELECT * FROM datasets WHERE id=?", (identifier,))
        if not rows:
            raise KeyError("Dataset not found")
        return rows[0]

    def job(self, identifier):
        rows = self.catalog.rows("SELECT * FROM jobs WHERE id=?", (identifier,))
        if not rows:
            raise KeyError("Job not found")
        return rows[0]

    def submit(self, dataset_id, spec):
        with self.lock:
            dataset = self.dataset(dataset_id)
            if not dataset["available"] or (
                dataset["session"] != self.files.session
                and dataset["size"] > self.settings.persistent_file_bytes
            ):
                raise ValueError("Dataset has expired")
            validate(spec, dataset["columns"])
            identifier = uuid4().hex
            self.catalog.write(
                "INSERT INTO jobs(id,dataset_id,spec_json,status,session) VALUES(?,?,?,'queued',?)",
                (identifier, dataset_id, json.dumps(spec), self.files.session),
            )
            self.wake.set()
            return self.job(identifier)

    def schedule(self):
        while not self.stopping.is_set():
            self.wake.clear()
            if self.stopping.is_set():
                return
            queued = self.catalog.rows(
                "SELECT * FROM jobs WHERE status='queued' ORDER BY rowid LIMIT 1"
            )
            if not queued:
                self.wake.wait()
                continue
            self.run(queued[0])

    def run(self, job):
        identifier = job["id"]
        start = monotonic()

        def progress(rows, skipped):
            self.catalog.write(
                "UPDATE jobs SET processed=?, skipped=?, elapsed=? WHERE id=?",
                (rows, skipped, monotonic() - start, identifier),
            )

        destination = self.files.path("results", identifier)
        try:
            self.catalog.write(
                "UPDATE jobs SET status='running',workers=? WHERE id=?",
                (self.settings.workers, identifier),
            )
            dataset = self.dataset(job["dataset_id"])
            with TemporaryDirectory(prefix="job-", dir=self.root / "scratch") as directory:
                work = Path(directory)
                staged = work / "result.csv"
                execute(
                    self.files.path("datasets", dataset["id"]),
                    dataset["columns"],
                    job["spec"],
                    work,
                    staged,
                    self.settings,
                    progress,
                )
                size = staged.stat().st_size
                staged.replace(destination)
            self.catalog.write(
                "UPDATE jobs SET status='completed',available=1,result_size=?,elapsed=? WHERE id=?",
                (size, monotonic() - start, identifier),
            )
        except Exception as error:
            destination.unlink(missing_ok=True)
            log.exception("Failed job %s", identifier)
            self.catalog.write(
                "UPDATE jobs SET status='failed',error=?,elapsed=? WHERE id=?",
                (str(error), monotonic() - start, identifier),
            )
        finally:
            with self.lock:
                self.files.clean()
