"""Instagram Reels queue: decides when a Reel is due and which video goes next.

Videos waiting for Instagram are assets of the GitHub release "ig-queue" (<run>.mp4 + <run>.json), so they
outlive the 7-day run artifacts. state/ig_queue.json holds the preferred order (best YouTube videos first)
and what was posted. Only the "Post Instagram Reels" workflow writes that file.

Usage: ig_queue.py due <asset names...>  -> prints go=true/false and run=<N>
       ig_queue.py done <N> <media_id>
"""
import datetime as dt
import json
import sys
from pathlib import Path

STATE = Path("state/ig_queue.json")
# Hours in UTC. Normal: 9 AM, 7 PM and 9 PM IST (morning commute, and the evening peak most Reels studies find).
NORMAL = [3, 13, 15]
# While a backlog is waiting (Harsh, 2026-12-22: post more until caught up): add noon, 3 PM and 11 PM IST.
BACKLOG = [3, 6, 9, 13, 15, 17]
BACKLOG_ABOVE = 3  # more than this many waiting -> backlog schedule
MIN_GAP_MIN = 100


def load():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"order": [], "posted": []}


def waiting(state, assets):
    runs = sorted({int(a.split(".")[0]) for a in assets if a.split(".")[0].isdigit() and a.endswith(".mp4")})
    done = {p["run"] for p in state["posted"]}
    runs = [r for r in runs if r not in done]
    first = [r for r in state["order"] if r in runs]
    return first + [r for r in runs if r not in first]


def due(state, queue, now):
    """Due when we're within 2 hours after a slot and nothing was posted since that slot began.
    A slot missed by more than that is skipped rather than posted at a bad hour."""
    if not queue:
        return False
    slots = BACKLOG if len(queue) > BACKLOG_ABOVE else NORMAL
    open_slots = [h for h in slots if 0 <= now.hour - h <= 2]
    if not open_slots:
        return False
    start = now.replace(hour=max(open_slots), minute=0, second=0)
    if any(dt.datetime.fromisoformat(p["time"]) >= start for p in state["posted"]):
        return False
    if state["posted"]:
        last = dt.datetime.fromisoformat(state["posted"][-1]["time"])
        if (now - last).total_seconds() < MIN_GAP_MIN * 60:
            return False
    return True


def main():
    state = load()
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    if sys.argv[1] == "due":
        q = waiting(state, sys.argv[2:])
        go = due(state, q, now)
        print(f"go={'true' if go else 'false'}")
        print(f"run={q[0] if q else ''}")
        print(f"waiting={len(q)}", file=sys.stderr)
    elif sys.argv[1] == "done":
        state["posted"].append({"run": int(sys.argv[2]), "media": sys.argv[3], "time": now.isoformat()})
        state["posted"] = state["posted"][-200:]
        STATE.write_text(json.dumps(state, indent=1) + "\n")


if __name__ == "__main__":
    main()
