import hashlib
import time
from contextlib import contextmanager
from types import SimpleNamespace

from fastapi.testclient import TestClient
from vercel.blob import BlobNotFoundError, BlobPreconditionFailedError

from incubrix_music import api, blob_jobs


def test_persistent_job_survives_new_request_context(monkeypatch):
    objects = {}

    def put(path, body, **options):
        if path in objects and not options.get("allow_overwrite"):
            raise BlobPreconditionFailedError("exists")
        objects[path] = bytes(body)

    def get(path, **_options):
        if path not in objects:
            raise BlobNotFoundError("missing")
        return SimpleNamespace(body=objects[path])

    monkeypatch.setattr(blob_jobs, "put_blob", put)
    monkeypatch.setattr(blob_jobs, "get_blob", get)
    @contextmanager
    def stream(path, **_options):
        yield iter([objects[path]])
    monkeypatch.setattr(blob_jobs, "stream_blob", stream)
    monkeypatch.setattr(api, "BLOB_JOBS", True)
    payload = {"prompt": "Warm piano and gentle pulse", "duration_s": 5, "seed": 21}
    headers = {"Idempotency-Key": "durable-test-1"}
    with TestClient(api.app) as client:
        assert client.get("/ready").json()["storage"] == "vercel-blob"
        first = client.post("/api/v1/music/jobs", json=payload, headers=headers)
        assert first.status_code == 202, first.text
        job_id = first.json()["job_id"]
        assert first.json()["status"] == "succeeded"
        assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "succeeded"
        assert client.get(first.json()["result_links"]["mix.mp3"]).status_code == 200
        assert client.post("/api/v1/music/jobs", json=payload, headers=headers).json()["job_id"] == job_id
        assert client.post("/api/v1/music/jobs", json={**payload, "seed": 22}, headers=headers).status_code == 409
        assert f"jobs/{job_id}.done.json" in objects
        assert f"audio/{job_id}/mix.mp3" in objects
