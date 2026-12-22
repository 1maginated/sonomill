r"""redownload.py - "Download again" on Library > File check (roadmap 48f step 3b part 2, 20 Dec 2026). Standard library.

A broken song Sonomill downloaded from YouTube (<YouTube id>.mp3 that won't play, or that the ReplayGain scan marked
silent or unreadable) can be fetched again. Sonomill already has a safe way to do that: the nightly repair pass
(sonomill/audio/repair_bad_audio.py) downloads a fresh copy into a temp folder, checks that it plays, and only then
swaps it in, keeping the old file in <music>\bad-audio-quarantine. It works from <app folder>\replaygain-bad.json
({id: {"reason", "at", "tries", "status", ...}}), so "Download again" only puts the song on that list:

  * a song that isn't on the list yet gets an entry (reason "unreadable"),
  * a song the pass gave up on, or one already tried, starts over with 3 fresh tries,
  * the entry is marked "asked", and the repair pass takes asked songs first.

Nothing in the library changes here. The song never leaves the library while it waits, and it stays as it is when the
new copy is bad too or the video is gone from YouTube. Only YouTube songs qualify: the repair pass downloads from
YouTube by id, so a SoundCloud or Bandcamp song, or a file Sonomill didn't add, needs a good copy put in by hand.

    ask(key, state)        puts the song on the list; -> True when that changed anything
    waiting(state)         {key: {"status", "tries", "note"}} for every song asked for in the last KEEP_DAYS days:
                           waiting, trying (a try failed, it tries again on another night), gave_up, or done (the
                           repair pass swapped a fresh copy in and took it off its list)
    can_fetch(path)        True for a <YouTube id>.mp3

What was asked, and when, is kept in <app folder>\redownload-asked.json ({key: unix time}), so the page can tell a
song that was fixed from one nobody asked about.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from sonomill.core.durable import replace_retry

FILE = "replaygain-bad.json"
ASKED = "redownload-asked.json"
KEEP_DAYS = 14
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")       # the same rule as songkey.YOUTUBE_ID
NOTE = "asked for on Library > File check"


def path(state) -> Path:
    return Path(state) / FILE


def can_fetch(rel) -> bool:
    p = Path(str(rel or "").replace("\\", "/"))
    return p.suffix.lower() == ".mp3" and bool(YOUTUBE_ID.match(p.stem))


def _load(state) -> dict:
    try:
        d = json.loads(path(state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _asked(state) -> dict:
    try:
        d = json.loads((Path(state) / ASKED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): int(v) for k, v in d.items() if isinstance(v, (int, float))} if isinstance(d, dict) else {}


def _save(state, data, name=FILE) -> None:
    p = Path(state) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=0), encoding="utf-8")
    replace_retry(tmp, p)


def ask(key, state, clock=time.time) -> bool:
    """Put one YouTube song on the repair pass's list with 3 fresh tries, asked first. -> True when anything changed
    (False when it is already waiting as asked). Raises ValueError for a key that isn't a YouTube id."""
    key = str(key or "")
    if not YOUTUBE_ID.match(key):
        raise ValueError("Only songs Sonomill downloaded from YouTube can be downloaded again.")
    bad = _load(state)
    old = bad.get(key) if isinstance(bad.get(key), dict) else {}
    if old.get("asked") and old.get("status", "pending") == "pending" and not old.get("tries"):
        return False
    entry = dict(old)
    entry.update(reason=old.get("reason") or "unreadable", at=old.get("at") or int(clock()), tries=0, last=0,
                 status="pending", asked=int(clock()), note=NOTE)
    bad[key] = entry
    _save(state, bad)
    asked = {k: t for k, t in _asked(state).items() if clock() - t < KEEP_DAYS * 86400}
    asked[key] = int(clock())
    _save(state, asked, ASKED)
    return True


def waiting(state, clock=time.time) -> dict:
    """{key: {"status": "waiting" | "trying" | "gave_up" | "done", "tries", "note"}} for songs asked for in the last
    KEEP_DAYS days. "done" is a song the repair pass took off its list: a fresh copy that plays is in."""
    bad, out = _load(state), {}
    for k, t in _asked(state).items():
        if clock() - t >= KEEP_DAYS * 86400:
            continue
        e = bad.get(k)
        if not isinstance(e, dict):
            out[k] = {"status": "done", "tries": 0, "note": ""}
            continue
        st = e.get("status", "pending")
        out[k] = {"status": "gave_up" if st == "gave_up" else ("trying" if e.get("tries") else "waiting"),
                  "tries": int(e.get("tries") or 0), "note": str(e.get("note") or "")}
    return out
