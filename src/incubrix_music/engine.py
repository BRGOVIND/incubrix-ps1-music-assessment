"""Deterministic symbolic composition and sample-free synthesis.

Every instrument is composed separately. The final mix is an exact sum of the
rendered stems, including the shared mastering gain. No external audio samples
or pre-existing musical phrases are used.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 48_000
STEM_NAMES = ("drums", "bass", "harmony", "melody")


def _ffmpeg() -> str:
    installed = shutil.which("ffmpeg")
    if installed:
        return installed
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()
MAJOR = (0, 2, 4, 5, 7, 9, 11)
MINOR = (0, 2, 3, 5, 7, 8, 10)


@dataclass(frozen=True)
class Style:
    name: str
    bpm: float
    minor: bool
    harmony_patch: str
    melody_patch: str
    swing: float = 0.0


STYLES = (
    ("cinematic", ("cinematic", "epic", "orchestral", "film"), Style("cinematic", 92, True, "strings", "bell")),
    ("lofi", ("lo-fi", "lofi", "chill", "study"), Style("lofi", 78, False, "keys", "pluck", 0.10)),
    ("acoustic", ("acoustic", "folk", "guitar", "organic"), Style("acoustic", 104, False, "pluck", "pluck")),
    ("electronic", ("electronic", "synth", "dance", "edm"), Style("electronic", 126, False, "pad", "lead")),
    ("tense", ("tense", "dark", "suspense", "mystery", "aggressive"), Style("tense", 110, True, "strings", "lead")),
    ("playful", ("playful", "fun", "quirky", "kids"), Style("playful", 118, False, "keys", "bell")),
    ("corporate", ("corporate", "business", "presentation", "uplifting"), Style("corporate", 112, False, "pad", "bell")),
    ("calm", ("calm", "peaceful", "ambient", "relax", "meditation"), Style("calm", 72, False, "pad", "bell")),
    ("jazz", ("jazz", "swing", "lounge"), Style("jazz", 116, False, "keys", "bell", 0.15)),
    ("rock", ("rock", "driving", "anthem"), Style("rock", 124, False, "pluck", "lead")),
    ("synthwave", ("synthwave", "retro", "80s"), Style("synthwave", 108, True, "pad", "lead")),
)
DEFAULT_STYLE = Style("optimistic", 106, False, "keys", "bell")
KEY_SEMITONES = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}


def _select_style(prompt: str) -> Style:
    lower = prompt.lower()
    scores = [(sum(lower.count(word) for word in words), style) for _, words, style in STYLES]
    return max(scores, key=lambda item: item[0])[1] if max(x[0] for x in scores) else DEFAULT_STYLE


def _frequency(midi_note: int) -> float:
    return 440.0 * 2.0 ** ((midi_note - 69) / 12.0)


def _envelope(length: int, duration_s: float, patch: str) -> np.ndarray:
    t = np.arange(length, dtype=np.float32) / SAMPLE_RATE
    if patch in ("pluck", "keys", "bell"):
        decay = {"pluck": 5.5, "keys": 3.0, "bell": 2.4}[patch]
        env = np.exp(-decay * t / max(duration_s, 0.12))
        attack = np.minimum(1.0, t / 0.006)
        release = np.minimum(1.0, (duration_s - t) / 0.025)
        return (env * attack * np.maximum(0.0, release)).astype(np.float32)
    attack_s = 0.16 if patch in ("pad", "strings") else 0.015
    release_s = min(0.28, duration_s * 0.25)
    attack = np.minimum(1.0, t / attack_s)
    release = np.minimum(1.0, (duration_s - t) / max(release_s, 0.01))
    return (np.maximum(0.0, attack * release)).astype(np.float32)


def _note(midi_note: int, duration_s: float, patch: str, velocity: float) -> np.ndarray:
    length = max(1, round(duration_s * SAMPLE_RATE))
    t = np.arange(length, dtype=np.float32) / SAMPLE_RATE
    f = _frequency(midi_note)
    phase = 2.0 * np.pi * f * t
    if patch == "bass":
        signal = np.sin(phase) + 0.18 * np.sin(2 * phase)
    elif patch == "strings":
        signal = sum(np.sin(k * phase) * (0.6 / k) for k in range(1, 6))
    elif patch == "pad":
        signal = np.sin(phase) + 0.32 * np.sin(2 * phase + 0.2) + 0.13 * np.sin(3 * phase)
        signal *= 0.88 + 0.12 * np.sin(2 * np.pi * 0.42 * t)
    elif patch == "keys":
        signal = np.sin(phase) + 0.25 * np.sin(2 * phase) + 0.1 * np.sin(3 * phase)
    elif patch == "pluck":
        signal = np.sin(phase) + 0.42 * np.sin(2 * phase) + 0.17 * np.sin(3 * phase)
    elif patch == "bell":
        signal = np.sin(phase) + 0.33 * np.sin(2.01 * phase) + 0.16 * np.sin(3.93 * phase)
    else:
        signal = np.sin(phase) + 0.38 * np.sin(2 * phase) + 0.2 * np.sin(3 * phase)
    return (signal * _envelope(length, duration_s, patch) * velocity).astype(np.float32)


def _place(track: np.ndarray, audio: np.ndarray, start_s: float) -> None:
    start = max(0, round(start_s * SAMPLE_RATE))
    end = min(len(track), start + len(audio))
    if end > start:
        track[start:end] += audio[: end - start]


def _drum(kind: str, rng: np.random.Generator) -> np.ndarray:
    duration = {"kick": 0.30, "snare": 0.22, "hat": 0.08}[kind]
    t = np.arange(round(duration * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
    if kind == "kick":
        phase = 2 * np.pi * (53 * t + 65 * (1 - np.exp(-22 * t)) / 22)
        signal = np.sin(phase) * np.exp(-17 * t)
    elif kind == "snare":
        noise = rng.standard_normal(len(t)).astype(np.float32)
        signal = (noise * 0.45 + np.sin(2 * np.pi * 185 * t) * 0.35) * np.exp(-23 * t)
    else:
        noise = rng.standard_normal(len(t)).astype(np.float32)
        high = noise - np.convolve(noise, np.ones(20) / 20, mode="same")
        signal = high * np.exp(-55 * t) * 0.23
    attack = np.minimum(1.0, t / 0.002)
    release = np.minimum(1.0, (duration - t) / 0.005)
    return (signal * attack * np.maximum(0.0, release)).astype(np.float32)


def _parse_sections(request: dict[str, Any], duration: float) -> list[dict[str, Any]]:
    raw = request.get("sections") or [{"start_s": 0.0, "mood": request["prompt"]}]
    sections = []
    for entry in raw:
        start = float(entry["start_s"])
        if start < 0 or start >= duration:
            raise ValueError("Every section start_s must be within the track")
        sections.append({"start_s": start, "mood": str(entry["mood"])})
    sections.sort(key=lambda item: item["start_s"])
    if sections[0]["start_s"] != 0:
        sections.insert(0, {"start_s": 0.0, "mood": request["prompt"]})
    if len({s["start_s"] for s in sections}) != len(sections):
        raise ValueError("Section start times must be unique")
    return sections


def _style_at(sections: list[dict[str, Any]], t: float) -> Style:
    return _select_style(next(s["mood"] for s in reversed(sections) if s["start_s"] <= t))


def _write_wav(path: Path, samples: np.ndarray) -> None:
    command = [_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0", "-c:a", "pcm_s24le", str(path)]
    result = subprocess.run(command, input=np.asarray(samples, dtype="<f4").tobytes(), capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))


def _read_wav(path: Path) -> np.ndarray:
    command = [_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1"]
    result = subprocess.run(command, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    return np.frombuffer(result.stdout, dtype="<f4").copy()


def _loudness(samples: np.ndarray) -> tuple[float, float]:
    command = [_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "info", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0", "-af", "loudnorm=I=-16:TP=-1:LRA=11:print_format=json", "-f", "null", "-"]
    result = subprocess.run(command, input=np.asarray(samples, dtype="<f4").tobytes(), capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    output = result.stderr.decode(errors="replace")
    match = re.search(r'\{\s*"input_i".*?\}', output, re.S)
    if not match:
        raise RuntimeError("FFmpeg did not report integrated loudness")
    values = json.loads(match.group())
    return float(values["input_i"]), float(values["input_tp"])


def _master(stems: dict[str, np.ndarray], target_lufs: float) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    raw_mix = sum(stems.values())
    peak = max(float(np.max(np.abs(raw_mix))), 1e-9)
    x = raw_mix / peak
    best = None
    for drive in (0.7, 1.0, 1.5, 2.5, 4.0, 6.0, 9.0):
        y = np.tanh(x * drive) / np.tanh(drive)
        measured_i, measured_tp = _loudness(y)
        gain_db = target_lufs - measured_i
        if measured_tp + gain_db <= -1.05:
            best = (drive, gain_db, measured_i, measured_tp)
            break
    if best is None:
        drive, gain_db, measured_i, measured_tp = drive, gain_db, measured_i, measured_tp
        gain_db = min(gain_db, -1.05 - measured_tp)
    else:
        drive, gain_db, measured_i, measured_tp = best
    factor = np.full_like(x, drive / np.tanh(drive), dtype=np.float32)
    np.divide(np.tanh(x * drive), x * np.tanh(drive), out=factor, where=np.abs(x) > 1e-7)
    factor *= 10 ** (gain_db / 20) / peak
    mastered = {name: (audio * factor).astype(np.float32) for name, audio in stems.items()}
    final_i, final_tp = _loudness(sum(mastered.values()))
    return mastered, {"integrated_lufs": final_i, "true_peak_dbtp": final_tp, "mastering_drive": drive, "gain_db": gain_db}


def _load_narration(source: str, duration: float) -> np.ndarray:
    command = [_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", source, "-t", str(duration), "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1"]
    result = subprocess.run(command, capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError("Cannot decode narration_url")
    audio = np.frombuffer(result.stdout, dtype="<f4")
    return np.pad(audio, (0, max(0, round(duration * SAMPLE_RATE) - len(audio))))[: round(duration * SAMPLE_RATE)]


def _duck_curve(narration: np.ndarray) -> tuple[np.ndarray, list[dict[str, float]]]:
    frame = 960
    padded = np.pad(narration, (0, (-len(narration)) % frame))
    rms = np.sqrt(np.mean(padded.reshape(-1, frame) ** 2, axis=1))
    active = rms > max(0.006, float(np.max(rms)) * 0.06)
    target = np.where(active, 10 ** (-11 / 20), 1.0)
    smoothed = np.empty_like(target, dtype=np.float32)
    last = 1.0
    for i, desired in enumerate(target):
        smoothing = 0.45 if desired < last else 0.06
        last += (float(desired) - last) * smoothing
        smoothed[i] = last
    curve = np.repeat(smoothed, frame)[: len(narration)]
    points = [{"time_s": round(i * frame / SAMPLE_RATE, 3), "gain_db": round(20 * math.log10(max(float(g), 1e-6)), 2)} for i, g in enumerate(smoothed) if i == 0 or i == len(smoothed)-1 or i % 25 == 0]
    return curve, points


def generate_music(request: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    """Render original music and return its manifest. No paid services used."""
    started = time.perf_counter()
    prompt = str(request.get("prompt") or "").strip()
    duration = float(request.get("duration_s") or 0)
    if not prompt:
        raise ValueError("prompt is required")
    if not 5 <= duration <= 300:
        raise ValueError("duration_s must be between 5 and 300")
    sections = _parse_sections({**request, "prompt": prompt}, duration)
    style = _select_style(prompt)
    warnings: list[str] = []
    output_settings = request.get("output") or {}
    if output_settings.get("sample_rate") not in (None, SAMPLE_RATE):
        warnings.append("Requested sample rate was overridden to 48000 Hz to meet the assessment output contract.")
    target_lufs = float(output_settings.get("target_lufs", -16))
    if not -24 <= target_lufs <= -10:
        raise ValueError("target_lufs must be between -24 and -10")
    formats = set(output_settings.get("formats") or ["wav", "mp3"])
    if not formats <= {"wav", "mp3"}:
        raise ValueError("Only wav and mp3 output formats are supported")
    if re.search(r"\b(vocal|lyrics|sing|singer|rap)\b", prompt, re.I):
        warnings.append("Vocals requested; instrumental-only output was produced.")
    if re.search(r"\b(in the style of|sound like|copy|same as|like the song|song by|by the artist)\b", prompt, re.I):
        warnings.append("Reference to another work or artist was ignored; output is original.")
    if re.search(r"\b(calm|peaceful|relaxed)\b", prompt, re.I) and re.search(r"\b(aggressive|intense|chaotic)\b", prompt, re.I):
        warnings.append("Conflicting mood terms were interpreted using the selected dominant style.")
    if any(sections[i + 1]["start_s"] - sections[i]["start_s"] < 1.5 for i in range(len(sections) - 1)):
        warnings.append("Closely spaced sections may sound like a rapid transition.")
    if any(ord(ch) > 127 for ch in prompt):
        warnings.append("Non-English prompt detected; mood interpretation may be limited.")
    seed = request.get("seed")
    if seed is None:
        seed = int(hashlib.sha256(prompt.encode()).hexdigest()[:8], 16)
    seed = int(seed)
    rng = np.random.default_rng(seed)
    bpm = float(request.get("tempo_bpm") or style.bpm)
    if not 40 <= bpm <= 240:
        raise ValueError("tempo_bpm must be between 40 and 240")
    if request.get("loopable") or request.get("tempo_bpm") is None:
        bars = max(1, round(duration * bpm / 240))
        bpm = bars * 240 / duration
        if request.get("loopable"):
            warnings.append("Tempo adjusted to put a full bar at the loop boundary.")
        else:
            warnings.append("Tempo adjusted so the ending lands on a bar line.")
    beat_s = 60 / bpm
    length = round(duration * SAMPLE_RATE)
    stems = {name: np.zeros(length, dtype=np.float32) for name in STEM_NAMES}
    requested_key = request.get("key")
    if requested_key:
        key_match = re.fullmatch(r"\s*([A-Ga-g](?:#|b)?)(?:\s+(major|minor))?\s*", str(requested_key), re.I)
        if not key_match:
            raise ValueError("key must be a note name, optionally followed by major or minor")
        key_name = key_match.group(1).upper()
        minor = (key_match.group(2) or ("minor" if style.minor else "major")).lower() == "minor"
    else:
        key_name = {"cinematic": "A", "lofi": "F", "acoustic": "G", "electronic": "D", "tense": "E", "playful": "G", "corporate": "D", "calm": "F", "jazz": "B", "rock": "A", "synthwave": "A"}.get(style.name, "C")
        minor = style.minor
    tonic = 48 + KEY_SEMITONES[key_name]
    scale = MINOR if minor else MAJOR
    roots = tuple(tonic + degree for degree in ((0, 8, 3, 10) if minor else (0, 7, 9, 5)))
    snapped_sections = []
    for section in sections:
        snapped = round(section["start_s"] / beat_s) * beat_s
        if abs(snapped - section["start_s"]) > 0.5:
            raise ValueError("A section cannot align to a beat within 0.5 seconds at this tempo")
        snapped_sections.append({"requested_start_s": section["start_s"], "start_s": round(snapped, 5), "mood": section["mood"]})
    if len({s["start_s"] for s in snapped_sections}) != len(snapped_sections):
        raise ValueError("Two sections are too close to place on separate beats")
    beat_count = math.ceil(duration / beat_s)
    for beat in range(beat_count):
        t = beat * beat_s
        if t >= duration:
            break
        bar, beat_in_bar = divmod(beat, 4)
        root = roots[bar % len(roots)]
        section_style = _style_at(snapped_sections, t + 1e-5)
        energy = 0.60 if section_style.name == "calm" else 0.78 if section_style.name in ("lofi", "acoustic") else 1.0
        if beat_in_bar in (0, 2) and section_style.name != "calm":
            _place(stems["drums"], _drum("kick", rng) * energy * 0.33, t)
        if beat_in_bar in (1, 3) and section_style.name not in ("calm", "acoustic"):
            _place(stems["drums"], _drum("snare", rng) * energy * 0.27, t)
        for subdivision in (() if section_style.name == "calm" else (0, 0.5)):
            _place(stems["drums"], _drum("hat", rng) * energy * 0.45, t + subdivision * beat_s)
        bass_note = root - 12 if beat_in_bar in (0, 1) else root - 5
        if beat_in_bar == 3 and rng.random() < 0.35:
            bass_note += 5
        _place(stems["bass"], _note(bass_note, min(beat_s * 0.85, duration - t), "bass", 0.16 * energy), t)
        if beat_in_bar == 0:
            chord = (root, root + scale[2], root + scale[4])
            if rng.random() < 0.30:
                chord = (chord[0], chord[1], chord[2] - 12)
            for pitch in chord:
                _place(stems["harmony"], _note(pitch + 12, min(beat_s * 4.25, duration - t), section_style.harmony_patch, 0.075 * energy), t)
        if beat_in_bar in (0, 2, 3) and section_style.name != "calm":
            pitch = root + 12 + scale[int(rng.integers(0, len(scale)))]
            _place(stems["melody"], _note(pitch, min(beat_s * (0.55 if beat_in_bar == 3 else 0.85), duration - t), section_style.melody_patch, 0.09 * energy), t)
        elif beat_in_bar == 0:
            _place(stems["melody"], _note(root + 12 + scale[4], min(beat_s * 1.8, duration - t), "bell", 0.07), t)
    if request.get("loopable"):
        overlap = min(round(SAMPLE_RATE * 0.16), length // 8)
        for audio in stems.values():
            correction = float(audio[0] - audio[-1])
            audio[-overlap:] += np.linspace(0, correction, overlap, dtype=np.float32)
    else:
        fade_length = min(round(SAMPLE_RATE * 0.7), length // 8)
        fade = np.linspace(1, 0, fade_length, dtype=np.float32)
        for audio in stems.values():
            audio[-fade_length:] *= fade
    stems, mastering = _master(stems, target_lufs)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    for name, audio in stems.items():
        path = output / "stems" / f"{name}.wav"
        path.parent.mkdir(exist_ok=True)
        _write_wav(path, audio)
    mix = sum(stems.values())
    _write_wav(output / "mix.wav", mix)
    if "mp3" in formats:
        subprocess.run([_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(output / "mix.wav"), "-codec:a", "libmp3lame", "-qscale:a", "2", str(output / "mix.mp3")], check=True)
    ducking = None
    if request.get("narration_url"):
        narration = _load_narration(str(request["narration_url"]), duration)
        curve, points = _duck_curve(narration)
        (output / "duck_curve.f32").write_bytes(curve.astype("<f4").tobytes())
        _write_wav(output / "mix_ducked.wav", mix * curve)
        ducking = {"attenuation_db": 11, "curve": points}
    manifest = {
        "engine": "IncuBrix candidate original symbolic composer v0.1.0",
        "prompt": prompt,
        "style": style.name,
        "seed": seed,
        "duration_s": duration,
        "sample_rate": SAMPLE_RATE,
        "target_lufs": target_lufs,
        "channels": 1,
        "tempo_bpm": round(bpm, 5),
        "key": f"{key_name} {'minor' if minor else 'major'}",
        "sections": snapped_sections,
        "beat_times_s": [round(i * beat_s, 4) for i in range(beat_count) if i * beat_s < duration],
        "bar_times_s": [round(i * 4 * beat_s, 4) for i in range(math.ceil(beat_count / 4)) if i * 4 * beat_s < duration],
        "stems": [{"name": name, "file": f"stems/{name}.wav", "gain": 1.0, "production": "Original note events and sample-free synthesis"} for name in STEM_NAMES],
        "mix": "mix.wav",
        "mix_mp3": "mix.mp3" if "mp3" in formats else None,
        "ducking": ducking,
        "mastering": mastering,
        "loopable": bool(request.get("loopable")),
        "providers": [{"name": "local symbolic composer", "version": "0.1.0", "cost_inr": 0}],
        "rights": {"samples_used": False, "preexisting_music_used": False, "commercial_use": True, "ai_generated": True, "generation_method": "Original symbolic composition and code-generated waveforms; no neural music model"},
        "cost_estimate_inr": 0,
        "cost_basis": "No paid API or media cost; local electricity and hardware depreciation were not measured.",
        "render_seconds": round(time.perf_counter() - started, 3),
        "warnings": warnings,
    }
    (output / "music_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def regenerate_stem(output_dir: str | Path, stem_name: str, variant_seed: int) -> dict[str, Any]:
    """Replace one instrument while retaining every other stem byte-for-byte."""
    output = Path(output_dir)
    if stem_name not in STEM_NAMES:
        raise ValueError(f"stem_name must be one of {STEM_NAMES}")
    manifest_path = output / "music_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source = {
        "prompt": manifest["prompt"],
        "duration_s": manifest["duration_s"],
        "tempo_bpm": manifest["tempo_bpm"],
        "key": manifest["key"],
        "seed": int(variant_seed),
        "sections": [{"start_s": s["requested_start_s"], "mood": s["mood"]} for s in manifest["sections"]],
        "loopable": manifest["loopable"],
        "output": {"sample_rate": SAMPLE_RATE, "target_lufs": manifest.get("target_lufs", -16), "formats": ["wav"]},
    }
    with tempfile.TemporaryDirectory(prefix="incubrix-stem-") as tmp:
        generate_music(source, tmp)
        replacement = _read_wav(Path(tmp) / "stems" / f"{stem_name}.wav")
    old = _read_wav(output / "stems" / f"{stem_name}.wav")
    if len(replacement) != len(old):
        raise RuntimeError("Replacement stem duration changed")
    old_rms = float(np.sqrt(np.mean(old * old)))
    new_rms = float(np.sqrt(np.mean(replacement * replacement)))
    if new_rms > 1e-9:
        replacement *= old_rms / new_rms
    others = sum(_read_wav(output / "stems" / f"{name}.wav") for name in STEM_NAMES if name != stem_name)
    for _ in range(5):
        mix = others + replacement
        measured_i, measured_tp = _loudness(mix)
        if measured_tp <= -1.05:
            break
        replacement *= 10 ** ((-1.15 - measured_tp) / 20)
    _write_wav(output / "stems" / f"{stem_name}.wav", replacement)
    mix = others + _read_wav(output / "stems" / f"{stem_name}.wav")
    _write_wav(output / "mix.wav", mix)
    if manifest.get("mix_mp3"):
        subprocess.run([_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(output / "mix.wav"), "-codec:a", "libmp3lame", "-qscale:a", "2", str(output / "mix.mp3")], check=True)
    curve_file = output / "duck_curve.f32"
    if curve_file.exists():
        curve = np.frombuffer(curve_file.read_bytes(), dtype="<f4")
        if len(curve) == len(mix):
            _write_wav(output / "mix_ducked.wav", mix * curve)
    measured_i, measured_tp = _loudness(mix)
    manifest["mastering"]["integrated_lufs"] = measured_i
    manifest["mastering"]["true_peak_dbtp"] = measured_tp
    manifest.setdefault("stem_revisions", []).append({"stem": stem_name, "seed": int(variant_seed), "other_stems_unchanged": True})
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
