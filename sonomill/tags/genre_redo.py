r"""genre_redo.py - songs to give the genre tagger another try (roadmap 48f step 3b, 19 Dec 2026). Standard library only.

Library > File check lists songs with no Genre tag. A song the genre pass has never looked at is picked up by the next
nightly pass anyway; a song it already looked at, but couldn't name a genre for, is not looked at again. "Try the genre
again" on that page puts the song's key in <app folder>\genre-redo.json ({"ids": [...]}), and the next genre pass
(sonomill/tags/genre_tagger.py) classifies it again, like --force for that one song, then takes it off the list.

    ask(keys, state)     adds keys; -> how many were new
    ids(state)           the keys waiting
    done(keys, state)    takes keys off once the pass has classified them
"""
from __future__ import annotations

import json
from pathlib import Path
from sonomill.core.durable import replace_retry

FILE = "genre-redo.json"
MAX = 5000


def path(state) -> Path:
    return Path(state) / FILE


def ids(state) -> list:
    try:
        d = json.loads(path(state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = d.get("ids") if isinstance(d, dict) else None
    return [str(i) for i in out if isinstance(i, str) and i] if isinstance(out, list) else []


def _save(state, keys) -> None:
    p = path(state)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"ids": keys[-MAX:]}, indent=1) + "\n", encoding="utf-8")
    replace_retry(tmp, p)


def ask(keys, state) -> int:
    have = ids(state)
    new = [k for k in dict.fromkeys(str(k) for k in keys if k) if k not in have]
    if new:
        _save(state, have + new)
    return len(new)


def done(keys, state) -> int:
    gone = {str(k) for k in keys}
    have = ids(state)
    keep = [k for k in have if k not in gone]
    if len(keep) != len(have):
        _save(state, keep)
    return len(have) - len(keep)
