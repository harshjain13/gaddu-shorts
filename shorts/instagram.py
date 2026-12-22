"""Cross-posts a finished Short to Instagram as a Reel (Instagram API with Instagram Login, no Facebook Page needed).

Instagram fetches the video from a public URL, so the workflow first attaches the mp4 to a GitHub release
of this (public) repository and passes that download URL here.

Env: IG_USER_ID, IG_ACCESS_TOKEN. Works with either an Instagram-login token (starts "IG", graph.instagram.com)
or a Facebook/unified-login system-user token (starts "EAA", graph.facebook.com). IG_USER_ID may be left blank
with a system-user token: the Instagram account linked to the token is found automatically.
Usage: python -m shorts.instagram <public_video_url> <episode.json>
"""
import json
import os
import sys
import time

import requests

VER = os.environ.get("IG_API_VERSION", "v25.0")


def _host(tok: str) -> str:
    return "https://graph.instagram.com" if tok.startswith("IG") else "https://graph.facebook.com"


def _find_ig_user(tok: str) -> str:
    """Find the Instagram account this token can publish to (Instagram-login or system-user token)."""
    h = _host(tok)
    seen = []
    if h.endswith("instagram.com"):
        r = requests.get(f"{h}/{VER}/me", params={"fields": "user_id,username", "access_token": tok}, timeout=30).json()
        seen.append(r)
        if r.get("user_id") or r.get("id"):
            print("Instagram account:", r.get("username"), flush=True)
            return str(r.get("user_id") or r.get("id"))
    else:
        # the Facebook Page linked to @amythingpossibleai (new-style Pages don't show in me/accounts)
        for path in (os.environ.get("IG_PAGE_ID", "1563715586818007"), "me/accounts", "me"):
            r = requests.get(f"{h}/{VER}/{path}", params={"fields": "instagram_business_account{id,username}",
                                                           "access_token": tok}, timeout=30).json()
            seen.append(r)
            for row in r.get("data", [r]):
                ig = (row or {}).get("instagram_business_account", {})
                if ig.get("id"):
                    print("Instagram account:", ig.get("username"), flush=True)
                    return ig["id"]
        # system-user tokens: Instagram accounts belong to the business portfolio, not to a Page
        r = requests.get(f"{h}/{VER}/me/businesses", params={"access_token": tok}, timeout=30).json()
        seen.append(r)
        for biz in r.get("data", []):
            for edge in ("owned_instagram_accounts", "instagram_accounts", "client_instagram_accounts"):
                q = requests.get(f"{h}/{VER}/{biz['id']}/{edge}", params={"fields": "id,username",
                                                                           "access_token": tok}, timeout=30).json()
                seen.append(q)
                for acc in q.get("data", []):
                    if acc.get("id"):
                        print("Instagram account:", acc.get("username"), flush=True)
                        return acc["id"]
    # never print the token; API error bodies don't contain it
    raise RuntimeError(f"Could not find the Instagram account for this token (set IG_USER_ID). API said: "
                       f"{json.dumps(seen)[:600]}")


def _check(r: requests.Response) -> dict:
    data = r.json()
    if r.status_code != 200 or "error" in data:
        raise RuntimeError(f"Instagram API error {r.status_code}: {json.dumps(data)[:400]}")
    return data


def caption_for(ep: dict) -> str:
    title = ep["yt_title"].replace("#shorts", "").replace("#Shorts", "").strip()
    tags = " ".join("#" + t.replace(" ", "").replace("#", "") for t in ep.get("tags", [])[:8])
    footer = ep.get("ig_footer") or "AI-generated animated story. Fictional."
    extra = "#reels #story #redditstories" if ep.get("format") == "reddit" else "#reels #story #animation"
    return f"{title}\n\n{ep.get('description', '').strip()}\n\n{tags} {extra}\n\n{footer}"[:2100]


def post_reel(video_url: str, caption: str) -> str:
    tok = os.environ["IG_ACCESS_TOKEN"].strip()
    try:
        uid = _find_ig_user(tok)
    except RuntimeError:
        uid = os.environ.get("IG_USER_ID", "").strip()
        if not uid:
            raise
    HOST = _host(tok)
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
    if not os.environ["IG_ACCESS_TOKEN"].startswith("IG"):
        return None  # system-user tokens never expire
    r = requests.get("https://graph.instagram.com/refresh_access_token", params={
        "grant_type": "ig_refresh_token", "access_token": os.environ["IG_ACCESS_TOKEN"]}, timeout=30)
    return r.json().get("access_token") if r.status_code == 200 else None


def check() -> None:
    """Prints what the token and account ID can see (never the token itself)."""
    tok = os.environ["IG_ACCESS_TOKEN"].strip()
    uid = os.environ.get("IG_USER_ID", "").strip()
    print("token starts:", tok[:2].isalpha() and tok[:2] or "?", "| has whitespace:", any(c.isspace() for c in tok))
    for h in ("https://graph.instagram.com", "https://graph.facebook.com"):
        print("== host", h)
        _check_host(h, tok, uid)


def _check_host(h, tok, uid):
    print("token kind:", "Instagram-login (IG...)" if tok.startswith("IG") else
          "Facebook/system-user (EAA...)" if tok.startswith("EAA") else f"other ({len(tok)} chars)")
    print("IG_USER_ID length:", len(uid), "starts 1784:", uid.startswith("1784"))
    for path, fields in (("me", "id"), (uid, "id,username,name"),
                         ("me/accounts", "name,instagram_business_account{id,username}"),
                         ("me/permissions", ""), (os.environ.get("IG_PAGE_ID", "1563715586818007"), "name,instagram_business_account,connected_instagram_account"), ("me/businesses", "id,name"),
                         ):
        if not path:
            continue
        r = requests.get(f"{h}/{VER}/{path}", params={"fields": fields, "access_token": tok}, timeout=30)
        body = json.dumps(r.json())[:500].replace(uid, "<IG_USER_ID>") if uid else json.dumps(r.json())[:500]
        body = body.replace(str(r.json().get("id", "@@")), "<id>") if isinstance(r.json(), dict) else body
        print(f"GET {path if path != uid else '<IG_USER_ID>'} -> {r.status_code} {body}")


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        check()
        sys.exit(0)
    if sys.argv[1] == "--refresh":
        if not os.environ["IG_ACCESS_TOKEN"].startswith("IG"):
            print("Token never expires; nothing to refresh")
            sys.exit(0)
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
