"""One run = write a blocky-3D episode (or take the next history story from the bank) -> voice -> animate in Blender -> captions/sticker/SFX/music -> upload.

  python -m shorts.blocky_main               # full run, uploads publicly
  python -m shorts.blocky_main --no-upload   # make the video only
  python -m shorts.blocky_main --demo        # offline test: canned story, robot voice
"""
import argparse
import datetime as dt
import json
import os
import random
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shorts import bank  # noqa: E402
from shorts import music as music_mod  # noqa: E402
from shorts import sfx as sfx_mod  # noqa: E402
from shorts import voice  # noqa: E402

HISTORY = ROOT / "state" / "history.json"
FONTS = ROOT / "assets" / "fonts"
FPS, RES = 24, (576, 1024)
W, H = 1080, 1920
FORMAT = os.environ.get("SHORTS_FORMAT", "mystery")  # mystery (cinematic stories) | history | comedy (office one-rule)
CINEMATIC = FORMAT in ("mystery", "history")
if CINEMATIC:
    NARRATOR = {"voice": os.environ.get("SHORTS_VOICE", "en-US-AndrewNeural"), "rate": "+28%", "pitch": "+0Hz"}
    PAD = 0.0  # no gaps: lines run straight into each other
else:
    NARRATOR = {"voice": "hi-IN-MadhurNeural", "rate": "+18%", "pitch": "+0Hz"}
    PAD = 0.12  # silence after each line

DEMO = {
    "job": "slowest typer becomes CEO (demo)",
    "sticker_text": "SLOWEST TYPER WINS",
    "yt_title": "Is office mein slow typing = promotion 😂 #shorts",
    "description": "Demo.", "tags": ["demo"], "set": "office", "extras": 6,
    "characters": [{"id": "boss", "shirt": "black", "pants": "black", "tie": True, "hair": "black"},
                   {"id": "rohan", "shirt": "orange", "pants": "navy", "hat": "hardhat"}],
    "shots": [
        {"line": "Is office mein sirf ek rule hai:", "line_hi": "इस ऑफिस में सिर्फ एक रूल है:", "highlight": "rule",
         "camera": "wide", "focus": "boss", "actions": [], "talking": None, "crowd": "type", "sfx": "whoosh", "shake": False},
        {"line": "jo sabse slow type karega, wahi CEO banega.", "line_hi": "जो सबसे स्लो टाइप करेगा, वही सीईओ बनेगा।",
         "highlight": "CEO", "camera": "medium", "focus": "boss", "actions": [], "talking": "boss", "crowd": "shocked",
         "sfx": "ding", "shake": False},
        {"line": "Rohan ne ek ghante mein sirf ek letter likha.", "line_hi": "रोहन ने एक घंटे में सिर्फ एक लेटर लिखा।",
         "highlight": "letter", "camera": "closeup", "focus": "rohan", "actions": [{"char": "rohan", "action": "type"}],
         "talking": None, "crowd": "idle", "sfx": "pop", "shake": False},
        {"line": "Tabhi usse zor ki chheenk aayi!", "line_hi": "तभी उसे ज़ोर की छींक आई!", "highlight": "chheenk",
         "camera": "medium", "focus": "rohan", "actions": [{"char": "rohan", "action": "sneeze"}], "talking": None,
         "crowd": "shocked", "sfx": "sneeze", "shake": True},
        {"line": "Keyboard par sau letters type ho gaye.", "line_hi": "कीबोर्ड पर सौ लेटर्स टाइप हो गए।",
         "highlight": "sau", "camera": "low_angle", "focus": "boss", "actions": [{"char": "boss", "action": "angry"}],
         "talking": "boss", "crowd": "shocked", "sfx": "scratch", "shake": False},
        {"line": "Aaj Rohan office ka sabse fast intern hai.", "line_hi": "आज रोहन ऑफिस का सबसे फास्ट इंटर्न है।",
         "highlight": "intern", "camera": "wide", "focus": "rohan", "actions": [{"char": "rohan", "action": "cry"}],
         "talking": None, "crowd": "laugh", "sfx": "boing", "shake": False},
    ],
}


MYSTERY_DEMO = {
    "job": "doors that open once a year (demo)", "yt_title": "The Green Doors 🚪 #shorts",
    "description": "Demo.", "tags": ["demo"], "set": "grand_hall", "extras": 70,
    "characters": [{"id": "me", "shirt": "#2b2b2b", "pants": "#5d6b7a", "hair": "#d8c9a0"}],
    "shots": [
        {"line": "Hamare shehar mein do darwaze hain.", "line_hi": "हमारे शहर में दो दरवाज़े हैं।", "highlight": "darwaze",
         "camera": "establishing", "focus": "me", "crowd": "still", "events": [], "sfx": "rumble"},
        {"line": "Saal mein sirf ek baar khulte hain.", "line_hi": "साल में सिर्फ एक बार खुलते हैं।", "highlight": "ek",
         "camera": "behind", "focus": "me", "actions": [{"char": "me", "action": "walk_forward"}], "crowd": "murmur"},
        {"line": "Aur jo andar jaata hai, woh wapas nahi aata.", "line_hi": "और जो अंदर जाता है, वो वापस नहीं आता।",
         "highlight": "wapas", "camera": "landmark", "focus": "me", "crowd": "still", "sfx": "creak"},
        {"line": "Is saal, unhone mera naam pukara.", "line_hi": "इस साल, उन्होंने मेरा नाम पुकारा।", "highlight": "naam",
         "camera": "face", "focus": "me", "actions": [{"char": "me", "action": "freeze"}], "crowd": "turn", "sfx": "sting"},
        {"line": "Darwaze khule... aur andar se roshni aayi.", "line_hi": "दरवाज़े खुले... और अंदर से रोशनी आई।",
         "highlight": "roshni", "camera": "landmark", "focus": "me", "events": ["doors_open"], "sfx": "boom", "shake": True},
        {"line": "Main mud kar dekha... sab gayab the.", "line_hi": "मैं मुड़ कर देखा... सब गायब थे।", "highlight": "gayab",
         "camera": "crowd", "focus": "me", "events": ["crowd_vanish", "lights_out"], "sfx": "static"},
    ]}


def trim_silence(wav: Path, words, margin=0.02):
    """Cut the TTS's leading/trailing silence so lines butt together; shifts word timings to match."""
    with wave.open(str(wav)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    loud = np.nonzero(np.abs(x) > 700)[0]
    if len(loud) == 0:
        return len(x) / sr, words
    a = max(int(loud[0] - margin * sr), 0)
    b = min(int(loud[-1] + margin * sr), len(x))
    y = x[a:b]
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(y.tobytes())
    lead, dur = a / sr, len(y) / sr
    return dur, [dict(wd, start=max(wd["start"] - lead, 0), end=min(max(wd["end"] - lead, 0.01), dur)) for wd in words]


def ff(*a, cwd=None):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *a], check=True, cwd=cwd)


def ts(t):
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def caption_words(shot, words_hi, dur):
    """Roman words with times: zip with the Devanagari TTS timings when word counts match, else spread evenly."""
    roman = shot["line"].split()
    if words_hi and len(words_hi) == len(roman):
        return [{"text": r, "start": w["start"], "end": w["end"]} for r, w in zip(roman, words_hi)]
    weights = [max(len(w), 2) for w in roman]
    tot, t, out = sum(weights), 0.05, []
    for r, wt in zip(roman, weights):
        d = (dur - 0.1) * wt / tot
        out.append({"text": r, "start": t, "end": t + d})
        t += d
    return out


def build_ass(shots, total, sticker, out: Path):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Montserrat ExtraBold,102,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,7,3,2,70,70,700,1
Style: CapM,Montserrat ExtraBold,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,6,2,2,70,70,560,1
Style: StickRed,Montserrat ExtraBold,100,&H002323D8,&H002323D8,&H002323D8,&H002323D8,0,0,0,0,100,100,1,0,3,30,0,8,60,60,330,1
Style: StickWhite,Montserrat ExtraBold,100,&H002323D8,&H002323D8,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,1,0,3,19,0,8,60,60,330,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    st, en = 0.15, min(2.8, total)
    words = sticker.split()
    style = "CapM" if not sticker and FORMAT != "history" else "Cap"
    sticker_txt = (esc(" ".join(words[: (len(words) + 1) // 2])) + "\\N" + esc(" ".join(words[(len(words) + 1) // 2:]))
                   if len(words) > 2 else esc(sticker))
    pop = "\\fscx40\\fscy40\\t(0,140,\\fscx112\\fscy112)\\t(140,220,\\fscx100\\fscy100)\\frz4"
    if sticker:
        ev.append(f"Dialogue: 2,{ts(st)},{ts(en)},StickRed,,0,0,0,,{{{pop}}}{sticker_txt}")
        ev.append(f"Dialogue: 3,{ts(st)},{ts(en)},StickWhite,,0,0,0,,{{{pop}}}{sticker_txt}")
    for s in shots:
        hl = s.get("highlight", "").lower()
        ws = [dict(w, start=w["start"] + s["t0"], end=w["end"] + s["t0"]) for w in s["cap_words"]]
        chunks, cur = [], []
        for w in ws:
            cur.append(w)
            if len(cur) == (2 if style == "CapM" else 3) or w["text"].endswith((",", ".", "!", "?", ":", "…")):
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
        for i, ch in enumerate(chunks):
            start = ch[0]["start"]
            end = chunks[i + 1][0]["start"] if i + 1 < len(chunks) else min(s["t1"], ch[-1]["end"] + 0.35)
            parts = []
            for w in ch:
                t = esc(w["text"])
                parts.append(f"{{\\c&H0000D7FF&}}{t}{{\\c&H00FFFFFF&}}" if w["text"].strip(" ,.!?:").lower() == hl and hl else t)
            ev.append(f"Dialogue: 0,{ts(start)},{ts(end)},{style},,0,0,0,,{{\\fscx85\\fscy85\\t(0,90,\\fscx100\\fscy100)}}{' '.join(parts)}")
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return out


def sfx_track(shots, total, work: Path) -> Path:
    sr = 44100
    track = np.zeros(int((total + 1.5) * sr))

    def place(name, at, gain=0.55):
        p = sfx_mod.write(name, work / f"sfx_{name}.wav")
        if not p:
            return
        with wave.open(str(p)) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16) / 32767
        i = int(at * sr)
        seg = x[: max(len(track) - i, 0)]
        track[i:i + len(seg)] += seg * gain

    if not CINEMATIC:
        place("pop", 0.15, 0.5)
    for s in shots:
        if s["sfx"] == "sneeze":
            place("sneeze", s["t0"] + (s["t1"] - s["t0"]) * 0.45 - 0.35, 0.8)
        elif s["sfx"] != "none":
            place(s["sfx"], s["t0"], {"sting": 0.85, "rumble": 0.7, "heartbeat": 0.8}.get(s["sfx"], 0.5))
    track = np.clip(track, -1, 1)
    out = work / "sfx.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((track * 32767).astype(np.int16).tobytes())
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--id", help="make this story from the bank instead of the next one (history only)")
    ap.add_argument("--privacy", default=os.environ.get("YT_PRIVACY", "public"))
    args = ap.parse_args()

    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M")
    work = (ROOT / "work" / stamp).resolve()
    work.mkdir(parents=True, exist_ok=True)
    (ROOT / "out").mkdir(exist_ok=True)

    if FORMAT == "history":
        ep = bank.history_episode(bank.next_entry("history", history, args.id))
    elif args.demo:
        os.environ.setdefault("TTS_ENGINE", "espeak")
        ep = json.loads(json.dumps(MYSTERY_DEMO if FORMAT == "mystery" else DEMO))
        if FORMAT == "mystery":
            from shorts.mystery import clean
            clean(ep)
    elif FORMAT == "mystery":
        from shorts.mystery import write_mystery
        tone = os.environ.get("SHORTS_TONE") or ["mystery", "heartwarming", "mystery", "funny"][
            sum(1 for h in history if h.get("format") == "mystery") % 4]
        ep = write_mystery([h["job"] for h in history], tone)
    else:
        from shorts.story import write_story
        ep = write_story([h["job"] for h in history])
    print(f"[1/5] Story: {ep['job']} | {ep['yt_title']}", flush=True)

    t = 0.0
    alines = []
    silence = work / "gap.wav"
    if PAD > 0:
        ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{PAD}", str(silence))
    for i, s in enumerate(ep["shots"]):
        mp3 = work / f"line_{i:02d}.mp3"
        dur, words = voice.speak(s["line"] if CINEMATIC else s["line_hi"], NARRATOR, mp3)
        wav = work / f"line_{i:02d}.wav"
        ff("-i", str(mp3), "-ar", "44100", "-ac", "1", str(wav))
        if CINEMATIC:
            dur, words = trim_silence(wav, words)
        seg = dur + PAD
        alines.append(f"file '{wav.name}'")
        if PAD > 0:
            alines.append(f"file '{silence.name}'")
        hold = 0.0
        if s.get("sfx") == "sneeze" or any(a.get("action") == "sneeze" for a in s.get("actions", [])):
            hold = max(0.0, 1.6 - seg)
        if i == len(ep["shots"]) - 1:
            hold += 0.5 if CINEMATIC else 0.6
        if hold > 0.01:
            extra = work / f"hold_{i:02d}.wav"
            ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{hold:.3f}", str(extra))
            alines.append(f"file '{extra.name}'")
            seg += hold
        s.update(t0=t, t1=t + seg, cap_words=caption_words(s, words, dur))
        t += seg
    total = t
    (work / "voice.txt").write_text("\n".join(alines) + "\n")
    ff("-f", "concat", "-safe", "0", "-i", "voice.txt", "voice.wav", cwd=work)
    print(f"[2/5] Voice ready, {total:.1f}s", flush=True)

    sb = {"fps": FPS, "res": list(RES), "set": ep["set"], "extras": ep.get("extras", 4), "mode": ep.get("mode", ""),
          "signs": ep.get("signs", []),
          "seed": random.randint(1, 10**6), "characters": ep["characters"],
          "shots": [{k: s.get(k) for k in ("camera", "focus", "actions", "talking", "crowd", "shake", "events", "show")}
                    | {"start": s["t0"], "end": s["t1"]} for s in ep["shots"]]}
    (work / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=1))
    frames = work / "frames"
    frames.mkdir(exist_ok=True)
    cmd = ["blender", "-b", "-P", str(ROOT / "blocky" / "engine.py"), "--", str(work / "storyboard.json"), str(frames) + "/"]
    if os.environ.get("DISPLAY") is None:
        cmd = ["xvfb-run", "-a"] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not list(frames.glob("*.png")):
        print(r.stdout[-3000:], r.stderr[-3000:])
        raise RuntimeError("Blender render failed")
    print(f"[3/5] Animated {len(list(frames.glob('*.png')))} frames", flush=True)

    ass = build_ass(ep["shots"], total, ep["sticker_text"], work / "captions.ass")
    fx = sfx_track(ep["shots"], total, work)
    if CINEMATIC:
        warm = ep.get("tone") in ("heartwarming", "funny")
        bgm, mvol = music_mod.dark_drone(total + 1, work / "music.wav", warm=warm), 0.26
        look = ("eq=saturation=1.08,vignette=PI/6," if warm
                else "eq=contrast=1.06:saturation=0.85,vignette=PI/4.5,noise=alls=3:allf=t,")
    else:
        bgm, mvol = music_mod.pick_music(total + 1, work / "music.wav", ROOT / "assets" / "music"), 0.10
        look = ""
    out = (ROOT / "out" / f"{stamp}.mp4").resolve()
    ff("-framerate", str(FPS), "-i", "frames/%04d.png", "-i", "voice.wav", "-i", "sfx.wav",
       "-stream_loop", "-1", "-i", str(Path(bgm).resolve()),
       "-filter_complex",
       f"[0:v]scale={W}:{H}:flags=lanczos,{look}ass=captions.ass:fontsdir={FONTS}[v];"
       f"[1:a]volume=1.7,apad[vo];[2:a]apad[fx];[3:a]volume={mvol}[mu];"
       f"[vo][fx][mu]amix=inputs=3:duration=first:normalize=0,"
       f"afade=t=out:st={max(total - 0.5, 0):.2f}:d=0.5,loudnorm=I=-14:TP=-1.5[a]",
       "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
       "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", str(out), cwd=work)
    (work / "episode.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2))
    print(f"[4/5] Rendered {out} ({total:.1f}s)", flush=True)

    entry = {"time": stamp, "job": ep["job"], "title": ep["yt_title"], "format": FORMAT}
    if ep.get("source_id"):
        entry["source_id"] = ep["source_id"]
    if args.no_upload or args.demo:
        print("[5/5] Upload skipped", flush=True)
        if not args.demo and not ep.get("source_id"):
            history.append(entry)
            HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
        return 0
    from shorts.upload import upload
    desc = ep["description"]
    if FORMAT != "history":
        desc += "\n\nAI-written, computer-animated fictional story."
    res = upload(str(out), ep["yt_title"], desc, ep.get("tags", []), privacy=args.privacy)
    entry.update(video_id=res["id"], privacy=res["privacy"])
    history.append(entry)
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
    print(f"[5/5] Uploaded {res['url']} ({res['privacy']})", flush=True)
    if args.privacy == "public" and res["privacy"] != "public":
        print("WARNING: YouTube set this video to", res["privacy"])
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
