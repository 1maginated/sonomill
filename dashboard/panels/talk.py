r"""Talk (26 Nov 2026, docs/designs/talk-vs-music.md "Dashboard Talk panel", design tasks DT1, DT2, DT4, DT6; re-review R2, R4).

Data for the Library > Talk tab (static/app/js/pages/library.js, #/library/talk). Read-only except for one file:
  digest\talk.json            written only by the nightly classifier (talkclass.py, task T4; until it runs this file is missing,
                              and the tab shows the "never run" state)
  digest\talk-overrides.json  written only here, by the "set" and "undo" actions
  digest\talk-off.flag        present = talk sorting is off (the tab says so and offers no buttons)
  digest\mix-exclude.json     read only, for the R2 note "Still skipped as a long mix"

talk-overrides.json, in the shape mixlist._overrides() reads (a dict of entries under "items"; mixlist reads only "verdict"):
  {"version": 1, "items": {stem: {"verdict": "song" | "talk", "when": epoch seconds, "title": str (optional),
                                  "prev": the entry this one replaced, or null}}}
Undo (re-review R4) puts back "prev": the earlier entry (with its own "prev"), or no entry at all. Each write replaces the file
atomically (temp file, then os.replace) under one lock kept on the common module, so a panel hot-reload does not make a second lock.
A click names the state it saw ("from": that entry's "when", or null); if the file has changed since, the action answers 409 with a
sentence and writes nothing, so two quick clicks never lose a correction.

Listener isolation (design 7B): titles, channels and reasons are sent only for items the owner holds (the owner's uid in the item's
"holders", or, when an item has no holders list, sources.holdings()). Other items are a count per tab, nothing else.
20 Dec 2026 (roadmap 67, owner: "an admin should be able to see all of what's on the server"): that is now a switch,
users.json "hide_listener_titles", off by default. Off, every item is listed and can be corrected, and a song only other
listeners hold is marked "listener" (the page says it is in a listener's library). On, the 7B rule above holds.
The search box reads the owner's own library only (ndread.lib_sql for the owner). The dashboard gate (this PC or the owner's devices,
plus X-Dash) runs in server.py before act() is reached. No music file or tag is ever written.
"""
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path, PurePosixPath

import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

ID = "talk"
TITLE = "Talk"
ORDER = 45
TTL = 30
PAGE, TAB, SLOT, ICON = "library", "talk", "main", "headphones"

TALK = c.DIGEST / "talk.json"
OVERRIDES = c.DIGEST / "talk-overrides.json"
OFF_FLAG = c.DIGEST / "talk-off.flag"
MIX = c.DIGEST / "mix-exclude.json"
STALE_H = 36
PREV_DEPTH = 10                        # Undo history kept per item (older steps are dropped)
STEM_RE = re.compile(r'^[^\\/:*?"<>|\x00-\x1f]{1,120}$')
BY = {"auto": "auto", "name": "playlist", "override": "you", "provisional": "auto, provisional"}

# one lock for every write of talk-overrides.json in this process; kept on `common`, which never reloads
_LOCK = c.__dict__.setdefault("_talk_overrides_lock", threading.Lock())


class _Conflict(Exception):
    pass


class _Bad(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------- reading
def _read(path):
    """(state, value): state is "missing", "ok" or "bad" (exists but cannot be read or parsed)."""
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return "missing", None
    except OSError:
        return "bad", None
    try:
        return "ok", json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return "bad", None


def _epoch(v):
    """Epoch seconds from a number or an ISO 8601 string; None when neither."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str) and v.strip():
        try:
            return datetime.fromisoformat(v.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _entries():
    """(state, {stem: entry}) of talk-overrides.json. Entries without a song/talk verdict are ignored, as in mixlist."""
    st, raw = _read(OVERRIDES)
    if st != "ok":
        return st, {}
    rows = raw.get("items", raw) if isinstance(raw, dict) else None
    if rows is None:
        rows = {}
    if not isinstance(rows, dict):
        return "bad", {}
    out = {}
    for k, v in rows.items():
        if k == "version" and rows is raw:
            continue
        if isinstance(v, dict) and v.get("verdict") in ("talk", "song"):
            out[str(k)] = v
        elif v in ("talk", "song"):
            out[str(k)] = {"verdict": v}
    return "ok", out


def _mix_stems():
    st, raw = _read(MIX)
    try:
        return set(raw.get("stems") or []) if st == "ok" else set()
    except AttributeError:
        return set()


def hide_listener_titles() -> bool:
    """users.json "hide_listener_titles" (roadmap 67, off by default): True keeps other listeners' titles a count only."""
    try:
        from sonomill.core import users as U
        raw = json.loads(Path(U.CONFIG).read_text(encoding="utf-8-sig"))
    except Exception:
        return False
    return isinstance(raw, dict) and raw.get("hide_listener_titles") is True


def _owner_held(items):
    """Stems the owner holds. Uses each item's holders[] when it has one; sources.holdings() only for items that have none."""
    from sonomill.core import users as U
    owner = U.OWNER_UID
    held, unknown = set(), []
    for stem, it in items.items():
        h = it.get("holders") if isinstance(it, dict) else None
        if isinstance(h, list):
            if owner in h:
                held.add(stem)
        else:
            unknown.append(stem)
    if unknown:
        try:
            from sonomill.fetch import sources as S
            hold = S.holdings()
            held |= {s for s in unknown if owner in hold.get(s, set())}
        except Exception:
            pass                                   # fail closed: no title for an item whose holder is unknown
    return held


# ------------------------------------------------------------------------------------------------------------- get()
def _row(stem, it, ov, mix, built):
    """One visible row. `it` is the talk.json item ({} when the stem is only in the overrides file)."""
    # 1 Dec 2026: the row already shows the score as "speech 0.99", so the classifier's "clap 0.993" reason is dropped here
    reasons = [str(r) for r in (it.get("reasons") or []) if str(r).strip() and not str(r).startswith("clap ")][:2]
    score = it.get("score")
    raw = it.get("verdict") if it.get("verdict") in ("talk", "song", "unsure") else None
    when = _epoch(ov.get("when")) if ov else None
    mins = it.get("minutes")
    return {"stem": stem,
            "title": str(it.get("title") or (ov or {}).get("title") or stem),
            "channel": str(it.get("channel") or it.get("artist") or ""),
            "minutes": round(float(mins)) if isinstance(mins, (int, float)) and not isinstance(mins, bool) else None,
            "score": round(float(score), 2) if isinstance(score, (int, float)) and not isinstance(score, bool) else None,
            "reasons": reasons,
            "by": "you" if ov else BY.get(str(it.get("decided_by") or ""), str(it.get("decided_by") or "auto")),
            "raw": raw,
            "verdict": ov["verdict"] if ov else ("talk" if raw == "talk" else "song"),
            "override": {"verdict": ov["verdict"], "when": ov.get("when")} if ov else None,
            "undo_to": ((ov.get("prev") or {}).get("verdict") if ov else None),
            "pending": bool(ov) and (built is None or (when or 0) > built),
            "mix": stem in mix,
            "added": _epoch(it.get("added")) or 0}


def get():
    off = OFF_FLAG.exists()
    tst, talk = _read(TALK)
    ost, ovs = _entries()
    base = {"off": off, "overrides_bad": ost == "bad", "stale_h": STALE_H}
    if off:
        return {"status": "ok", "summary": "talk sorting is off", "data": dict(base, state="off"), "blocks": []}
    if tst == "missing":
        return {"status": "ok", "summary": "talk sorting has not run yet", "data": dict(base, state="never"), "blocks": []}
    if tst == "bad" or not isinstance(talk, dict) or not isinstance(talk.get("items") or {}, dict):
        return {"status": "warn", "summary": "talk.json cannot be read",
                "data": dict(base, state="error", error="digest\\talk.json cannot be read."), "blocks": []}
    if talk.get("enabled", True) is False:
        return {"status": "ok", "summary": "talk sorting is off", "data": dict(base, state="off"), "blocks": []}

    items = {str(k): v for k, v in (talk.get("items") or {}).items() if isinstance(v, dict)}
    built = _epoch(talk.get("built"))
    mix = _mix_stems()
    every = dict(items)
    for stem in ovs:
        every.setdefault(stem, {})
    held = _owner_held(every)
    hide = hide_listener_titles()
    rows = {"talk": [], "unsure": [], "corrected": []}
    hidden = {"talk": 0, "unsure": 0, "corrected": 0}
    for stem, it in every.items():
        ov = ovs.get(stem)
        if ov:
            tab = "corrected"
        elif it.get("verdict") == "talk":
            tab = "talk"
        elif it.get("verdict") == "unsure":
            tab = "unsure"
        else:
            continue
        if stem in held:
            rows[tab].append(_row(stem, it, ov, mix, built))
        elif not hide:                             # roadmap 67: admins see every song on the server
            rows[tab].append(dict(_row(stem, it, ov, mix, built), listener=True))
        else:
            hidden[tab] += 1                       # design 7B: a count only, never a title
    rows["talk"].sort(key=lambda r: -r["added"])
    rows["unsure"].sort(key=lambda r: -(r["score"] if r["score"] is not None else -1))
    rows["corrected"].sort(key=lambda r: -(_epoch((r["override"] or {}).get("when")) or 0))
    for rs in rows.values():
        for r in rs:
            r.pop("added", None)
    counts = {k: len(rows[k]) + hidden[k] for k in rows}
    age_h = (time.time() - built) / 3600 if built else None
    stale = age_h is None or age_h > STALE_H
    state = "empty" if not any(counts.values()) else "ok"
    summary = "%d talk · %d unsure · %d corrected" % (counts["talk"], counts["unsure"], counts["corrected"])
    return {"status": "warn" if stale or ost == "bad" else "ok", "summary": summary,
            "data": dict(base, state=state, built=built, stale=stale, counts=counts, hidden=hidden, rows=rows), "blocks": []}


# ----------------------------------------------------------------------------------------------------------- actions
def _write(entries):
    """Replace talk-overrides.json atomically. Windows refuses os.replace while a reader has the file open, so retry briefly."""
    body = {"version": 1, "items": entries}
    data = (json.dumps(body, indent=1, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    tmp = OVERRIDES.with_name(OVERRIDES.name + ".tmp-%d" % os.getpid())
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    for i in range(20):
        try:
            os.replace(tmp, OVERRIDES)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    raise _Conflict("The overrides file is busy, so nothing was changed. Try again in a moment.")


def _raw_entries():
    """Every entry in the file as stored (for writing back). Refuses to write over a file it cannot read."""
    st, raw = _read(OVERRIDES)
    if st == "missing":
        return {}
    if st == "bad":
        raise _Conflict("digest\\talk-overrides.json cannot be read, so nothing was changed. Fix or delete that file, then try again.")
    rows = raw.get("items", raw) if isinstance(raw, dict) else None
    if not isinstance(rows, dict):
        raise _Conflict("digest\\talk-overrides.json is not in the expected shape, so nothing was changed.")
    return {str(k): v for k, v in rows.items() if not (k == "version" and rows is raw)}


def _stem(body):
    stem = str(body.get("stem") or "")
    if not STEM_RE.match(stem):
        raise _Bad("bad item id")
    return stem


def _same(entry, seen):
    """Is the stored entry the one the page saw? seen is that entry's "when", or None for no override."""
    cur = entry.get("when") if isinstance(entry, dict) and entry.get("verdict") in ("talk", "song") else None
    if cur is None or seen is None:
        return cur is None and seen is None
    return _epoch(cur) is not None and _epoch(seen) is not None and abs(_epoch(cur) - _epoch(seen)) < 1e-6


def _trim(entry, depth=PREV_DEPTH):
    if not isinstance(entry, dict):
        return None
    out = {k: v for k, v in entry.items() if k != "prev"}
    if depth > 1 and isinstance(entry.get("prev"), dict):
        out["prev"] = _trim(entry["prev"], depth - 1)
    else:
        out["prev"] = None
    return out


def _owner_library_title(stem):
    """The title of the owner's own song with this file stem, or None when the owner's library has no such file."""
    from sonomill.core import ndread
    from sonomill.core import users as U
    con = ndread.connect()
    try:
        lib, args = ndread.lib_sql("", U.OWNER_UID, con)
        pat = "%/" + stem.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"
        for path, title in con.execute("select path, title from media_file where replace(path, '\\', '/') like ? escape '\\' and"
                                       + lib + "limit 5", [pat] + args):
            if PurePosixPath(str(path).replace("\\", "/")).stem == stem:
                return str(title or stem)
    finally:
        con.close()
    return None


def _set(body, ctx):
    stem, verdict = _stem(body), body.get("verdict")
    if verdict not in ("talk", "song"):
        raise _Bad("verdict must be talk or song")
    if OFF_FLAG.exists():
        raise _Conflict("Talk sorting is off, so nothing was changed. Delete digest\\talk-off.flag to turn it back on.")
    _, talk = _read(TALK)
    items = (talk.get("items") or {}) if isinstance(talk, dict) and isinstance(talk.get("items") or {}, dict) else {}
    title = None
    with _LOCK:
        entries = _raw_entries()
        cur = entries.get(stem)
        if not _same(cur, body.get("from")):
            raise _Conflict("This item changed since the page loaded, so nothing was changed.")
        if stem in items:
            if hide_listener_titles() and stem not in _owner_held({stem: items[stem]}):
                raise _Bad("that item is not in your library")
        elif cur is None:
            title = _owner_library_title(stem)      # marked from the search box: must be one of the owner's own songs
            if title is None:
                raise _Bad("that item is not in your library")
        now = round(time.time(), 3)
        last = max([_epoch(e.get("when")) or 0 for e in entries.values() if isinstance(e, dict)] + [0])
        if now <= last:
            now = round(last + 0.001, 3)
        new = {"verdict": verdict, "when": now, "prev": _trim(cur) if isinstance(cur, dict) and cur.get("verdict") in ("talk", "song") else None}
        if title or (isinstance(cur, dict) and cur.get("title")):
            new["title"] = title or cur.get("title")
        entries[stem] = new
        _write(entries)
    ctx.log("talk: %s -> %s" % (stem, verdict))
    words = "Moved to songs." if verdict == "song" else "Moved to talk."
    return 200, {"ok": True, "stem": stem, "verdict": verdict, "when": now, "message": words + " Undo available."}


def _undo(body, ctx):
    stem = _stem(body)
    with _LOCK:
        entries = _raw_entries()
        cur = entries.get(stem)
        if not isinstance(cur, dict) or cur.get("verdict") not in ("talk", "song"):
            raise _Conflict("There is no correction to undo for this item.")
        if not _same(cur, body.get("from")):
            raise _Conflict("This item changed since the page loaded, so nothing was undone.")
        prev = cur.get("prev")
        if isinstance(prev, dict) and prev.get("verdict") in ("talk", "song"):
            entries[stem] = prev
        else:
            entries.pop(stem, None)
        _write(entries)
    back = entries.get(stem, {}).get("verdict")
    ctx.log("talk: undo %s -> %s" % (stem, back or "no override"))
    return 200, {"ok": True, "stem": stem, "verdict": back, "message": "Undone."}


def _search(body):
    """Owner's own songs whose title contains the text (read-only)."""
    q = " ".join(str(body.get("q") or "").split())[:80]
    if len(q) < 2:
        return 200, {"ok": True, "rows": []}
    from sonomill.core import ndread
    from sonomill.core import users as U
    _, talk = _read(TALK)
    items = (talk.get("items") or {}) if isinstance(talk, dict) and isinstance(talk.get("items") or {}, dict) else {}
    _, ovs = _entries()
    mix = _mix_stems()
    pat = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    con = ndread.connect()
    try:
        lib, args = ndread.lib_sql("", U.OWNER_UID, con)
        found = con.execute("select path, title, artist, duration from media_file where lower(title) like ? escape '\\' and" + lib
                            + "order by title limit 40", [pat] + args).fetchall()
    finally:
        con.close()
    rows, seen = [], set()
    for path, title, artist, dur in found:
        stem = PurePosixPath(str(path).replace("\\", "/")).stem
        if stem in seen or not STEM_RE.match(stem):
            continue
        seen.add(stem)
        it = dict(items.get(stem) or {})
        it.setdefault("title", title)
        it.setdefault("channel", artist)
        if "minutes" not in it and isinstance(dur, (int, float)):
            it["minutes"] = dur / 60.0
        r = _row(stem, it, ovs.get(stem), mix, None)
        r.pop("added", None)
        r["pending"] = False
        rows.append(r)
        if len(rows) >= 25:
            break
    return 200, {"ok": True, "rows": rows}


def act(action, body, ctx):
    try:
        if action == "set":
            return _set(body, ctx)
        if action == "undo":
            return _undo(body, ctx)
        if action == "search":
            return _search(body)
        return 404, {"error": "unknown action"}
    except _Conflict as e:
        return 409, {"error": str(e)}
    except _Bad as e:
        return 400, {"error": str(e)}
