"""Serve the reviewer studio and music API together for a local browser test."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from src.incubrix_music.api import app

app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent / "public", html=True), name="reviewer_studio")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8766)
