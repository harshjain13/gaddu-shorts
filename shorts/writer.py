"""Writes one episode (script, scene image prompts, YouTube metadata) with Gemini."""
import json
import os
import re

import requests

API = "https://generativelanguage.googleapis.com/v1beta"


def _pick_model(key: str) -> str:
    """Use GEMINI_MODEL if set, else the newest non-lite text 'flash' model the key can use."""
    if os.environ.get("GEMINI_MODEL"):
        return os.environ["GEMINI_MODEL"]
    r = requests.get(f"{API}/models", params={"key": key, "pageSize": 200}, timeout=30)
    r.raise_for_status()
    cands = []
    for m in r.json().get("models", []):
        name = m["name"].split("/")[-1]
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        if not re.match(r"gemini-[\d.]+-flash", name):
            continue
        if any(x in name for x in ("lite", "image", "tts", "audio", "live", "thinking", "exp")):
            continue
        ver = tuple(int(p) for p in re.findall(r"\d+", name.split("-flash")[0]))
        preview = "preview" in name
        cands.append((not preview, ver, name))
    if not cands:
        raise RuntimeError("No Gemini flash model available for this key; set GEMINI_MODEL")
    cands.sort()
    return cands[-1][2]


PROMPT = """You write viral, absurd, desi-comedy YouTube Shorts starring an ORIGINAL recurring AI character.

CHARACTER
Name: {name}
Look (for image prompts): {look}
Personality & world: {personality}
Catchphrase: "{catchphrase}"
Language: {language}
Rules:
{rules}

RECENT EPISODES (do NOT repeat these jobs/situations or their jokes):
{recent}

Write ONE new episode, 35-50 seconds when spoken. Structure:
1. Hook in the first line (a crazy situation, said in under 2 seconds).
2. 5-7 scenes that escalate, each funnier than the last, with one big visual gag each.
3. A twist or punchline ending that makes people rewatch or comment.

Speakers: "gaddu" (main character, first person, swaggering), "narrator" (short dramatic setup lines), "chhotu" (tiny goat sidekick, 1-2 short squeaky lines max).
Each scene line must be short and punchy (max ~18 words), written in Devanagari Hindi (English words like "billionaire", "VIP" may stay in Devanagari transliteration).

For every scene give an image prompt in ENGLISH that describes ONE vivid, absurd, funny moment with the character's full look repeated, the setting, the action and the expression. Indian settings and props. No text or letters in the image.

Return ONLY JSON in exactly this shape:
{{
  "job": "short English label of the job/situation, e.g. 'traffic police'",
  "episode_title_hi": "Devanagari banner text for the top of the video, max 5 words, e.g. 'सेठ गड्डू बने ट्रैफिक पुलिस'",
  "yt_title": "YouTube title, Hinglish in Roman script, max 70 chars, funny, ends with #shorts",
  "description": "2-3 line Hinglish description with 3-5 hashtags",
  "tags": ["8-12 tags"],
  "scenes": [
    {{"speaker": "narrator|gaddu|chhotu", "line": "Devanagari line", "image_prompt": "English prompt", "motion": "zoom_in|zoom_out|pan_left|pan_right|shake"}}
  ]
}}
"""


def write_episode(character: dict, recent: list[str]) -> dict:
    key = os.environ["GEMINI_API_KEY"]
    model = _pick_model(key)
    prompt = PROMPT.format(
        name=character["name"],
        look=character["look"],
        personality=character["personality"],
        catchphrase=character["catchphrase"],
        language=character["language"],
        rules="\n".join(f"- {r}" for r in character["rules"]),
        recent="\n".join(f"- {r}" for r in recent[-40:]) or "- (none yet, this is episode 1)",
    )
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 1.1, "responseMimeType": "application/json"},
    }
    last_err = None
    for _ in range(3):
        r = requests.post(f"{API}/models/{model}:generateContent", params={"key": key}, json=body, timeout=120)
        if r.status_code != 200:
            last_err = f"{r.status_code} {r.text[:300]}"
            continue
        try:
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            ep = json.loads(text)
            _validate(ep)
            ep["_model"] = model
            return ep
        except Exception as e:  # malformed output: retry
            last_err = repr(e)
    raise RuntimeError(f"Gemini episode generation failed: {last_err}")


def _validate(ep: dict) -> None:
    for k in ("job", "episode_title_hi", "yt_title", "description", "tags", "scenes"):
        if k not in ep:
            raise ValueError(f"missing {k}")
    if not 4 <= len(ep["scenes"]) <= 9:
        raise ValueError("bad scene count")
    for s in ep["scenes"]:
        if not s.get("line") or not s.get("image_prompt"):
            raise ValueError("scene missing line or image_prompt")
        s.setdefault("speaker", "gaddu")
        s.setdefault("motion", "zoom_in")
    if "#shorts" not in ep["yt_title"].lower():
        ep["yt_title"] = (ep["yt_title"][:90] + " #shorts").strip()
    ep["yt_title"] = ep["yt_title"][:100]
