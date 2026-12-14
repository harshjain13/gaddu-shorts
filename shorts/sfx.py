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


def rumble():
    n = int(2.2 * SR)
    t = np.arange(n) / SR
    x = _lowpass(np.random.uniform(-1, 1, n), 220) * 6 + np.sin(2 * np.pi * 38 * t) * 0.6
    return x * np.sin(np.pi * t / t[-1]) ** 1.5


def heartbeat():
    out = []
    for _ in range(3):
        for gap, g in ((0.22, 1.0), (0.62, 0.7)):
            n = int(gap * SR)
            t = np.arange(n) / SR
            out.append(np.sin(2 * np.pi * (55 * np.exp(-t * 8) + 40) * t) * _env(n, 0.003, 0.07) * g)
    return np.concatenate(out)


def creak():
    n = int(1.1 * SR)
    t = np.arange(n) / SR
    f = 140 + 60 * np.sin(2 * np.pi * 0.9 * t) + 25 * np.sin(2 * np.pi * 7 * t)
    saw = 2 * ((np.cumsum(f) / SR) % 1.0) - 1
    grit = (np.random.uniform(0, 1, n) < 0.02) * 1.0
    return (_lowpass(saw, 6) * 0.7 + _lowpass(grit, 4) * 0.6) * np.sin(np.pi * t / t[-1])


def sting():
    n = int(2.0 * SR)
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * t + i) for i, f in enumerate((233.1, 246.9, 349.2, 466.2, 493.9)))
    hit = np.sin(2 * np.pi * (60 * np.exp(-t * 5) + 32) * t) * 1.5
    return (x * 0.35 + hit) * _env(n, 0.004, 0.7)


def knock():
    out = []
    for gap in (0.32, 0.32, 0.6):
        n = int(gap * SR)
        t = np.arange(n) / SR
        out.append((np.sin(2 * np.pi * 110 * t) + _lowpass(np.random.uniform(-1, 1, n), 6) * 0.7) * _env(n, 0.001, 0.03))
    return np.concatenate(out)


def static():
    n = int(0.9 * SR)
    t = np.arange(n) / SR
    x = np.random.uniform(-1, 1, n) * (np.random.uniform(0, 1, n // 400 + 1).repeat(400)[:n] > 0.35)
    return x * 0.6 * np.sin(np.pi * t / t[-1])


FX = {"rumble": rumble, "heartbeat": heartbeat, "creak": creak, "sting": sting, "knock": knock, "static": static,
      "whoosh": whoosh, "boom": boom, "pop": pop, "ding": ding, "scratch": scratch, "boing": boing,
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
