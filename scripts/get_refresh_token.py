"""Run once on your own computer to get YT_REFRESH_TOKEN.

  pip install google-auth-oauthlib
  python scripts/get_refresh_token.py path/to/client_secret.json

A browser opens; sign in with the Google account that owns the channel, pick the channel, allow access.
"""
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]

flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
print("\nYT_CLIENT_ID     =", creds.client_id)
print("YT_CLIENT_SECRET =", creds.client_secret)
print("YT_REFRESH_TOKEN =", creds.refresh_token)
print("\nPaste these three into GitHub > Settings > Secrets and variables > Actions. Keep them private.")
