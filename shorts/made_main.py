"""One run = take the next how-it's-made build from the bank -> voice -> assemble it in Blender -> captions -> upload.

  python -m shorts.made_main                       # full run, uploads publicly
  python -m shorts.made_main --no-upload [--id battery]
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shorts import bank  # noqa: E402
from shorts import music as music_mod  # noqa: E402
from shorts import voice  # noqa: E402
from shorts.blocky_main import FONTS, FPS, H, HISTORY, RES, W, caption_words, esc, ff, sfx_track, trim_silence, ts  # noqa: E402

NARRATOR = {"voice": os.environ.get("MADE_VOICE", "en-US-AndrewNeural"), "rate": "+22%", "pitch": "+0Hz"}
BEAT = 0.22  # a short pause after each line, so every part has time to land
ENDING = 1.4  # the finished machine keeps running after the last word


def speak(lines: list[dict], work: Path) -> float:
    """Records every line, sets its t0/t1/cap_words, writes voice.wav; returns the total length."""
    t, parts = 0.0, []
    for i, s in enumerate(lines):
        mp3, wav = work / f"line_{i:02d}.mp3", work / f"line_{i:02d}.wav"
        _, words = voice.speak(s["line"], NARRATOR, mp3)
        ff("-i", str(mp3), "-ar", "44100", "-ac", "1", str(wav))
        dur, words = trim_silence(wav, words)
        gap = ENDING if i == len(lines) - 1 else BEAT
        pause = work / f"pause_{i:02d}.wav"
        ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{gap}", str(pause))
        parts += [f"file '{wav.name}'", f"file '{pause.name}'"]
        s.update(t0=t, t1=t + dur + gap, cap_words=caption_words(s, words, dur))
        t += dur + gap
    (work / "voice.txt").write_text("\n".join(parts) + "\n")
    ff("-f", "concat", "-safe", "0", "-i", "voice.txt", "voice.wav", cwd=work)
    return t


def build_ass(lines: list[dict], final: int, out: Path) -> None:
    """Word captions low in the frame, and a label at the top naming each part as it lands."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Montserrat ExtraBold,108,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,3,2,80,80,520,1
Style: Part,Montserrat ExtraBold,84,&H00201A17,&H00201A17,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,24,0,8,90,90,270,1
Style: Win,Montserrat ExtraBold,96,&H00FFFFFF,&H00FFFFFF,&H0035A02A,&H0035A02A,0,0,0,0,100,100,0,0,3,28,0,8,90,90,270,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for i, s in enumerate(lines):
        if s.get("add"):
            pop = "{\\fscx60\\fscy60\\t(0,110,\\fscx108\\fscy108)\\t(110,180,\\fscx100\\fscy100)}"
            end = lines[-1]["t1"] if i == final and not any(x.get("add") for x in lines[i + 1:]) else s["t1"] - 0.05
            ev.append(f"Dialogue: 1,{ts(s['t0'] + (0.15 if i else 0))},{ts(end)},{'Win' if i == final else 'Part'},,0,0,0,,"
                      f"{pop}{esc(s['add'])}")
        hl, chunks, cur = s.get("highlight", "").lower(), [], []
        for w in s["cap_words"]:
            cur.append(w)
            if len(cur) == 3 or w["text"].endswith((",", ".", "!", "?")):
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
        for j, ch in enumerate(chunks):
            end = chunks[j + 1][0]["start"] if j + 1 < len(chunks) else ch[-1]["end"] + 0.2
            text = " ".join(f"{{\\c&H0000D7FF&}}{esc(w['text'])}{{\\c&H00FFFFFF&}}"
                            if hl and w["text"].strip(" ,.!?").lower() == hl else esc(w["text"]) for w in ch)
            ev.append(f"Dialogue: 0,{ts(s['t0'] + ch[0]['start'])},{ts(s['t0'] + end)},Cap,,0,0,0,,"
                      f"{{\\fscx85\\fscy85\\t(0,90,\\fscx100\\fscy100)}}{text}")
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


def make_video(e: dict, work: Path, out: Path) -> dict:
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(exist_ok=True)
    lines, final = e["script"], e["final"]
    print(f"[1/5] Build: {e['title']} | {e['yt_title']}", flush=True)
    total = speak(lines, work)
    print(f"[2/5] Voice ready, {total:.1f}s", flush=True)

    cfg = {"fps": FPS, "res": list(RES), "object": e["id"], "steps": [s["t0"] for s in lines], "final": final,
           "duration": total}
    (work / "build.json").write_text(json.dumps(cfg))
    frames = work / "frames"
    frames.mkdir(exist_ok=True)
    cmd = ["blender", "-b", "-P", str(ROOT / "blocky" / "build.py"), "--", str(work / "build.json"), str(frames) + "/"]
    if os.environ.get("DISPLAY") is None:
        cmd = ["xvfb-run", "-a"] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True)
    done = len(list(frames.glob("*.png")))
    if r.returncode != 0 or done < total * FPS - 2:
        print(r.stdout[-3000:], r.stderr[-3000:])
        raise RuntimeError(f"Blender render failed after {done} frames")
    print(f"[3/5] Animated {done} frames", flush=True)

    build_ass(lines, final, work / "captions.ass")
    for i, s in enumerate(lines):
        s["sfx"] = "ding" if i == final else "pop" if s.get("add") else "none"
    sfx_track(lines, total, work)
    bgm = music_mod.synth_beat(total + 1, work / "music.wav")
    ff("-framerate", str(FPS), "-i", "frames/%04d.png", "-i", "voice.wav", "-i", "sfx.wav",
       "-stream_loop", "-1", "-i", str(Path(bgm).resolve()),
       "-filter_complex",
       f"[0:v]scale={W}:{H}:flags=lanczos,ass=captions.ass:fontsdir={FONTS}[v];"
       f"[1:a]volume=1.7,apad[vo];[2:a]apad[fx];[3:a]volume=0.09[mu];"
       f"[vo][fx][mu]amix=inputs=3:duration=first:normalize=0,"
       f"afade=t=out:st={max(total - 0.5, 0):.2f}:d=0.5,loudnorm=I=-14:TP=-1.5[a]",
       "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
       "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", str(out), cwd=work)
    ep = {"job": e["title"], "source_id": e["id"], "yt_title": e["yt_title"],
          "description": bank.description(e, e["payoff"], "#howitsmade #engineering #science #shorts"),
          "tags": ["how it's made", "how it works", "engineering", "science", "3d animation", "inventions", e["title"]],
          "ig_footer": "Computer-animated."}
    (work / "episode.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2))
    print(f"[4/5] Rendered {out} ({total:.1f}s)", flush=True)
    return ep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--id", help="make this one instead of the next one")
    ap.add_argument("--privacy", default=os.environ.get("YT_PRIVACY", "public"))
    args = ap.parse_args()

    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    entry = bank.next_entry("made", history, args.id)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M")
    out = (ROOT / "out" / f"{stamp}.mp4").resolve()
    ep = make_video(entry, (ROOT / "work" / stamp).resolve(), out)
    if args.no_upload:
        print("[5/5] Upload skipped", flush=True)
        return 0
    from shorts.upload import upload
    res = upload(str(out), ep["yt_title"], ep["description"], ep["tags"], privacy=args.privacy)
    history.append({"time": stamp, "job": ep["job"], "title": ep["yt_title"], "format": "made", "source_id": ep["source_id"],
                    "video_id": res["id"], "privacy": res["privacy"]})
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
    print(f"[5/5] Uploaded {res['url']} ({res['privacy']})", flush=True)
    if args.privacy == "public" and res["privacy"] != "public":
        print("WARNING: YouTube set this video to", res["privacy"])
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
