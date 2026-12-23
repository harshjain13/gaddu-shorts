"""Picks a real, popular Reddit story post and turns it into a narration script.

Reddit closed its free API and anonymous .json/.rss feeds in 2026, so posts come from the public Arctic Shift
archive (https://arctic-shift.photon-reddit.com), which mirrors Reddit and is reachable from GitHub runners.
Gemini then retells the post in its own words (same story, same ending) so the video isn't a word-for-word reading,
which YouTube's 2026 inauthentic-content rules penalise.

Longer posts are preferred. A long post becomes two parts (never more), a short one stays a single video.
If Arctic Shift is down, posts come from public datasets of older Reddit posts on Hugging Face.
"""
import datetime as dt
import hashlib
import json
import os
import random
import re
import time

import requests

from shorts.writer import _models, gemini_json

DATASETS = "https://datasets-server.huggingface.co/filter"
BACKUPS = [  # dataset, split, text column, subreddit
    ("OsamaBsher/AITA-Reddit-Dataset", "train", "text", "AmItheAsshole"),
    ("HuggingFaceGECLM/REDDIT_submissions", "tifu", "selftext", "tifu"),
    ("HuggingFaceGECLM/REDDIT_submissions", "relationship_advice", "selftext", "relationship_advice"),
]
ARCHIVE = "https://arctic-shift.photon-reddit.com/api/posts/search"
SUBS = ["AmItheAsshole", "AITAH", "tifu", "pettyrevenge", "MaliciousCompliance", "ProRevenge", "entitledparents",
        "confession", "TrueOffMyChest", "BestofRedditorUpdates"]
BIG = {"AmItheAsshole", "AITAH", "TrueOffMyChest", "confession", "tifu"}  # busy: read one day at a time
TWO_PART_WORDS = 450  # posts at least this long are told in two parts
MAX_POST_WORDS = 3500
UA = {"User-Agent": "story-shorts/1.0 (+https://github.com/harshjain13/gaddu-shorts)"}
BAD = re.compile(r"\b(suicid|self.harm|rape|sexual|abus|molest|overdos|died|death|funeral|cancer|nsfw|porn|kink|sex|masturbat|orgasm|"
                 r"penis|vagina|threesome|slut|whore|drugged|weed|marijuana|cannabis|cocaine|heroin)",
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


def n_words(p: dict) -> int:
    return len((p.get("selftext") or "").split())


def usable(p: dict, used: set[str]) -> bool:
    title, text = p.get("title") or "", (p.get("selftext") or "").strip()
    return not (p.get("id") in used or p.get("over_18") or p.get("removed_by_category") or p.get("is_self") is False
                or text in ("[removed]", "[deleted]") or len(text) < 500 or n_words(p) > MAX_POST_WORDS
                or (p.get("score") or 0) < 100
                or BAD.search(title + " " + text)
                or re.search(r"\b(update|meta|mod post)\b", title, re.I))


def rank(posts: list[dict]) -> list[dict]:
    """Posts long enough for two parts first, then the most popular."""
    unique = {p["id"]: p for p in posts}
    return sorted(unique.values(), reverse=True, key=lambda p: (
        n_words(p) >= TWO_PART_WORDS, (p.get("score") or 0) + 2 * (p.get("num_comments") or 0)))


def candidates(used: set[str]) -> list[dict]:
    """Popular self posts from story subreddits, at least two days old (scores have settled), not used before.
    The archive can't sort by score and times out on wide ranges of big subreddits, so read random windows."""
    now = dt.datetime.now(dt.timezone.utc)
    subs = SUBS[:]
    random.shuffle(subs)
    out, failed = [], 0
    for sub in subs:
        big = sub in BIG
        rows = []
        for hours in ((24, 24) if big else (24 * 21,)):  # two separate days of a busy subreddit
            end = now - dt.timedelta(days=random.randint(2, 45))
            got = _get({"subreddit": sub, "after": int((end - dt.timedelta(hours=hours)).timestamp()),
                        "before": int(end.timestamp()), "limit": "auto",
                        "fields": "id,title,selftext,score,num_comments,over_18,subreddit"})
            failed = 0 if got else failed + 1
            rows += got
            time.sleep(1.5)
            if failed >= 3:
                break
        out += [p for p in rows if usable(p, used)]
        n_long = sum(n_words(p) >= TWO_PART_WORDS for p in out)
        print(f"  archive: r/{sub} {len(rows)} posts, {len(out)} usable so far, {n_long} long", flush=True)
        if failed >= 3:
            print("  archive: looks down, giving up on it", flush=True)
            break
    return rank(out)


def backup_candidates(used: set[str]) -> list[dict]:
    """Older popular posts from Hugging Face datasets: a random page of the ones with 1000+ upvotes. Tries the
    subreddits in random order and stops at the first with enough long posts, so stories don't all come from one."""
    out = []
    for name, split_name, column, sub in random.sample(BACKUPS, len(BACKUPS)):
        if name.startswith("HuggingFaceGECLM"):  # scores are text here, so "over 1000" can't be asked for
            where = " OR ".join(f"\"score\"='{n}'" for n in random.sample(range(1000, 9000), 100))
        else:
            where = '"score">=1000'
        params = {"dataset": name, "config": "default", "split": split_name, "where": where, "length": 100}
        try:
            page = _dataset(params)
            total = page["num_rows_total"]
            if total > 100:
                page = _dataset({**params, "offset": random.randint(0, total - 100)})
        except (requests.RequestException, ValueError, KeyError) as e:
            print(f"  backup: r/{sub} failed: {repr(e)[:200]}", flush=True)
            continue
        found = []
        for r in page["rows"]:
            row = r["row"]
            title = row.get("title") or ""
            if column in (r.get("truncated_cells") or []) or str(row.get("over_18")) == "True":
                continue
            p = {"id": row.get("id") or "old-" + hashlib.sha1(title.encode()).hexdigest()[:10], "title": title,
                 "selftext": row.get(column) or "", "score": int(row.get("score") or 0),
                 "num_comments": int(row.get("num_comments") or 0), "subreddit": sub}
            if usable(p, used):
                found.append(p)
        out += found
        n_long = sum(n_words(p) >= TWO_PART_WORDS for p in found)
        print(f"  backup: r/{sub} {len(page['rows'])} of {total} posts, {len(found)} usable, {n_long} long", flush=True)
        if n_long >= 5:
            break
    return rank(out)


def _dataset(params: dict) -> dict:
    for attempt in range(3):
        r = requests.get(DATASETS, params=params, headers=UA, timeout=90)
        if r.status_code < 500:
            break
        time.sleep(10 + attempt * 20)  # the index loads on first use
    if r.status_code != 200:
        raise ValueError(f"{r.status_code} {r.text[:150]}")
    return r.json()


PROMPT = """You turn a real Reddit post into the narration for a viral "Reddit story" YouTube Short (fast narrator
voice, big captions, parkour gameplay in the background).

THE POST (from r/{sub}, {score} upvotes, {comments} comments):
Title: {title}
Text:
{text}

Retell it IN YOUR OWN WORDS, first person, as the original poster. Rules:
- Keep the real story: same events, same order, same key details, same ending. Do not invent new plot.
- Rewrite every sentence (no copied sentences). Change people's names (or use "my sister", "my boss").
- Spoken, punchy, simple English. Cut boring background. Keep the best line or twist for the end.
{length_rule}
- Expand abbreviations for speech: AITA -> "Am I the jerk", WIBTA -> "Would I be the jerk", MIL -> "mother in law",
  SIL -> "sister in law", BF/GF -> boyfriend/girlfriend, "(25F)" -> "twenty five year old woman" or drop it.
  No swear words (use "jerk" for "asshole"). No URLs, no "edit:", no "throwaway".
- End the story with one short question to the viewer that makes them comment (e.g. "So... am I the jerk?",
  "What would you have done?").
- "title_card": the post title cleaned up for display (max 120 chars, swear words softened, AITA can stay).
- Spelling and grammar must be correct everywhere, titles included.
- If the post is about self-harm, sexual content, drug use, abuse of a child, serious violence, a real death or a real
  identifiable person, or it is not a story at all, set "safe": false.

Return ONLY JSON:
{{
  "safe": true,
  "title_card": "AITA for refusing to change my baby's name after my sister in law used it?",
  "spoken_title": "the title written for speech, abbreviations expanded",
{narration_fields}
  "yt_title": "curiosity title, max 70 chars, one emoji that fits this story (not 😳), ends with #shorts",
  "description": "1-2 lines asking viewers to judge + 4 hashtags",
  "tags": ["8-12 tags"]
}}
"""


ONE_PART = {
    "length_rule": "- {words} words.",
    "narration_fields": '  "narration": "the retold story, {words} words, ending with the question",',
}
TWO_PARTS = {
    "length_rule": """- Tell it in TWO videos of {words} words EACH, so there is room for the good details. Together they cover the whole
  story, with no overlap and nothing important skipped.
- Part 1 opens with the hook and stops right before the biggest turn, on a line that makes people need to know what
  happens next. Don't give away the ending, don't ask the final question and don't mention "part two" in it.
- Part 2 carries straight on from that moment to the ending. Only part 2 ends with the question to the viewer.""",
    "narration_fields": '''  "part1": "first half, {words} words, ending on the cliffhanger",
  "recap": "one spoken sentence, max 20 words, first person, catching up someone who missed part 1",
  "part2": "second half, {words} words, ending with the question",''',
}
SUBSCRIBE = "Subscribe for part two."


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


def write_reddit(used: set[str]) -> list[dict]:
    """Writes one new story. Returns its videos in posting order: one episode, or two for a long post."""
    models = _models(os.environ["GEMINI_API_KEY"])
    cands = queued(used) or candidates(used)
    if len(cands) < 3:
        seen = {p["id"] for p in cands}
        cands += [p for p in backup_candidates(used) if p["id"] not in seen]
    if not cands:
        raise RuntimeError("no usable Reddit posts found in the archive or the backup")
    err = None
    for p in cands[:8]:
        two = n_words(p) >= TWO_PART_WORDS
        words = os.environ.get("REDDIT_WORDS") or ("210-260" if two else "170-230")
        shape = {k: v.format(words=words) for k, v in (TWO_PARTS if two else ONE_PART).items()}
        prompt = PROMPT.format(sub=p["subreddit"], score=p.get("score", 0), comments=p.get("num_comments", 0),
                               title=p["title"], text=p["selftext"], **shape)
        for _ in range(2):
            ep, model = gemini_json(prompt, models)
            if not ep.get("safe", False):
                err = f"post {p['id']} judged unsafe"
                break
            needed = ("title_card", "part1", "part2", "recap") if two else ("title_card", "narration")
            if not all(isinstance(ep.get(k), str) and ep[k].strip() for k in needed):
                err = "missing fields"
                continue
            if two and min(len(ep["part1"].split()), len(ep["part2"].split())) < 120:
                err = "a part came back too short"
                continue
            print(f"  picked r/{p['subreddit']} {p['id']}: {n_words(p)} words, {p.get('score')} upvotes, "
                  f"{2 if two else 1} part(s)", flush=True)
            return split(finish(ep, p, model)) if two else [finish(ep, p, model)]
    raise RuntimeError(f"Reddit story generation failed: {err}")


def split(ep: dict) -> list[dict]:
    """Turns a finished two-part story into two episodes."""
    first, second, recap = (re.sub(r"\s+", " ", ep.pop(k)).strip() for k in ("part1", "part2", "recap"))
    base = re.sub(r"\s*#shorts", "", ep["yt_title"], flags=re.I).strip()[:80].strip()
    parts = []
    for n, text in ((1, f"{first} {SUBSCRIBE}"), (2, second)):
        parts.append({**ep, "narration": text, "part": n, "parts": 2, "yt_title": f"{base} (Part {n}) #shorts"})
    parts[0]["description"] = "Part 1 of 2. " + ep["description"]
    parts[1]["description"] = "Part 2 of 2. " + ep["description"]
    parts[1]["spoken_title"] = f"Part two. {recap}"
    return parts


def finish(ep: dict, p: dict, model: str) -> dict:
    if "narration" in ep:
        ep["narration"] = re.sub(r"\s+", " ", ep["narration"]).strip()
    ep["spoken_title"] = (ep.get("spoken_title") or ep["title_card"]).strip()
    ep["title_card"] = ep["title_card"].strip()[:140]
    t = (ep.get("yt_title") or ep["title_card"][:70]).strip()
    if "#shorts" not in t.lower():
        t = t[:85] + " #shorts"
    ep["yt_title"] = t[:100]
    ep["description"] = (ep.get("description") or "").strip() + f"\n\nStory based on a post from r/{p['subreddit']}, retold."
    ep["tags"] = list(dict.fromkeys(["reddit stories", "reddit"] + (ep.get("tags") or [])[:12]))
    ep.update(job=f"r/{p['subreddit']}: {p['title'][:80]}", source_id=p["id"], subreddit=p["subreddit"],
              score=p.get("score") or 0, comments=p.get("num_comments") or 0, _model=model,
              ig_footer=f"Based on a post from r/{p['subreddit']}, retold.")
    return ep
