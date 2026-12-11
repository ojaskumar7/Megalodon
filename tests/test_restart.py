import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from megalodon.api import create_app
from megalodon.config import Settings
from megalodon.service import Service
from tests.test_api import wait


class Restart(unittest.TestCase):
    def test_saved_inputs_resume_and_interrupted_jobs_remain_visible(self):
        with TemporaryDirectory() as tmp:
            settings = Settings(Path(tmp), free_reserve_bytes=0)
            previous = Service(settings)
            identifier = uuid4().hex
            path = previous.files.path("datasets", identifier)
            path.write_bytes(b'\xef\xbb\xbf"group","fare"\r\nA,12\r\n')
            dataset = previous.register(identifier, "trips.csv", path, previous.files.session)
            self.assertEqual(dataset["columns"], ["group", "fare"])
            spec = {"task": "aggregate", "group": "group", "value": "fare"}
            interrupted = previous.submit(identifier, spec)["id"]
            queued = previous.submit(identifier, spec)["id"]
            previous.catalog.write("UPDATE jobs SET status='running' WHERE id=?", (interrupted,))
            with TestClient(create_app(settings)) as client:
                self.assertEqual(wait(client, interrupted)["error"], "Service interrupted")
                self.assertEqual(wait(client, queued)["status"], "completed")
                client.post("/api/session/end").raise_for_status()
            with TestClient(create_app(settings)) as client:
                self.assertEqual(client.get("/api/datasets").json()[0]["id"], identifier)
                self.assertEqual(
                    client.get(f"/api/jobs/{queued}/preview").json()["rows"], [["A", "12"]]
                )
                client.delete(f"/api/jobs/{queued}/result").raise_for_status()
                self.assertEqual(client.get(f"/api/jobs/{queued}").json()["processed"], 1)
                self.assertEqual(client.get(f"/api/jobs/{queued}/result").status_code, 409)
