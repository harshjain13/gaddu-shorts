"""Cross-posts a finished Short to Instagram as a Reel (Instagram API with Instagram Login, no Facebook Page needed).

Instagram fetches the video from a public URL, so the workflow first attaches the mp4 to a GitHub release
of this (public) repository and passes that download URL here.

Env: IG_USER_ID, IG_ACCESS_TOKEN (long-lived Instagram user token with instagram_business_content_publish).
Usage: python -m shorts.instagram <public_video_url> <episode.json>
"""
import json
import os
import sys
import time

import requests

HOST = "https://graph.instagram.com"
VER = os.environ.get("IG_API_VERSION", "v25.0")


def _check(r: requests.Response) -> dict:
    data = r.json()
    if r.status_code != 200 or "error" in data:
        raise RuntimeError(f"Instagram API error {r.status_code}: {json.dumps(data)[:400]}")
    return data


def caption_for(ep: dict) -> str:
    title = ep["yt_title"].replace("#shorts", "").replace("#Shorts", "").strip()
    tags = " ".join("#" + t.replace(" ", "").replace("#", "") for t in ep.get("tags", [])[:8])
    return f"{title}\n\n{ep.get('description', '').strip()}\n\n{tags} #reels #funny #ai\n\nAI-generated comedy. Characters are fictional."[:2100]


def post_reel(video_url: str, caption: str) -> str:
    uid, tok = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
    c = _check(requests.post(f"{HOST}/{VER}/{uid}/media", data={
        "media_type": "REELS", "video_url": video_url, "caption": caption,
        "share_to_feed": "true", "access_token": tok}, timeout=60))
    cid = c["id"]
    for _ in range(30):  # up to ~10 minutes of processing
        time.sleep(20)
        s = _check(requests.get(f"{HOST}/{VER}/{cid}", params={
            "fields": "status_code,status", "access_token": tok}, timeout=30))
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {s}")
    else:
        raise RuntimeError("Instagram processing timed out")
    p = _check(requests.post(f"{HOST}/{VER}/{uid}/media_publish",
                             data={"creation_id": cid, "access_token": tok}, timeout=60))
    return p["id"]


def refresh_token() -> str | None:
    """Long-lived tokens last 60 days; refreshing returns a fresh 60-day token."""
    r = requests.get(f"{HOST}/refresh_access_token", params={
        "grant_type": "ig_refresh_token", "access_token": os.environ["IG_ACCESS_TOKEN"]}, timeout=30)
    return r.json().get("access_token") if r.status_code == 200 else None


if __name__ == "__main__":
    if sys.argv[1] == "--refresh":
        t = refresh_token()
        if not t:
            sys.exit("token refresh failed")
        print(f"::add-mask::{t}")
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"token={t}\n")
        sys.exit(0)
    ep = json.load(open(sys.argv[2]))
    media_id = post_reel(sys.argv[1], caption_for(ep))
    print("Posted Instagram reel, media id", media_id)
