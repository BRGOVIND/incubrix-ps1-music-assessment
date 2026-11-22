"""HTTP integration for the local symbolic music engine."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .engine import generate_music, regenerate_stem


DATA_DIR = Path(os.getenv("INCUBRIX_DATA_DIR", "/tmp/incubrix-music" if os.getenv("VERCEL") else "./data")).resolve()
DB_PATH = DATA_DIR / "jobs.sqlite3"
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")
BLOB_JOBS = bool(os.getenv("VERCEL") and os.getenv("BLOB_STORE_ID"))
S3_BUCKET = os.getenv("S3_BUCKET", "incubrix-music")
POOL = ThreadPoolExecutor(max_workers=int(os.getenv("WORKER_CONCURRENCY", "2")))
WRITE_LOCK = threading.Lock()
RATE_LOCK = threading.Lock()
POST_TIMES: dict[str, deque[float]] = defaultdict(deque)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "job_id": getattr(record, "job_id", None),
            "correlation_id": getattr(record, "correlation_id", None),
        })


logger = logging.getLogger("incubrix_music")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)


class OutputOptions(BaseModel):
    sample_rate: int = 48_000
    target_lufs: float = -16.0
    formats: list[str] = Field(default_factory=lambda: ["wav", "mp3"])


class Section(BaseModel):
    start_s: float
    mood: str


class MusicRequest(BaseModel):
    prompt: str = Field(min_length=1)
    duration_s: float = Field(ge=5, le=300)
    sections: list[Section] | None = None
    tempo_bpm: float | None = Field(default=None, ge=40, le=240)
    key: str | None = None
    loopable: bool = False
    narration_url: str | None = None
    seed: int | None = None
    output: OutputOptions = Field(default_factory=OutputOptions)


class JobResponse(BaseModel):
    job_id: str
    status: str
    progress: int
    result_links: dict[str, str]
    error: dict[str, Any] | None = None


class RegenerateRequest(BaseModel):
    seed: int


class ErrorEnvelope(BaseModel):
    error: dict[str, Any]


app = FastAPI(title="IncuBrix Candidate Music Engine", version="0.1.0")
app.openapi_version = "3.1.0"


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse("/music/")


@app.middleware("http")
async def limit_post_rate(request: Request, call_next):
    if request.method == "POST":
        key = request.client.host if request.client else "unknown"
        now = time.monotonic()
        limit = int(os.getenv("MAX_POSTS_PER_MINUTE", "60"))
        with RATE_LOCK:
            window = POST_TIMES[key]
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= limit:
                return _error("SERVICE_RATE_LIMIT", "Too many requests; retry later", 429, retryable=True, details={"retry_after_s": 60})
            window.append(now)
    return await call_next(request)


@contextmanager
def _connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=30000")
    try:
        with db:
            yield db
    finally:
        db.close()


def _init_db() -> None:
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL,
                request_hash TEXT NOT NULL, request_json TEXT NOT NULL,
                status TEXT NOT NULL, progress INTEGER NOT NULL,
                result_json TEXT, error_json TEXT,
                correlation_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )
        """)


def _s3_client():
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT_URL", "http://objects:8333"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
        region_name=os.getenv("S3_REGION", "us-east-1"),
    )


def _storage_ready() -> bool:
    if STORAGE_BACKEND == "local":
        (DATA_DIR / "objects").mkdir(parents=True, exist_ok=True)
        return True
    client = _s3_client()
    try:
        client.head_bucket(Bucket=S3_BUCKET)
    except Exception:
        client.create_bucket(Bucket=S3_BUCKET)
    return True


def _error(code: str, message: str, status: int, *, retryable: bool = False, details: Any = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "retryable": retryable, "details": details or {}}})


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    logger.exception("Unhandled request error", extra={"correlation_id": request.headers.get("X-Correlation-Id")})
    return _error("INTERNAL_ERROR", "An unexpected error occurred", 500, retryable=True)


@app.on_event("startup")
def startup() -> None:
    if BLOB_JOBS:
        return
    _init_db()
    for attempt in range(30):
        try:
            _storage_ready()
            break
        except Exception:
            if attempt == 29:
                raise
            time.sleep(1)
    with _connect() as db:
        pending = db.execute("SELECT id FROM jobs WHERE status IN ('queued', 'running')").fetchall()
        db.execute("UPDATE jobs SET status='queued', progress=0 WHERE status='running'")
    for row in pending:
        POOL.submit(_run_job, row["id"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        if BLOB_JOBS:
            from .blob_jobs import _read
            _read("health/check.json")
            return {"status": "ready", "storage": "vercel-blob"}
        with _connect() as db:
            db.execute("SELECT 1").fetchone()
        _storage_ready()
        return {"status": "ready"}
    except Exception as exc:
        return _error("NOT_READY", str(exc), 503, retryable=True)


def _update_job(job_id: str, **fields: Any) -> None:
    fields["updated_at"] = datetime.now(timezone.utc).isoformat()
    columns = ", ".join(f"{key}=?" for key in fields)
    with _connect() as db:
        db.execute(f"UPDATE jobs SET {columns} WHERE id=?", [*fields.values(), job_id])


def _upload_file(job_id: str, path: Path, relative_name: str) -> None:
    if STORAGE_BACKEND == "local":
        target = DATA_DIR / "objects" / job_id / relative_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    else:
        _s3_client().upload_file(str(path), S3_BUCKET, f"{job_id}/{relative_name}")


def _download_file(job_id: str, relative_name: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if STORAGE_BACKEND == "local":
        shutil.copyfile(DATA_DIR / "objects" / job_id / relative_name, path)
    else:
        _s3_client().download_file(S3_BUCKET, f"{job_id}/{relative_name}", str(path))


def _run_job(job_id: str) -> None:
    with _connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None or row["status"] == "succeeded":
        return
    correlation_id = row["correlation_id"]
    try:
        _update_job(job_id, status="running", progress=5)
        request = json.loads(row["request_json"])
        with tempfile.TemporaryDirectory(prefix=f"incubrix-{job_id}-") as tmp:
            folder = Path(tmp) / "result"
            if request.get("_operation") == "regenerate":
                with _connect() as db:
                    parent = db.execute("SELECT * FROM jobs WHERE id=?", (request["parent_job_id"],)).fetchone()
                if parent is None or parent["status"] != "succeeded":
                    raise ValueError("Parent result is not available")
                for name in json.loads(parent["result_json"])["files"]:
                    _download_file(parent["id"], name, folder / name)
                manifest = regenerate_stem(folder, request["stem"], request["seed"])
            else:
                manifest = generate_music(request, folder)
            _update_job(job_id, progress=80)
            files = []
            for path in folder.rglob("*"):
                if path.is_file():
                    relative_name = path.relative_to(folder).as_posix()
                    _upload_file(job_id, path, relative_name)
                    files.append(relative_name)
        result = {"files": files, "manifest": manifest}
        _update_job(job_id, status="succeeded", progress=100, result_json=json.dumps(result))
        logger.info("Job succeeded", extra={"job_id": job_id, "correlation_id": correlation_id})
    except Exception as exc:
        error = {"code": "GENERATION_FAILED", "message": str(exc), "retryable": False, "details": {}}
        _update_job(job_id, status="failed", progress=100, error_json=json.dumps(error))
        logger.error("Job failed: %s", exc, extra={"job_id": job_id, "correlation_id": correlation_id})


def _job_response(row: sqlite3.Row, request: Request) -> dict[str, Any]:
    result = json.loads(row["result_json"]) if row["result_json"] else None
    return {
        "job_id": row["id"],
        "status": row["status"],
        "progress": row["progress"],
        "result_links": {name: str(request.url_for("get_file", job_id=row["id"], file_path=name)) for name in result["files"]} if result else {},
        "error": json.loads(row["error_json"]) if row["error_json"] else None,
    }


@app.post(
    "/api/v1/music/jobs",
    status_code=202,
    response_model=JobResponse,
    responses={400: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
    openapi_extra={"requestBody": {"required": True, "content": {
        "application/json": {"schema": {"type": "object", "required": ["prompt", "duration_s"], "properties": {
            "prompt": {"type": "string"}, "duration_s": {"type": "number", "minimum": 5, "maximum": 300},
            "sections": {"type": "array", "items": {"type": "object", "properties": {"start_s": {"type": "number"}, "mood": {"type": "string"}}}},
            "tempo_bpm": {"type": "number"}, "key": {"type": "string"}, "loopable": {"type": "boolean"},
            "narration_url": {"type": "string"}, "seed": {"type": "integer"}, "output": {"type": "object"},
        }}},
        "multipart/form-data": {"schema": {"type": "object", "required": ["prompt", "duration_s"], "properties": {
            "prompt": {"type": "string"}, "duration_s": {"type": "number"}, "narration_file": {"type": "string", "format": "binary"},
            "sections": {"type": "string", "description": "JSON array"}, "output": {"type": "string", "description": "JSON object"},
        }}},
    }}},
)
async def create_job(request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not idempotency_key:
        return _error("IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key header is required", 400)
    try:
        content_type = request.headers.get("content-type", "")
        if "multipart/form-data" in content_type:
            form = await request.form()
            payload = {key: value for key, value in form.items() if key != "narration_file"}
            for key in ("duration_s", "tempo_bpm", "seed"):
                if key in payload and payload[key] != "":
                    payload[key] = float(payload[key]) if key != "seed" else int(payload[key])
            if "sections" in payload:
                payload["sections"] = json.loads(str(payload["sections"]))
            if "output" in payload:
                payload["output"] = json.loads(str(payload["output"]))
            if "loopable" in payload:
                payload["loopable"] = str(payload["loopable"]).lower() in ("true", "1", "yes")
            upload = form.get("narration_file")
            if upload is not None:
                content = await upload.read()
                if len(content) > int(os.getenv("MAX_UPLOAD_BYTES", "104857600")):
                    return _error("UPLOAD_TOO_LARGE", "Narration file exceeds the configured size limit", 413)
                digest = hashlib.sha256(content).hexdigest()
                if BLOB_JOBS:
                    from .blob_jobs import store_narration
                    payload["narration_url"] = store_narration(digest, content)
                else:
                    destination = DATA_DIR / "uploads" / f"{digest}.audio"
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(content)
                    payload["narration_url"] = str(destination)
        else:
            payload = await request.json()
        parsed = MusicRequest.model_validate(payload)
    except Exception as exc:
        return _error("INVALID_REQUEST", str(exc), 422)
    request_json = parsed.model_dump_json(exclude_none=True)
    request_hash = hashlib.sha256(request_json.encode()).hexdigest()
    if BLOB_JOBS:
        from .blob_jobs import reserve, run
        try:
            row, created = reserve(idempotency_key, request_json, request.headers.get("X-Correlation-Id"))
            if row["request_hash"] != request_hash:
                return _error("IDEMPOTENCY_CONFLICT", "The key was already used for a different request", 409)
            if created or row["status"] == "queued":
                row = run(row)
            return JSONResponse(status_code=202, content=_job_response(row, request))
        except Exception:
            logger.exception("Persistent job storage failed")
            return _error("STORAGE_UNAVAILABLE", "Persistent storage is unavailable", 503, retryable=True)
    now = datetime.now(timezone.utc).isoformat()
    with WRITE_LOCK:
        with _connect() as db:
            existing = db.execute("SELECT * FROM jobs WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    return _error("IDEMPOTENCY_CONFLICT", "The key was already used for a different request", 409)
                return JSONResponse(status_code=202, content=_job_response(existing, request))
            job_id = uuid.uuid4().hex
            db.execute("INSERT INTO jobs (id,idempotency_key,request_hash,request_json,status,progress,correlation_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)", (job_id, idempotency_key, request_hash, request_json, "queued", 0, request.headers.get("X-Correlation-Id"), now, now))
    if os.getenv("VERCEL"):
        _run_job(job_id)
    else:
        POOL.submit(_run_job, job_id)
    logger.info("Job queued", extra={"job_id": job_id, "correlation_id": request.headers.get("X-Correlation-Id")})
    with _connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return JSONResponse(status_code=202, content=_job_response(row, request))


@app.post("/api/v1/music/jobs/{job_id}/stems/{stem_name}/regenerate", status_code=202, response_model=JobResponse, responses={400: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}})
async def regenerate_job(job_id: str, stem_name: str, body: RegenerateRequest, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not idempotency_key:
        return _error("IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key header is required", 400)
    if stem_name not in ("drums", "bass", "harmony", "melody"):
        return _error("INVALID_STEM", "Unknown instrument stem", 400)
    if BLOB_JOBS:
        from .blob_jobs import record, reserve, run
        parent = record(job_id)
        if not parent or parent["status"] != "succeeded":
            return _error("JOB_NOT_FOUND", "Parent result is not available", 404)
        payload = {"_operation": "regenerate", "parent_job_id": job_id, "stem": stem_name, "seed": body.seed}
        request_json = json.dumps(payload, sort_keys=True)
        row, created = reserve(idempotency_key, request_json, request.headers.get("X-Correlation-Id"))
        if row["request_hash"] != hashlib.sha256(request_json.encode()).hexdigest():
            return _error("IDEMPOTENCY_CONFLICT", "The key was already used for a different request", 409)
        if created or row["status"] == "queued":
            row = run(row)
        return JSONResponse(status_code=202, content=_job_response(row, request))
    with _connect() as db:
        parent = db.execute("SELECT id,status FROM jobs WHERE id=?", (job_id,)).fetchone()
    if parent is None or parent["status"] != "succeeded":
        return _error("JOB_NOT_FOUND", "Parent result is not available", 404)
    payload = {"_operation": "regenerate", "parent_job_id": job_id, "stem": stem_name, "seed": body.seed}
    request_json = json.dumps(payload, sort_keys=True)
    request_hash = hashlib.sha256(request_json.encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    with WRITE_LOCK:
        with _connect() as db:
            existing = db.execute("SELECT * FROM jobs WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    return _error("IDEMPOTENCY_CONFLICT", "The key was already used for a different request", 409)
                return JSONResponse(status_code=202, content=_job_response(existing, request))
            new_id = uuid.uuid4().hex
            db.execute("INSERT INTO jobs (id,idempotency_key,request_hash,request_json,status,progress,correlation_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)", (new_id, idempotency_key, request_hash, request_json, "queued", 0, request.headers.get("X-Correlation-Id"), now, now))
    if os.getenv("VERCEL"):
        _run_job(new_id)
    else:
        POOL.submit(_run_job, new_id)
    with _connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (new_id,)).fetchone()
    return JSONResponse(status_code=202, content=_job_response(row, request))


@app.get("/api/v1/jobs/{job_id}", response_model=JobResponse, responses={404: {"model": ErrorEnvelope}})
def get_job(job_id: str, request: Request):
    if BLOB_JOBS:
        from .blob_jobs import record
        row = record(job_id)
        if row is None:
            return _error("JOB_NOT_FOUND", "No job has this ID", 404)
        return _job_response(row, request)
    with _connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        return _error("JOB_NOT_FOUND", "No job has this ID", 404)
    return _job_response(row, request)


@app.get("/api/v1/music/jobs/{job_id}/files/{file_path:path}", name="get_file")
def get_file(job_id: str, file_path: str):
    if ".." in Path(file_path).parts or file_path.startswith("/"):
        return _error("INVALID_FILE_PATH", "Invalid result path", 400)
    if BLOB_JOBS:
        from .blob_jobs import file_chunks, record
        row = record(job_id)
    else:
        with _connect() as db:
            row = db.execute("SELECT status,result_json FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None or row["status"] != "succeeded":
        return _error("FILE_NOT_FOUND", "Result is not available", 404)
    files = json.loads(row["result_json"])["files"]
    if file_path not in files:
        return _error("FILE_NOT_FOUND", "Result file is not available", 404)
    if BLOB_JOBS:
        return StreamingResponse(file_chunks(job_id, file_path), media_type=__import__("mimetypes").guess_type(file_path)[0] or "application/octet-stream")
    if STORAGE_BACKEND == "local":
        return FileResponse(DATA_DIR / "objects" / job_id / file_path)
    response = _s3_client().get_object(Bucket=S3_BUCKET, Key=f"{job_id}/{file_path}")
    return StreamingResponse(response["Body"].iter_chunks(), media_type=response.get("ContentType", "application/octet-stream"))
