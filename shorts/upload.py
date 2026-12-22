"""Uploads a finished Short with the YouTube Data API v3 (OAuth refresh token, youtube.upload scope)."""
import os
import time

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from httplib2 import HttpLib2Error

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def _client():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        # no scopes here: the refresh then keeps whatever the token was granted (asking for more fails)
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload(path: str, title: str, description: str, tags: list[str], privacy: str = "public") -> dict:
    yt = _client()
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4900],
            "tags": [t[:30] for t in tags][:15],
            "categoryId": "23",  # Comedy
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            # YouTube's AI disclosure ("altered or synthetic content")
            "containsSyntheticMedia": True,
        },
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp, retries = None, 0
    while resp is None:
        try:
            _, resp = req.next_chunk()
        except (HttpError, OSError, HttpLib2Error) as e:  # the upload resumes where it stopped
            if (not isinstance(e, HttpError) or e.resp.status in (500, 502, 503, 504)) and retries < 5:
                retries += 1
                time.sleep(2 ** retries)
                continue
            raise
    vid = resp["id"]
    # Read back what YouTube actually set, so a forced-private upload is noticed rather than silent.
    # The video is up by now, so a failed check must not fail the run: it would be posted again.
    time.sleep(5)
    try:
        info = yt.videos().list(part="status", id=vid).execute(num_retries=3)["items"][0]["status"]
    except Exception as e:
        print(f"Could not read back the video status: {e!r}"[:200], flush=True)
        info = {"privacyStatus": privacy}
    return {"id": vid, "url": f"https://youtube.com/shorts/{vid}", "privacy": info.get("privacyStatus"),
            "upload_status": info.get("uploadStatus")}
