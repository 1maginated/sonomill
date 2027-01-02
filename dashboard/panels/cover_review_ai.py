"""Cover review v2 (9 Dec 2026, roadmap item 14 / TODO-07): Library > Cover review (#/library/review).

The page where an admin goes through the AI covers the night job painted: original next to the result, the state of every
cover in the queue, filters by state, kind, flag and vision verdict, batch use / skip, flags, undo, and a "Run checks"
button that starts sonomill.covers.vision (CPU check on every new cover, then the vision model on the flagged ones).
2 Jan 2027: a cover an admin flagged moves from "Ready" to "Flagged", because it has been looked at; "New AI covers" on the page is the
setting hold_ai_for_review (saved by cover_settings.py), and "Use all" writes every waiting cover that shows no line.
"In songs" (24 Dec 2026, roadmap 89) lists every cover Sonomill put into a song, painted, cropped, filled, official or found,
each with the picture before it and an Undo; with New AI covers on "Use automatically", they go there by themselves.
28 Dec 2026: every cover names its song, and covers whose song isn't in the library any more are left out (only counted, "hidden").
Data and rules: sonomill/covers/ai_review.py, changes.py and vision.py. Shown on the Admin tab too (Navidrome admins), so
nothing here is owner-only. Decisions only ever touch covers that are waiting for review; the night job's queue is never
changed. Pictures come from GET /api/cover-review/img (dashboard/server.py).
Actions: list {status (also "flagged"), kind, flag, vision, order, q, offset, limit} (status applied: {how, q, order}); decide {ids, action:
approve|skip}; undo {ids, song}, again {ids}, crop {ids}: one cover each; measure {ids}: look for lines on waiting covers; flag
{ids, issue or null, undo?}; checks {ids?}.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import os, subprocess, sys, time

ID = "cover_review_ai"
TITLE = "Cover review"
ORDER = 13
TTL = 15
PAGE, TAB, SLOT, ICON = "library", "review", "main", "image"
ROOT = _P(__file__).resolve().parents[2]
ADOPT_MAX = 20          # covers of another painter that opening the page may write into songs; the rest follow on the next look
BATCH_MAX = 60          # covers written per request; the page sends bigger batches in steps and shows progress
PAGE_MAX = 96


def _covers():
    try:
        import sonopaths
        return _P(sonopaths.COVERS)
    except Exception:
        return None


def _quiet():
    try:
        from sonomill.covers import settings as S
        cfg = S.load(True)
        return {"hours": cfg.get("ai_quiet_hours", "01:00-07:00") if cfg.get("ai_quiet_hours_only") else "",
                "per_night": cfg.get("ai_per_night"), "hold": bool(cfg.get("hold_ai_for_review")), "ai_on": S.ai_on(cfg),
                "since": cfg.get("ai_unheld_since") or 0}
    except Exception:
        return {}


def _vision_state(cov):
    from sonomill.covers import vision as CV
    return {"running": CV.running(cov), "last": CV.last_result(cov), "model": CV.model_name() or None}


def _items(cov):
    """The covers this page shows, and how many it leaves out by state, because their song isn't in the library any more."""
    from sonomill.covers import ai_review as V
    its = V.items(cov)
    return [i for i in its if not i.get("gone")], V.counts([i for i in its if i.get("gone")])["status"]


def _counts(its, mine):
    """The numbers on the tiles. "In songs" counts every cover Sonomill put in, not only the AI ones."""
    from sonomill.covers import ai_review as V
    from sonomill.covers import changes as C
    out = V.counts(its)
    out["songs"] = C.counts(mine)
    out["status"]["applied"] = out["songs"]["in"]
    return out


def _older(its, night):
    """The waiting covers "Use all" is about; None when there are none. While new ones go in by themselves ("auto"), only those from before."""
    from sonomill.covers import ai_review as V
    auto = not night.get("hold", True)
    old = V.older(its, (night.get("since") or time.time()) if auto else None)
    return dict(old, auto=auto) if old["n"] else None


def get():
    from sonomill.covers import ai_review as V
    from sonomill.covers import changes as C
    cov = _covers()
    if cov is None:
        return {"data": None, "status": "warn", "summary": "the covers folder isn't set", "alerts": [], "blocks": []}
    its, _hidden = _items(cov)
    c, night = _counts(its, C.items(cov)), _quiet()
    data = {"counts": c, "last_painted": V.last_painted(its), "night": night, "older": _older(its, night),
            "vision": _vision_state(cov), "labels": {"kind": V.KINDS, "issue": V.ISSUES}}
    ready = c["status"].get("review", 0)
    summ = "%d ready for review" % ready + (", %d flagged by a check" % c["flagged"] if c["flagged"] else "")
    if c["status"].get("flagged"):
        summ += "; %d you flagged" % c["status"]["flagged"]
    if c["status"].get("waiting"):
        summ += "; %d waiting to be painted" % c["status"]["waiting"]
    return {"data": data, "status": "ok", "summary": summ, "alerts": [], "blocks": []}


def feed():
    """The count beside Library > Cover review (24 Dec 2026, roadmap 86e). Reads one small file, not the whole list; which songs
    are gone comes from a look at the library in the background, so the first answer may count them."""
    cov = _covers()
    if cov is None:
        return {}
    import feedkit as fk
    from sonomill.covers import ai as A
    from sonomill.covers import ai_review as V
    st, away = A.load_state(cov), fk.bg("cover_review.gone", lambda: V.gone_covers(cov), 600, wait=0.5) or ()
    notes = V.load_notes(cov)                       # one an admin flagged has been looked at (V.judged)
    return {"metrics": {"covers_to_review": sum(1 for v, s in st.items() if isinstance(s, dict) and s.get("status") == "review" and v not in away
                                                and not (notes.get(v) or {}).get("flag"))}}


def _ids(body, limit=PAGE_MAX * 10):
    ids = body.get("ids")
    if isinstance(ids, str):
        ids = [ids]
    if not isinstance(ids, list):
        return None
    from sonomill.covers import router as R
    ids = [str(x) for x in ids if isinstance(x, (str, int)) and R._SAFE_ID.match(str(x))]
    return ids[:limit] if ids else None


def _spawn_checks(cov, ids):
    args = [sys.executable, "-m", "sonomill.covers.vision", "run"]     # 15 Dec 2026: moved into the package; runs in ROOT
    if ids:
        args += ["--ids", ",".join(ids)]
    (cov / "vision-running.json").write_text('{"step": "start", "done": 0, "total": 0, "t": %d}' % int(time.time()), encoding="utf-8")
    kw = {"cwd": str(ROOT), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)


def _one(action, vid, cov, ctx, song=False, brief=False):
    """undo, again or crop for one cover. The answer holds the cover as it is now, so the page redraws one card.
    song: undo what is in the song, whatever the AI queue says of it; without it, a skipped AI cover goes back to Ready.
    brief: only the words, for a page that takes back many in a row."""
    from sonomill.covers import ai_review as V
    from sonomill.covers import changes as C
    try:
        if action == "undo" and song:
            msg = C.undo(vid, cov)
        elif action == "undo":
            ok, msg = V.undo(vid, cov)
            if not ok:
                return 409, {"error": msg}
        elif action == "again":
            vid, msg = C.again(vid, cov), "The cover is in the song again."
        else:
            vid, msg = C.plain_crop(vid, cov), "The song has a plain crop of its thumbnail now."
    except ValueError as e:
        return 409, {"error": str(e)}
    ctx.log("cover review: %s %s" % (action, vid))
    if brief:
        return 200, {"ok": True, "message": msg}
    mine = C.items(cov)
    return 200, {"ok": True, "message": msg, "item": next(iter(C.named([i for i in mine if i["id"] == vid])), None),
                 "counts": _counts(_items(cov)[0], mine)}


def act(action, body, ctx):
    from sonomill.covers import ai_review as V
    from sonomill.covers import changes as C
    cov = _covers()
    if cov is None:
        return 400, {"error": "the covers folder isn't set"}
    if action == "list":
        try:                                        # 20 Dec 2026 (roadmap 62): covers the Worker's older runner painted
            from sonomill.covers import ai as A
            A.adopt_outside(cov, lambda m: ctx.log("cover review: " + m), most=ADOPT_MAX)
        except Exception as e:
            ctx.log("cover review: covers in the out folder were not checked (%s)" % e)
        (its, hidden), mine, night = _items(cov), C.items(cov), _quiet()
        if C._names["why"]:
            ctx.log("cover review: Navidrome's list of songs couldn't be read, so no cover is hidden (%s)" % C._names["why"])
        applied = body.get("status") == "applied"
        order, q = str(body.get("order") or "new"), str(body.get("q") or "")[:64]
        if applied:
            sel = C.select(C.named(mine) if q else mine, str(body.get("how") or ""), order, q)
        else:
            sel = V.select(its, status=str(body.get("status", "review")), kind=str(body.get("kind") or ""),
                           flag=str(body.get("flag") or ""), vision=str(body.get("vision") or ""), order=order, q=q)
        try:
            off = max(0, int(body.get("offset") or 0))
            lim = max(1, min(PAGE_MAX, int(body.get("limit") or 48)))
        except (TypeError, ValueError):
            return 400, {"error": "offset and limit must be numbers"}
        page = sel[off:off + lim]
        return 200, {"ok": True, "total": len(sel), "items": C.named(page) if applied else V.named(page), "hidden": hidden,
                     "all_ids": [i["id"] for i in sel][:2000], "counts": _counts(its, mine), "older": _older(its, night),
                     "labels": {"kind": V.KINDS, "issue": V.ISSUES}}
    if action == "decide":
        what = body.get("action")
        ids = _ids(body, BATCH_MAX)
        if what not in ("approve", "skip") or not ids:
            return 400, {"error": "give ids and action approve or skip"}
        res = V.decide(ids, what, cov)
        ctx.log("cover review: %s %d (%d missing, %d not waiting)" % (what, len(res["done"]), len(res["missing"]), len(res["not_waiting"])))
        return 200, dict(res, ok=True)
    if action in ("undo", "again", "crop"):
        ids = _ids(body, 1)
        if not ids:
            return 400, {"error": "give the id"}
        return _one(action, ids[0], cov, ctx, bool(body.get("song")), bool(body.get("brief")))
    if action == "measure":
        ids = _ids(body, BATCH_MAX)
        if not ids:
            return 400, {"error": "give ids"}
        n = V.measure(ids, cov)["done"]
        return 200, {"ok": True, "done": n, "older": _older(_items(cov)[0], _quiet())}
    if action == "flag":
        ids = _ids(body)
        issue = body.get("issue")
        if not ids or (issue is not None and issue not in V.ISSUES):
            return 400, {"error": "give ids and an issue (or null to clear)"}
        n = V.set_flag(ids, issue, cov, undo=bool(body.get("undo")))
        its, mine = _items(cov)[0], C.items(cov)
        return 200, {"ok": True, "n": n, "counts": _counts(its, mine), "older": _older(its, _quiet())}
    if action == "checks":
        from sonomill.covers import vision as CV
        if CV.running(cov):
            return 409, {"error": "checks are already running"}
        ids = _ids(body, 500) if body.get("ids") else None
        _spawn_checks(cov, ids)
        ctx.log("cover review: checks started (%s)" % ("%d covers" % len(ids) if ids else "new and flagged"))
        return 200, {"ok": True, "message": "Checks started. Results show on the covers as they finish."}
    return 404, {"error": "unknown action"}
