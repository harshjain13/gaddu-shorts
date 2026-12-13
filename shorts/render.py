"""Turns scene images + voice lines into a 1080x1920 Short with motion, captions, a title banner and music."""
import subprocess
from pathlib import Path

FPS = 30
W, H = 1080, 1920
GAP = 0.18  # silence between lines
FONT = "Noto Sans Devanagari"


def _ff(*args):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def _motion_filter(motion: str, frames: int) -> str:
    n = max(frames, 1)
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if motion == "zoom_out":
        z, x, y = f"1.28-0.28*on/{n}", cx, cy
    elif motion == "pan_left":
        z, x, y = "1.18", f"(iw-iw/zoom)*(1-on/{n})", cy
    elif motion == "pan_right":
        z, x, y = "1.18", f"(iw-iw/zoom)*on/{n}", cy
    elif motion == "shake":
        z = f"if(lt(on,5),1.35-0.04*on,1.15)"
        x = f"{cx}+14*sin(on*1.9)"
        y = f"{cy}+11*cos(on*2.7)"
    else:  # zoom_in with a quick punch at the start
        z, x, y = f"if(lt(on,4),1.12-0.03*on,1.0+0.25*on/{n})", cx, cy
    return (
        f"scale=1620:2880:force_original_aspect_ratio=increase,crop=1620:2880,"
        f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={W}x{H}:fps={FPS},"
        f"eq=saturation=1.12:contrast=1.04,format=yuv420p"
    )


def scene_clip(img: Path, seconds: float, motion: str, out: Path) -> Path:
    frames = int(round(seconds * FPS))
    _ff("-loop", "1", "-i", str(img), "-vf", _motion_filter(motion, frames), "-frames:v", str(frames),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(FPS), str(out))
    return out


def _ts(t: float) -> str:
    t = max(t, 0)
    h, m = int(t // 3600), int(t % 3600 // 60)
    s = t - h * 3600 - m * 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(words: list[dict], title: str, total: float, out: Path) -> Path:
    """words: [{text,start,end}] on the global timeline. Shows 3-word chunks, active word in yellow."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{FONT},92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,3,2,60,60,560,1
Style: Title,{FONT},96,&H0000F0FF,&H0000F0FF,&H001A1AD0,&H001A1AD0,1,0,0,0,100,100,0,0,3,18,0,8,50,50,170,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 1,{_ts(0)},{_ts(min(3.2, total))},Title,,0,0,0,,{{\\fad(0,250)\\t(0,200,\\fscx112\\fscy112)\\t(200,400,\\fscx100\\fscy100)}}{_esc(title)}"]
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) == 3 or w["text"].rstrip().endswith(("!", "?", "।", ",", ".")):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    flat = [w for ch in chunks for w in ch]
    k = 0
    for ch in chunks:
        for i, w in enumerate(ch):
            start = w["start"]
            nxt = flat[k + 1]["start"] if k + 1 < len(flat) else total
            end = ch[i + 1]["start"] if i + 1 < len(ch) else min(w["end"] + 0.25, nxt)
            k += 1
            parts = []
            for j, o in enumerate(ch):
                t = _esc(o["text"])
                parts.append(f"{{\\c&H0000E5FF&\\fscx108\\fscy108}}{t}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}" if j == i else t)
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{' '.join(parts)}")
    out.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    return out


def render(scenes: list[dict], title: str, music: Path, work: Path, out: Path) -> Path:
    """scenes: [{image, audio, duration, words, motion}] with per-line word timings (relative)."""
    clips, all_words, t = [], [], 0.0
    concat_audio = work / "voice_list.txt"
    silence = work / "gap.wav"
    _ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{GAP}", str(silence))
    alines = []
    for i, s in enumerate(scenes):
        seg = s["duration"] + GAP + (0.7 if i == len(scenes) - 1 else 0)
        clips.append(scene_clip(Path(s["image"]), seg, s.get("motion", "zoom_in"), work / f"clip_{i:02d}.mp4"))
        wav = work / f"line_{i:02d}.wav"
        _ff("-i", str(s["audio"]), "-ar", "44100", "-ac", "1", str(wav))
        alines += [f"file '{wav.name}'", f"file '{silence.name}'"]
        for w in s["words"]:
            all_words.append({"text": w["text"], "start": t + w["start"], "end": t + w["end"]})
        t += seg
    total = t
    concat_audio.write_text("\n".join(alines) + "\n")
    voice = work / "voice.wav"
    _ff("-f", "concat", "-safe", "0", "-i", str(concat_audio), str(voice))
    vlist = work / "clips.txt"
    vlist.write_text("".join(f"file '{c.name}'\n" for c in clips))
    video = work / "video.mp4"
    _ff("-f", "concat", "-safe", "0", "-i", str(vlist), "-c", "copy", str(video))
    ass = build_ass(all_words, title, total, work / "captions.ass")
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-i", str(video.name), "-i", str(voice.name), "-stream_loop", "-1", "-i", str(music.resolve()),
         "-filter_complex",
         f"[0:v]ass={ass.name}[v];"
         f"[1:a]volume=1.6,apad[vo];[2:a]volume=0.13[mu];"
         f"[vo][mu]amix=inputs=2:duration=first:dropout_transition=0,"
         f"afade=t=out:st={max(total - 0.6, 0):.2f}:d=0.6,loudnorm=I=-14:TP=-1.5[a]",
         "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", str(out.resolve())],
        check=True, cwd=work,
    )
    return out
