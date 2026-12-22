# Seth Gaddu Lal: AI Shorts bot

Writes, animates, voices and uploads Reddit-story Shorts via GitHub Actions, 3 a day. Long posts are told in two parts (never more),
posted in back-to-back slots. Scripts waiting to post are in `state/reddit_ready.json`; put post links in `state/reddit_queue.json` to pick stories by hand.
Older format (manual runs, `format=story`): blocky 3D "one weird rule" stories animated in Blender (blocky/engine.py), Hinglish voice, captions, sticker title. Setup: see [SETUP.md](SETUP.md). Offline test: `python -m shorts.blocky_main --demo` (needs blender, xvfb, ffmpeg, espeak-ng).
