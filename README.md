# Gaddu Shorts bot

Writes, animates, voices, edits and posts three English Shorts a day via GitHub Actions. Three kinds take turns:

| Bucket | What it is | Where stories come from | Code |
|---|---|---|---|
| `reddit` | Reddit stories over parkour, up to two parts | popular posts, retold by Gemini | `shorts/reddit_main.py` |
| `history` | weird true stories in blocky 3D | `bank/history.json` | `shorts/blocky_main.py`, `blocky/engine.py` |
| `made` | "Congratulations, you've made a..." builds | `bank/made.json` | `shorts/made_main.py`, `blocky/build.py` |

`shorts/run.py` picks whose turn it is and tries the next bucket if one can't make a video. `shorts/gate.py` decides when a
post is due. Reddit scripts waiting to post are in `state/reddit_ready.json`; put post links in `state/reddit_queue.json` to pick
stories by hand. Setup: see [SETUP.md](SETUP.md).

## Adding ideas

Ideas live in [bank/](bank/README.md) with their facts and sources. An entry is posted once it has a `script`:

- **history**: `yt_title`, `set`, `extras` (crowd size), `characters` and `script`. Each line has `line`, `highlight` (the
  yellow word), `camera`, and optionally `show` (a prop: the `pr_...` functions in `blocky/engine.py`, or
  `"text:18 DAYS"`), `focus`, `actions`, `crowd`, `sfx`, `shake`.
- **made**: `yt_title`, `final` (the number of the "Congratulations" line, from 0) and `script`. Each line has `line`,
  `highlight` and optionally `add` (the label). It also needs a recipe with the same name in `blocky/build.py`, where
  `step(n)` says which parts arrive on line n.

Then run `python -m shorts.bank`: it checks the entries and rebuilds `bank/README.md`.
Test a video without posting: `python -m shorts.made_main --no-upload --id battery`, or
`SHORTS_FORMAT=history python -m shorts.blocky_main --no-upload --id emu-war`.
