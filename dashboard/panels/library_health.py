"""Library > Health (18 Dec 2026, roadmap 48f step 2): the library health report on a page (pages/libraryhealth.js).

Reads digest/library-health.json, which `python -m sonomill.ops.library_health` writes (copies of the same audio, the
same song in two files, broken files, songs with no cover and songs with no genre; docs/designs/library-health-48f.md).
Scan now runs that scan in the background; it only reads the library. Ignore and Show again edit
digest/library-health-ignore.json ({"ids": [...]}) and take effect at once: the next scan keeps them apart too.
Nothing here changes a song. The fixes (keep one copy, download again, make a cover, tag the genre) are step 3, and
each will ask first.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import json
import os
import subprocess
import time

import common as c

ID = "library_health"
TITLE = "Library health"
ORDER = 34
TTL = 15
PAGE, TAB, SLOT, ICON = "library", "health", "main", "scan-eye"

KINDS = ("copies", "same_song", "broken", "no_cover", "no_genre")
TITLES = {"copies": "Copies of the same audio", "same_song": "Same song in two files", "broken": "Broken files",
          "no_cover": "No cover", "no_genre": "No genre"}
LIST_MAX = 400          # items sent to the page per list; the counts are always whole
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "t": 0.0}


def _digest():
    return _P(c.DIGEST)


def report_file():
    return _digest() / "library-health.json"


def ignore_file():
    return _digest() / "library-health-ignore.json"


def log_file():
    return _digest() / "library-health.log"


def read_ignore() -> list:
    d = c.read_json(ignore_file(), {}) or {}
    ids = d.get("ids") if isinstance(d, dict) else None
    return [str(i) for i in ids if isinstance(i, str) and i] if isinstance(ids, list) else []


def write_ignore(ids) -> None:
    f = ignore_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"ids": sorted(set(ids))}, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def running() -> bool:
    p = _job["p"]
    return bool(p and p.poll() is None)


def _tail(n=6):
    try:
        lines = log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [l for l in lines if l.strip()][-n:]


def _view(rep, ignore):
    """Every item from the report, split by the ignore list as it is now (an Ignore shows before the next scan)."""
    every = list(rep.get("items") or []) + list(rep.get("ignored_items") or [])
    seen, items, ignored = set(), [], []
    for it in every:
        if not isinstance(it, dict) or it.get("id") in seen or it.get("kind") not in KINDS:
            continue
        seen.add(it.get("id"))
        (ignored if it.get("id") in ignore else items).append(it)
    order = {k: i for i, k in enumerate(KINDS)}
    key = lambda it: (order[it["kind"]], str((it.get("paths") or [""])[0]).lower())   # noqa: E731
    items.sort(key=key)
    ignored.sort(key=key)
    return items, ignored


def get():
    rep = c.read_json(report_file(), None)
    ign = set(read_ignore())
    data = {"scanned": False, "running": running(), "log": _tail() if running() or _job["t"] else [],
            "titles": TITLES, "kinds": list(KINDS)}
    if not isinstance(rep, dict):
        data.update(counts=dict.fromkeys(KINDS, 0), items=[], ignored_items=[], ignored=0, files=0, at=None)
        return {"status": "info", "summary": "No scan yet", "data": data,
                "blocks": [{"type": "text", "text": "No library health scan yet. Scan now on Library > Health."}]}
    items, ignored = _view(rep, ign)
    counts = {k: sum(1 for it in items if it["kind"] == k) for k in KINDS}
    total = sum(counts.values())
    data.update(scanned=True, at=rep.get("at"), files=rep.get("files", 0), counts=counts, total=total,
                ignored=len(ignored), items=items[:LIST_MAX], ignored_items=ignored[:LIST_MAX],
                more=max(0, len(items) - LIST_MAX))
    status = "warn" if counts["broken"] or counts["copies"] else "ok"
    summary = "Nothing needs a look" if not total else "%d to look at (%s)" % (
        total, ", ".join("%d %s" % (counts[k], TITLES[k].lower()) for k in KINDS if counts[k]))
    return {"status": status, "summary": summary, "data": data,
            "blocks": [{"type": "stats", "items": [c.stat(TITLES[k], counts[k]) for k in KINDS]}]}


def _start(ctx):
    f = log_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as log:
        log.write("\n[%s] scan started\n" % time.strftime("%Y-%m-%d %H:%M"))
        log.flush()
        _job.update(p=subprocess.Popen([_sys.executable, "-m", "sonomill.ops.library_health", "--print"], cwd=str(c.NAV),
                                       stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                    t=time.time())
    ctx.log("library health: scan started")


def act(action, body, ctx):
    """scan: run the read-only scan in the background. ignore {id} / unignore {id}: hide an item or show it again.
    None of these changes a song, so none asks first."""
    body = body if isinstance(body, dict) else {}
    if action == "scan":
        if running():
            return 409, {"error": "A scan is already running."}
        _start(ctx)
        return 200, {"ok": True, "running": True, "message": "Scanning the library. Nothing is changed; the list updates when it ends."}
    if action in ("ignore", "unignore"):
        item = body.get("id")
        if not isinstance(item, str) or not item or len(item) > 2000 or item.split(":", 1)[0] not in KINDS:
            return 400, {"error": "Pick an item from the list."}
        ids = set(read_ignore())
        if action == "ignore":
            changed = item not in ids
            ids.add(item)
        else:
            changed = item in ids
            ids.discard(item)
        if changed:
            write_ignore(ids)
            ctx.log("library health: %s %s" % ("ignored" if action == "ignore" else "showing again", item[:120]))
        return 200, {"ok": True, "changed": changed,
                     "message": "Hidden from the list. Show it again under Ignored." if action == "ignore"
                     else "Back in the list."}
    return 404, {"error": "unknown action"}
