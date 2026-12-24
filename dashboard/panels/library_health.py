"""Library > Health (18 Dec 2026, roadmap 48f step 2): the library health report on a page (pages/libraryhealth.js).

Reads digest/library-health.json, which `python -m sonomill.ops.library_health` writes (copies of the same audio, the
same song in two files, broken files, songs with no cover and songs with no genre; docs/designs/library-health-48f.md).
Scan now runs that scan in the background; it only reads the library. Ignore and Show again edit
digest/library-health-ignore.json ({"ids": [...]}) and take effect at once: the next scan keeps them apart too.
Step 3 (18 Dec, sonomill/ops/health_fix.py): Keep this one on a copies item moves the other copies out of the library
to the duplicates quarantine, after asking, and Undo puts them back. Step 3b (19 Dec): Try the genre again on a
"No genre" item asks, then puts the song on sonomill/tags/genre_redo.py's list, so the next nightly genre pass
classifies it again (a song it looked at before is otherwise never looked at again). Step 3b part 2 (20 Dec): Download
again on a broken YouTube song asks, then puts it on the nightly repair pass's list (sonomill/ops/redownload.py) and
starts that pass for this one song at once; the pass swaps in a fresh copy only once it plays, so the song never
leaves the library. Step 3b part 3 (20 Dec): Find a cover on a "No cover" song looks it up on MusicBrainz and the
Cover Art Archive in the background (sonomill/ops/cover_lookup.py; only reads the song) and shows the picture found;
Use this cover asks, then writes it into the file, and Recent covers has an Undo.
Roadmap 55 step 2 (22 Dec 2026): Use the better copy on a "Same song in two files" item asks, then puts the better copy
in the other one's place in the background (sonomill/ops/better_copy.py), history kept; Recent fixes has its Undo.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import json
import os
import subprocess
import threading
import time

import common as c
from sonomill.core.durable import replace_retry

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
_fetch = {"p": None, "key": None}     # the repair pass started by Download again (one song at a time)
_looks = {}                           # song key -> the Find a cover thread looking it up
_looks_lock = threading.Lock()
LOOKS_MAX = 4                         # looks at once (MusicBrainz takes one call a second for the whole machine)
PREVIEWS_MAX = 40                     # different pictures sent to the page; songs that share one count once
BATCH_MAX = 300                       # songs one press of Find covers looks up (MusicBrainz: one call a second)
_batch = {"t": None, "what": "", "done": 0, "total": 0, "found": 0, "stop": False, "note": ""}


def _fix():
    from sonomill.ops import health_fix
    return health_fix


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
    replace_retry(tmp, f)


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
            "titles": TITLES, "kinds": list(KINDS), "fixes": _recent(), "genre_waiting": _genre_waiting(),
            "redownload": _redownload_state(), "covers": {}, "cover_fixes": _cover_recent(),
            "better": _better_state(), "cover_batch": None}
    if not isinstance(rep, dict):
        data.update(counts=dict.fromkeys(KINDS, 0), items=[], ignored_items=[], ignored=0, files=0, at=None)
        return {"status": "info", "summary": "No scan yet", "data": data,
                "blocks": [{"type": "text", "text": "No library health scan yet. Scan now on Library > File check."}]}
    items, ignored = _view(rep, ign)
    counts = {k: sum(1 for it in items if it["kind"] == k) for k in KINDS}
    total = sum(counts.values())
    from sonomill.ops import library_health as scan
    checks = rep.get("checks")
    data.update(old_scan=not isinstance(checks, int) or checks < scan.CHECKS)      # before what this page can offer
    data.update(scanned=True, at=rep.get("at"), files=rep.get("files", 0), counts=counts, total=total,
                ignored=len(ignored), items=items[:LIST_MAX], ignored_items=ignored[:LIST_MAX],
                more=max(0, len(items) - LIST_MAX), covers=_cover_state(items[:LIST_MAX]))
    data["cover_batch"] = _batch_state(items, data["covers"])
    status = "warn" if counts["broken"] or counts["copies"] else "ok"
    summary = "Nothing needs a look" if not total else "%d to look at (%s)" % (
        total, ", ".join("%d %s" % (counts[k], TITLES[k].lower()) for k in KINDS if counts[k]))
    return {"status": status, "summary": summary, "data": data,
            "blocks": [{"type": "stats", "items": [c.stat(TITLES[k], counts[k]) for k in KINDS]}]}


def _genre_waiting():
    try:
        from sonomill.tags import genre_redo
        return genre_redo.ids(c.NAV)
    except Exception:
        return []


def _genre(body, ctx):
    item_id = body.get("id")
    if not isinstance(item_id, str) or not item_id.startswith("no_genre:"):
        return 400, {"error": "Pick a song with no genre."}
    item = _find(item_id)
    if not item:
        return 404, {"error": "That item is no longer on the report. Scan again."}
    paths, keys = item.get("paths") or [], [k for k in item.get("keys") or [] if isinstance(k, str) and k]
    if not keys:
        return 400, {"error": "That item has no song to try again."}
    from sonomill.tags import genre_redo, ownership
    if paths and not ownership.is_sonomills(paths[0]) and not ownership.write_others():
        return 400, {"error": "Sonomill didn't add this song, and Library > Overview's switch \"Write tags into songs "
                              "Sonomill didn't add\" is off, so the genre pass leaves it alone. Turn it on first."}
    ctx.need_confirm(body, "Have tonight's genre pass try %s again? If it can name a genre, it writes it into the file; "
                     "a genre write can be undone with the genre tagger's --undo." % (paths[0] if paths else keys[0]))
    n = genre_redo.ask(keys, c.NAV)
    ctx.log("library health: genre again for %s" % ", ".join(keys)[:120])
    return 200, {"ok": True, "changed": bool(n),
                 "message": "The genre pass tries it again tonight." if n else "It's already waiting for tonight's genre pass."}


def _redl():
    from sonomill.ops import redownload
    return redownload


def fetching():
    p = _fetch["p"]
    return _fetch["key"] if p and p.poll() is None else None


def _redownload_state():
    """{key: {"status": waiting | trying | gave_up | fetching, "tries", "note"}} for songs asked for on this page."""
    try:
        out = _redl().waiting(c.NAV)
    except Exception:
        return {}
    now = fetching()
    if now in out and out[now]["status"] != "gave_up":
        out[now]["status"] = "fetching"
    return out


def _start_fetch(key, ctx):
    """Run the repair pass for this one song in the background. It leaves the song alone while a pipeline step holds
    a lock (the nightly pass then picks it up), and never runs twice at once."""
    if fetching():
        return False
    f = _digest() / "library-health-redownload.log"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as log:
        log.write("\n[%s] download again: %s\n" % (time.strftime("%Y-%m-%d %H:%M"), key))
        log.flush()
        _fetch.update(p=subprocess.Popen([_sys.executable, "-m", "sonomill.audio.repair_bad_audio", "--id", key],
                                         cwd=str(c.NAV), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         creationflags=NO_WIN, env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                      key=key)
    ctx.log("library health: download again started for %s" % key)
    return True


def _redownload(body, ctx):
    item_id = body.get("id")
    if not isinstance(item_id, str) or not item_id.startswith("broken:"):
        return 400, {"error": "Pick a broken song."}
    item = _find(item_id)
    if not item:
        return 404, {"error": "That item is no longer on the report. Scan again."}
    paths, keys = item.get("paths") or [], [k for k in item.get("keys") or [] if isinstance(k, str) and k]
    rd = _redl()
    if not keys or not paths or item.get("fix") != "redownload" or not rd.can_fetch(paths[0]) or keys[0] != _P(paths[0]).stem:
        return 400, {"error": "Only songs Sonomill downloaded from YouTube can be downloaded again. Replace this file "
                              "with a good copy instead."}
    key = keys[0]
    ctx.need_confirm(body, "Download a fresh copy of %s from YouTube? It replaces the file only once the new copy plays; "
                     "the old file is kept in the bad-audio-quarantine folder. If the video is gone or the new copy is "
                     "bad too, the song stays as it is." % paths[0])
    changed = rd.ask(key, c.NAV)
    started = _start_fetch(key, ctx)
    ctx.log("library health: download again for %s" % key)
    if started:
        msg = "Downloading a fresh copy now. This page shows when it's done; a scan afterwards takes it off the list."
    elif fetching() == key:
        msg = "It's already downloading."
    else:
        msg = "Another song is downloading again right now, so this one waits for tonight's repair pass."
    return 200, {"ok": True, "changed": changed, "started": started, "message": msg}


def _cl():
    from sonomill.ops import cover_lookup
    return cover_lookup


def looking():
    with _looks_lock:
        return {k for k, t in _looks.items() if t.is_alive()}


def _cover_state(items):
    """{key: {"status": looking | found | none | error | used, "why", "release_title", "px", "preview"}} for the
    "No cover" songs on the list that someone looked up."""
    try:
        cl = _cl()
        saved = cl.states(_digest())
    except Exception:
        return {}
    busy, out, pics = looking(), {}, {}               # pics: picture hash -> the song key that carries its preview
    for it in items:
        if it.get("kind") != "no_cover" or not it.get("keys"):
            continue
        key = it["keys"][0]
        st = dict(saved.get(key) or {})
        if key in busy:
            st["status"] = "looking"
        elif st.get("status") == "looking":         # a look the dashboard lost when it restarted
            st = {"status": "error", "why": "The look stopped before it ended. Try again."}
        if not st:
            continue
        sha = st.pop("sha1", None) or key
        if st.get("status") == "found":
            if sha in pics:
                st["preview_of"] = pics[sha]           # the same album's cover, already sent with that song
            elif len(pics) < PREVIEWS_MAX:
                st["preview"] = cl.preview(_digest(), key)
                if st["preview"]:
                    pics[sha] = key
        out[key] = st
    return out


def _cover_recent():
    try:
        return _cl().recent(_digest(), 10)
    except Exception:
        return []


def _cover_item(body):
    item_id = body.get("id")
    if not isinstance(item_id, str) or not item_id.startswith("no_cover:"):
        return None, (400, {"error": "Pick a song with no cover."})
    item = _find(item_id)
    if not item:
        return None, (404, {"error": "That item is no longer on the report. Scan again."})
    paths, keys = item.get("paths") or [], [k for k in item.get("keys") or [] if isinstance(k, str) and k]
    if not paths or not keys:
        return None, (400, {"error": "That item has no song to look up."})
    return (keys[0], paths[0]), None


def _run_look(key, rel):
    try:
        _cl().look(key, rel, c.LIB, _digest())
    except Exception as e:                          # never leave it "looking"
        try:
            _cl()._save(_digest(), key, rel, {"status": "error", "why": "The look failed (%s)." % type(e).__name__})
        except Exception:
            pass


def _find_cover(body, ctx):
    """Look the song up in the background. It only reads the song, so it doesn't ask."""
    got, err = _cover_item(body)
    if err:
        return err
    key, rel = got
    with _looks_lock:
        for k in [k for k, t in _looks.items() if not t.is_alive()]:
            _looks.pop(k)
        if key in _looks:
            return 200, {"ok": True, "changed": False, "message": "Already looking for this one."}
        if len(_looks) >= LOOKS_MAX:
            return 409, {"error": "Sonomill is looking up %d songs already. Try this one when they're done." % LOOKS_MAX}
        _cl().mark_looking(key, rel, _digest())
        t = threading.Thread(target=_run_look, args=(key, rel), name="find-cover", daemon=True)
        _looks[key] = t
        t.start()
    ctx.log("library health: find a cover for %s" % rel[:120])
    return 200, {"ok": True, "changed": True, "looking": True,
                 "message": "Looking it up on MusicBrainz and the Cover Art Archive. Nothing changes until you pick Use this cover."}


def _use_cover(body, ctx):
    got, err = _cover_item(body)
    if err:
        return err
    key, rel = got
    cl = _cl()
    from sonomill.tags import ownership
    if not ownership.is_sonomills(rel) and not ownership.write_others():
        return 400, {"error": "Sonomill didn't add this song, and Library > Overview's switch \"Write tags into songs "
                              "Sonomill didn't add\" is off, so its file stays as it is. Turn it on first, or add a cover "
                              "image to its folder by hand."}
    if not cl.can_write(rel):
        return 400, {"error": "Sonomill can put a picture into MP3, FLAC and M4A files. Add one to this file by hand."}
    st = cl.state(_digest(), key)
    if st.get("status") != "found":
        return 400, {"error": "There's no cover found for this song yet. Find a cover first."}
    what = (" (from %s)" % st["release_title"]) if st.get("release_title") else ""
    ctx.need_confirm(body, "Put this cover%s into %s? Navidrome shows it after its next scan. Undo on this page takes "
                     "it out again." % (what, rel))
    try:
        rec = cl.use(key, rel, c.LIB, _digest())
    except ValueError as e:
        return 400, {"error": str(e)}
    _drop("no_cover:" + key)
    ctx.log("library health: cover added to %s (%s)" % (rel[:120], rec["run"]))
    return 200, {"ok": True, "run": rec["run"], "message": "Cover added. Navidrome shows it after its next scan."}


# 22 Dec 2026 (roadmap 48h): covers for many songs at once, for a library brought along with its art missing
def _batch_running():
    t = _batch["t"]
    return bool(t and t.is_alive())


def _no_covers(items):
    return [(it["keys"][0], it["paths"][0]) for it in items if it.get("kind") == "no_cover" and it.get("keys") and it.get("paths")]


def _shown(items, covers):
    """[(key, rel)] of the covers found whose picture is on the page: Use the covers never writes one nobody could look at."""
    return [s for s in _no_covers(items) if covers.get(s[0], {}).get("status") == "found"
            and (covers[s[0]].get("preview") or covers[s[0]].get("preview_of"))]


def _batch_state(items, covers):
    """What Find covers and Use the covers found show: the songs still to look up, the covers found, and the work going on."""
    songs = _no_covers(items)
    try:
        saved = _cl().states(_digest())
    except Exception:
        saved = {}
    status = [(saved.get(k) or {}).get("status") for k, _rel in songs]
    shown = len(_shown(items, covers))
    out = {"songs": len(songs), "found": shown, "more_found": status.count("found") - shown, "todo": sum(1 for s in status if s not in ("found", "used", "none")),
           "running": _batch_running(), "note": _batch["note"]}
    if out["running"]:
        out.update({k: _batch[k] for k in ("what", "done", "total")}, got=_batch["found"], stopping=_batch["stop"])
    return out


def _start_batch(what, total, work):
    """Run work(step) on its own thread, one batch at a time. -> False when one is running."""
    with _looks_lock:
        if _batch_running():
            return False
        _batch.update(what=what, done=0, total=total, found=0, stop=False, note="")

        def step(done, found):
            _batch.update(done=done, found=found)

        def go():
            try:
                _batch["note"] = work(step)
            except Exception as e:
                _batch["note"] = "It stopped early (%s). What was done so far is kept." % type(e).__name__
        t = threading.Thread(target=go, name="cover-batch", daemon=True)
        _batch["t"] = t
        t.start()
    return True


def _report_songs():
    rep = c.read_json(report_file(), None)
    return _no_covers(_view(rep, set(read_ignore()))[0]) if isinstance(rep, dict) else []


def _find_covers(ctx):
    """Look up every song on the No cover list, in the background. Only reads, so it doesn't ask."""
    songs = _report_songs()
    if not songs:
        return 400, {"error": "No song on the list is missing a cover."}
    saved = _cl().states(_digest())
    songs = [s for s in songs if (saved.get(s[0]) or {}).get("status") not in ("found", "used")]
    if not songs:
        return 400, {"error": "Every song on the list has a cover found already."}
    songs.sort(key=lambda s: (saved.get(s[0]) or {}).get("at") or 0)      # not looked up yet first, then the oldest look
    songs = sorted(songs[:BATCH_MAX], key=lambda s: s[1].lower())          # an album's songs together

    def work(step):
        r = _cl().look_many(songs, c.LIB, _digest(), step=step, stop=lambda: _batch["stop"])
        more = " %d services didn't answer; press it again later." % r["errors"] if r["errors"] else ""
        return "Looked up %d songs: a cover for %d, none for %d.%s" % (len(songs), r["found"], r["none"], more)
    if not _start_batch("look", len(songs), work):
        return 409, {"error": "Covers are being worked on already. Wait until that ends."}
    ctx.log("library health: find covers for %d songs" % len(songs))
    return 200, {"ok": True, "message": "Looking up %d songs, about one a second. Nothing changes until you use the covers." % len(songs)}


def _use_covers(body, ctx):
    """Write every cover found into its song, after asking. Songs Sonomill didn't add need the 48c switch."""
    from sonomill.tags import ownership
    cl, data = _cl(), get()["data"]
    found = _shown(data["items"], data["covers"])
    if not found:
        return 400, {"error": "No covers are found yet. Find covers first."}
    others = ownership.write_others()
    ok = [s for s in found if cl.can_write(s[1]) and (others or ownership.is_sonomills(s[1]))]
    left = len(found) - len(ok)
    if not ok:
        return 400, {"error": "Sonomill didn't add these songs, and Library > Overview's switch \"Write tags into songs Sonomill "
                              "didn't add\" is off, so they stay as they are. Turn it on first."}
    ctx.need_confirm(body, "Put the covers found into %d song%s? Look through the pictures first and press Ignore on a wrong one. %s"
                     "Undo on this page takes them all out again." % (
                         len(ok), "" if len(ok) == 1 else "s",
                         "%d more stay as they are: Sonomill may not write into them. " % left if left else ""))

    def work(step):
        r = cl.use_many(ok, c.LIB, _digest(), step=step)
        for key in r["used"]:
            _drop("no_cover:" + key)
        skipped = " %d were left as they were, for example %s: %s" % (len(r["skipped"]), r["skipped"][0][0], r["skipped"][0][1]) \
            if r["skipped"] else ""
        return "Covers added to %d songs. Navidrome shows them after its next scan.%s" % (len(r["used"]), skipped)
    if not _start_batch("use", len(ok), work):
        return 409, {"error": "Covers are being worked on already. Wait until that ends."}
    ctx.log("library health: use the covers found for %d songs" % len(ok))
    return 200, {"ok": True, "message": "Adding %d covers." % len(ok)}


def _undo_covers(rec, body, ctx):
    ctx.need_confirm(body, "Take these %d covers out of their songs again? A song whose picture changed since stays as it is." % rec["songs"])

    def work(step):
        r = _cl().undo(rec["run"], c.LIB, _digest())
        return "Covers taken out of %d songs.%s Scan again to see them on the list." % (
            r["songs"], " %d had changed and stayed." % r["left"] if r["left"] else "")
    if not _start_batch("undo", rec["songs"], work):
        return 409, {"error": "Covers are being worked on already. Wait until that ends."}
    ctx.log("library health: take covers out again (%s)" % rec["run"])
    return 200, {"ok": True, "message": "Taking the covers out."}


def _undo_cover(body, ctx):
    run = body.get("run")
    rec = next((r for r in _cover_recent() if r.get("run") == run), None)
    if not rec:
        return 404, {"error": "That cover isn't on record."}
    if rec.get("songs"):
        return _undo_covers(rec, body, ctx)
    ctx.need_confirm(body, "Take the cover out of %s again?" % rec.get("rel"))
    try:
        res = _cl().undo(rec["run"], c.LIB, _digest())
    except ValueError as e:
        return 400, {"error": str(e)}
    ctx.log("library health: cover taken out of %s (%s)" % (str(rec.get("rel"))[:120], rec["run"]))
    return 200, dict(res, message="Cover taken out. Scan again to see the song on the list.")


def _recent():
    try:
        return _fix().recent(_digest(), 10)
    except Exception:
        return []


def _find(item_id):
    rep = c.read_json(report_file(), None)
    if not isinstance(rep, dict):
        return None
    for it in list(rep.get("items") or []) + list(rep.get("ignored_items") or []):
        if isinstance(it, dict) and it.get("id") == item_id:
            return it
    return None


def _drop(item_id):
    """Take a fixed item off the saved report, so the page doesn't offer it again before the next scan."""
    f = report_file()
    rep = c.read_json(f, None)
    if not isinstance(rep, dict):
        return
    for k in ("items", "ignored_items"):
        rep[k] = [it for it in rep.get(k) or [] if not (isinstance(it, dict) and it.get("id") == item_id)]
    rep["counts"] = {k: sum(1 for it in rep.get("items") or [] if it.get("kind") == k) for k in KINDS}
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_retry(tmp, f)


def _keep(body, ctx):
    item_id, keep = body.get("id"), body.get("keep")
    if not isinstance(item_id, str) or not item_id.startswith("copies:") or not isinstance(keep, str) or not keep:
        return 400, {"error": "Pick the copy to keep."}
    item = _find(item_id)
    if not item:
        return 404, {"error": "That item is no longer on the report. Scan again."}
    if keep not in (item.get("paths") or []):
        return 400, {"error": "Pick the copy to keep from this item."}
    others = [p for p in item["paths"] if p != keep]
    from sonomill.tags import ownership
    own = [p for p in others if ownership.is_sonomills(p)]
    if own:
        return 400, {"error": "%s is one of Sonomill's own songs, so it stays. Keep it and move the others instead." % own[0]}
    ctx.need_confirm(body, "Keep %s and move %s out of the library to the duplicates quarantine? Navidrome forgets "
                     "the plays, stars and playlist places of the moved %s. Undo on this page puts %s back."
                     % (keep, ", ".join(others), "copy" if len(others) == 1 else "copies",
                        "it" if len(others) == 1 else "them"))
    try:
        res = _fix().keep_one(item, keep, c.LIB, c.MUSIC, _digest())
    except ValueError as e:
        return 400, {"error": str(e)}
    if res["moved"]:
        _drop(item_id)
    ctx.log("library health: kept %s, moved %d (%s)" % (keep[:120], res["moved"], res["run"]))
    return 200, res


_swap = {"id": None, "t": None, "last": {}}      # the item being swapped, its thread, {item id: why it didn't work}


def _bc():
    from sonomill.ops import better_copy
    return better_copy


def swapping():
    t = _swap["t"]
    return _swap["id"] if t and t.is_alive() else None


def _better_state():
    """{item id: {"status": "swapping" | "error", "why"}} for Use the better copy."""
    out = {k: {"status": "error", "why": v} for k, v in _swap["last"].items()}
    now = swapping()
    if now:
        out[now] = {"status": "swapping"}
    return out


def _run_swap(item, log):
    try:
        res = _bc().swap(item, c.LIB, c.MUSIC, _digest())
        _drop(item["id"])
        log("library health: used the better copy %s for %d song(s) (%s)" % (str(item.get("better"))[:120], res["swapped"], res["run"]))
    except ValueError as e:
        _swap["last"][item["id"]] = str(e)
    except Exception as e:                          # never leave it "swapping" without a word
        _swap["last"][item["id"]] = "It didn't work (%s). Nothing more was changed; see Recent fixes." % type(e).__name__
        log("library health: better copy failed: %s: %s" % (type(e).__name__, str(e)[:200]))


def _better(body, ctx):
    item_id = body.get("id")
    if not isinstance(item_id, str) or not item_id.startswith("same_song:"):
        return 400, {"error": "Pick a song with a better copy."}
    item = _find(item_id)
    if not item:
        return 404, {"error": "That item is no longer on the report. Scan again."}
    if swapping():
        return 409, {"error": "Another song is being swapped right now. Try again when it's done."}
    try:
        p = _bc().plan(item, c.LIB)
    except ValueError as e:
        return 400, {"error": str(e)}
    s = p["swaps"][0]
    ctx.need_confirm(body, "Put the better copy (%s) in the place of %s? Listen to both first: they should be the same recording. "
                     "The song becomes %s and keeps its plays, likes, playlists, tags and cover. %s stays where it is, "
                     "and the old file moves to the duplicates quarantine. Undo on this page puts it back."
                     % (p["label"], ", ".join(x["old"] for x in p["swaps"]), s["label"], p["better"]))
    _swap["last"].pop(item_id, None)
    t = threading.Thread(target=_run_swap, args=(item, ctx.log), daemon=True)
    _swap.update(id=item_id, t=t)
    t.start()
    return 200, {"ok": True, "started": True, "message": "Making the new copy now. This page shows when it's in."}


def _undo(body, ctx):
    run = body.get("run")
    fix = next((r for r in _recent() if r["run"] == run), None)
    if not fix:
        return 404, {"error": "That fix isn't on record."}
    if fix.get("kind") == "better":
        ctx.need_confirm(body, "Put the old file of %s back in its place? The better copy goes to the duplicates quarantine, "
                         "and the song keeps its plays, likes and playlists." % ", ".join(fix["paths"]))
    else:
        ctx.need_confirm(body, "Put %s back in the library? The kept copy stays where it is." % ", ".join(fix["paths"]))
    try:
        res = _fix().undo(run, c.LIB, _digest())
    except ValueError as e:
        return 400, {"error": str(e)}
    ctx.log("library health: undid %s, %d back" % (run, res["moved"]))
    return 200, res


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
    None of these changes a song, so none asks first. keep {id, keep}: keep one copy, move the others out of the
    library; undo {run}: put them back. genre {id}: the next genre pass tries a "No genre" song again. redownload {id}:
    fetch a fresh copy of a broken YouTube song (it replaces the file only once it plays). All four ask first.
    find_cover {id}: look a "No cover" song up (reads only, doesn't ask). use_cover {id}: write the picture found into
    the file; undo_cover {run}: take it out again. Both ask first. find_covers, use_covers and stop_covers do the same for the
    whole No cover list, in the background (48h). better {id}: put a same_song item's better copy in the
    other file's place, in the background; asks first."""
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
    if action == "keep":
        return _keep(body, ctx)
    if action == "better":
        return _better(body, ctx)
    if action == "undo":
        return _undo(body, ctx)
    if action == "genre":
        return _genre(body, ctx)
    if action == "redownload":
        return _redownload(body, ctx)
    if action == "find_cover":
        return _find_cover(body, ctx)
    if action == "use_cover":
        return _use_cover(body, ctx)
    if action == "find_covers":
        return _find_covers(ctx)
    if action == "use_covers":
        return _use_covers(body, ctx)
    if action == "stop_covers":
        if _batch_running() and _batch["what"] == "look":
            _batch["stop"] = True
        return 200, {"ok": True, "message": "Stopping after this song."}
    if action == "undo_cover":
        return _undo_cover(body, ctx)
    return 404, {"error": "unknown action"}
