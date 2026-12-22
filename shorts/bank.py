"""The idea banks: bank/history.json (weird history) and bank/made.json (how it's made).

Every entry carries its facts and sources. An entry can be made into a video once it has a written "script";
until then it is just an idea.  `python -m shorts.bank` rewrites bank/README.md from the two files.
"""
import json
from pathlib import Path

BANK = Path(__file__).resolve().parent.parent / "bank"
NAMES = {"history": "Weird history", "made": "How it's made"}


def load(bucket: str) -> list[dict]:
    return json.loads((BANK / f"{bucket}.json").read_text(encoding="utf-8"))


def ready(bucket: str, history: list[dict]) -> list[dict]:
    """Entries that have a script and haven't been posted, in bank order."""
    posted = {e.get("source_id") for e in history if e.get("video_id")}
    return [e for e in load(bucket) if e.get("script") and e["id"] not in posted]


def next_entry(bucket: str, history: list[dict], wanted: str | None = None) -> dict:
    if wanted:
        return next(e for e in load(bucket) if e["id"] == wanted and e.get("script"))
    left = ready(bucket, history)
    if not left:
        raise RuntimeError(f"no unposted {bucket} scripts left in the bank")
    return left[0]


def description(e: dict, first: str, hashtags: str) -> str:
    return f"{first}\n\nSources:\n" + "\n".join(e["sources"]) + f"\n\nComputer-animated. {hashtags}"


def history_episode(e: dict) -> dict:
    """A bank entry as an episode for blocky_main (same shape as shorts.mystery makes)."""
    lead = e["characters"][0]["id"]
    shots = [{"actions": [], "crowd": "still", "events": [], "sfx": "none", "shake": False, "talking": None, "show": None,
              "focus": lead, **line} for line in e["script"]]
    return {"job": e["title"], "source_id": e["id"], "yt_title": e["yt_title"], "sticker_text": "",
            "description": description(e, e["hook"] + " True story.", "#history #weirdhistory #facts #shorts"),
            "tags": ["history", "weird history", "true story", "history facts", "did you know", "facts", e["title"]],
            "ig_footer": "True story, computer-animated.", "mode": "cinema", "tone": "funny", "set": e["set"],
            "extras": e.get("extras", 0),
            "characters": [{"skin": "skin_light", **c} for c in e["characters"]], "shots": shots}


def readme() -> str:
    out = ["# Idea bank", "", "Made by `python -m shorts.bank` from history.json and made.json: edit those, not this file.",
           "Where to find more: [sources.md](sources.md)."]
    for bucket, name in NAMES.items():
        out += ["", f"## {name}", "", "| Idea | Opening line | Script | Sources |", "|---|---|---|---|"]
        for e in load(bucket):
            links = ", ".join(f"[{i}]({u})" for i, u in enumerate(e["sources"], 1))
            out.append(f"| {e['title']} | {e['hook']} | {'ready' if e.get('script') else 'idea'} | {links} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    (BANK / "README.md").write_text(readme(), encoding="utf-8")
