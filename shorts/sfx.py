"""Synthesised, copyright-free sound effects (whoosh, boom, pop, ding, scratch, sneeze, boing, crowd)."""
import wave
from pathlib import Path

import numpy as np

SR = 44100


def _env(n, a=0.005, d=0.2):
    t = np.arange(n) / SR
    return np.minimum(t / a, 1) * np.exp(-t / d)


def _lowpass(x, k):
    k = max(int(k), 1)
    return np.convolve(x, np.ones(k) / k, mode="same")


def whoosh():
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    noise = np.random.uniform(-1, 1, n)
    out = np.zeros(n)
    for i, k in enumerate(np.linspace(40, 4, 6)):
        seg = slice(i * n // 6, (i + 1) * n // 6)
        out[seg] = _lowpass(noise, k)[seg]
    return out * np.sin(np.pi * t / t[-1]) ** 2 * 2.5


def boom():
    n = int(0.9 * SR)
    t = np.arange(n) / SR
    f = 90 * np.exp(-t * 6) + 35
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.002, 0.35)
            + 0.4 * _lowpass(np.random.uniform(-1, 1, n), 12) * _env(n, 0.001, 0.12))


def pop():
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    f = 900 * np.exp(-t * 40) + 300
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.03)


def ding():
    n = int(0.9 * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * 1320 * t) + 0.5 * np.sin(2 * np.pi * 2640 * t)) * _env(n, 0.002, 0.3) * 0.6


def scratch():
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    f = 300 + 900 * np.sin(2 * np.pi * 3 * t) ** 2
    return (np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.3 + _lowpass(np.random.uniform(-1, 1, n), 3) * 0.5) * _env(n, 0.002, 0.25)


def boing():
    n = int(0.6 * SR)
    t = np.arange(n) / SR
    f = 220 + 140 * np.sin(2 * np.pi * 9 * t) * np.exp(-t * 3)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.003, 0.3)


def sneeze():
    n1, n2 = int(0.35 * SR), int(0.35 * SR)
    t1 = np.arange(n1) / SR
    ah = np.sin(2 * np.pi * np.cumsum(180 + 140 * t1 / t1[-1]) / SR) * np.linspace(0, 0.6, n1)
    choo = _lowpass(np.random.uniform(-1, 1, n2), 2) * _env(n2, 0.002, 0.12) * 1.4
    return np.concatenate([ah, choo])


def crowd():
    n = int(1.2 * SR)
    t = np.arange(n) / SR
    x = _lowpass(np.random.uniform(-1, 1, n), 25) * 3
    return x * np.sin(np.pi * t / t[-1])


FX = {"whoosh": whoosh, "boom": boom, "pop": pop, "ding": ding, "scratch": scratch, "boing": boing,
      "sneeze": sneeze, "crowd": crowd}


def write(name: str, out: Path) -> Path | None:
    if name not in FX:
        return None
    x = FX[name]()
    x = x / max(np.abs(x).max(), 1e-6) * 0.9
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return out
