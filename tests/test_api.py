import csv
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fastapi.testclient import TestClient

from megalodon.api import create_app
from megalodon.config import Settings


def upload(client, content):
    response = client.post("/api/datasets", params={"name": "trips.csv"}, content=content)
    response.raise_for_status()
    return response.json()


def submit(client, dataset, spec):
    response = client.post("/api/jobs", json={"dataset_id": dataset["id"], "spec": spec})
    response.raise_for_status()
    return response.json()["id"]


def wait(client, job_id):
    deadline = monotonic() + 30
    while monotonic() < deadline:
        job = client.get("/api/jobs/" + job_id).json()
        if job["status"] in ("completed", "failed"):
            return job
        sleep(0.02)
    raise AssertionError("Job timed out")


class DashboardFlow(unittest.TestCase):
    def test_grouped_sum(self):
        for workers in (1, 4):
            with self.subTest(workers=workers), TemporaryDirectory() as tmp:
                settings = Settings(Path(tmp), workers=workers, free_reserve_bytes=0)
                with TestClient(create_app(settings)) as client:
                    self.assertEqual(client.get("/").status_code, 200)
                    data = upload(client, 'area,fare\nA,0.1\nA,0.2\nB, \nB,x\n"B\nC",7\n')
                    job_id = submit(
                        client, data, {"task": "aggregate", "group": "area", "value": "fare"}
                    )
                    job = wait(client, job_id)
                    self.assertEqual(job["status"], "completed", job["error"])
                    self.assertEqual((job["processed"], job["skipped"]), (5, 2))
                    self.assertGreater(job["elapsed"], 0)
                    self.assertEqual(job["workers"], workers)
                    rows = client.get(f"/api/jobs/{job_id}/preview").json()["rows"]
                    self.assertEqual(rows, [["A", "0.3"], ["B\nC", "7"]])
                    result = client.get(f"/api/jobs/{job_id}/result")
                    self.assertEqual(list(csv.reader(io.StringIO(result.text)))[1:], rows)
