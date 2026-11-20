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
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 48_000
STEM_NAMES = ("drums", "bass", "harmony", "melody")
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
)
DEFAULT_STYLE = Style("optimistic", 106, False, "keys", "bell")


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
        return (env * attack).astype(np.float32)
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
    return signal.astype(np.float32)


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
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0", "-c:a", "pcm_s24le", str(path)]
    result = subprocess.run(command, input=np.asarray(samples, dtype="<f4").tobytes(), capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))


def _loudness(samples: np.ndarray) -> tuple[float, float]:
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0", "-af", "loudnorm=I=-16:TP=-1:LRA=11:print_format=json", "-f", "null", "-"]
    result = subprocess.run(command, input=np.asarray(samples, dtype="<f4").tobytes(), capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    output = result.stderr.decode(errors="replace")
    match = re.search(r'\{\s*"input_i".*?\}', output, re.S)
    if not match:
        raise RuntimeError("FFmpeg did not report integrated loudness")
    values = json.loads(match.group())
    return float(values["input_i"]), float(values["input_tp"])


def _master(stems: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    raw_mix = sum(stems.values())
    peak = max(float(np.max(np.abs(raw_mix))), 1e-9)
    x = raw_mix / peak
    best = None
    for drive in (0.7, 1.0, 1.5, 2.5, 4.0, 6.0, 9.0):
        y = np.tanh(x * drive) / np.tanh(drive)
        measured_i, measured_tp = _loudness(y)
        gain_db = -16.0 - measured_i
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
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", source, "-t", str(duration), "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1"]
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
    if re.search(r"\b(vocal|lyrics|sing|singer|rap)\b", prompt, re.I):
        warnings.append("Vocals requested; instrumental-only output was produced.")
    if re.search(r"\b(in the style of|sound like|copy|same as)\b", prompt, re.I):
        warnings.append("Reference to another work or artist was ignored; output is original.")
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
    if request.get("loopable"):
        bars = max(1, round(duration * bpm / 240))
        bpm = bars * 240 / duration
        warnings.append("Tempo adjusted to put a full bar at the loop boundary.")
    beat_s = 60 / bpm
    length = round(duration * SAMPLE_RATE)
    stems = {name: np.zeros(length, dtype=np.float32) for name in STEM_NAMES}
    roots = (48, 45, 41, 43) if style.minor else (48, 43, 45, 41)
    scale = MINOR if style.minor else MAJOR
    beat_count = math.ceil(duration / beat_s)
    for beat in range(beat_count):
        t = beat * beat_s
        if t >= duration:
            break
        bar, beat_in_bar = divmod(beat, 4)
        root = roots[bar % len(roots)]
        section_style = _style_at(sections, t)
        energy = 0.60 if section_style.name == "calm" else 0.78 if section_style.name in ("lofi", "acoustic") else 1.0
        if beat_in_bar in (0, 2):
            _place(stems["drums"], _drum("kick", rng) * energy * 0.33, t)
        if beat_in_bar in (1, 3):
            _place(stems["drums"], _drum("snare", rng) * energy * 0.27, t)
        for subdivision in (0, 0.5):
            _place(stems["drums"], _drum("hat", rng) * energy * 0.45, t + subdivision * beat_s)
        bass_note = root - 12 if beat_in_bar in (0, 1) else root - 5
        _place(stems["bass"], _note(bass_note, min(beat_s * 0.85, duration - t), "bass", 0.16 * energy), t)
        if beat_in_bar == 0:
            chord = (root, root + scale[2], root + scale[4])
            for pitch in chord:
                _place(stems["harmony"], _note(pitch + 12, min(beat_s * 3.8, duration - t), section_style.harmony_patch, 0.075 * energy), t)
        if beat_in_bar in (0, 2, 3) and section_style.name != "calm":
            pitch = root + 12 + scale[int(rng.integers(0, len(scale)))]
            _place(stems["melody"], _note(pitch, min(beat_s * (0.55 if beat_in_bar == 3 else 0.85), duration - t), section_style.melody_patch, 0.09 * energy), t)
        elif beat_in_bar == 0:
            _place(stems["melody"], _note(root + 12 + scale[4], min(beat_s * 1.8, duration - t), "bell", 0.07), t)
    if request.get("loopable"):
        overlap = min(round(SAMPLE_RATE * 0.16), length // 8)
        for audio in stems.values():
            start = audio[:overlap].copy()
            fade = np.linspace(0, 1, overlap, dtype=np.float32)
            audio[-overlap:] = audio[-overlap:] * (1 - fade) + start * fade
    else:
        fade_length = min(round(SAMPLE_RATE * 0.7), length // 8)
        fade = np.linspace(1, 0, fade_length, dtype=np.float32)
        for audio in stems.values():
            audio[-fade_length:] *= fade
    stems, mastering = _master(stems)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    for name, audio in stems.items():
        path = output / "stems" / f"{name}.wav"
        path.parent.mkdir(exist_ok=True)
        _write_wav(path, audio)
    mix = sum(stems.values())
    _write_wav(output / "mix.wav", mix)
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(output / "mix.wav"), "-codec:a", "libmp3lame", "-qscale:a", "2", str(output / "mix.mp3")], check=True)
    ducking = None
    if request.get("narration_url"):
        narration = _load_narration(str(request["narration_url"]), duration)
        curve, points = _duck_curve(narration)
        _write_wav(output / "mix_ducked.wav", mix * curve)
        ducking = {"attenuation_db": 11, "curve": points}
    manifest = {
        "engine": "IncuBrix candidate original symbolic composer v0.1.0",
        "prompt": prompt,
        "style": style.name,
        "seed": seed,
        "duration_s": duration,
        "sample_rate": SAMPLE_RATE,
        "channels": 1,
        "tempo_bpm": round(bpm, 5),
        "key": "C minor" if style.minor else "C major",
        "sections": sections,
        "beat_times_s": [round(i * beat_s, 4) for i in range(beat_count) if i * beat_s < duration],
        "bar_times_s": [round(i * 4 * beat_s, 4) for i in range(math.ceil(beat_count / 4)) if i * 4 * beat_s < duration],
        "stems": [{"name": name, "file": f"stems/{name}.wav", "gain": 1.0, "production": "Original note events and sample-free synthesis"} for name in STEM_NAMES],
        "mix": "mix.wav",
        "mix_mp3": "mix.mp3",
        "ducking": ducking,
        "mastering": mastering,
        "loopable": bool(request.get("loopable")),
        "providers": [{"name": "local symbolic composer", "version": "0.1.0", "cost_inr": 0}],
        "rights": {"samples_used": False, "preexisting_music_used": False, "commercial_use": True, "ai_generated": True},
        "cost_estimate_inr": 0,
        "render_seconds": round(time.perf_counter() - started, 3),
        "warnings": warnings,
    }
    (output / "music_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
