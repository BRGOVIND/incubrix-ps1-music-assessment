"""Run a folder of JSON inputs against the HTTP API with one command."""

import argparse
import json
import time
import uuid
from pathlib import Path

import httpx

parser = argparse.ArgumentParser()
parser.add_argument("inputs", help="A JSON file or folder of JSON files")
parser.add_argument("output", help="Directory for responses and downloaded results")
parser.add_argument("--base-url", default="http://localhost:8000")
args = parser.parse_args()
input_path = Path(args.inputs)
files = sorted(input_path.glob("*.json")) if input_path.is_dir() else [input_path]
output = Path(args.output)
output.mkdir(parents=True, exist_ok=True)
with httpx.Client(timeout=120, follow_redirects=True) as client:
    for source in files:
        payload = json.loads(source.read_text(encoding="utf-8"))
        key = f"batch-{source.stem}-{uuid.uuid4().hex}"
        response = client.post(f"{args.base_url}/api/v1/music/jobs", json=payload, headers={"Idempotency-Key": key})
        record = {"input": str(source), "request": payload, "create_status": response.status_code, "create_response": response.json()}
        if response.status_code == 202:
            job_id = response.json()["job_id"]
            for _ in range(600):
                job = client.get(f"{args.base_url}/api/v1/jobs/{job_id}").json()
                if job["status"] in ("succeeded", "failed"):
                    break
                time.sleep(1)
            record["final_response"] = job
            if job["status"] == "succeeded":
                result_dir = output / source.stem
                result_dir.mkdir(exist_ok=True)
                for name, url in job["result_links"].items():
                    target = result_dir / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(client.get(url).content)
        (output / f"{source.stem}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(source.name, record.get("final_response", record["create_response"]).get("status", "error"))
