"""Automations (22 Dec 2026, roadmap 41f): Settings > Schedule, under the job times. The admin's own "when this happens, do that" rules.

Data and rules live in sonomill/ops/automations.py: config.json "automations" holds them, the dashboard's own thread checks every
5 minutes, and digest\\automations-state.json remembers what was seen and done.
Actions: list; save {rule}: add or change one; switch {id, on}; remove {id}; untag {id}: take the tag off the songs the rule tagged
last. Saving, removing and taking a tag off ask first.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "automations"
TITLE = "Automations"
ORDER = 17.5
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "schedule", "main", "zap"


def _targets():
    from sonomill.ops import health_alerts
    try:
        t = health_alerts.targets()
        return bool(t.get("ntfy") or t.get("webhook"))
    except Exception:
        return False


def _rows():
    from sonomill.ops import automations as A
    st = A.status()
    out = []
    for r in A.rules():
        last = next((x for x in st["log"] if x.get("rule") == r["id"]), None)
        tagged = A.last_tagged(st, r["id"])
        out.append(dict(r, text=A.describe(r), last=last and {k: last.get(k) for k in ("at", "text", "ok")},
                        tagged=tagged and {"at": tagged["at"], "tag": tagged["tagged"]["tag"]}))
    return out, st


def get():
    try:
        rows, st = _rows()
    except Exception as e:
        return {"data": {"rules": [], "error": str(e)[:200]}, "status": "warn", "alerts": []}
    stuck = [r for r in rows if r["on"] and r["last"] and not r["last"]["ok"]]
    alerts = [{"key": "automation-" + r["id"], "level": "warn", "link": "#/settings/schedule",
               "text": "An automation didn't work: %s" % r["last"]["text"]} for r in stuck]
    return {"data": {"rules": rows, "checked": st["checked"], "every_min": 5}, "status": "warn" if stuck else "ok", "alerts": alerts}


def _full():
    from sonomill.ops import automations as A
    return dict(get()["data"], choices=A.choices(), can_alert=_targets(), can_start=A.builtin_scheduler(), max=A.MAX_RULES)


def act(action, body, ctx):
    from sonomill.ops import automations as A
    if action == "list":
        return 200, _full()
    if action == "save":
        clean, errors = A.check(body.get("rule"))
        if not errors:
            errors = [e for e in [A.tag_gone(clean)] if e]
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.need_confirm(body, "%s Checked every 5 minutes, for what is new from now on." % A.describe(clean))
        saved, errors = A.save(clean, change=bool(body["rule"].get("id")))
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.log("automation saved: %s" % saved["id"])
        return 200, {"ok": True, "message": "Saved.", "data": _full()}
    rule = next((r for r in A.rules() if r["id"] == body.get("id")), None)
    if action in ("switch", "remove", "untag") and not rule:
        return 404, {"error": "That rule isn't there any more."}
    if action == "switch":
        if not isinstance(body.get("on"), bool):
            return 400, {"error": "on or off"}
        _r, errors = A.save(dict(rule, on=body["on"]))
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.log("automation %s: %s" % ("on" if body["on"] else "off", rule["id"]))
        return 200, {"ok": True, "message": "On." if body["on"] else "Off.", "data": _full()}
    if action == "untag":
        last = A.last_tagged(A.status(), rule["id"])
        if not last:
            return 404, {"error": "This rule has no tag to take off."}
        if body.get("at") not in (None, last["at"]):
            return 409, {"error": "The rule has tagged other songs since. Look at the card again and press it once more.", "data": _full()}
        ctx.need_confirm(body, "Take “%s” off the songs this rule tagged last? %s. Songs that had the tag before keep it."
                         % (last["tagged"]["tag"], last["text"].split(". ")[0]))
        try:
            got = A.untag(rule["id"], body.get("at"))
            if got is None:
                return 409, {"error": "The rule has tagged other songs since. Look at the card again and press it once more.", "data": _full()}
            n, name = got
        except Exception as e:
            return 409, {"error": "Not done: %s. Try again in a few minutes." % str(e)[:160]}
        ctx.log("automation %s: tag taken off %d file(s)" % (rule["id"], n))
        return 200, {"ok": True, "message": "“%s” taken off %d song%s." % (name, n, "" if n == 1 else "s"), "data": _full()}
    if action == "remove":
        ctx.need_confirm(body, "Remove this rule? %s What it already did stays." % A.describe(rule))
        _r, errors = A.save(remove=rule["id"])
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.log("automation removed: %s" % rule["id"])
        return 200, {"ok": True, "message": "Removed.", "data": _full()}
    return 400, {"error": "unknown action"}
