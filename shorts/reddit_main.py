"""One run = pick a real Reddit story -> retell -> voice -> parkour background -> post card + captions -> upload.

  python -m shorts.reddit_main               # full run, uploads publicly
  python -m shorts.reddit_main --no-upload   # make the video only
  python -m shorts.reddit_main --demo        # offline test: canned story, no Gemini/archive
"""
import argparse
import datetime as dt
import json
import os
import random
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shorts import music as music_mod  # noqa: E402
from shorts import voice  # noqa: E402
from shorts.blocky_main import esc, ff, trim_silence, ts  # noqa: E402

HISTORY = ROOT / "state" / "history.json"
FONTS = ROOT / "assets" / "fonts"
FONT = FONTS / "Montserrat-ExtraBold.ttf"
W, H = 1080, 1920
FPS, RES = 24, (576, 1024)
NARRATOR = {"voice": os.environ.get("REDDIT_VOICE", "en-US-AndrewNeural"), "rate": "+30%", "pitch": "+0Hz"}

DEMO = {
    "title_card": "AITA for refusing to give my parking spot to my neighbour's new car?",
    "spoken_title": "Am I the jerk for refusing to give my parking spot to my neighbour's new car?",
    "narration": "So I have lived in my building for six years, and I have one parking spot. It's mine, I pay for it. "
                 "Last week my neighbour bought a huge shiny truck and asked if he could have my spot because it's "
                 "closer to the door. I said no. The next morning there was a note on my car. It said, a real "
                 "neighbour would share. So I wrote back, a real neighbour would buy a smaller truck. "
                 "Now half the building isn't talking to me. So... am I the jerk?",
    "yt_title": "He wanted MY parking spot 🚗 #shorts", "description": "Demo.", "tags": ["demo"],
    "job": "demo parking spot", "source_id": "demo", "subreddit": "AmItheAsshole", "score": 4712, "comments": 1033,
}


def fmt_count(n: int) -> str:
    return f"{n / 1000:.1f}k".replace(".0k", "k") if n >= 1000 else str(n)


def post_card(ep: dict, out: Path) -> Path:
    """A clean Reddit-style post card (our own design) with the subreddit, title and real vote/comment counts."""
    from PIL import Image, ImageDraw, ImageFont
    scale = 2  # draw big, downsample for smooth edges
    cw = 900
    f_name = ImageFont.truetype(str(FONT), 34 * scale)
    f_small = ImageFont.truetype(str(FONT), 24 * scale)
    f_title = ImageFont.truetype(str(FONT), 46 * scale)
    lines = []
    for width in (30, 32, 34, 36):
        lines = textwrap.wrap(ep["title_card"], width=width)
        if len(lines) <= 4:
            break
    lines = lines[:5]
    ch = 150 + len(lines) * 58 + 100
    img = Image.new("RGBA", (cw * scale, ch * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, cw * scale - 1, ch * scale - 1), radius=34 * scale, fill=(255, 255, 255, 255))
    # avatar
    ax, ay, ar = 40 * scale, 34 * scale, 42 * scale
    d.ellipse((ax, ay, ax + 2 * ar, ay + 2 * ar), fill=(255, 112, 46, 255))
    d.text((ax + ar, ay + ar + 2 * scale), "r/", font=f_name, fill="white", anchor="mm")
    d.text((ax + 2 * ar + 22 * scale, ay + 6 * scale), f"r/{ep['subreddit']}", font=f_name, fill=(20, 20, 20, 255))
    d.text((ax + 2 * ar + 22 * scale, ay + 50 * scale), "Reddit story · retold", font=f_small, fill=(128, 128, 128, 255))
    # title
    y = 150 * scale
    for ln in lines:
        d.text((40 * scale, y), ln, font=f_title, fill=(17, 17, 17, 255))
        y += 58 * scale
    # footer: upvote arrow + score, comment bubble + count
    fy = y + 30 * scale
    grey = (110, 110, 110, 255)
    x = 44 * scale
    d.polygon([(x, fy + 26 * scale), (x + 16 * scale, fy + 4 * scale), (x + 32 * scale, fy + 26 * scale)], fill=(255, 69, 0, 255))
    d.rectangle((x + 9 * scale, fy + 24 * scale, x + 23 * scale, fy + 38 * scale), fill=(255, 69, 0, 255))
    d.text((x + 44 * scale, fy + 22 * scale), fmt_count(int(ep.get("score") or 0)), font=f_small, fill=grey, anchor="lm")
    x += 190 * scale
    d.rounded_rectangle((x, fy + 6 * scale, x + 36 * scale, fy + 32 * scale), radius=9 * scale, outline=grey, width=4 * scale)
    d.polygon([(x + 8 * scale, fy + 30 * scale), (x + 8 * scale, fy + 42 * scale), (x + 20 * scale, fy + 30 * scale)], fill=grey)
    d.text((x + 50 * scale, fy + 22 * scale), fmt_count(int(ep.get("comments") or 0)), font=f_small, fill=grey, anchor="lm")
    d.text((cw * scale - 44 * scale, fy + 22 * scale), "Share", font=f_small, fill=grey, anchor="rm")
    img = img.resize((cw, ch), Image.LANCZOS)
    img.save(out)
    return out


def build_ass(words: list[dict], start_at: float, total: float, out: Path) -> Path:
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Montserrat ExtraBold,104,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,9,4,5,80,80,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev, chunk = [], []
    chunks = []
    for wd in words:
        chunk.append(wd)
        if len(chunk) == 3 or wd["text"].endswith((",", ".", "!", "?")) or len(" ".join(c["text"] for c in chunk)) > 14:
            chunks.append(chunk)
            chunk = []
    if chunk:
        chunks.append(chunk)
    for i, ch in enumerate(chunks):
        s = ch[0]["start"] + start_at
        e = (chunks[i + 1][0]["start"] + start_at) if i + 1 < len(chunks) else min(total, ch[-1]["end"] + start_at + 0.4)
        # the word being spoken turns yellow
        for j, wd in enumerate(ch):
            ws = wd["start"] + start_at
            we = (ch[j + 1]["start"] + start_at) if j + 1 < len(ch) else e
            parts = []
            for k, w2 in enumerate(ch):
                t = esc(w2["text"].upper())
                parts.append(f"{{\\c&H0000E5FF&}}{t}{{\\c&H00FFFFFF&}}" if k == j else t)
            anim = "{\\fscx88\\fscy88\\t(0,80,\\fscx100\\fscy100)}" if j == 0 else ""
            ev.append(f"Dialogue: 0,{ts(max(ws, s))},{ts(we)},Cap,,0,0,0,,{anim}{' '.join(parts)}")
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--privacy", default=os.environ.get("YT_PRIVACY", "public"))
    args = ap.parse_args()

    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M")
    work = (ROOT / "work" / stamp).resolve()
    work.mkdir(parents=True, exist_ok=True)
    (ROOT / "out").mkdir(exist_ok=True)

    if args.demo:
        ep = dict(DEMO)
    else:
        from shorts.reddit import write_reddit
        ep = write_reddit(history)
    ep["format"] = "reddit"
    print(f"[1/5] Story: {ep['job']} | {ep['yt_title']}", flush=True)

    # voice: title, a short beat, then the story
    t_mp3, s_mp3 = work / "title.mp3", work / "story.mp3"
    _, _ = voice.speak(ep["spoken_title"], NARRATOR, t_mp3)
    _, s_words = voice.speak(ep["narration"], NARRATOR, s_mp3)
    ff("-i", str(t_mp3), "-ar", "44100", "-ac", "1", str(work / "title.wav"))
    ff("-i", str(s_mp3), "-ar", "44100", "-ac", "1", str(work / "story.wav"))
    t_dur, _ = trim_silence(work / "title.wav", [])
    s_dur, s_words = trim_silence(work / "story.wav", s_words)
    gap = 0.3
    ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{gap}", str(work / "gap.wav"))
    (work / "voice.txt").write_text("file 'title.wav'\nfile 'gap.wav'\nfile 'story.wav'\n")
    ff("-f", "concat", "-safe", "0", "-i", "voice.txt", "voice.wav", cwd=work)
    story_at = t_dur + gap
    total = story_at + s_dur + 0.6
    print(f"[2/5] Voice ready, {total:.1f}s (title {t_dur:.1f}s)", flush=True)

    # background: a fresh first-person parkour run, rendered in Blender
    frames = work / "frames"
    frames.mkdir(exist_ok=True)
    cfg = {"fps": FPS, "res": list(RES), "duration": total + 0.5, "seed": random.randint(1, 10**6),
           "taa": int(os.environ.get("PARKOUR_TAA", "4"))}
    if os.environ.get("PARKOUR_ENGINE"):  # local testing (e.g. CYCLES)
        cfg.update(engine=os.environ["PARKOUR_ENGINE"], samples=4)
    (work / "parkour.json").write_text(json.dumps(cfg))
    cmd = ["blender", "-b", "-P", str(ROOT / "blocky" / "parkour.py"), "--", str(work / "parkour.json"), str(frames) + "/"]
    if os.environ.get("DISPLAY") is None:
        cmd = ["xvfb-run", "-a"] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not list(frames.glob("*.png")):
        print(r.stdout[-3000:], r.stderr[-3000:])
        raise RuntimeError("Blender parkour render failed")
    print(f"[3/5] Background: {len(list(frames.glob('*.png')))} frames", flush=True)

    card = post_card(ep, work / "card.png")
    ass = build_ass(s_words, story_at, total, work / "captions.ass")
    bgm = music_mod.synth_beat(total + 1, work / "music.wav")
    card_end = story_at + 0.15
    out = (ROOT / "out" / f"{stamp}.mp4").resolve()
    ff("-framerate", str(FPS), "-i", "frames/%04d.png", "-loop", "1", "-t", f"{card_end:.2f}", "-i", card.name,
       "-i", "voice.wav", "-stream_loop", "-1", "-i", str(Path(bgm).resolve()),
       "-filter_complex",
       f"[0:v]scale={W}:{H}:flags=lanczos,eq=saturation=1.12[bg];"
       f"[1:v]format=rgba,fade=t=in:st=0:d=0.18:alpha=1,fade=t=out:st={max(card_end - 0.18, 0):.2f}:d=0.18:alpha=1[cd];"
       f"[bg][cd]overlay=(W-w)/2:(H-h)/2-120:eof_action=pass:shortest=0,ass={ass.name}:fontsdir={FONTS}[v];"
       f"[2:a]volume=1.6,apad[vo];[3:a]volume=0.07[mu];"
       f"[vo][mu]amix=inputs=2:duration=first:normalize=0,"
       f"afade=t=out:st={max(total - 0.5, 0):.2f}:d=0.5,loudnorm=I=-14:TP=-1.5[a]",
       "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
       "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", str(out), cwd=work)
    (work / "episode.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2))
    print(f"[4/5] Rendered {out} ({total:.1f}s)", flush=True)

    entry = {"time": stamp, "job": ep["job"], "title": ep["yt_title"], "format": "reddit", "source_id": ep["source_id"]}
    if args.no_upload or args.demo:
        print("[5/5] Upload skipped", flush=True)
        if not args.demo:
            history.append(entry)
            HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
        return 0
    from shorts.upload import upload
    res = upload(str(out), ep["yt_title"], ep["description"], ep.get("tags", []), privacy=args.privacy)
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
