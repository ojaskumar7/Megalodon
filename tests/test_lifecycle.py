import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient

from megalodon.api import create_app
from megalodon.config import Settings
from megalodon.engine import run_chunk
from tests.test_api import submit, upload, wait


def crash_once(path, bounds, columns, spec, destination, settings):
    if destination.suffix == ".attempt-1":
        destination.write_text("incomplete output")
        os._exit(17)
    return run_chunk(path, bounds, columns, spec, destination, settings)


def crash_always(*args):
    os._exit(17)


class Recovery(unittest.TestCase):
    spec = {"task": "aggregate", "group": "g", "value": "n"}

    def test_worker_crash_and_retry(self):
        with (
            TemporaryDirectory() as tmp,
            TestClient(create_app(Settings(Path(tmp), free_reserve_bytes=0))) as client,
        ):
            data = upload(client, "g,n\nX,2\nX,2\n")
            with patch("megalodon.engine.run_chunk", crash_once):
                job = submit(client, data, self.spec)
                self.assertEqual(wait(client, job)["status"], "completed")
                self.assertEqual(
                    client.get(f"/api/jobs/{job}/preview").json()["rows"], [["X", "4"]]
                )
            with patch("megalodon.engine.run_chunk", crash_always):
                job = submit(client, data, self.spec)
                failed = wait(client, job)
                self.assertEqual(failed["status"], "failed")
                self.assertFalse(failed["available"])
            self.assertEqual(list((Path(tmp) / "scratch").iterdir()), [])

    def test_end_session_pins_queued_inputs(self):
        from megalodon.engine import execute

        entered, release = Event(), Event()

        def paused(*args):
            entered.set()
            if not release.wait(10):
                raise RuntimeError("Timed out waiting for test")
            return execute(*args)

        with TemporaryDirectory() as tmp:
            settings = Settings(Path(tmp), persistent_file_bytes=2, free_reserve_bytes=0)
            with (
                TestClient(create_app(settings)) as client,
                patch("megalodon.service.execute", paused),
            ):
                data = upload(client, "g,n\na,1\n")
                first = submit(client, data, self.spec)
                self.assertTrue(entered.wait(5))
                second = submit(client, data, self.spec)
                try:
                    self.assertEqual(client.get("/api/jobs/" + second).json()["status"], "queued")
                    self.assertEqual(client.delete("/api/datasets/" + data["id"]).status_code, 409)
                    client.post("/api/session/end").raise_for_status()
                    self.assertEqual(client.get("/api/datasets").json(), [])
                    self.assertTrue((Path(tmp) / "datasets" / (data["id"] + ".csv")).exists())
                finally:
                    release.set()
                for job in (first, second):
                    self.assertEqual(wait(client, job)["status"], "completed")
            with TestClient(create_app(settings)) as client:
                self.assertEqual(client.get("/api/datasets").json(), [])
                for job in client.get("/api/jobs").json():
                    self.assertFalse(job["available"])
                    self.assertEqual(job["processed"], 1)
                self.assertEqual(list((Path(tmp) / "datasets").iterdir()), [])
