"""One run = write -> draw -> voice -> render -> upload one Short.

Usage:
  python -m shorts.main                 # full run, uploads publicly
  python -m shorts.main --no-upload     # make the video only (out/<date>.mp4)
  python -m shorts.main --demo          # offline smoke test: canned script, placeholder art, robot voice
"""
import argparse
import datetime as dt
import json
import os
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shorts import music as music_mod  # noqa: E402
from shorts import render, voice  # noqa: E402

HISTORY = ROOT / "state" / "history.json"
REF = ROOT / "assets" / "character_ref.jpg"

DEMO_EPISODE = {
    "job": "traffic police (demo)",
    "episode_title_hi": "सेठ गड्डू बने ट्रैफिक पुलिस",
    "yt_title": "Seth Gaddu bana Traffic Police 🚦😂 #shorts",
    "description": "Demo episode.",
    "tags": ["seth gaddu lal", "funny", "ai comedy"],
    "scenes": [
        {"speaker": "narrator", "line": "आज सेठ गड्डू लाल ने ट्रैफिक पुलिस की नौकरी ले ली!", "image_prompt": "-", "motion": "zoom_in"},
        {"speaker": "gaddu", "line": "जाम लगा है? कोई बात नहीं, हर गाड़ी को हेलीकॉप्टर दे दो!", "image_prompt": "-", "motion": "shake"},
        {"speaker": "chhotu", "line": "सेठ जी, हेलीकॉप्टर ख़त्म हो गए!", "image_prompt": "-", "motion": "pan_left"},
        {"speaker": "gaddu", "line": "तो पूरी सड़क ही ख़रीद लो। धेंचू धेंचू, पैसा ही पैसा!", "image_prompt": "-", "motion": "zoom_out"},
    ],
}


def load_history() -> list[dict]:
    return json.loads(HISTORY.read_text()) if HISTORY.exists() else []


def save_history(h: list[dict]) -> None:
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(h, ensure_ascii=False, indent=2) + "\n")


def placeholder(i: int, out: Path) -> Path:
    colors = ["0xF7B32B", "0xE4572E", "0x29335C", "0x669BBC", "0x8F2D56"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"gradients=s=768x1344:c0={colors[i % 5]}:c1=0x111111:duration=1:speed=0.02",
                    "-frames:v", "1", str(out)], check=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--privacy", default=os.environ.get("YT_PRIVACY", "public"))
    args = ap.parse_args()

    character = json.loads((ROOT / "character.json").read_text())
    history = load_history()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M")
    work = ROOT / "work" / stamp
    work.mkdir(parents=True, exist_ok=True)
    (ROOT / "out").mkdir(exist_ok=True)

    # 1. Script
    if args.demo:
        os.environ.setdefault("TTS_ENGINE", "espeak")
        episode = DEMO_EPISODE
    else:
        from shorts.writer import write_episode
        episode = write_episode(character, [h["job"] for h in history])
    (work / "episode.json").write_text(json.dumps(episode, ensure_ascii=False, indent=2))
    print(f"[1/5] Episode: {episode['job']} | {episode['yt_title']}", flush=True)

    # 2. Images
    if not args.demo:
        from shorts import images
        images.ensure_reference(character, REF)
    for i, s in enumerate(episode["scenes"]):
        img = work / f"scene_{i:02d}.jpg"
        if args.demo:
            placeholder(i, img)
        else:
            images.scene_image(character, s["image_prompt"], REF, img)
        s["image"] = str(img)
    print(f"[2/5] {len(episode['scenes'])} images ready", flush=True)

    # 3. Voice
    for i, s in enumerate(episode["scenes"]):
        cfg = character["voices"].get(s.get("speaker", "gaddu"), character["voices"]["gaddu"])
        dur, words = voice.speak(s["line"], cfg, work / f"line_{i:02d}.mp3")
        s.update(audio=str(work / f"line_{i:02d}.mp3"), duration=dur, words=words)
    total = sum(s["duration"] + render.GAP for s in episode["scenes"]) + 0.7
    print(f"[3/5] Voice ready, {total:.1f}s", flush=True)

    # 4. Render
    bgm = music_mod.pick_music(total + 1, work / "music.wav", ROOT / "assets" / "music")
    out = ROOT / "out" / f"{stamp}.mp4"
    render.render(episode["scenes"], episode["episode_title_hi"], bgm, work, out)
    print(f"[4/5] Rendered {out}", flush=True)

    entry = {"time": stamp, "job": episode["job"], "title": episode["yt_title"]}

    # 5. Upload
    if args.no_upload or args.demo:
        print("[5/5] Upload skipped", flush=True)
        if not args.demo:
            history.append(entry)
            save_history(history)
        return 0
    from shorts.upload import upload
    desc = episode["description"] + "\n\nAI-generated comedy. Characters are fictional."
    res = upload(str(out), episode["yt_title"], desc, episode.get("tags", []), privacy=args.privacy)
    entry.update(video_id=res["id"], privacy=res["privacy"])
    history.append(entry)
    save_history(history)
    print(f"[5/5] Uploaded {res['url']} ({res['privacy']}, {res['upload_status']})", flush=True)
    if args.privacy == "public" and res["privacy"] != "public":
        print("WARNING: YouTube set this video to", res["privacy"], "- the API project may need an audit. See SETUP.md.")
        return 2
    return 0


if __name__ == "__main__":
    random.seed()
    sys.exit(main())
