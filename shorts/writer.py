"""Writes one episode (script, scene image prompts, YouTube metadata) with Gemini."""
import json
import os
import re
import time

import requests

API = "https://generativelanguage.googleapis.com/v1beta"


def _get_models(key: str) -> list[dict]:
    for attempt in range(4):
        try:
            r = requests.get(f"{API}/models", params={"key": key, "pageSize": 200}, timeout=30)
            if r.status_code == 200:
                return r.json().get("models", [])
            err = str(r.status_code)
        except requests.RequestException as e:
            err = type(e).__name__  # the full message would include the key
        time.sleep(5 * 3 ** attempt)
    raise RuntimeError(f"Gemini model list failed: {err}")


def _models(key: str) -> list[str]:
    """Non-lite text 'flash' models the key can use, best first: GEMINI_MODEL if set, then the newest."""
    cands = []
    for m in _get_models(key):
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
    names = [name for *_, name in sorted(cands, reverse=True)]
    if os.environ.get("GEMINI_MODEL"):
        names = [os.environ["GEMINI_MODEL"]] + [n for n in names if n != os.environ["GEMINI_MODEL"]]
    if not names:
        raise RuntimeError("No Gemini flash model available for this key; set GEMINI_MODEL")
    return names


def _pick_model(key: str) -> str:
    return _models(key)[0]


def gemini_json(prompt: str, models: list[str], temperature: float = 0.8, thinking: int = 1500) -> tuple[dict, str]:
    """Asks Gemini for a JSON object and returns it with the model that answered. Waits out overloads and timeouts,
    and moves on to the next model when one keeps failing."""
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json",
                                 "thinkingConfig": {"thinkingBudget": thinking}}}
    err = None
    for attempt, wait in enumerate((5, 20, 45, 90, 0)):
        model = models[min(attempt // 2, len(models) - 1)]
        try:
            r = requests.post(f"{API}/models/{model}:generateContent", params={"key": os.environ["GEMINI_API_KEY"]},
                              json=body, timeout=240)
            if r.status_code == 200:
                out = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                if isinstance(out, dict):
                    return out, model
                err = "not a JSON object"
            else:
                err = f"{r.status_code} {r.text[:200]}"
                if r.status_code == 400 and "thinking" in r.text.lower():
                    body["generationConfig"].pop("thinkingConfig", None)
        except requests.RequestException as e:
            err = type(e).__name__  # the full message would include the key
        except (ValueError, KeyError, IndexError, TypeError) as e:
            err = f"bad answer: {e!r}"[:200]
        print(f"  Gemini {model}: {err}", flush=True)
        time.sleep(wait)
    raise RuntimeError(f"Gemini kept failing: {err}")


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
