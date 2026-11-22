"""Persistent job records and audio for Vercel's private Blob store."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import tempfile
from pathlib import Path
from typing import Any

from vercel.blob import BlobNotFoundError, BlobPreconditionFailedError
from vercel.blob.sync import get_blob, put_blob, stream_blob

from .engine import generate_music, regenerate_stem


def job_id_for_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def _read(path: str) -> bytes | None:
    try:
        return get_blob(path, access="private").body
    except BlobNotFoundError:
        return None


def _write(path: str, data: bytes, *, overwrite: bool = False, content_type: str | None = None) -> None:
    put_blob(path, data, access="private", content_type=content_type,
             allow_overwrite=overwrite, add_random_suffix=False)


def record(job_id: str) -> dict[str, Any] | None:
    for suffix in ("done", "failed", "queued"):
        raw = _read(f"jobs/{job_id}.{suffix}.json")
        if raw is not None:
            return json.loads(raw)
    return None


def reserve(key: str, request_json: str, correlation_id: str | None) -> tuple[dict[str, Any], bool]:
    job_id = job_id_for_key(key)
    existing = record(job_id)
    if existing:
        return existing, False
    row = {"id": job_id, "request_hash": hashlib.sha256(request_json.encode()).hexdigest(),
           "request_json": request_json, "correlation_id": correlation_id,
           "status": "queued", "progress": 0, "result_json": None, "error_json": None}
    try:
        _write(f"jobs/{job_id}.queued.json", json.dumps(row).encode(), content_type="application/json")
        return row, True
    except BlobPreconditionFailedError:
        existing = record(job_id)
        if existing is None:
            raise
        return existing, False


def run(row: dict[str, Any]) -> dict[str, Any]:
    job_id = row["id"]
    completed = record(job_id)
    if completed and completed["status"] in ("succeeded", "failed"):
        return completed
    try:
        request = json.loads(row["request_json"])
        with tempfile.TemporaryDirectory(prefix=f"audiora-{job_id}-") as tmp:
            folder = Path(tmp) / "result"
            if request.get("_operation") == "regenerate":
                parent = record(request["parent_job_id"])
                if not parent or parent["status"] != "succeeded":
                    raise ValueError("Parent result is not available")
                for name in json.loads(parent["result_json"])["files"]:
                    target = folder / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(file_bytes(parent["id"], name))
                manifest = regenerate_stem(folder, request["stem"], request["seed"])
            else:
                if request.get("narration_url", "").startswith("blob://"):
                    source = Path(tmp) / "narration.audio"
                    source.write_bytes(_read(request["narration_url"][7:]) or b"")
                    request["narration_url"] = str(source)
                manifest = generate_music(request, folder)
            files = []
            for path in folder.rglob("*"):
                if path.is_file():
                    name = path.relative_to(folder).as_posix()
                    _write(f"audio/{job_id}/{name}", path.read_bytes(),
                           overwrite=True,
                           content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
                    files.append(name)
        row = {**row, "status": "succeeded", "progress": 100,
               "result_json": json.dumps({"files": files, "manifest": manifest})}
        _write(f"jobs/{job_id}.done.json", json.dumps(row).encode(), content_type="application/json")
    except Exception as exc:
        row = {**row, "status": "failed", "progress": 100,
               "error_json": json.dumps({"code": "GENERATION_FAILED", "message": str(exc),
                                         "retryable": False, "details": {}})}
        _write(f"jobs/{job_id}.failed.json", json.dumps(row).encode(), content_type="application/json")
    return row


def file_bytes(job_id: str, name: str) -> bytes:
    raw = _read(f"audio/{job_id}/{name}")
    if raw is None:
        raise FileNotFoundError(name)
    return raw


def file_chunks(job_id: str, name: str):
    with stream_blob(f"audio/{job_id}/{name}", access="private") as download:
        yield from download


def store_narration(digest: str, content: bytes) -> str:
    path = f"inputs/{digest}.audio"
    try:
        _write(path, content, content_type="application/octet-stream")
    except BlobPreconditionFailedError:
        pass
    return f"blob://{path}"
