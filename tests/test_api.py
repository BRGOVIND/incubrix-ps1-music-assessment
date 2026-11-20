import time

import numpy as np
from fastapi.testclient import TestClient

from incubrix_music import api
from incubrix_music.engine import _write_wav


def test_job_idempotency_and_result_download(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    monkeypatch.setattr(api, "DB_PATH", tmp_path / "jobs.sqlite3")
    monkeypatch.setattr(api, "STORAGE_BACKEND", "local")
    payload = {"prompt": "Warm playful instrumental", "duration_s": 5, "seed": 12}
    with TestClient(api.app) as client:
        assert client.get("/ready").status_code == 200
        assert client.post("/api/v1/music/jobs", json=payload).status_code == 400
        headers = {"Idempotency-Key": "test-job-1", "X-Correlation-Id": "corr-test-1"}
        first = client.post("/api/v1/music/jobs", json=payload, headers=headers)
        assert first.status_code == 202
        job_id = first.json()["job_id"]
        again = client.post("/api/v1/music/jobs", json=payload, headers=headers)
        assert again.status_code == 202
        assert again.json()["job_id"] == job_id
        conflict = client.post("/api/v1/music/jobs", json={**payload, "seed": 13}, headers=headers)
        assert conflict.status_code == 409
        for _ in range(100):
            job = client.get(f"/api/v1/jobs/{job_id}").json()
            if job["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.1)
        assert job["status"] == "succeeded", job
        assert job["progress"] == 100
        manifest_url = job["result_links"]["music_manifest.json"]
        manifest = client.get(manifest_url).json()
        assert manifest["duration_s"] == 5
        assert manifest["cost_estimate_inr"] == 0
        revision = client.post(
            f"/api/v1/music/jobs/{job_id}/stems/bass/regenerate",
            json={"seed": 99},
            headers={"Idempotency-Key": "test-job-1-bass-revision"},
        )
        assert revision.status_code == 202
        for _ in range(100):
            revised = client.get(f"/api/v1/jobs/{revision.json()['job_id']}").json()
            if revised["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.1)
        assert revised["status"] == "succeeded", revised
        for name in ("drums", "harmony", "melody"):
            original_data = client.get(job["result_links"][f"stems/{name}.wav"]).content
            revised_data = client.get(revised["result_links"][f"stems/{name}.wav"]).content
            assert original_data == revised_data
        assert client.get(job["result_links"]["stems/bass.wav"]).content != client.get(revised["result_links"]["stems/bass.wav"]).content


def test_multipart_upload_and_failed_job(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    monkeypatch.setattr(api, "DB_PATH", tmp_path / "jobs.sqlite3")
    monkeypatch.setattr(api, "STORAGE_BACKEND", "local")
    wave = tmp_path / "voice.wav"
    _write_wav(wave, np.zeros(5 * 48_000, dtype=np.float32))
    with TestClient(api.app) as client:
        form = {"prompt": "Calm instrumental", "duration_s": "5", "seed": "12"}
        files = {"narration_file": ("voice.wav", wave.read_bytes(), "audio/wav")}
        headers = {"Idempotency-Key": "upload-001"}
        first = client.post("/api/v1/music/jobs", data=form, files=files, headers=headers)
        duplicate = client.post("/api/v1/music/jobs", data=form, files=files, headers=headers)
        assert first.status_code == duplicate.status_code == 202
        assert first.json()["job_id"] == duplicate.json()["job_id"]
        bad = client.post("/api/v1/music/jobs", json={"prompt": "Calm", "duration_s": 5, "key": "Invalid key"}, headers={"Idempotency-Key": "fail-001"})
        assert bad.status_code == 202
        for _ in range(100):
            result = client.get(f"/api/v1/jobs/{bad.json()['job_id']}").json()
            if result["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.1)
        assert result["status"] == "failed"
        assert result["error"]["code"] == "GENERATION_FAILED"
