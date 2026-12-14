"""Copyright-free background beat, synthesised fresh for every episode (no licensing or Content ID risk).
If assets/music/ contains your own royalty-free tracks (.mp3/.wav), one of those is used instead."""
import random
import wave
from pathlib import Path

import numpy as np

SR = 44100


def _env(n, attack=0.002, decay=0.15):
    t = np.arange(n) / SR
    a = np.minimum(t / attack, 1.0)
    return a * np.exp(-t / decay)


def _kick(n):
    t = np.arange(n) / SR
    f = 120 * np.exp(-t * 18) + 45
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.18)


def _dhol(n, f0):
    t = np.arange(n) / SR
    f = f0 * (1 + 0.6 * np.exp(-t * 30))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.12)


def _noise(n, decay):
    return np.random.uniform(-1, 1, n) * _env(n, 0.001, decay)


def _pluck(n, freq):
    t = np.arange(n) / SR
    tone = np.sign(np.sin(2 * np.pi * freq * t)) * 0.5 + np.sin(2 * np.pi * freq * 2 * t) * 0.3
    return tone * _env(n, 0.003, 0.09)


def synth_beat(seconds: float, out: Path, seed: int | None = None) -> Path:
    rng = random.Random(seed)
    np.random.seed(rng.randint(0, 2**31 - 1))
    bpm = rng.choice([96, 100, 104, 110, 116])
    root = rng.choice([110.0, 116.5, 123.5, 130.8])  # A2..C3
    scale = [0, 3, 5, 7, 10, 12]  # minor pentatonic, the classic "mischief" sound
    riff = [rng.choice(scale) for _ in range(8)]
    step = 60 / bpm / 2  # eighth notes
    total = int(seconds * SR) + SR
    mix = np.zeros(total)
    i = 0
    while True:
        pos = int(i * step * SR)
        if pos >= total - SR // 2:
            break
        n = int(0.4 * SR)
        seg = slice(pos, pos + n)
        beat = i % 8
        if beat in (0, 4):
            mix[seg] += 0.9 * _kick(n)
        if beat in (2, 6):
            mix[seg] += 0.35 * _noise(n, 0.07) + 0.4 * _dhol(n, 220)
        if beat in (3, 7) and rng.random() < 0.7:
            mix[seg] += 0.45 * _dhol(n, 160)
        mix[seg] += 0.08 * _noise(n, 0.02)  # hi-hat
        semis = riff[i % 8] + (12 if (i // 16) % 2 and beat == 7 else 0)
        mix[seg] += 0.22 * _pluck(n, root * 2 ** (semis / 12))
        i += 1
    mix = mix[: int(seconds * SR)]
    mix /= max(np.abs(mix).max(), 1e-6)
    fade = int(0.8 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade)
    pcm = (mix * 0.8 * 32767).astype(np.int16)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out


def dark_drone(seconds: float, out: Path, seed: int | None = None, warm: bool = False) -> Path:
    """Slow, dark ambient bed: detuned low drones, wind, and a sparse minor piano-like motif."""
    rng = np.random.default_rng(seed)
    n = int((seconds + 1) * SR)
    t = np.arange(n) / SR
    root = rng.choice([65.41, 73.42, 87.31]) if warm else rng.choice([55.0, 58.27, 61.74, 49.0])
    lfo = 0.5 + 0.5 * np.sin(2 * np.pi * 0.07 * t)
    x = np.zeros(n)
    for mult, g in ((1, 0.5), (1.5, 0.22), (2, 0.18), (2.4, 0.08)):
        f = root * mult
        x += g * (np.sin(2 * np.pi * f * t) + np.sin(2 * np.pi * (f * 1.004) * t + 1.3)) * (0.6 + 0.4 * lfo)
    wind = np.convolve(rng.uniform(-1, 1, n), np.ones(160) / 160, mode="same") * 7
    x += wind * (0.4 + 0.6 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.05 * t + 2))) * (0.25 if warm else 1.0)
    scale = [1, 1.125, 1.26, 1.498, 1.682, 2] if warm else [1, 1.189, 1.335, 1.498, 1.587, 2]
    beat = 1.3 if warm else 2.6
    k = 0.0
    while k < seconds - 1:
        if rng.random() < 0.7:
            f = root * 4 * scale[rng.integers(len(scale))]
            i, m = int(k * SR), int(2.4 * SR)
            tt = np.arange(min(m, n - i)) / SR
            x[i:i + len(tt)] += (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)) * np.exp(-tt * 1.6) * 0.35
        k += beat * rng.choice([1, 1, 0.5, 1.5])
    fade = np.minimum(1, np.minimum(t / 1.5, (t[-1] - t) / 1.5))
    x = x * fade
    x = x / max(np.abs(x).max(), 1e-6) * 0.8
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return out


def pick_music(seconds: float, out: Path, music_dir: Path) -> Path:
    tracks = [p for p in music_dir.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a")] if music_dir.exists() else []
    if tracks:
        return random.choice(tracks)
    return synth_beat(seconds, out)
