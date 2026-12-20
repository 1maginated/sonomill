"""Sonomill Worker (7 Dec 2026): Settings > Worker. Whether the second machine is free, Pause / Resume, and its rules.

Data and rules live in worker_settings.py (the "worker" block of config.json) and worker_rules.py; laptop_llm.py does the
live check. Shown on the Admin tab too (Navidrome admins), so nothing here is owner-only. docs/WORKER.md explains it.
Actions: check {} (one live check, about 2 s); pause {minutes|null} (also unloads Sonomill's models there); resume {};
save {changes} (asks first); pair_start {} (a one-time pairing code for a new Worker, item 37); pair_cancel {}.
"""
import os
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
from datetime import datetime

ID = "worker"
TITLE = "Sonomill Worker"
ORDER = 13
TTL = 20
PAGE, TAB, SLOT, ICON = "settings", "worker", "main", "laptop"

def _view(refresh=False):
    """laptop_llm.view(): the switch, the last check (or a fresh one) and its failed rules. Never raises."""
    try:
        from sonomill.worker import llm as laptop_llm
        return laptop_llm.view(refresh=refresh)
    except Exception as e:
        return {"switch": None, "free": None, "reasons": ["the Worker check is not available (%s)" % type(e).__name__], "age": None}


def _fallback_words(fb):
    return ", then ".join(fb) if fb else "wait for it"


def _state(cfg, v):
    """-> (state, why). state: off | paused | outside | free | busy | unknown."""
    from sonomill.worker import rules as WR
    if v.get("switch") is False:
        return "off", "the laptop switch is off, so Sonomill does not contact the Worker"
    held = WR.schedule_block(cfg, datetime.now())
    if held:
        return ("paused" if "paused" in held else "outside"), held
    if v.get("free") is True:
        return "free", "every rule passes"
    if v.get("free") is False:
        return "busy", "; ".join(v.get("reasons") or [])
    return "unknown", "no check since the dashboard started"


def pair_port():
    """16 Dec 2026: the dashboard port a Worker's installer pairs with (server.py's DASH_PORT, else 4540). The page builds
    the install command from it and its own address, so the command can be pasted as it is."""
    try:
        return int(os.environ.get("DASH_PORT") or 4540)
    except ValueError:
        return 4540


def _pack(v):
    from sonomill.worker import settings as WS
    cfg = WS.load(refresh=True)
    state, why = _state(cfg, v)
    try:
        from sonomill.worker import pairing as worker_pairing
        pairing = worker_pairing.status()
    except Exception:
        pairing = {"waiting": False, "expires": None, "last": None}
    try:                                   # 15 Dec 2026 (roadmap 37b): does the Worker run this server's Worker files?
        from sonomill.worker import version as worker_version
        files = worker_version.compare()
    except Exception:
        files = None
    return {"files": files, "pairing": pairing, "pair_port": pair_port(), "settings": cfg, "profiles": WS.PROFILES, "editable": list(WS.EDITABLE), "state": state, "why": why,
            "age": v.get("age"), "active": v.get("active", 0), "fallback_words": _fallback_words(cfg["fallback"])}


NAMES = {"unload_idle_min": "unload after unused minutes"}     # 14 Dec 2026 (item 41b): readable names in the save question


def get():
    d = _pack(_view(False))
    st = {"free": "ok", "busy": "info", "unknown": "info", "paused": "warn", "outside": "info", "off": "idle"}[d["state"]]
    return {"data": d, "status": st, "blocks": [], "alerts": [],
            "summary": "%s profile; when busy: %s; %s" % (d["settings"]["profile"].capitalize(), d["fallback_words"], d["why"])}


def act(action, body, ctx):
    from sonomill.worker import settings as WS
    if action == "check":
        return 200, dict(_pack(_view(True)), ok=True)
    if action == "pause":
        m = body.get("minutes")
        if m is not None:
            try:
                m = float(m)
            except (TypeError, ValueError):
                return 400, {"error": "minutes must be a number"}
            if not 1 <= m <= 60 * 24 * 30:
                return 400, {"error": "pause for 1 minute to 30 days"}
        cfg = WS.pause(m)
        why = WS.paused(cfg, datetime.now())
        ctx.log("worker paused (%s)" % why)
        try:                                    # 14 Dec 2026: a pause also unloads the models Sonomill loaded there, at once
            from sonomill.worker import free as worker_free
            worker_free.free_async([why], log=ctx.log)
        except Exception:
            pass
        return 200, {"ok": True, "message": why[0].upper() + why[1:] + "."}
    if action == "resume":
        WS.resume()
        ctx.log("worker resumed")
        return 200, {"ok": True, "message": "Resumed. Jobs can use the Worker again."}
    if action == "save":
        changes = body.get("changes")
        if not isinstance(changes, dict):
            return 400, {"error": "bad changes"}
        cur = WS.load(refresh=True)
        probe = WS.clean(dict(cur, **{k: v for k, v in changes.items() if k in WS.EDITABLE}))
        diff = sorted(k for k in WS.EDITABLE if k in changes and probe[k] != cur[k])
        if not diff:
            return 200, {"ok": True, "message": "Nothing changed."}
        ctx.need_confirm(body, "Save the Worker rules (%s)? Jobs use them from the next check." % ", ".join(NAMES.get(d, d.replace("_", " ")) for d in diff))
        _, diff = WS.save({k: changes[k] for k in diff})
        ctx.log("worker settings: %s" % ", ".join(diff))
        return 200, {"ok": True, "message": "Saved."}
    if action == "pair_start":                  # 14 Dec 2026 (item 37): the code is shown once, here; only its hash is kept
        from sonomill.worker import pairing as worker_pairing
        code, expires = worker_pairing.start()
        ctx.log("worker pairing code made")
        return 200, {"ok": True, "code": code, "expires": expires, "minutes": worker_pairing.TTL // 60}
    if action == "pair_cancel":
        from sonomill.worker import pairing as worker_pairing
        worker_pairing.cancel()
        ctx.log("worker pairing code cancelled")
        return 200, {"ok": True, "message": "The pairing code no longer works."}
    return 400, {"error": "unknown action"}
