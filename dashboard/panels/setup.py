r"""Get started (15 Dec 2026, roadmap 44a): the admin's first-run guide, data and small actions.

The checks live in admin_setup.py (plan: docs/designs/admin-onboarding.md). This panel only reports them. The page that draws
them is Settings > Get started (static/app/js/pages/setupguide.js, 44c); the Home card and opening by itself on a new install
read the same data.

Actions (the dashboard gate runs in server.py first; every admin is an owner, so any admin may use them):
  status        {}             -> the same data as get()
  skip          {step}         -> hide a recommended step ("I'll skip this"); a required step can't be skipped
  unskip        {step}
  later         {}             -> "I'll do this later": the guide closes, the Overview card stays
  hide          {}             -> "Don't show this again": the card goes too; Settings > Get started still opens it
  show          {}             -> undoes later and hide
  kept_password {}             -> the admin says they kept the backup password somewhere safe
  alert_seen    {}             -> the admin says the test alert reached their phone
Nothing here changes a setting outside admin-setup.json; each step's own screen does that.
"""
import sys

import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

ID = "setup"
TITLE = "Get started"
ORDER = 5
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "setup", "main", "circle-check"

_LABEL = {"done": "done", "todo": "to do", "unknown": "can't tell", "skipped": "skipped", "later": "later"}


def _mod():
    import importlib
    import admin_setup
    return admin_setup if hasattr(admin_setup, "status") else importlib.reload(admin_setup)


def get():
    d = _mod().status()
    sm = d["summary"]
    items = ["%s (%s): %s" % (s["title"], _LABEL.get(s["status"], s["status"]), s["text"])
             for s in d["steps"] if s["kind"] != "later"]
    # No alert: the Home card (pages/overview.js) is the reminder, and it goes away with "Don't show this again".
    return {"status": "ok" if sm["done"] else "info",
            "summary": "Setup done" if sm["done"] else "Setup: %d of %d required steps done" % (sm["required_done"], sm["required_total"]),
            "blocks": [{"type": "list", "title": "Steps", "items": items}], "alerts": [], "data": d}


def act(action, body, ctx):
    m = _mod()
    if action == "status":
        return 200, m.status()
    if action not in m.ACTIONS:
        return 400, {"error": "unknown action"}
    step = body.get("step") if isinstance(body, dict) else None
    try:
        m.change(action, step if isinstance(step, str) else None)
    except ValueError as e:
        return 400, {"error": str(e)}
    ctx.log("setup guide: %s%s" % (action, " " + step if isinstance(step, str) and step in m.KINDS else ""))
    return 200, dict(m.status(), ok=True)
