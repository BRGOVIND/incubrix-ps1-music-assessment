"""Generate the ten varied Core examples and their measured evidence index."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from incubrix_music import generate_music

CASES = [
    ("01_cinematic", "Cinematic orchestral suspense with a hopeful final lift", 10),
    ("02_lofi", "Lo-fi chill study beat with soft keys and relaxed swing", 18),
    ("03_corporate", "Uplifting corporate instrumental for a product presentation", 24),
    ("04_electronic", "Energetic electronic dance music with a bright synth melody", 35),
    ("05_acoustic", "Warm acoustic folk guitar instrumental for a creator story", 45),
    ("06_tense", "Dark tense mystery underscore with restrained percussion", 60),
    ("07_playful", "Playful quirky upbeat music for a light tutorial", 75),
    ("08_calm", "Calm ambient meditation music with gentle bells", 90),
    ("09_jazz", "Light jazz lounge instrumental with swinging keys", 120),
    ("10_rock", "Driving rock instrumental with a big final section", 180),
]

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("outputs/core_pack")
root.mkdir(parents=True, exist_ok=True)
rows = []
for index, (name, prompt, duration) in enumerate(CASES, start=1):
    request = {"prompt": prompt, "duration_s": duration, "seed": 1000 + index}
    folder = root / name
    folder.mkdir(exist_ok=True)
    (folder / "request.json").write_text(json.dumps(request, indent=2), encoding="utf-8")
    try:
        manifest = generate_music(request, folder)
        measured = manifest["mastering"]
        row = {"case": name, "prompt": prompt, "duration_s": duration, "status": "succeeded", "style": manifest["style"], "render_seconds": manifest["render_seconds"], "integrated_lufs": measured["integrated_lufs"], "true_peak_dbtp": measured["true_peak_dbtp"], "evidence": str(folder / "music_manifest.json")}
    except Exception as exc:
        row = {"case": name, "prompt": prompt, "duration_s": duration, "status": "failed", "style": "", "render_seconds": "", "integrated_lufs": "", "true_peak_dbtp": "", "evidence": str(exc)}
    rows.append(row)
    print(name, row["status"], row["evidence"])
with (root / "index.csv").open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
