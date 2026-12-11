import csv
import sqlite3
import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from megalodon.api import create_app
from megalodon.config import Settings
from megalodon.csvio import chunks
from megalodon.engine import execute


class BoundedProcessing(unittest.TestCase):
    def test_multi_pass_merge_matches_sql(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            rows = [(str(i % 73), i % 19) for i in range(10_000)]
            with source.open("w", newline="") as output:
                csv.writer(output).writerows([("group", "value"), *rows])
            settings = Settings(root, workers=2, free_reserve_bytes=0)
            work = root / "scratch"
            work.mkdir()
            with patch("megalodon.engine.chunks", partial(chunks, chunk_bytes=1024)):
                execute(
                    source,
                    ["group", "value"],
                    {"task": "aggregate", "group": "group", "value": "value"},
                    work,
                    root / "output.csv",
                    settings,
                    lambda *_: None,
                )
            with sqlite3.connect(":memory:") as db:
                db.execute("CREATE TABLE records(g TEXT, v INTEGER)")
                db.executemany("INSERT INTO records VALUES(?,?)", rows)
                expected = list(db.execute("SELECT g,SUM(v) FROM records GROUP BY g ORDER BY g"))
            with (root / "output.csv").open() as result:
                reader = csv.reader(result)
                next(reader)
                self.assertEqual([(g, int(v)) for g, v in reader], expected)

    def test_failed_upload_is_reclaimed(self):
        with TemporaryDirectory() as directory:
            settings = Settings(Path(directory), disk_budget_bytes=300_000, free_reserve_bytes=0)
            with TestClient(create_app(settings)) as client:
                response = client.post("/api/datasets?name=large.csv", content=b"x\n" * 200_000)
                self.assertEqual(response.status_code, 507)
                self.assertEqual(client.get("/api/datasets").json(), [])
                self.assertEqual(list((Path(directory) / "datasets").iterdir()), [])

    def test_full_output_budget_preserves_input(self):
        from tests.test_api import submit, upload, wait

        with TemporaryDirectory() as directory:
            root = Path(directory)
            settings = Settings(root, disk_budget_bytes=2_050_000, free_reserve_bytes=0)
            with TestClient(create_app(settings)) as client:
                data = upload(client, "x\n" + "keep\n" * 150_000)
                job_id = submit(
                    client,
                    data,
                    {
                        "task": "filter",
                        "conditions": [{"column": "x", "op": "eq", "value": "keep"}],
                    },
                )
                job = wait(client, job_id)
                self.assertEqual(job["status"], "failed")
                self.assertIn("budget", job["error"])
                self.assertTrue((root / "datasets" / (data["id"] + ".csv")).exists())
                self.assertEqual(list((root / "results").iterdir()), [])
                self.assertEqual(list((root / "scratch").iterdir()), [])
