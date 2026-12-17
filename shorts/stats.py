"""Collects channel numbers for the dashboard and writes state/stats.json.

Order of sources, best first:
  1. YouTube Data API with the channel's OAuth token (needs the youtube.readonly scope on YT_REFRESH_TOKEN):
     subscribers, total views, and views/likes/comments per video.
  2. If the token lacks that scope: the channel's public RSS feed (views per video for the latest 15)
     and the public channel page (subscriber count, best effort).
Also records the last GitHub Actions runs, so the dashboard can show whether the autopilot is healthy.
Never fails the workflow: whatever it can't read is left empty.
"""
import datetime as dt
import json
import os
import pathlib
import re
import xml.etree.ElementTree as ET

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
HISTORY = ROOT / "state" / "history.json"
OUT = ROOT / "state" / "stats.json"
QUEUE = ROOT / "state" / "reddit_queue.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}
KEEP_POINTS = 400  # about 7 weeks of 3-hourly snapshots


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load(p, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def via_api(ids):
    from googleapiclient.discovery import build
    from google.oauth2.credentials import Credentials

    creds = Credentials(token=None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
                        token_uri="https://oauth2.googleapis.com/token")
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="snippet,statistics", mine=True).execute()["items"][0]
    st = ch["statistics"]
    channel = {"id": ch["id"], "title": ch["snippet"]["title"], "handle": ch["snippet"].get("customUrl"),
               "subs": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
               "views": int(st.get("viewCount", 0)), "videos": int(st.get("videoCount", 0))}
    vids = {}
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="statistics,contentDetails", id=",".join(ids[i:i + 50])).execute()
        for it in r.get("items", []):
            s = it["statistics"]
            m = re.match(r"PT(?:(\d+)M)?(?:(\d+)S)?", it["contentDetails"].get("duration", ""))
            vids[it["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)) if "likeCount" in s else None,
                              "comments": int(s.get("commentCount", 0)) if "commentCount" in s else None,
                              "length": (int(m.group(1) or 0) * 60 + int(m.group(2) or 0)) if m else None}
    return channel, vids, "api"


def via_public(ids, prev_channel):
    """No API scope: read what any visitor can see."""
    channel = dict(prev_channel or {})
    cid = channel.get("id")
    if not cid and ids:
        o = requests.get("https://www.youtube.com/oembed", params={"url": f"https://youtube.com/shorts/{ids[-1]}", "format": "json"},
                         headers=UA, timeout=20).json()
        channel["title"] = o.get("author_name")
        channel["handle"] = o.get("author_url", "").rsplit("/", 1)[-1] or None
    page = ""
    if channel.get("handle"):
        page = requests.get(f"https://www.youtube.com/{channel['handle']}", headers=UA, timeout=30).text
        m = re.search(r'"(?:externalId|channelId)":"(UC[\w-]{22})"', page)
        cid = cid or (m.group(1) if m else None)
        m = re.search(r'([\d.,]+[KM]?) subscribers?"', page)
        if m:
            t = m.group(1).replace(",", "")
            mult = 1000 if t.endswith("K") else 1_000_000 if t.endswith("M") else 1
            channel["subs"] = int(float(t.rstrip("KM")) * mult)
    channel["id"] = cid
    vids = {}
    if cid:
        x = requests.get("https://www.youtube.com/feeds/videos.xml", params={"channel_id": cid}, headers=UA, timeout=20).text
        ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}
        for e in ET.fromstring(x).findall("a:entry", ns):
            vid = e.findtext("yt:videoId", namespaces=ns)
            stt = e.find("media:group/media:community/media:statistics", ns)
            rat = e.find("media:group/media:community/media:starRating", ns)
            vids[vid] = {"views": int(stt.get("views")) if stt is not None else None,
                         "likes": int(rat.get("count")) if rat is not None else None, "comments": None}
    if vids:
        channel["views"] = sum(v["views"] or 0 for v in vids.values())
        channel["videos"] = len(vids)
    return channel, vids, "public"


def runs():
    tok, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo:
        return []
    r = requests.get(f"https://api.github.com/repos/{repo}/actions/runs", params={"per_page": 40},
                     headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}, timeout=20)
    out = []
    for w in r.json().get("workflow_runs", []):
        if w["name"] == "Dashboard stats":
            continue
        out.append({"name": w["name"], "event": w["event"], "status": w["status"], "conclusion": w["conclusion"],
                    "at": w["created_at"], "done": w["updated_at"], "n": w["run_number"], "url": w["html_url"]})
    return out[:30]


def main():
    hist = load(HISTORY, [])
    prev = load(OUT, {})
    ids = [e["video_id"] for e in hist if e.get("video_id")]
    source, err = None, None
    try:
        channel, vids, source = via_api(ids)
    except Exception as e:  # most likely the token was made without youtube.readonly
        err = f"API: {str(e)[:160]}"
        try:
            channel, vids, source = via_public(ids, prev.get("channel"))
        except Exception as e2:
            err += f" | public: {str(e2)[:160]}"
            channel, vids = prev.get("channel", {}), {}
    old = {v["id"]: v for v in prev.get("videos", [])}
    videos = []
    for e in hist:
        vid = e.get("video_id")
        if not vid:
            continue
        s = vids.get(vid) or {}
        o = old.get(vid, {})
        t = e["time"]
        posted = f"{t[:4]}-{t[4:6]}-{t[6:8]}T{t[9:11]}:{t[11:13]}:00Z"
        videos.append({"id": vid, "title": e.get("title", "").replace(" #shorts", ""), "format": e.get("format", "story"),
                       "topic": e.get("job"), "posted": posted,
                       "views": s.get("views", o.get("views")), "likes": s.get("likes", o.get("likes")),
                       "comments": s.get("comments", o.get("comments")), "length": s.get("length", o.get("length"))})
    points = prev.get("history", [])
    points.append({"at": now(), "subs": channel.get("subs"), "views": channel.get("views"),
                   "v": {v["id"]: v["views"] for v in videos if v["views"] is not None}})
    out = {"generated_at": now(), "source": source, "error": err, "channel": channel, "videos": videos,
           "history": points[-KEEP_POINTS:], "runs": runs(), "reddit_queue": len(load(QUEUE, [])),
           "attempts": [{"time": e["time"], "title": e.get("title"), "format": e.get("format"), "posted": bool(e.get("video_id"))} for e in hist]}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"stats: source={source} subs={channel.get('subs')} views={channel.get('views')} videos={len(videos)} err={err}")


if __name__ == "__main__":
    main()
