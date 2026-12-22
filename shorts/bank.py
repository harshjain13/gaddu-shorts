"""The idea banks: bank/history.json (weird history) and bank/made.json (how it's made).

Every entry carries its facts and sources. An entry can be made into a video once it has a written "script";
until then it is just an idea.  `python -m shorts.bank` checks both files and rewrites bank/README.md from the two files.
"""
import json
import re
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


def check() -> None:
    """Catches mistakes here instead of in the middle of a posting run."""
    engine, build = ((BANK.parent / "blocky" / f).read_text() for f in ("engine.py", "build.py"))
    props = set(re.findall(r"^def pr_(\w+)", engine, re.M)) | {"robot_open"}
    sets = set(re.findall(r"^def set_(\w+)", engine, re.M))
    recipes = {r.replace("_", "-") for r in re.findall(r"\w+", re.search(r"for f in \((.*?)\)\}", build, re.S).group(1))}
    seen = set()
    for bucket in NAMES:
        for e in load(bucket):
            where = f"{bucket}/{e['id']}"
            assert e["id"] not in seen, f"{where}: this id is used twice"
            seen.add(e["id"])
            assert e["facts"] and e["sources"] and e["hook"] and e["title"], f"{where}: facts, sources, hook or title missing"
            if not e.get("script"):
                continue
            assert len(e["yt_title"]) <= 100 and "#shorts" in e["yt_title"], f"{where}: bad yt_title"
            for s in e["script"]:
                words = [w.strip(" ,.!?").lower() for w in s["line"].split()]
                assert s["highlight"].lower() in words, f"{where}: '{s['highlight']}' is not a word of '{s['line']}'"
            if bucket == "history":
                ids = {c["id"] for c in e["characters"]}
                assert e["set"] in sets, f"{where}: no set called {e['set']}"
                for s in e["script"]:
                    show = s.get("show") or ""
                    assert not show or show.startswith("text:") or show in props, f"{where}: no prop called {show}"
                    assert s["camera"] != "prop" or show, f"{where}: the prop camera needs something to show"
                    assert {a["char"] for a in s.get("actions", [])} | {s.get("focus") or min(ids)} <= ids, f"{where}: who?"
            else:
                assert e["id"] in recipes, f"{where}: no recipe in blocky/build.py"
                assert 0 < e["final"] < len(e["script"]), f"{where}: bad final"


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
    check()
    (BANK / "README.md").write_text(readme(), encoding="utf-8")
