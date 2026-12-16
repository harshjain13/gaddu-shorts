"""Picks a real, popular Reddit story post and turns it into a narration script.

Reddit closed its free API and anonymous .json/.rss feeds in 2026, so posts come from the public Arctic Shift
archive (https://arctic-shift.photon-reddit.com), which mirrors Reddit and is reachable from GitHub runners.
Gemini then retells the post in its own words (same story, same ending) so the video isn't a word-for-word reading,
which YouTube's 2026 inauthentic-content rules penalise.
"""
import datetime as dt
import json
import os
import random
import re
import time

import requests

from shorts.writer import API, _pick_model

ARCHIVE = "https://arctic-shift.photon-reddit.com/api/posts/search"
SUBS = ["AmItheAsshole", "AITAH", "tifu", "pettyrevenge", "MaliciousCompliance", "ProRevenge", "entitledparents",
        "confession", "TrueOffMyChest", "BestofRedditorUpdates"]
BIG = {"AmItheAsshole", "AITAH", "TrueOffMyChest", "confession", "tifu"}  # busy: read one day at a time
UA = {"User-Agent": "story-shorts/1.0 (+https://github.com/harshjain13/gaddu-shorts)"}
BAD = re.compile(r"\b(suicid|self.harm|rape|sexual|abus|molest|overdos|died|death|funeral|cancer|nsfw|porn|kink)",
                 re.I)


def _get(params: dict) -> list[dict]:
    err = None
    for attempt in range(3):
        try:
            r = requests.get(ARCHIVE, params=params, headers=UA, timeout=90)
            if r.status_code == 200 and isinstance(r.json().get("data"), list):
                return r.json()["data"]
            err = f"{r.status_code} {r.text[:120]}"
        except (requests.RequestException, ValueError) as e:
            err = repr(e)[:160]
        time.sleep(3 + attempt * 4)
    print(f"  archive: {params.get('subreddit')} failed: {err}", flush=True)
    return []


def candidates(used: set[str], days=(2, 10)) -> list[dict]:
    """Highest-scoring self posts from story subreddits, a few days old (scores have settled), not used before.
    The archive can't sort by score and times out on wide ranges of big subreddits, so read random one-day windows."""
    now = dt.datetime.now(dt.timezone.utc)
    subs = SUBS[:]
    random.shuffle(subs)
    out = []
    for sub in subs[:6]:
        big = sub in BIG
        day = now - dt.timedelta(days=random.randint(*days) if big else days[0])
        for hours in ((24, 8) if big else (24 * 7, 24 * 3)):
            rows = _get({"subreddit": sub, "after": int((day - dt.timedelta(hours=hours)).timestamp()),
                         "before": int(day.timestamp()), "limit": "auto",
                         "fields": "id,title,selftext,score,num_comments,over_18,subreddit"})
            if rows:
                break
        for p in rows:
            text = (p.get("selftext") or "").strip()
            if (p.get("id") in used or p.get("over_18") or p.get("removed_by_category") or p.get("is_self") is False
                    or text in ("[removed]", "[deleted]") or not 500 <= len(text) <= 6000
                    or (p.get("score") or 0) < 100
                    or BAD.search(p.get("title", "") + " " + text)
                    or re.search(r"\b(update|meta|mod post)\b", p.get("title", ""), re.I)):
                continue
            out.append(p)
        print(f"  archive: r/{sub} {len(rows)} posts, {len(out)} usable so far", flush=True)
        time.sleep(1.5)
    out.sort(key=lambda p: (p.get("score") or 0) + 2 * (p.get("num_comments") or 0), reverse=True)
    return out


PROMPT = """You turn a real Reddit post into the narration for a viral "Reddit story" YouTube Short (fast narrator
voice, big captions, parkour gameplay in the background).

THE POST (from r/{sub}, {score} upvotes, {comments} comments):
Title: {title}
Text:
{text}

Retell it IN YOUR OWN WORDS, first person, as the original poster. Rules:
- Keep the real story: same events, same order, same key details, same ending. Do not invent new plot.
- Rewrite every sentence (no copied sentences). Change people's names (or use "my sister", "my boss").
- {words} words. Spoken, punchy, simple English. Cut boring background. Keep the best line or twist for the end.
- Expand abbreviations for speech: AITA -> "Am I the jerk", WIBTA -> "Would I be the jerk", MIL -> "mother in law",
  SIL -> "sister in law", BF/GF -> boyfriend/girlfriend, "(25F)" -> "twenty five year old woman" or drop it.
  No swear words (use "jerk" for "asshole"). No URLs, no "edit:", no "throwaway".
- End with one short question to the viewer that makes them comment (e.g. "So... am I the jerk?",
  "What would you have done?").
- "title_card": the post title cleaned up for display (max 120 chars, swear words softened, AITA can stay).
- If the post is about self-harm, sexual content, abuse of a child, serious violence, a real death or a real
  identifiable person, or it is not a story at all, set "safe": false.

Return ONLY JSON:
{{
  "safe": true,
  "title_card": "AITA for refusing to change my baby's name after my sister in law used it?",
  "spoken_title": "the title written for speech, abbreviations expanded",
  "narration": "the retold story, {words} words, ending with the question",
  "yt_title": "curiosity title, max 70 chars, one emoji, ends with #shorts",
  "description": "1-2 lines asking viewers to judge + 4 hashtags",
  "tags": ["8-12 tags"]
}}
"""


QUEUE = os.path.join(os.path.dirname(__file__), "..", "state", "reddit_queue.json")


def queued(used: set[str]) -> list[dict]:
    """Hand-picked posts first: state/reddit_queue.json is a list of Reddit post links or ids."""
    try:
        items = json.load(open(QUEUE))
    except (OSError, ValueError):
        return []
    ids = []
    for it in items:
        m = re.search(r"comments/([a-z0-9]+)", str(it)) or re.fullmatch(r"(?:t3_)?([a-z0-9]{5,10})", str(it).strip())
        if m and m.group(1) not in used:
            ids.append(m.group(1))
    if not ids:
        return []
    try:
        r = requests.get(ARCHIVE.replace("/search", "/ids"), params={"ids": ",".join(ids[:20])}, headers=UA, timeout=60)
        rows = r.json().get("data") or []
    except (requests.RequestException, ValueError):
        return []
    order = {i: n for n, i in enumerate(ids)}
    rows = [p for p in rows if (p.get("selftext") or "").strip() not in ("", "[removed]", "[deleted]")]
    return sorted(rows, key=lambda p: order.get(p.get("id"), 99))


def write_reddit(history: list[dict]) -> dict:
    key = os.environ["GEMINI_API_KEY"]
    model = _pick_model(key)
    used = {h.get("source_id") for h in history if h.get("source_id")}
    cands = queued(used) + candidates(used)
    if len(cands) < 3:
        cands += [c for c in candidates(used, days=(10, 40)) if c not in cands]
    if not cands:
        raise RuntimeError("no usable Reddit posts found in the archive")
    words = os.environ.get("REDDIT_WORDS", "170-230")
    err = None
    for p in cands[:8]:
        prompt = PROMPT.format(sub=p["subreddit"], score=p.get("score", 0), comments=p.get("num_comments", 0),
                               title=p["title"], text=p["selftext"][:6000], words=words)
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json",
                                     "thinkingConfig": {"thinkingBudget": 1500}}}
        for _ in range(2):
            try:
                r = requests.post(f"{API}/models/{model}:generateContent", params={"key": key}, json=body, timeout=240)
                if r.status_code == 400 and "thinking" in r.text.lower():
                    body["generationConfig"].pop("thinkingConfig", None)
                    continue
                if r.status_code != 200:
                    err = f"{r.status_code} {r.text[:200]}"
                    continue
                ep = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            except Exception as e:  # timeout or malformed JSON: retry
                err = repr(e)
                continue
            if not ep.get("safe", False):
                err = f"post {p['id']} judged unsafe"
                break
            if not ep.get("narration") or not ep.get("title_card"):
                err = "missing fields"
                continue
            return finish(ep, p, model)
    raise RuntimeError(f"Reddit story generation failed: {err}")


def finish(ep: dict, p: dict, model: str) -> dict:
    ep["narration"] = re.sub(r"\s+", " ", ep["narration"]).strip()
    ep["spoken_title"] = (ep.get("spoken_title") or ep["title_card"]).strip()
    ep["title_card"] = ep["title_card"].strip()[:140]
    t = (ep.get("yt_title") or ep["title_card"][:70]).strip()
    if "#shorts" not in t.lower():
        t = t[:85] + " #shorts"
    ep["yt_title"] = t[:100]
    ep["description"] = (ep.get("description") or "").strip() + f"\n\nStory based on a post from r/{p['subreddit']}, retold."
    ep["tags"] = (ep.get("tags") or [])[:12] + ["reddit stories", "reddit"]
    ep.update(job=f"r/{p['subreddit']}: {p['title'][:80]}", source_id=p["id"], subreddit=p["subreddit"],
              score=p.get("score") or 0, comments=p.get("num_comments") or 0, _model=model,
              ig_footer=f"Based on a post from r/{p['subreddit']}, retold.")
    return ep
