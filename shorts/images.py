"""Scene images via Cloudflare Workers AI (FLUX.2 klein), using a reference image so the character stays consistent."""
import base64
import os
import random
import re
import time
from pathlib import Path

import requests

MODEL = os.environ.get("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-2-klein-4b")
W, H = 768, 1344  # ~9:16, upscaled to 1080x1920 at render time


def _run(prompt: str, width: int, height: int, ref: Path | None, seed: int) -> bytes:
    raw = os.environ["CF_ACCOUNT_ID"].strip()
    m = re.search(r"[0-9a-f]{32}", raw)  # tolerate a pasted dashboard URL
    acct, token = (m.group(0) if m else raw), os.environ["CF_API_TOKEN"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{MODEL}"
    fields = {
        "prompt": (None, prompt[:2000]),
        "width": (None, str(width)),
        "height": (None, str(height)),
        "seed": (None, str(seed)),
    }
    if ref is not None and ref.exists():
        b = ref.read_bytes()
        mime = "image/png" if b[:4] == b"\x89PNG" else "image/jpeg"
        fields["input_image_0"] = ("ref." + mime.split("/")[1], b, mime)
    last = None
    for attempt in range(4):
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"}, files=fields, timeout=180)
        if r.status_code == 200:
            data = r.json()
            img = (data.get("result") or {}).get("image") or data.get("image")
            if img:
                return base64.b64decode(img)
            last = f"no image in response: {str(data)[:300]}"
        else:
            last = f"{r.status_code} {r.text[:300]}"
            if r.status_code in (400, 401, 403, 404):
                hint = " (check CF_ACCOUNT_ID: it must be the 32-character Account ID)" if r.status_code == 404 else ""
                raise RuntimeError(f"Cloudflare image generation failed: {last}{hint}")
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Cloudflare image generation failed: {last}")


def ensure_reference(character: dict, path: Path) -> Path:
    """Create the character reference sheet once (<512px, as the API requires); it is committed and reused."""
    if path.exists():
        return path
    prompt = (
        f"Character reference portrait: {character['look']}. Full body, front view, plain light studio "
        f"background, friendly confident pose. {character['style']}"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_run(prompt, 448, 448, None, seed=7))
    return path


def scene_image(character: dict, scene_prompt: str, ref: Path, out: Path) -> Path:
    prompt = (
        f"The donkey character from the reference image ({character['look']}). Scene: {scene_prompt}. "
        f"{character['style']}. No text, no letters, no watermark."
    )
    out.write_bytes(_run(prompt, W, H, ref, seed=random.randint(1, 2**31 - 1)))
    return out
