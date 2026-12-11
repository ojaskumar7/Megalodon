import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from megalodon.api import create_app
from megalodon.config import Settings
from megalodon.csvio import chunks
from tests.test_api import submit, upload, wait
from tests.test_lifecycle import crash_once


class Tasks(unittest.TestCase):
    def test_filter_and_profile_across_chunks(self):
        with (
            TemporaryDirectory() as tmp,
            TestClient(create_app(Settings(Path(tmp), free_reserve_bytes=0))) as client,
        ):
            data = upload(client, "group,n\nA,0.3\nB,4\nA,no\nA, \nA,1.7\n")
            spec = {
                "task": "filter",
                "conditions": [
                    {"column": "group", "op": "eq", "value": "A"},
                    {"column": "n", "op": "gt", "value": "0"},
                ],
            }
            with (
                patch("megalodon.engine.chunks", partial(chunks, chunk_bytes=8)),
                patch("megalodon.engine.run_chunk", crash_once),
            ):
                job = submit(client, data, spec)
                result = wait(client, job)
                self.assertEqual((result["status"], result["skipped"]), ("completed", 3))
                self.assertEqual(
                    client.get(f"/api/jobs/{job}/preview").json()["rows"],
                    [["A", "0.3"], ["A", "1.7"]],
                )
            with patch("megalodon.engine.chunks", partial(chunks, chunk_bytes=8)):
                job = submit(client, data, {"task": "profile", "numeric_columns": ["n"]})
                self.assertEqual(wait(client, job)["status"], "completed")
                profile = client.get(f"/api/jobs/{job}/preview").json()["rows"]
                self.assertEqual(profile[1], ["n", "5", "1", "3", "1", "0.3", "4", "2.0"])
            spec["conditions"][1]["value"] = "invalid"
            self.assertEqual(
                client.post("/api/jobs", json={"dataset_id": data["id"], "spec": spec}).status_code,
                422,
            )

    def test_header_only_profile_and_preview_limit(self):
        with (
            TemporaryDirectory() as tmp,
            TestClient(create_app(Settings(Path(tmp), free_reserve_bytes=0))) as client,
        ):
            data = upload(client, "one\n")
            job = submit(client, data, {"task": "profile", "numeric_columns": ["one"]})
            self.assertEqual(wait(client, job)["status"], "completed")
            self.assertEqual(
                client.get(f"/api/jobs/{job}/preview").json()["rows"],
                [["one", "0", "0", "0", "0", "", "", ""]],
            )
            data = upload(client, "one\n" + "A\n" * 101)
            job = submit(
                client,
                data,
                {"task": "filter", "conditions": [{"column": "one", "op": "eq", "value": "A"}]},
            )
            self.assertEqual(wait(client, job)["status"], "completed")
            self.assertEqual(len(client.get(f"/api/jobs/{job}/preview").json()["rows"]), 100)
            self.assertEqual(len(client.get(f"/api/jobs/{job}/result").text.splitlines()), 102)
