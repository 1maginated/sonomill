"""Song requests (30 Nov 2026): the owner's view of the listener page's request queue (sonoweb/reqqueue.py).

Two pages read it: Listeners > Requests (pages/requests.js) is the list, where an admin approves or denies; Settings > People
(pages/peoplesettings.js, 24 Dec 2026, roadmap 78d) holds who can ask, how much, and what people can do. Both also open through
the listener page's Admin tab (/sonomill/admin/).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import time

import common as c

ID = "song_requests"
TITLE = "Song requests"
ORDER = 60
TTL = 30
PAGE, TAB, SLOT, ICON = "listeners", "requests", "main", "music"   # 30 Nov 2026: Listeners > Requests (pages/requests.js)


def _data():
    from sonoweb import reqqueue, settings as S
    if not reqqueue.db_path().exists():
        return None
    con = reqqueue.connect()
    try:
        st = reqqueue.status(con)
        waiting = reqqueue.all_requests(con, ["waiting"], limit=50)
        recent = reqqueue.all_requests(con, ["queued", "downloading", "ready", "failed", "denied"], limit=40)
        log = reqqueue.log_rows(con, limit=10)
    finally:
        con.close()
    return st, waiting, log, S.requests(), S.web(), recent


def _settings():
    """What Settings > People shows. It needs no request yet, so a new install can set its limits before anybody asks."""
    from sonomill.settings import menu
    from sonoweb import settings as S
    keys = ["%s.%s" % (b, k) for b in S.EDITABLE for k in S.EDITABLE[b]]
    return {"settings": {b: {k: getattr(S, BLOCK_FN[b])()[k] for k in S.EDITABLE[b]} for b in S.EDITABLE},
            "advanced": [k for k in keys if menu.advanced({"key": k, "name": ""})]}


def get():
    try:
        d = _data()
    except Exception as e:
        return {"status": "warn", "summary": "could not read the request queue: %s" % type(e).__name__, "blocks": []}
    if d is None:
        return {"status": "info", "summary": "No requests yet. The listener page hasn't been used.", "blocks": [], "data": _settings()}
    st, waiting, log, cfg, web, recent = d
    n = st["counts"]
    share = st["storage_share"]
    status = "warn" if share >= cfg["storage_warn"] or n["waiting"] else "ok"
    alerts = []
    if n["waiting"]:
        alerts.append({"level": "info", "text": "%d song request(s) waiting for your OK under Listeners > Requests" % n["waiting"], "link": "#/listeners/requests"})
    if share >= cfg["storage_warn"]:
        alerts.append({"level": "warn", "text": "Requested music uses %.0f%% of its %.0f GB cap" % (share * 100, cfg["storage_cap_gb"])})
    if web["enabled"] and not c.port_open(web["host"] if web["host"] not in ("0.0.0.0", "") else "127.0.0.1", web["port"]):
        alerts.append({"level": "warn", "text": "The listener page isn't running (port %d)" % web["port"]})
    keep = ("id", "artist", "title", "who", "source", "state", "reason", "created", "updated", "kind", "songs")
    data = {"counts": n, "last_hour": st["last_hour"], "per_hour_server": st["per_hour_server"],
            "storage_gb": round(st["storage_bytes"] / 1e9, 2), "storage_cap_gb": cfg["storage_cap_gb"],
            "waiting": [{k: r.get(k) for k in keep} for r in waiting], "recent": [{k: r.get(k) for k in keep} for r in recent],
            **_settings()}
    return {
        "data": data,
        "status": status,
        "summary": "%d waiting, %d queued, %d downloading, %d ready, %d failed" % (
            n["waiting"], n["queued"], n["downloading"], n["ready"], n["failed"]),
        "alerts": alerts,
        "blocks": [
            {"type": "stats", "items": [
                {"label": "Waiting for OK", "value": n["waiting"], "tone": "warn" if n["waiting"] else None},
                {"label": "In progress", "value": n["queued"] + n["downloading"]},
                {"label": "Ready", "value": n["ready"]},
                {"label": "Downloads this hour", "value": "%d / %d" % (st["last_hour"], st["per_hour_server"])},
                {"label": "Storage", "value": "%.1f / %.0f GB" % (st["storage_bytes"] / 1e9, cfg["storage_cap_gb"]),
                 "tone": "warn" if share >= cfg["storage_warn"] else None}]},
            {"type": "table", "title": "Waiting for your OK", "cols": ["Song", "Asked by", "When"],
             "rows": [["%s - %s%s" % (r["artist"], r["title"], " (%s)" % (r.get("songs") or "whole album") if r.get("source") == "mb" else ""),
                       r.get("who") or "", c.ago(r["created"])] for r in waiting]},
            {"type": "table", "title": "Request log", "cols": ["When", "Who", "What"],
             "rows": [[time.strftime("%d %b %H:%M", time.localtime(r["t"])), r["username"] or "server",
                       "%s: %s" % (r["action"], r["detail"])] for r in log]},
        ],
    }


def feed():
    try:
        res = get()
    except Exception:
        return {}
    out = {"alerts": [dict(a, tier="attention") for a in res.get("alerts") or []]}
    n = ((res.get("data") or {}).get("counts") or {}).get("waiting")
    if n is not None:
        out["metrics"] = {"requests_waiting": n}     # the count beside Listeners > Requests (roadmap 86e)
    return out


# ------------------------------------------------------------------------------------------------------------ actions
BLOCK_FN = {"requests": "requests", "onboarding": "onboarding", "listener_dashboard": "dash"}


def act(action, body, ctx):
    """decide {id, approve, reason}: approve or deny one waiting request (no confirmation: it is one song and can be asked again).
    settings {block, changes}: the limits; asks for confirmation first. ctx.user is the admin who acts (logged)."""
    from sonoweb import reqqueue, settings as S
    if action == "decide":
        try:
            rid = int(body.get("id") or 0)
        except (TypeError, ValueError):
            return 400, {"error": "bad request id"}
        ok, msg = reqqueue.decide({"username": ctx.user}, rid, bool(body.get("approve")), str(body.get("reason") or "")[:200])
        ctx.log("song request %d %s" % (rid, "approved" if body.get("approve") else "denied"))
        return (200 if ok else 400), ({"ok": True, "message": msg} if ok else {"error": msg})
    if action == "settings":
        block = str(body.get("block") or "")
        if block not in S.EDITABLE:
            return 400, {"error": "unknown settings block"}
        changes = {k: v for k, v in (body.get("changes") or {}).items() if k in S.EDITABLE[block]}
        cur = getattr(S, BLOCK_FN[block])(True)
        diff = sorted(k for k, v in changes.items() if S._as(v, cur[k]) != cur[k])
        if not diff:
            return 200, {"ok": True, "message": "Nothing changed."}
        ctx.need_confirm(body, "Save %s for the whole server (%s)? Listeners see the change within a minute." % (
            {"requests": "the request limits", "onboarding": "the new-listener settings",
             "listener_dashboard": "the My music settings"}[block], ", ".join(diff)))
        S.save_block(block, {k: changes[k] for k in diff})
        reqqueue._log_simple(ctx.user, "settings", "%s: %s" % (block, ", ".join(diff)))
        ctx.log("settings %s: %s" % (block, ", ".join(diff)))
        return 200, {"ok": True, "message": "Saved."}
    return 404, {"error": "unknown action"}
