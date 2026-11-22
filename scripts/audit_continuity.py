"""Measure endings, section joins, and unexpected silence in the ten core WAVs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile


ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("outputs/core_pack")
records = []
for folder in sorted(ROOT.iterdir()):
    manifest_file = folder / "music_manifest.json"
    if not manifest_file.exists():
        continue
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    rate, samples = wavfile.read(folder / "mix.wav")
    audio = samples.astype(np.float64) / 2**31
    diffs = np.abs(np.diff(audio))
    boundary_jump = []
    for section in manifest.get("sections", [])[1:]:
        index = round(float(section["start_s"]) * rate)
        if 1 <= index < len(audio):
            boundary_jump.append({
                "time_s": section["start_s"],
                "sample_jump": round(float(abs(audio[index] - audio[index - 1])), 6),
            })
    window = rate // 10
    frame_rms = [float(np.sqrt(np.mean(audio[i:i + window] ** 2))) for i in range(0, len(audio), window)]
    interior = frame_rms[2:-2]
    silent_interior_frames = sum(r < 1e-5 for r in interior)
    ending_rms = float(np.sqrt(np.mean(audio[-rate // 5:] ** 2)))
    record = {
        "case": folder.name,
        "duration_s": len(audio) / rate,
        "last_sample": round(float(audio[-1]), 8),
        "first_sample": round(float(audio[0]), 8),
        "max_sample_jump": round(float(np.max(diffs)), 6),
        "p99999_sample_jump": round(float(np.quantile(diffs, 0.99999)), 6),
        "section_jumps": boundary_jump,
        "silent_interior_100ms_frames": silent_interior_frames,
        "ending_200ms_rms": round(ending_rms, 6),
    }
    record["measured_continuity_pass"] = (
        silent_interior_frames == 0
        and abs(record["last_sample"]) < 1e-4
        and all(item["sample_jump"] < 0.1 for item in boundary_jump)
    )
    records.append(record)

output = Path("evidence/continuity_audit.json")
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
print(f"measured_continuity_pass={sum(r['measured_continuity_pass'] for r in records)}/{len(records)}")
for record in records:
    print(record["case"], "PASS" if record["measured_continuity_pass"] else "CHECK", record["section_jumps"])
