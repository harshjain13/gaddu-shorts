"""Writes one blocky-3D episode: an absurd 'in this place, one weird rule' story as a shot list."""
import json
import os
import re

import requests

from shorts.writer import API, _pick_model

ACTIONS = ["idle", "talk", "walk_to", "run_to", "jump", "shocked", "cheer", "laugh", "dance", "sneeze", "fall",
           "angry", "facepalm", "cry", "point", "spin", "fly", "sit", "bow", "type"]
CAMERAS = ["wide", "medium", "closeup", "low_angle", "top", "two_shot"]
SETS = ["office", "classroom", "street", "home", "gym", "restaurant"]
COLORS = ["red", "blue", "navy", "green", "yellow", "orange", "purple", "pink", "white", "black", "grey", "brown",
          "teal", "maroon", "gold"]
SFX = ["none", "whoosh", "boom", "pop", "ding", "scratch", "boing", "sneeze", "crowd"]

PROMPT = """You write viral absurd-comedy YouTube Shorts / Instagram Reels for Indian audiences, animated with simple
BLOCKY 3D characters (cube heads, cube bodies). Format that goes viral: "Is office/school/ghar mein sirf ek rule hai: ..."
- one ridiculous rule or situation, taken completely seriously, escalating fast, with a twist ending.

Example premise styles (do NOT reuse these exact ones): the loudest sneeze gets promoted; whoever yawns first pays
for everyone's chai; the slowest typer becomes CEO; in this gym you lift the trainer, not the weights.

RECENT EPISODES (do NOT repeat these premises or jokes):
{recent}

Write ONE new episode. Requirements:
- 6-9 shots, total spoken narration 45-75 words (about 20-30 seconds). Fast and punchy.
- Narration by one storyteller voice, in casual Hinglish (Roman script), e.g. "Is office mein sirf ek rule hai: ..."
- Shot 1 states the rule (the hook). Middle shots escalate. Last shot is a twist/punchline that makes people comment.
- For every shot also give "line_hi": the SAME words transliterated into Devanagari, word-for-word, with exactly
  the same number of words as "line" (this is only for the text-to-speech voice).
- "highlight": one word from that shot's line to show in yellow (the funniest/most important word).
- Characters: 1-4 named characters (Indian first names, ids lowercase), plus 0-6 background "extras".
  Allowed colours: {colors}. hat: none|hardhat|cap|crown|tophat. hair: black|brown|none.
- Each shot: camera one of {cameras}; focus = a character id; actions = list of {{char, action, target?}} where
  action is one of {actions} and target (for walk_to/run_to/point) is another character id;
  "talking": id of the character whose mouth moves (or null); "crowd": what extras do (idle|type|shocked|cheer|laugh|dance);
  "sfx": one of {sfx}; "shake": true for big moments (max 2 shots).
- Use the set that fits: one of {sets}.
- Keep it wholesome and silly: no politics, religion, caste, real people/brands, violence or anything mean-spirited.

Return ONLY JSON:
{{
  "job": "short English label of the premise",
  "sticker_text": "2-4 word title card in English CAPS, e.g. 'LOUDEST SNEEZE WINS'",
  "yt_title": "Hinglish title, max 70 chars, funny, ends with #shorts",
  "description": "2 short Hinglish lines + 3-5 hashtags",
  "tags": ["8-12 tags"],
  "set": "office",
  "extras": 5,
  "characters": [{{"id": "rohan", "shirt": "orange", "pants": "navy", "hat": "hardhat", "hair": "black", "tie": false, "glasses": false}}],
  "shots": [{{"line": "Is office mein sirf ek rule hai:", "line_hi": "इस ऑफिस में सिर्फ एक रूल है:", "highlight": "rule",
             "camera": "wide", "focus": "rohan", "actions": [{{"char": "rohan", "action": "type"}}], "talking": null,
             "crowd": "type", "sfx": "whoosh", "shake": false}}]
}}
"""


def write_story(recent: list[str]) -> dict:
    key = os.environ["GEMINI_API_KEY"]
    model = _pick_model(key)
    prompt = PROMPT.format(recent="\n".join(f"- {r}" for r in recent[-60:]) or "- (none yet)",
                           colors=", ".join(COLORS), cameras="|".join(CAMERAS), actions="|".join(ACTIONS),
                           sfx="|".join(SFX), sets="|".join(SETS))
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 1.05, "responseMimeType": "application/json"}}
    err = None
    for _ in range(3):
        r = requests.post(f"{API}/models/{model}:generateContent", params={"key": key}, json=body, timeout=120)
        if r.status_code != 200:
            err = f"{r.status_code} {r.text[:300]}"
            continue
        try:
            ep = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            clean(ep)
            ep["_model"] = model
            return ep
        except Exception as e:
            err = repr(e)
    raise RuntimeError(f"story generation failed: {err}")


def clean(ep: dict) -> None:
    for k in ("job", "sticker_text", "yt_title", "description", "shots", "characters"):
        if not ep.get(k):
            raise ValueError(f"missing {k}")
    ep["set"] = ep.get("set") if ep.get("set") in SETS else "office"
    ep["extras"] = max(0, min(int(ep.get("extras", 4) or 0), 6))
    ids = []
    for c in ep["characters"][:4]:
        c["id"] = re.sub(r"[^a-z0-9_]", "", str(c.get("id", "")).lower()) or f"c{len(ids)}"
        for f, d in (("shirt", "blue"), ("pants", "navy")):
            c[f] = c.get(f) if c.get(f) in COLORS else d
        c["hat"] = c.get("hat") if c.get("hat") in ("none", "hardhat", "cap", "crown", "tophat") else "none"
        c["hair"] = c.get("hair") if c.get("hair") in ("black", "brown", "none") else "black"
        c["skin"] = "skin_yellow"
        ids.append(c["id"])
    ep["characters"] = ep["characters"][:4]
    shots = []
    for s in ep["shots"][:10]:
        if not s.get("line"):
            continue
        s["camera"] = s.get("camera") if s.get("camera") in CAMERAS else "medium"
        s["focus"] = s.get("focus") if s.get("focus") in ids else ids[0]
        s["talking"] = s.get("talking") if s.get("talking") in ids else None
        s["actions"] = [a for a in (s.get("actions") or []) if isinstance(a, dict) and a.get("char") in ids
                        and a.get("action") in ACTIONS]
        s["crowd"] = s.get("crowd") if s.get("crowd") in ("idle", "type", "shocked", "cheer", "laugh", "dance") else "idle"
        s["sfx"] = s.get("sfx") if s.get("sfx") in SFX else "none"
        s["shake"] = bool(s.get("shake"))
        s["line_hi"] = s.get("line_hi") or s["line"]
        words = s["line"].split()
        hl = str(s.get("highlight", "")).strip(" ,.!?:").lower()
        s["highlight"] = hl if any(w.strip(" ,.!?:").lower() == hl for w in words) else ""
        shots.append(s)
    if len(shots) < 4:
        raise ValueError("too few shots")
    ep["shots"] = shots
    if "#shorts" not in ep["yt_title"].lower():
        ep["yt_title"] = ep["yt_title"][:90] + " #shorts"
    ep["yt_title"] = ep["yt_title"][:100]
    ep["sticker_text"] = ep["sticker_text"].upper()[:28]
