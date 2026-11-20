import hashlib
import json

import numpy as np
import pytest
from scipy.io import wavfile

from incubrix_music import generate_music, regenerate_stem
from incubrix_music.engine import _write_wav


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_core_output_and_ducking(tmp_path):
    narration = np.zeros(8 * 48_000, dtype=np.float32)
    t = np.arange(3 * 48_000, dtype=np.float32) / 48_000
    narration[48_000 : 4 * 48_000] = 0.2 * np.sin(2 * np.pi * 180 * t)
    narration_path = tmp_path / "narration.wav"
    _write_wav(narration_path, narration)
    output = tmp_path / "run"
    manifest = generate_music(
        {
            "prompt": "Calm intro, uplifting corporate finish, instrumental only",
            "duration_s": 8,
            "sections": [{"start_s": 0, "mood": "calm"}, {"start_s": 4, "mood": "uplifting corporate"}],
            "narration_url": str(narration_path),
            "seed": 8,
        },
        output,
    )
    rate, mix = wavfile.read(output / "mix.wav")
    assert rate == 48_000
    assert len(mix) / rate == 8
    assert len(manifest["stems"]) >= 3
    assert abs(manifest["mastering"]["integrated_lufs"] + 16) <= 1
    assert manifest["mastering"]["true_peak_dbtp"] <= -1
    assert abs(manifest["sections"][1]["start_s"] - 4) <= 0.5
    stems = [wavfile.read(output / "stems" / f"{name}.wav")[1].astype(np.float64) for name in ("drums", "bass", "harmony", "melody")]
    residual = mix.astype(np.float64) - sum(stems)
    assert np.max(np.abs(residual)) / (2**31) < 1e-5
    curve = np.frombuffer((output / "duck_curve.f32").read_bytes(), dtype="<f4")
    speech_gain_db = 20 * np.log10(float(np.mean(curve[int(1.3 * rate) : int(3.8 * rate)])))
    assert -15 <= speech_gain_db <= -8
    assert (output / "mix_ducked.wav").exists()


def test_loop_and_single_stem_replacement(tmp_path):
    output = tmp_path / "loop"
    generate_music({"prompt": "Playful bright instrumental loop", "duration_s": 6, "loopable": True, "seed": 1}, output)
    rate, mix = wavfile.read(output / "mix.wav")
    assert abs(float(mix[0]) - float(mix[-1])) / 2**31 < 1e-4
    before = {name: _digest(output / "stems" / f"{name}.wav") for name in ("drums", "bass", "harmony", "melody")}
    manifest = regenerate_stem(output, "bass", 99)
    after = {name: _digest(output / "stems" / f"{name}.wav") for name in before}
    assert [name for name in before if before[name] != after[name]] == ["bass"]
    assert manifest["mastering"]["true_peak_dbtp"] <= -1
    assert abs(manifest["mastering"]["integrated_lufs"] + 16) <= 1


def test_deterministic_mix_and_clear_rejection(tmp_path):
    request = {"prompt": "Retro synthwave instrumental", "duration_s": 5, "seed": 55}
    generate_music(request, tmp_path / "a")
    generate_music(request, tmp_path / "b")
    assert _digest(tmp_path / "a" / "mix.wav") == _digest(tmp_path / "b" / "mix.wav")
    with pytest.raises(ValueError, match="between 5 and 300"):
        generate_music({"prompt": "anything", "duration_s": 301}, tmp_path / "bad")
    with pytest.raises(ValueError, match="Section start times"):
        generate_music({"prompt": "anything", "duration_s": 10, "sections": [{"start_s": 0, "mood": "calm"}, {"start_s": 0, "mood": "tense"}]}, tmp_path / "bad")
