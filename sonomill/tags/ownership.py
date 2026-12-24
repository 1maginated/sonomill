r"""Whose songs are these? (roadmap 48c, 18 Dec 2026)

The library folder can hold songs Sonomill added (its own folders) and songs the person brought with them (everything
else). Library > Overview has one switch, "Write tags into songs Sonomill didn't add", saved as config.json "tag_others".
It is off unless it is set to true: then the genre tagger, ReplayGain, the tempo tags and the activity tags write only
into Sonomill's own songs, and leave the person's own files exactly as they are. The owner chose off by default, offered
in Get started (17 Dec 2026).

Sonomill's own folders, at the top of the library folder (case does not matter, as on Windows):
    the main playlist folder (sonopaths.MAIN_NAME, and its old name FULL PLAYLIST V2), _store, _playlists, _trials, _quarantine, Discovery Trial, Sources
Anything outside the library folder counts as the person's own too.

    writable_filter(lib=None)   -> a function path -> bool, reading the switch once (use it once per run)
    is_sonomills(rel)           -> True for a library-relative path inside one of Sonomill's folders
    write_others()              -> the switch (False unless config.json says true)
    set_write_others(on)        -> saves the switch under the config lock; True when it changed

Undo never goes through here: putting back what was written before stays possible whatever the switch says.
Standard library only.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths
from sonomill.core.durable import replace_retry

KEY = "tag_others"
OWN_FOLDERS = ("_store", "_playlists", "_trials", "_quarantine", "Discovery Trial", "Sources")


def folders():
    """The lower-case names of Sonomill's own top-level folders."""
    return {str(sonopaths.MAIN_NAME).lower(), sonopaths.LEGACY_MAIN_NAME.lower()} | {f.lower() for f in OWN_FOLDERS}


def is_sonomills(rel) -> bool:
    parts = [p for p in str(rel).replace("\\", "/").split("/") if p not in ("", ".")]
    return len(parts) > 1 and parts[0].lower() in folders() and ".." not in parts


def _config_file():
    return Path(sonopaths.CONFIG_FILE)


def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_others() -> bool:
    env = os.environ.get("SONO_TAG_OTHERS")
    if env is not None and env.strip():
        return env.strip().lower() in ("1", "true", "yes", "on")
    return _read(_config_file()).get(KEY) is True


def writable_filter(lib=None):
    """path -> True when a tag job may write into it. The switch is read once, here."""
    root = Path(lib or sonopaths.LIB)
    if write_others():
        return lambda path: True
    try:
        root = root.resolve()
    except OSError:
        pass

    def ok(path):
        p = Path(path)
        try:
            rel = p.resolve().relative_to(root)
        except (OSError, ValueError):
            try:
                rel = p.relative_to(root)
            except ValueError:
                return False
        return is_sonomills(rel.as_posix())

    return ok


def split(paths, lib=None):
    """(writable, left_alone) lists from an iterable of paths."""
    ok = writable_filter(lib)
    keep, alone = [], []
    for p in paths:
        (keep if ok(p) else alone).append(p)
    return keep, alone


def note(n_alone) -> str:
    """The one line a job prints when it left songs alone ('' when none)."""
    if not n_alone:
        return ""
    return ("%d song%s Sonomill didn't add left as they are (Library > Overview: \"Write tags into songs Sonomill didn't "
            "add\" is off)." % (n_alone, "" if n_alone == 1 else "s"))


def set_write_others(on) -> bool:
    from sonomill.core.config_lock import lock_config
    path = _config_file()
    want = bool(on)
    with lock_config(path):
        raw = _read(path)
        if (raw.get(KEY) is True) == want and KEY in raw:
            return False
        raw[KEY] = want
        if path.exists():
            path.with_name(path.name + ".bak-tagothers-%s" % time.strftime("%Y%m%d-%H%M%S")).write_bytes(path.read_bytes())
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, path)
        return True
