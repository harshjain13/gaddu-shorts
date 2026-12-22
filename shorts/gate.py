"""Decides whether an hourly run should post: prints go=true or go=false for the workflow.

Three posts a day fall due at 03, 07 and 13 UTC (about 9 AM, 1 PM and 7 PM IST). A post that was missed stays due,
so a later hour the same day makes it up, at least MIN_GAP after the previous post.
"""
import datetime as dt
import json
from pathlib import Path

DUE_HOURS = (3, 7, 13)
LAST_HOUR = 18  # nothing goes out after 18:59 UTC (about half past midnight IST)
MIN_GAP = dt.timedelta(hours=2)
HISTORY = Path(__file__).resolve().parent.parent / "state" / "history.json"


def should_post(history: list[dict], now: dt.datetime) -> bool:
    if not DUE_HOURS[0] <= now.hour <= LAST_HOUR:
        return False
    posted = [dt.datetime.strptime(e["time"], "%Y%m%d-%H%M").replace(tzinfo=dt.timezone.utc)
              for e in history if e.get("video_id")]
    today = [t for t in posted if t.date() == now.date()]
    due = sum(now.hour >= h for h in DUE_HOURS)
    return len(today) < due and (not today or now - max(today) >= MIN_GAP)


if __name__ == "__main__":
    hist = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    print("go=" + ("true" if should_post(hist, dt.datetime.now(dt.timezone.utc)) else "false"))
