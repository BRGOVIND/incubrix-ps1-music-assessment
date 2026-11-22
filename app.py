"""Deployment entrypoint with package imports and startup diagnostics."""
from fastapi import FastAPI
from fastapi.responses import JSONResponse

boot_error = None
try:
    from src.incubrix_music.api import app
except Exception as exc:
    boot_error = {"stage": "import", "type": type(exc).__name__, "message": str(exc)[:300]}
    app = FastAPI()

handlers = list(app.router.on_startup)
app.router.on_startup.clear()

@app.on_event("startup")
def initialize():
    global boot_error
    try:
        for handler in handlers:
            handler()
    except Exception as exc:
        boot_error = {"stage": "startup", "type": type(exc).__name__, "message": str(exc)[:300]}

@app.get("/deployment-health")
def deployment_health():
    return JSONResponse({"status": "failed" if boot_error else "ready", "error": boot_error}, status_code=503 if boot_error else 200)
