"""Writes one cinematic mystery episode (PurpleHat-style): a first-person creepy/mysterious story with a hook,
rising dread and a twist ending, as a shot list for the blocky 3D engine in cinema mode."""
import json
import os
import re

import requests

from shorts.writer import API, _pick_model

SETS = {
    "town": "a bright, sunny, colourful town square: shops with signs (you name them) around a tall clock tower, "
            "lots of townspeople. Use this for heartwarming and funny stories",
    "grand_hall": "a giant dark concrete hall with two huge green doors, a crowd of people waiting in front of them",
    "corridor": "a long, narrow concrete corridor with flickering ceiling lamps and a red door at the very end",
    "forest": "a foggy forest at night, a dirt path leading to a small cabin with one glowing window",
    "shore": "a foggy grey shore, a wooden pier stretching into dark water towards a lighthouse",
    "school_hall": "a school hallway at night with blue lockers, students standing in it, a classroom door at the end",
    "backrooms": "endless empty yellow rooms with buzzing ceiling lights and one black doorway",
}
CAMERAS = ["establishing", "behind", "face", "closeup", "landmark", "crowd", "top", "pov", "wide"]
ACTIONS = ["idle", "freeze", "walk_forward", "run_away", "look_around", "turn_back", "crouch", "reach", "knock",
           "point", "shocked", "talk", "fall", "sit", "cry"]
CROWD = ["still", "murmur", "turn", "face_away", "panic", "kneel", "walk"]
EVENTS = ["doors_open", "glow", "glow_off", "lights_flicker", "lights_out", "lights_on", "figure", "figure_close",
          "figure_gone", "crowd_vanish"]
SFX = ["none", "rumble", "heartbeat", "creak", "sting", "whoosh", "boom", "knock", "static"]
CROWD_SETS = ("grand_hall", "school_hall", "town")
TONES = {
    "mystery": "MYSTERY: creepy-mysterious, quiet rising dread, a chilling or mind-bending twist. Use a dark place.",
    "heartwarming": "HEARTWARMING: a sweet, slightly magical story (like a fairy tale or a strange town tradition) "
                    "with an emotional twist that makes people say 'part 2?'. Use the town.",
    "funny": "DESI FUNNY: a relatable Indian everyday situation told totally seriously as an epic legend "
             "(e.g. the friend who never bathes in winter is secretly saving the planet), with an absurd twist. "
             "Use the town or any place that fits.",
}

PROMPT = """You write viral, cinematic STORY YouTube Shorts for Indian viewers, animated with simple blocky
Roblox-like 3D characters. The style: one calm narrator tells a short first-person story ("main", "hum", "mere") about
a place with one strange rule, tradition or mystery. Like the hugely popular "Roblox story" Shorts: a hook in the
first line, a world that feels real, a reveal, and a twist ending that makes people rewatch and comment.

THIS EPISODE'S TONE: {tone}

Available places (pick ONE that fits your story):
{sets}

RECENT EPISODES (do NOT repeat these premises):
{recent}

Write ONE new episode. Requirements:
- 9-13 shots. Total narration 80-115 words (about 32-42 seconds). Short sentences. Each shot is one line.
- Narration in natural, casual Hinglish (Roman script), first person, calm storyteller voice (even funny stories
  are told with a straight face).
  e.g. "Hamare school mein ek darwaza tha... jo kabhi nahi khulta tha."
- Shot 1 = the HOOK: one strange fact that makes people stop scrolling. Shots 2-4 set the rule/mystery.
  Middle shots build dread with small specific details. Second-last shot = the reveal.
  Last shot = a twist line (short, chilling or bittersweet) that recontextualises everything.
- Safe for all ages: no gore, no violence, no death of real people, no religion, no gods,
  no ghosts named after real legends, no politics, no real brands or places. Original story only.
- For every shot give "line_hi": the SAME words in Devanagari, word-for-word, with exactly the same number of
  words as "line" (only used for the text-to-speech voice).
- "highlight": ONE word of that line to colour yellow (the key word).
- Characters: "me" (the narrator, always present) plus at most 2 others (ids lowercase, e.g. "dost", "guard").
  Each: shirt and pants as hex colours (muted, realistic: greys, navy, black, brown, beige, dark green),
  hair as hex colour or "none", facing "away" (looking at the place) or "camera".
- Per shot:
  "camera": one of {cameras}
     establishing=big wide view of the place, behind=over the shoulder of focus looking ahead,
     face=slow push-in on focus's face, closeup=tight on face, landmark=looking up at the door/cabin/lighthouse,
     crowd=slide past the crowd (only {crowd_sets}), top=overhead, pov=what focus sees, wide=general.
  "focus": a character id. "actions": list of {{"char": id, "action": one of {actions}}}.
  "crowd": one of {crowd} (what everyone in the crowd does; "turn" = everyone slowly turns to stare at camera).
  "events": list, any of {events} (doors_open/glow = the place's door or light opens/turns on;
     figure = a tall dark shape with glowing eyes appears far away; figure_close = right behind focus).
     Use events sparingly: most shots have none. Save figure/lights_out/doors_open for the big moments.
  "sfx": one of {sfx}. "shake": true only for the 1-2 biggest moments.
- The picture must MATCH the words: whenever a line describes something happening (someone walks, the crowd turns,
  lights flicker, a door opens, a figure appears), set that shot's actions/crowd/events so it is shown on screen.
  Don't describe things the engine can't show (faces changing, objects morphing); imply them instead.
- Vary the cameras: start with establishing, use behind/face/landmark a lot, never the same camera twice in a row.

Return ONLY JSON:
{{
  "job": "short English label of the premise",
  "yt_title": "2-4 word mysterious English title + one emoji, e.g. 'The Last Door 🚪', ending with #shorts",
  "description": "1-2 short Hinglish lines asking viewers their theory + 3-5 hashtags",
  "tags": ["8-12 tags"],
  "set": "grand_hall",
  "extras": 60,
  "signs": ["3 short shop names in English CAPS for the town, e.g. BAKERY"],
  "characters": [{{"id": "me", "shirt": "#2b2b2b", "pants": "#5d6b7a", "hair": "#1b1b1b", "facing": "away"}}],
  "shots": [{{"line": "Hamare shehar mein ek darwaza hai...", "line_hi": "हमारे शहर में एक दरवाज़ा है...",
             "highlight": "darwaza", "camera": "establishing", "focus": "me", "actions": [], "crowd": "still",
             "events": [], "sfx": "rumble", "shake": false}}]
}}
"""

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def write_mystery(recent: list[str], tone: str = "mystery") -> dict:
    key = os.environ["GEMINI_API_KEY"]
    model = _pick_model(key)
    prompt = PROMPT.format(tone=TONES.get(tone, TONES["mystery"]), sets="\n".join(f"- {k}: {v}" for k, v in SETS.items()),
                           recent="\n".join(f"- {r}" for r in recent[-60:]) or "- (none yet)",
                           cameras="|".join(CAMERAS), actions="|".join(ACTIONS), crowd="|".join(CROWD),
                           events="|".join(EVENTS), sfx="|".join(SFX), crowd_sets=", ".join(CROWD_SETS))
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 1.0, "responseMimeType": "application/json",
                                 "thinkingConfig": {"thinkingBudget": 3000}}}
    err = None
    for _ in range(3):
        try:
            r = requests.post(f"{API}/models/{model}:generateContent", params={"key": key}, json=body, timeout=300)
        except requests.RequestException as e:
            err = repr(e)
            continue
        if r.status_code == 400 and "thinking" in r.text.lower():
            body["generationConfig"].pop("thinkingConfig", None)
            continue
        if r.status_code != 200:
            err = f"{r.status_code} {r.text[:300]}"
            continue
        try:
            ep = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            clean(ep)
            ep["_model"] = model
            ep["tone"] = tone
            return ep
        except Exception as e:
            err = repr(e)
    raise RuntimeError(f"mystery generation failed: {err}")


def clean(ep: dict) -> None:
    for k in ("job", "yt_title", "description", "shots", "characters"):
        if not ep.get(k):
            raise ValueError(f"missing {k}")
    ep["mode"] = "cinema"
    ep["set"] = ep.get("set") if ep.get("set") in SETS else "grand_hall"
    ep["extras"] = max(0, min(int(ep.get("extras", 60) or 0), 100)) if ep["set"] in CROWD_SETS else 0
    if ep["set"] == "school_hall":
        ep["extras"] = min(ep["extras"], 24)
    chars, ids = [], []
    for c in ep["characters"][:3]:
        cid = re.sub(r"[^a-z0-9_]", "", str(c.get("id", "")).lower()) or f"c{len(ids)}"
        if cid in ids:
            continue
        chars.append({"id": cid,
                      "shirt": c.get("shirt") if HEX.match(str(c.get("shirt", ""))) else "#3c4a5c",
                      "pants": c.get("pants") if HEX.match(str(c.get("pants", ""))) else "#1b1b1b",
                      "hair": c.get("hair") if HEX.match(str(c.get("hair", ""))) or c.get("hair") == "none" else "#1b1b1b",
                      "skin": "skin_yellow", "hat": "none",
                      "facing": "camera" if c.get("facing") == "camera" else "away"})
        ids.append(cid)
    if "me" not in ids:
        chars.insert(0, {"id": "me", "shirt": "#2b2b2b", "pants": "#5d6b7a", "hair": "#1b1b1b", "skin": "skin_yellow",
                         "hat": "none", "facing": "away"})
        ids.insert(0, "me")
    ep["characters"] = chars[:3]
    ids = [c["id"] for c in ep["characters"]]
    shots, prev_cam = [], None
    for s in ep["shots"][:14]:
        if not s.get("line"):
            continue
        cam = s.get("camera") if s.get("camera") in CAMERAS else "behind"
        if cam == "crowd" and ep["set"] not in CROWD_SETS:
            cam = "wide"
        if cam == prev_cam:
            cam = "face" if cam != "face" else "behind"
        prev_cam = cam
        s["camera"] = cam
        s["focus"] = s.get("focus") if s.get("focus") in ids else "me"
        s["actions"] = [a for a in (s.get("actions") or []) if isinstance(a, dict) and a.get("char") in ids
                        and a.get("action") in ACTIONS]
        s["crowd"] = s.get("crowd") if s.get("crowd") in CROWD else "still"
        s["events"] = [e for e in (s.get("events") or []) if e in EVENTS]
        s["sfx"] = s.get("sfx") if s.get("sfx") in SFX else "none"
        s["shake"] = bool(s.get("shake"))
        s["talking"] = None
        s["line_hi"] = s.get("line_hi") or s["line"]
        words = s["line"].split()
        hl = str(s.get("highlight", "")).strip(" ,.!?:…").lower()
        s["highlight"] = hl if any(w.strip(" ,.!?:…").lower() == hl for w in words) else ""
        shots.append(s)
    if len(shots) < 6:
        raise ValueError("too few shots")
    ep["shots"] = shots
    t = ep["yt_title"].strip()
    if "#shorts" not in t.lower():
        t = t[:85] + " #shorts"
    ep["yt_title"] = t[:100]
    ep["sticker_text"] = ""
    ep["signs"] = [re.sub(r"[^A-Z0-9 ]", "", str(x).upper())[:12] for x in (ep.get("signs") or [])
                   if isinstance(x, str)][:6]
