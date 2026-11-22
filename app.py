NOT_FOUND_HTML = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Page not found · IncuBrix studios</title><link rel="stylesheet" href="/studio.css"><link rel="stylesheet" href="/editorial.css"><link rel="stylesheet" href="/immersive.css"><style>body{min-height:100dvh;display:grid;place-items:center}main{max-width:620px;padding:40px}h1{font:400 clamp(80px,18vw,160px)/1 StudioScript,serif;color:#92e0cf;margin:0 0 20px}p{font-size:20px;color:#d0dddd;margin-bottom:32px}nav{display:flex;gap:12px;background:none;padding:0;margin:0;flex-wrap:wrap}nav a{border:1px solid #92e0cf;padding:12px 18px;border-radius:3px;color:#f3f5ef}</style></head><body><main><small>INCUBRIX / LOST PAGE</small><h1>404</h1><p>This page wandered off. Pick a studio and keep making.</p><nav aria-label="Return to studios"><a href="/intro.html">Start page</a><a href="/content/">Content</a><a href="/music/">Music</a></nav></main></body></html>'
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
        return HTMLResponse(NOT_FOUND_HTML, status_code=404)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.get('/{missing_path:path}', include_in_schema=False)
def missing_page(missing_path: str):
    if missing_path.startswith('api/'):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return HTMLResponse(NOT_FOUND_HTML, status_code=404)
