"""Independently inspect a generated audio pack and write an evidence CSV."""

import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("outputs/core_pack")
rows = []
for folder in sorted(root.iterdir()):
    if not folder.is_dir() or not (folder / "music_manifest.json").exists():
        continue
    manifest = json.loads((folder / "music_manifest.json").read_text(encoding="utf-8"))
    rate, mix_raw = wavfile.read(folder / "mix.wav")
    mix = mix_raw.astype(np.float64) / (2**31)
    stem_audio = []
    for stem in manifest["stems"]:
        stem_rate, audio = wavfile.read(folder / stem["file"])
        assert stem_rate == rate and len(audio) == len(mix)
        stem_audio.append(audio.astype(np.float64) / (2**31))
    residual = mix - sum(stem_audio)
    residual_rms = float(np.sqrt(np.mean(residual**2)))
    stem_rms = [float(np.sqrt(np.mean(audio**2))) for audio in stem_audio]
    row = {
        "case": folder.name,
        "sample_rate": rate,
        "actual_duration_s": round(len(mix) / rate, 5),
        "duration_error_s": round(abs(len(mix) / rate - manifest["duration_s"]), 5),
        "integrated_lufs": manifest["mastering"]["integrated_lufs"],
        "true_peak_dbtp": manifest["mastering"]["true_peak_dbtp"],
        "stem_count": len(stem_audio),
        "audible_stem_count": sum(r > 1e-5 for r in stem_rms),
        "stem_sum_error_dbfs": round(20 * np.log10(max(residual_rms, 1e-12)), 2),
        "clipped_samples": int(np.sum(np.abs(mix) >= 1)),
        "last_sample_amplitude": round(abs(float(mix[-1])), 8),
        "pass_measured_checks": rate == 48000 and abs(len(mix) / rate - manifest["duration_s"]) <= 0.05 and len(stem_audio) >= 3 and sum(r > 1e-5 for r in stem_rms) >= 3 and residual_rms < 1e-5 and abs(manifest["mastering"]["integrated_lufs"] + 16) <= 1 and manifest["mastering"]["true_peak_dbtp"] <= -1 and not np.any(np.abs(mix) >= 1),
    }
    rows.append(row)
    print(folder.name, "PASS" if row["pass_measured_checks"] else "FAIL", row["stem_sum_error_dbfs"])
with (root / "audit.csv").open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
print(f"measured_pass={sum(row['pass_measured_checks'] for row in rows)}/{len(rows)}")
