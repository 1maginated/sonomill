#!/usr/bin/env python3
r"""video_mixes.py - long video mixes and loops kept out of song-level lists (20 Nov 2026, docs/BACKLOG.md PL-02).

The owner approved handling mixes without picking a style; the chosen default writes nothing to tags or playlists:
tracks that mix-detect.py classes as 'mix', 'likely_mix' or 'loop' are left out of the Daily mixes
(D:\Music\daily-mixes.py), Radio (radio.py), Brain Radio (brain_radio.py) and the brain's playlists (curator.py).
They stay in the library, in FULL PLAYLIST V2 and in search, and play normally when chosen by hand.
'long_song' (10 min or more with no mix signal) and 'short_mix_word' are NOT excluded: they are probably real songs.

  python -m sonomill.mixes.video_mixes --build     read digest\mix-candidates.tsv, map Navidrome ids to file stems (dbsnap copy),
                                write digest\mix-exclude.json (re-run after mix-detect.py)
  python -m sonomill.mixes.video_mixes             show what is excluded
Readers call stems(): a set of file stems (YouTube ids), empty when the file is missing or broken, so every
builder behaves exactly as before if this list is absent. Delete digest\mix-exclude.json to switch it off.

25 Nov 2026 (docs/designs/talk-vs-music.md T2 + T13, PL-03): stems() also leaves out talk (podcasts, essay videos).
  stems() = mix stems | talk stems. Two sets are kept apart inside:
    mix stems   digest\mix-exclude.json, exactly as before (missing or broken file: none)
    talk stems  digest\talk.json items with verdict "talk" (the nightly classifier; none until it runs)
                + the live set: files of sources marked "kind": "talk" in users.json that only that user holds
                  (sources.talk_held(); covers new downloads before the nightly run)
                then digest\talk-overrides.json: "talk" adds a stem, "song" removes it. Overrides never touch mix stems.
  talk_stems() and mix_stems() return the two sets on their own.
  digest\talk-off.flag present: no talk stems at all; mix stems stay.

18 Dec 2026 (roadmap 48i step 2): video mixes are a kind of song of their own. video_mix_stems() = files mix-detect
classes as "mix" (2+ chapters, or strong title and length signals), minus talk: talk comes first, so a podcast with
chapters is never a video mix. "likely_mix", "loop" and "amv_edit" stay out of song-level lists as before. Each listener
chooses where video mixes go (listener-prefs.json "video_mixes", read by daily-mixes.py):
  never   no "YouTube mixes" list, and kept out of the Daily mixes
  list    a "YouTube mixes" list of their own, kept out of the Daily mixes (the default; config.json video_mixes.default)
  mixed   the list, and they can also land in the Daily mixes like any song
  The result is cached on (path, st_mtime_ns, st_size) of mix-exclude.json, talk.json, talk-overrides.json, users.json,
  the off flag and the membership files talk_held() reads, so long-running callers pick up changes without a restart.
  A broken talk.json, talk-overrides.json or users.json (users.load_error()) keeps the last good value this process read;
  with no good read yet that input counts as empty (fail open). The nightly check reports the broken file.
"""
import json
import sys
from pathlib import Path

import sonomill.mixes   # first: puts the app folder on the import path
import sonopaths   # 27 Nov 2026 (REL-01)
HERE = sonopaths.NAV
TSV = HERE / "digest" / "mix-candidates.tsv"
OUT = HERE / "digest" / "mix-exclude.json"
TALK = HERE / "digest" / "talk.json"
TALK_OVERRIDES = HERE / "digest" / "talk-overrides.json"
TALK_OFF = HERE / "digest" / "talk-off.flag"
CLASSES = {"mix", "likely_mix", "loop"}
VIDEO_CLASS = "mix"                                  # 48i step 2: the class that makes a file a video mix
VIDEO_CHOICES = ("never", "list", "mixed")
VIDEO_DEFAULT = "list"                               # owner, 18 Dec 2026: "mixes list only" unless the listener picks
VIDEO_LIST = "YouTube mixes"
users = sources = None          # imported on first use (tests point them at temporary copies)
_cache = {"key": None, "mix": frozenset(), "talk": frozenset(), "video": frozenset(), "all": set()}
_good = {"talk": None, "overrides": None, "live": None}     # last good read of each talk input in this process (R3)


def _sig(p):
    try:
        st = Path(p).stat()
        return (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(p), None, None)


def _mods():
    global users, sources
    if users is None or sources is None:
        from sonomill.core import users as u_mod
        from sonomill.fetch import sources as s_mod
        users = users or u_mod
        sources = sources or s_mod
    return users, sources


def _mix():
    """Mix stems as before 25 Nov 2026: empty set on any problem."""
    try:
        return set(json.loads(OUT.read_text(encoding="utf-8")).get("stems") or [])
    except (OSError, ValueError, AttributeError):
        return set()


def _video():
    """Stems mix-detect classed as a video mix ("mix"), from the items of mix-exclude.json; empty on any problem."""
    try:
        items = json.loads(OUT.read_text(encoding="utf-8")).get("items") or []
        return {i["stem"] for i in items if isinstance(i, dict) and i.get("class") == VIDEO_CLASS and i.get("stem")}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def _read_json(path):
    """(ok, value): ok is False when the file exists but cannot be read or parsed. A missing file is a good read of None."""
    try:
        return True, json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True, None
    except (OSError, ValueError):
        return False, None


def _talk_json():
    """Stems talk.json calls talk. Missing file or "enabled": false: none. Unreadable: the last good set (none yet: empty)."""
    ok, raw = _read_json(TALK)
    if ok and raw is None:
        val = set()
    elif ok and isinstance(raw, dict) and isinstance(raw.get("items") or {}, dict):
        items = {} if raw.get("enabled", True) is False else (raw.get("items") or {})
        val = {str(s) for s, it in items.items() if isinstance(it, dict) and it.get("verdict") == "talk"}
    else:
        return set(_good["talk"] or ())
    _good["talk"] = val
    return set(val)


def _overrides():
    """{stem: "talk" | "song"}. Accepts {stem: {"verdict": v}} (optionally under "items") or a list of
    {"stem", "verdict"} rows where a later row wins; any other verdict (None after an undo) means no override."""
    ok, raw = _read_json(TALK_OVERRIDES)
    if ok:
        rows = raw.get("items", raw) if isinstance(raw, dict) else raw
        if rows is None:
            rows = {}
        if isinstance(rows, dict):
            rows = [dict(v, stem=k) if isinstance(v, dict) else {"stem": k, "verdict": v} for k, v in rows.items()]
        if isinstance(rows, list):
            val = {}
            for r in rows:
                if isinstance(r, dict) and r.get("stem"):
                    if r.get("verdict") in ("talk", "song"):
                        val[str(r["stem"])] = r["verdict"]
                    else:
                        val.pop(str(r["stem"]), None)
            _good["overrides"] = val
            return val
    return _good["overrides"] or {}


def _live(u, s):
    """Sole-held files of marked talk sources. users.json reporting an error keeps the last good set (none yet: empty)."""
    try:
        if u is None or s is None or u.load_error():
            raise ValueError("users.json unreadable")
        val = set()
        for ids in s.talk_held().values():
            val |= set(ids)
    except Exception:
        return _good["live"] or set()
    _good["live"] = val
    return val


def _refresh():
    off = Path(TALK_OFF).exists()
    try:
        u, s = _mods()
        extra = [Path(u.CONFIG)] + list(s.talk_inputs())
    except Exception:
        u = s = None
        extra = []
    key = (_sig(OUT), _sig(TALK), _sig(TALK_OVERRIDES), off) + tuple(_sig(p) for p in extra)
    if key == _cache["key"]:
        return
    mix = _mix()
    talk = set()
    if not off:
        talk = _talk_json() | _live(u, s)
        for stem, verdict in _overrides().items():
            if verdict == "talk":
                talk.add(stem)
            else:
                talk.discard(stem)
    _cache.update(key=key, mix=frozenset(mix), talk=frozenset(talk), video=frozenset(_video() - talk), all=mix | talk)


def stems():
    """File stems (YouTube ids) kept out of song-level lists: mix stems | talk stems. Never raises; empty on any problem."""
    try:
        _refresh()
    except Exception:
        pass
    return _cache["all"]


def mix_stems():
    stems()
    return set(_cache["mix"])


def talk_stems():
    """Talk stems after overrides (empty while digest\\talk-off.flag exists)."""
    stems()
    return set(_cache["talk"])


def video_mix_stems():
    """File stems of video mixes (48i step 2): class "mix", talk taken out. Never raises; empty on any problem."""
    stems()
    return set(_cache["video"])


def video_default(cfg=None):
    """The server's default choice for listeners who haven't picked: config.json {"video_mixes": {"default": ...}}."""
    v = ((cfg or {}).get("video_mixes") or {}).get("default") if isinstance(cfg, dict) else None
    return v if v in VIDEO_CHOICES else VIDEO_DEFAULT


def video_choice(pref, cfg=None):
    """A listener's choice ("never", "list" or "mixed"); anything else means the server default."""
    return pref if pref in VIDEO_CHOICES else video_default(cfg)


def build():
    import csv, shutil, sqlite3, tempfile
    from sonomill.core import dbsnap
    rows = [r for r in csv.DictReader(open(TSV, encoding="utf-8"), delimiter="\t") if r.get("class") in CLASSES]
    tmp = Path(tempfile.mkdtemp(prefix="mixlist-"))
    try:
        from sonomill.core import ndread   # 21 Nov 2026: shared recent snapshot and sonopaths.NDB (review items 3-4)
        con = ndread.connect(row_factory=None)
        from sonomill.audio.mix_detect import every_song   # 22 Dec 2026: mix-detect reads every listener's library
        path = {r[0]: r[1] for r in every_song(con)}
        lib, lib_args = ndread.lib_sql("", None, con)   # the anime edits below: the owner's library only, as before
        path.update(con.execute("select id, path from media_file where" + lib, lib_args))
        meta = con.execute("select id, title, artist, duration from media_file where missing = 0 and" + lib, lib_args).fetchall()
        con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    from sonomill.core import songkey   # 22 Dec 2026: the key Daily mixes and Radio look songs up by, so a FLAC mix is found too (same for an MP3)
    stem = songkey.of
    items = [{"stem": stem(path[r["id"]]), "class": r["class"], "minutes": r.get("minutes"), "title": r.get("title", "")[:90]}
             for r in rows if r.get("id") in path]
    # 20 Nov 2026 owner rule: a title with both "amv" and "edit" is an anime video edit, not music. Kept out of the same lists;
    # the files stay in the library (removing them is a separate owner decision).
    from sonomill.tags import songid
    seen = {i["stem"] for i in items}
    for mid, title, artist, dur in meta:
        if songid.is_amv_edit("%s %s" % (title or "", artist or "")) and stem(path[mid]) not in seen:
            items.append({"stem": stem(path[mid]), "class": "amv_edit", "minutes": round((dur or 0) / 60, 1), "title": (title or "")[:90]})
    body = {"built_from": str(TSV) + " + amv edit titles", "classes": sorted(CLASSES | {"amv_edit"}), "count": len(items),
            "stems": sorted({i["stem"] for i in items}), "items": items}
    OUT.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    print("mix-exclude.json: %d tracks (%s)" % (len(items), ", ".join("%s %d" % (c, sum(1 for i in items if i["class"] == c)) for c in sorted(CLASSES | {"amv_edit"}))))


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if argv and argv[0] == "--build":
        build()
        return 0
    s = stems()
    print("%d tracks excluded from Daily mixes, Radio, Brain Radio and brain playlists: %d mixes (%s), %d talk%s"
          % (len(s), len(_cache["mix"]), OUT, len(_cache["talk"]), " (talk off: %s)" % TALK_OFF if Path(TALK_OFF).exists() else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
