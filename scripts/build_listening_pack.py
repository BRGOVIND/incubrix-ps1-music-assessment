"""Create short review clips from the measured Core pack and two transition cases."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from incubrix_music.engine import _ffmpeg, generate_music


root = Path("outputs/core_pack")
review = Path("evidence/listening_pack")
review.mkdir(parents=True, exist_ok=True)
rows = []


def clip(source: Path, name: str, start_s: float, length_s: float, purpose: str) -> None:
    rate, samples = wavfile.read(source)
    start = max(0, round(start_s * rate))
    end = min(len(samples), start + round(length_s * rate))
    wav = review / f"{name}.wav"
    mp3 = review / f"{name}.mp3"
    wavfile.write(wav, rate, samples[start:end])
    subprocess.run([_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-qscale:a", "3", str(mp3)], check=True)
    wav.unlink()
    rows.append({"clip": mp3.name, "source": str(source), "start_s": round(start / rate, 3), "length_s": round((end - start) / rate, 3), "purpose": purpose})


for folder in sorted(root.iterdir()):
    manifest = folder / "music_manifest.json"
    if not manifest.exists():
        continue
    data = json.loads(manifest.read_text(encoding="utf-8"))
    clip(folder / "mix.wav", folder.name + "_ending", max(0, data["duration_s"] - 3), 3, "Listen for deliberate ending and no cut")

cases = {
    "calm_to_uplifting": {"prompt": "Calm cinematic opening, then uplifting finish", "duration_s": 12, "sections": [{"start_s": 0, "mood": "calm cinematic"}, {"start_s": 6, "mood": "uplifting corporate"}]},
    "tense_to_playful": {"prompt": "Tense mystery opening, then playful resolution", "duration_s": 12, "sections": [{"start_s": 0, "mood": "tense mystery"}, {"start_s": 6, "mood": "playful quirky"}]},
    "loop_join": {"prompt": "Warm optimistic acoustic loop", "duration_s": 8, "loopable": True},
}
for name, request in cases.items():
    folder = Path("outputs/listening_cases") / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "request.json").write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
    data = generate_music(request, folder)
    if name == "loop_join":
        clip(folder / "mix.wav", name, 0, request["duration_s"], "Repeat three times to judge loop join")
    else:
        boundary = data["sections"][1]["start_s"]
        clip(folder / "mix.wav", name, boundary - 2, 4, "Listen across section change")

with (review / "index.csv").open("w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(file, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
print(f"review_clips={len(rows)}")
