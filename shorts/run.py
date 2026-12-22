"""Fills one posting slot. Picks the bucket whose turn it is and, if that one can't make a video, tries the others.

  python -m shorts.run                     # rotate: reddit, history, made
  python -m shorts.run --format history    # only this one
  python -m shorts.run --no-upload         # test, posts nothing

A two-part Reddit story takes two slots but counts as one turn, so each bucket gets the same number of stories.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "state" / "history.json"
READY = ROOT / "state" / "reddit_ready.json"
BUCKETS = {  # name -> (module, extra environment)
    "reddit": ("shorts.reddit_main", {}),
    "history": ("shorts.blocky_main", {"SHORTS_FORMAT": "history"}),
    "made": ("shorts.made_main", {}),
    "story": ("shorts.blocky_main", {"SHORTS_FORMAT": "mystery"}),  # retired: only runs when asked for by name
}
ROTATION = ["history", "made", "reddit"]
LIMIT = 75 * 60  # seconds before a stuck run is given up, so the other buckets still fit in the job


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text()) if path.exists() else []


def order(history: list[dict], ready: list[dict]) -> list[str]:
    """Buckets to try, best first: a waiting part 2, then whichever had its last turn longest ago."""
    last = {name: -1 for name in ROTATION}
    for i, e in enumerate(history):
        if e.get("video_id") and e.get("format") in last:
            if e.get("part") == 2:  # belongs to the turn that part 1 took
                continue
            last[e["format"]] = i
    names = sorted(ROTATION, key=lambda n: last[n])
    if ready and ready[0].get("part") == 2:
        names.remove("reddit")
        names.insert(0, "reddit")
    return names


def posted() -> int:
    return sum(1 for e in load(HISTORY) if e.get("video_id"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default="", choices=["", *BUCKETS])
    ap.add_argument("--no-upload", action="store_true")
    args = ap.parse_args()
    names = [args.format] if args.format else order(load(HISTORY), load(READY))
    before, code = posted(), 1
    for name in names:
        module, env = BUCKETS[name]
        print(f"== {name}", flush=True)
        for d in ("work", "out"):  # leftovers of a failed try must not reach Instagram
            shutil.rmtree(ROOT / d, ignore_errors=True)
        cmd = [sys.executable, "-m", module] + (["--no-upload"] if args.no_upload else [])
        try:
            code = subprocess.run(cmd, cwd=ROOT, env={**os.environ, **env}, timeout=LIMIT).returncode
        except subprocess.TimeoutExpired:
            code = 1
            print(f"{name} took too long", flush=True)
        if posted() > before:  # never post twice in one slot, even if something failed after the upload
            return 2 if code == 2 else 0
        if code == 0:
            return 0
        print(f"::warning::The {name} video failed, trying the next bucket", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
