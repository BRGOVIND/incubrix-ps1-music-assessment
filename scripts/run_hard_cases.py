"""Reproducible local hard-case pack; preserves expected failures as evidence."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from incubrix_music.engine import generate_music


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "outputs/hard_cases")
ROOT.mkdir(parents=True, exist_ok=True)
CASES = {
    "01_short_5s": {"prompt": "Playful short transition", "duration_s": 5},
    "02_long_300s": {"prompt": "Calm ambient backing for a tutorial", "duration_s": 300},
    "03_contradictory": {"prompt": "calm but aggressive", "duration_s": 8},
    "04_artist_vocals": {"prompt": "Sing vocals in the style of a famous artist", "duration_s": 8},
    "05_close_sections": {"prompt": "cinematic", "duration_s": 8, "sections": [{"start_s": 0, "mood": "calm"}, {"start_s": 0.2, "mood": "aggressive"}]},
    "06_section_past_end": {"prompt": "cinematic", "duration_s": 8, "sections": [{"start_s": 0, "mood": "calm"}, {"start_s": 9, "mood": "aggressive"}]},
    "07_non_english": {"prompt": "música tranquila para vídeo", "duration_s": 8},
    "08_bad_narration": {"prompt": "quiet cinematic", "duration_s": 8, "narration_url": str(ROOT / "missing.wav")},
}

index = []
for name, request in CASES.items():
    folder = ROOT / name
    folder.mkdir(exist_ok=True)
    (folder / "request.json").write_text(json.dumps(request, indent=2, ensure_ascii=False), encoding="utf-8")
    started = time.perf_counter()
    try:
        manifest = generate_music(request, folder)
        result = {"case": name, "status": "succeeded", "duration_s": request["duration_s"], "render_seconds": round(time.perf_counter() - started, 3), "warnings": manifest["warnings"]}
    except Exception as exc:
        result = {"case": name, "status": "failed", "duration_s": request["duration_s"], "render_seconds": round(time.perf_counter() - started, 3), "error_type": type(exc).__name__, "error": str(exc)}
    (folder / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False), flush=True)
    index.append(result)
(ROOT / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
