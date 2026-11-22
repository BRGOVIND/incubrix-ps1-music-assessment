"""Deployment entrypoint with package imports and startup diagnostics."""
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from pathlib import Path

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


@app.exception_handler(StarletteHTTPException)
async def not_found_page(request, exc):
    if exc.status_code == 404 and not request.url.path.startswith('/api/'):
        return HTMLResponse((Path(__file__).resolve().parent / 'public' / '404.html').read_text(encoding='utf-8'), status_code=404)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.get('/{missing_path:path}', include_in_schema=False)
def missing_page(missing_path: str):
    if missing_path.startswith('api/'):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return HTMLResponse((Path(__file__).resolve().parent / 'public' / '404.html').read_text(encoding='utf-8'), status_code=404)
