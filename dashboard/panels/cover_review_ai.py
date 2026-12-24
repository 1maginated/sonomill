"""Cover review v2 (9 Dec 2026, roadmap item 14 / TODO-07): Library > Cover review (#/library/review).

The page where an admin goes through the AI covers the night job painted: original next to the result, the state of every
cover in the queue, filters by state, kind, flag and vision verdict, batch use / skip, flags, undo, and a "Run checks"
button that starts sonomill.covers.vision (CPU check on every new cover, then the vision model on the flagged ones).
Data and rules: sonomill/covers/ai_review.py and sonomill/covers/vision.py. Shown on the Admin tab too (Navidrome admins), so
nothing here is owner-only. Decisions only ever touch covers that are waiting for review; the night job's queue is never
changed. Pictures come from GET /api/cover-review/img (dashboard/server.py).
Actions: list {status, kind, flag, vision, order, q, offset, limit}; decide {ids, action: approve|skip}; undo {id};
flag {ids, issue or null}; checks {ids?}.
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
                "per_night": cfg.get("ai_per_night"), "hold": bool(cfg.get("hold_ai_for_review")), "ai_on": S.ai_on(cfg)}
    except Exception:
        return {}


def _vision_state(cov):
    from sonomill.covers import vision as CV
    return {"running": CV.running(cov), "last": CV.last_result(cov), "model": CV.model_name() or None}


def get():
    from sonomill.covers import ai_review as V
    cov = _covers()
    if cov is None:
        return {"data": None, "status": "warn", "summary": "the covers folder isn't set", "alerts": [], "blocks": []}
    its = V.items(cov)
    c = V.counts(its)
    data = {"counts": c, "last_painted": V.last_painted(its), "night": _quiet(), "vision": _vision_state(cov),
            "labels": {"kind": V.KINDS, "issue": V.ISSUES}}
    ready = c["status"].get("review", 0)
    summ = "%d ready for review" % ready + (", %d flagged" % c["flagged"] if c["flagged"] else "")
    if c["status"].get("waiting"):
        summ += "; %d waiting to be painted" % c["status"]["waiting"]
    return {"data": data, "status": "ok", "summary": summ, "alerts": [], "blocks": []}


def feed():
    """The count beside Library > Cover review (24 Dec 2026, roadmap 86e). Reads one small file, not the whole list."""
    cov = _covers()
    if cov is None:
        return {}
    from sonomill.covers import ai as A
    st = A.load_state(cov)
    return {"metrics": {"covers_to_review": sum(1 for s in st.values() if isinstance(s, dict) and s.get("status") == "review")}}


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


def act(action, body, ctx):
    from sonomill.covers import ai_review as V
    cov = _covers()
    if cov is None:
        return 400, {"error": "the covers folder isn't set"}
    if action == "list":
        try:                                        # 20 Dec 2026 (roadmap 62): covers the Worker's older runner painted
            from sonomill.covers import ai as A
            got = A.adopt_outside(cov)
            if got:
                ctx.log("cover review: %d covers from the out folder are ready for review" % len(got))
        except Exception as e:
            ctx.log("cover review: covers in the out folder were not checked (%s)" % e)
        its = V.items(cov)
        sel = V.select(its, status=str(body.get("status", "review")), kind=str(body.get("kind") or ""),
                       flag=str(body.get("flag") or ""), vision=str(body.get("vision") or ""),
                       order=str(body.get("order") or "new"), q=str(body.get("q") or "")[:64])
        try:
            off = max(0, int(body.get("offset") or 0))
            lim = max(1, min(PAGE_MAX, int(body.get("limit") or 48)))
        except (TypeError, ValueError):
            return 400, {"error": "offset and limit must be numbers"}
        return 200, {"ok": True, "total": len(sel), "items": sel[off:off + lim], "all_ids": [i["id"] for i in sel][:2000],
                     "counts": V.counts(its), "labels": {"kind": V.KINDS, "issue": V.ISSUES}}
    if action == "decide":
        what = body.get("action")
        ids = _ids(body, BATCH_MAX)
        if what not in ("approve", "skip") or not ids:
            return 400, {"error": "give ids and action approve or skip"}
        res = V.decide(ids, what, cov)
        ctx.log("cover review: %s %d (%d missing, %d not waiting)" % (what, len(res["done"]), len(res["missing"]), len(res["not_waiting"])))
        return 200, dict(res, ok=True)
    if action == "undo":
        ids = _ids(body, 1)
        if not ids:
            return 400, {"error": "give the id"}
        ok, msg = V.undo(ids[0], cov)
        if ok:
            ctx.log("cover review: undo %s" % ids[0])
        return (200 if ok else 409), ({"ok": True, "message": msg} if ok else {"error": msg})
    if action == "flag":
        ids = _ids(body)
        issue = body.get("issue")
        if not ids or (issue is not None and issue not in V.ISSUES):
            return 400, {"error": "give ids and an issue (or null to clear)"}
        n = V.set_flag(ids, issue, cov)
        return 200, {"ok": True, "n": n}
    if action == "checks":
        from sonomill.covers import vision as CV
        if CV.running(cov):
            return 409, {"error": "checks are already running"}
        ids = _ids(body, 500) if body.get("ids") else None
        _spawn_checks(cov, ids)
        ctx.log("cover review: checks started (%s)" % ("%d covers" % len(ids) if ids else "new and flagged"))
        return 200, {"ok": True, "message": "Checks started. Results show on the covers as they finish."}
    return 404, {"error": "unknown action"}
