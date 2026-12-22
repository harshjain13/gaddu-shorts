"""Hindi voiceover with per-word timings (Microsoft Edge neural voices via edge-tts, free, no key)."""
import asyncio
import json
import os
import subprocess
import time
from pathlib import Path


def _probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


async def _edge(text: str, cfg: dict, out: Path) -> list[dict]:
    import edge_tts

    comm = edge_tts.Communicate(text, cfg["voice"], rate=cfg.get("rate", "+0%"),
                                pitch=cfg.get("pitch", "+0Hz"), boundary="WordBoundary")
    words = []
    with open(out, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({
                    "text": chunk["text"],
                    "start": chunk["offset"] / 1e7,
                    "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                })
    return words


def _espeak(text: str, cfg: dict, out: Path) -> list[dict]:
    """Offline fallback for local testing only (robotic). Word timings are estimated."""
    wav = out.with_suffix(".wav")
    pitch = "35" if cfg.get("pitch", "+0").startswith("-") else "60"
    subprocess.run(["espeak-ng", "-v", "hi", "-s", "165", "-p", pitch, "-w", str(wav), text], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), str(out)], check=True)
    return []


def _estimate_words(text: str, duration: float) -> list[dict]:
    toks = text.split()
    weights = [max(len(t), 2) for t in toks]
    total = sum(weights) or 1
    t, words = 0.05, []
    span = max(duration - 0.1, 0.1)
    for tok, w in zip(toks, weights):
        d = span * w / total
        words.append({"text": tok, "start": t, "end": t + d})
        t += d
    return words


def speak(text: str, cfg: dict, out: Path) -> tuple[float, list[dict]]:
    """Returns (duration_seconds, words[{text,start,end}]) for one line."""
    engine = os.environ.get("TTS_ENGINE", "edge")
    words = []
    if engine == "edge":
        for attempt in range(5):
            try:
                words = asyncio.run(_edge(text, cfg, out))
                break
            except Exception:
                if attempt == 1 and cfg.get("voice", "").startswith("en-") and cfg.get("voice") != "en-US-GuyNeural":
                    cfg = dict(cfg, voice="en-US-GuyNeural")  # fallback if the chosen voice is unavailable
                if attempt == 4:
                    raise
                time.sleep(5 * 2 ** attempt)
    else:
        words = _espeak(text, cfg, out)
    dur = _probe_duration(out)
    if not words:
        words = _estimate_words(text, dur)
    return dur, words
