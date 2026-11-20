import os
import time
import uuid

import httpx
import pytest


@pytest.mark.skipif(not os.getenv("E2E_URL"), reason="Set E2E_URL to test a running Compose stack")
def test_compose_s3_job_and_download():
    base = os.environ["E2E_URL"].rstrip("/")
    with httpx.Client(timeout=30) as client:
        assert client.get(f"{base}/ready").status_code == 200
        payload = {"prompt": "Playful upbeat instrumental for a tutorial", "duration_s": 5, "seed": 77}
        key = f"compose-e2e-{uuid.uuid4().hex}"
        first = client.post(f"{base}/api/v1/music/jobs", json=payload, headers={"Idempotency-Key": key})
        assert first.status_code == 202, first.text
        job_id = first.json()["job_id"]
        duplicate = client.post(f"{base}/api/v1/music/jobs", json=payload, headers={"Idempotency-Key": key})
        assert duplicate.status_code == 202
        assert duplicate.json()["job_id"] == job_id
        for _ in range(100):
            status = client.get(f"{base}/api/v1/jobs/{job_id}").json()
            if status["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.1)
        assert status["status"] == "succeeded", status
        assert status["result_links"]
        manifest = client.get(status["result_links"]["music_manifest.json"])
        assert manifest.status_code == 200
        assert manifest.json()["duration_s"] == 5
