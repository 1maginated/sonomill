"""Restart Sonomill (20 Dec 2026, roadmap item 64 step 1), on System > Services.

One button restarts the dashboard and the listener page (and the other services Sonomill's scheduler runs) through
whatever started them: Sonomill's scheduler, or the Sonomill Updater for Windows scheduled tasks and Docker
(sonomill/ops/restart.py). The panel only writes a request; it never stops a process itself. Timed jobs keep running.
Only from the server, its tailnet or the listener page's Admin tab, like Install now, and asked first.
Stop Sonomill (23 Dec 2026) is beside it where Sonomill's own scheduler runs everything: it stops every service and job.
"""
import sys as _sys
import time
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)
from sonomill.ops import restart as R

ID = "restart"
TITLE = "Restart Sonomill"
ORDER = 22
TTL = 30
PAGE, TAB, SLOT, ICON = "server", "services", "side", "power"

ASK = ("Restart Sonomill? The dashboard and the listener page stop for a few seconds and start again. "
       "A sync or nightly job that's running keeps going.")


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def _when(t):
    return time.strftime("%d %b %H:%M", time.localtime(t)).lstrip("0") if t else ""


def get():
    r = R.route()
    last = R.last()
    blocks = [{"type": "text", "tone": "info" if r["how"] else "warn", "text": r["why"]}]
    if last:
        who = " by %s" % last["by"] if last.get("by") else ""
        blocks.append({"type": "text", "tone": "bad" if last.get("result") == "failed" else "",
                       "text": "Last restart %s%s: %s" % (_when(last["at"]), who, last.get("message") or last.get("result"))})
    items = [{"id": "restart", "label": "Restart Sonomill", "icon": "refresh-cw"}] if r["how"] else []
    halt = R.can_stop()
    if halt["ok"]:
        items.append({"id": "stop", "label": "Stop Sonomill", "icon": "power"})
    elif halt["text"]:
        blocks.append({"type": "text", "text": halt["text"]})
    if items:
        blocks.append({"type": "actions", "items": items})
    summary = "can restart" if r["how"] else "restart by hand"
    return {"status": "ok" if r["how"] else "warn", "summary": summary, "alerts": [], "blocks": blocks,
            "data": {"how": r["how"], "last": last}}


def act(action, body, ctx):
    if action not in ("restart", "stop"):
        return 400, {"error": "unknown action"}
    if not _allowed(ctx):
        return 403, {"error": "Sonomill can only be stopped or restarted from the server, its tailnet or the listener page's Admin tab."}
    if action == "stop":
        halt = R.can_stop()
        if not halt["ok"]:
            return 409, {"error": halt["text"] or "Sonomill can't be stopped from here."}
        ctx.need_confirm(body or {}, "Stop Sonomill? This page, the listener page and every job stop now, one that's running included. "
                                     "Navidrome keeps playing. %s" % halt["text"])
        from sonomill.ops import scheduler
        scheduler.request_stop(by=getattr(ctx, "user", "") or "")
        ctx.log("stop requested")
        return 200, {"ok": True, "message": "Sonomill is stopping. %s" % halt["text"]}
    if not R.route()["how"]:
        return 409, {"error": R.route()["why"]}
    ctx.need_confirm(body or {}, ASK)
    ok, msg = R.request(by=getattr(ctx, "user", "") or "")
    ctx.log("restart requested: %s" % msg)
    return (200 if ok else 409), ({"ok": True, "message": msg} if ok else {"error": msg})
