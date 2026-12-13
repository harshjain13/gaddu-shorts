# Seth Gaddu Lal: automated Shorts setup

Twice a day (12:47 and 19:17 India time) GitHub runs this pipeline for free:

1. **Writes** a new Hindi episode with Gemini (a new job or situation each time; past episodes are remembered in `state/history.json`).
2. **Draws** 5 to 7 scenes with Cloudflare Workers AI (FLUX.2), reusing one reference image so Gaddu looks the same every time.
3. **Voices** it with free Microsoft neural Hindi voices (Gaddu, the narrator, Chhotu), with word timings for captions.
4. **Edits** it to 1080x1920: zooms, pans, shakes, a title banner, word-by-word captions and a freshly made copyright-free beat.
5. **Uploads** it publicly to YouTube, labelled as AI-generated (the API's `containsSyntheticMedia` flag), in the Comedy category.

You need four free accounts. It takes about 30 to 40 minutes, once.

---

## Step 1. Create the YouTube channel

1. Open youtube.com, signed in with the Google account you want to use.
2. Click your profile picture, then **Create a channel**. Name it **Seth Gaddu Lal** (or your choice).
   Tip: create it as a separate channel (a Brand Account) so it isn't tied to your personal name.
3. Go to youtube.com/verify and verify your phone number. This unlocks custom thumbnails and longer videos, and makes the channel look less like spam.

## Step 2. Gemini key (writes the scripts, free)

1. Open **aistudio.google.com**, sign in, click **Get API key**, then **Create API key**.
2. Copy it. This is `GEMINI_API_KEY`.

## Step 3. Cloudflare (draws the images, free up to ~50 images a day)

1. Sign up at **dash.cloudflare.com** (free plan).
2. Your **Account ID** is on the right side of the account home page (or in the URL after `dash.cloudflare.com/`). This is `CF_ACCOUNT_ID`.
3. Click your profile icon, then **My Profile > API Tokens > Create Token**. Use the **Workers AI** template, then **Continue to summary > Create Token**.
4. Copy the token. This is `CF_API_TOKEN`.

## Step 4. Google Cloud: permission to upload to YouTube

1. Open **console.cloud.google.com** with the same Google account that owns the channel. Create a new project, for example `gaddu-shorts`.
2. Search for **YouTube Data API v3** in the top bar, open it, and click **Enable**.
3. Go to **Google Auth Platform** (APIs & Services > OAuth consent screen) and click **Get started**:
   - App name `Gaddu Shorts`, with your email as the support email.
   - Audience: **External**.
   - Contact email: your email. Agree, then **Create**.
4. Open **Data Access > Add or remove scopes**. Paste these two, then **Update** and **Save**:
   - `https://www.googleapis.com/auth/youtube.upload`
   - `https://www.googleapis.com/auth/youtube.readonly`
5. Open **Audience** and click **Publish app** so it shows **In production**.
   **This matters:** in "Testing" mode the permission expires every 7 days and uploads silently stop. You don't need Google's verification for your own use. You'll only see an "unverified app" warning once, in step 5.
6. Open **Clients > Create client**:
   - Application type **Web application**.
   - Under **Authorized redirect URIs**, add `https://developers.google.com/oauthplayground`.
   - Click **Create**, then copy the **Client ID** (`YT_CLIENT_ID`) and **Client secret** (`YT_CLIENT_SECRET`).

## Step 5. Get the refresh token (no install needed)

1. Open **developers.google.com/oauthplayground**.
2. Click the gear icon (top right), tick **Use your own OAuth credentials**, and paste your Client ID and secret.
3. In the left box **Input your own scopes**, paste:
   `https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly`
   Then click **Authorize APIs**.
4. Sign in and **choose the Seth Gaddu Lal channel** (not your personal one) if asked.
   On "Google hasn't verified this app", click **Advanced > Go to Gaddu Shorts (unsafe)**. It's your own app. Then click **Continue** or **Allow**.
5. Click **Exchange authorization code for tokens**, and copy the **Refresh token**. This is `YT_REFRESH_TOKEN`.

(Alternative if you have Python: create a *Desktop app* client instead, download its JSON, and run `python scripts/get_refresh_token.py client_secret.json`.)

Never paste these keys in a chat, email or public repo. They go only into GitHub Secrets.

## Step 6. GitHub: where it runs every day

1. Create a free account at github.com if you don't have one, then click **New repository**. Name it `gaddu-shorts` and make it **Private**.
2. Upload every file from this folder, keeping the folders (including `.github/workflows/shorts.yml`).
   (Or connect GitHub to Claude and I'll create and push it for you.)
3. In the repo, go to **Settings > Secrets and variables > Actions > New repository secret** and add all seven:
   `GEMINI_API_KEY`, `CF_ACCOUNT_ID`, `CF_API_TOKEN`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`
   (that's six; the seventh is optional, see below).
4. **Test without posting:** go to **Actions > Post a Short > Run workflow**, untick "Upload to YouTube?", and run it. When it finishes (about 3 to 5 minutes), download the video from the run's **Artifacts** section and watch it.
5. **First real post:** run it again with the box ticked. Check that the Short appears as **Public** on your channel.
6. Done. It now posts by itself twice a day.

## Controls

| Want to... | Do this |
|---|---|
| Pause posting | Settings > Secrets and variables > Actions > **Variables** > add `PAUSED` = `true` (delete it to resume) |
| Change post times | Edit the two `cron` lines in `.github/workflows/shorts.yml` (they're in UTC; India is UTC+5:30) |
| Use your own music | Put royalty-free `.mp3` files in `assets/music/` (YouTube Audio Library tracks are fine) |
| Change the character | Edit `character.json`, then delete `assets/character_ref.jpg` so a new reference is drawn |
| Pin a Gemini model | Add variable `GEMINI_MODEL`, for example `gemini-3.6-flash` |

If a run fails, GitHub emails you and that slot is skipped. The next run tries again.

## Honest limits

- **Monetisation.** Since July 2026, YouTube's Partner Program rejects "inauthentic" content: generic, template-made, mass-produced videos with little variation. A fully automatic channel is exactly what reviewers look for. What helps: a strong recurring character, a different story every time (which the pipeline enforces), and occasionally reviewing and pinning your best videos. Views can grow either way, but plan on YPP approval not being guaranteed.
- **AI label.** Every upload sets YouTube's "altered or synthetic content" flag, and the description says the content is AI-generated. Keep that on.
- **Unattended content.** With no approval step, a weird or off joke can go out. The script prompt bans sensitive topics, real people and brands, but check the channel now and then.
- **Private-lock risk.** Google's docs currently say uploads from unverified API projects are *not* forced to private, but older projects saw this happen. The pipeline reads the privacy back after each upload, and the run fails (so you get an email) if YouTube made it private. The fix is YouTube's API audit form: support.google.com/youtube/contact/yt_api_form.
- **Quota.** Uploads use a separate bucket of 100 a day, so 2 a day is nowhere near the limit.
- **Voice.** edge-tts uses Microsoft's free online voices without an official API. It's widely used and stable, but if Microsoft blocks it, runs fail until the voice step is swapped (for example to Google Cloud TTS, which has a free monthly allowance).
- **Cost.** Gemini text and Cloudflare images both fit in their free tiers at 2 videos a day. GitHub Actions is free for this (about 10 minutes a day). Expect ₹0, or a few rupees a month if Cloudflare's free allowance runs out.
