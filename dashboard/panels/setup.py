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
  preview       {done, state, do, step} -> the guide as a new install shows it, with made-up answers (roadmap 65b). Reads
                                  nothing from this install and writes nothing; the page keeps done and state itself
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
    from sonomill.settings import admin_setup
    return admin_setup if hasattr(admin_setup, "status") else importlib.reload(admin_setup)


WORKER = {"on": ("ok", "Connected"), "off": ("info", "Switched off"), "unreachable": ("warn", "Not reachable")}


_LAP = {}


def _worker_state():
    """The second computer's live state from the laptop panel (on, off, unreachable, none), or None when it can't be read.
    15 Dec 2026: Get started listed the Worker as a Later link with no word on whether it works. feed() reads the laptop
    panel's shared 30 s background check (feedkit key "laptop.get"), the same one Home uses."""
    try:
        if "m" not in _LAP:
            import importlib.util
            from pathlib import Path
            spec = importlib.util.spec_from_file_location("panel_setup_laptop", Path(__file__).with_name("laptop.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _LAP["m"] = m
        return (_LAP["m"].feed().get("metrics") or {}).get("laptop_state")
    except Exception:
        return None


def _with_worker(d, state):
    """Put the Worker's state on its Later step as a short label ("Connected", "Not reachable", ...)."""
    tone_label = WORKER.get(state)
    if tone_label:
        for st in d["steps"]:
            if st["id"] == "worker":
                st["badge"], st["tone"] = tone_label[1], tone_label[0]
    return d


def _listener_page():
    """Where the listener page is, for the link to its own preview (roadmap 65b)."""
    try:
        from sonomill.settings import exposure
        return exposure.page_address()
    except Exception:
        return None


def get():
    d = dict(_with_worker(_mod().status(), _worker_state()), listener_page=_listener_page())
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
    if action == "preview":
        b = body if isinstance(body, dict) else {}
        try:
            done, st = m.preview_step(b.get("done") if isinstance(b.get("done"), list) else [],
                                      b.get("state") if isinstance(b.get("state"), dict) else {},
                                      str(b.get("do") or ""), b.get("step") if isinstance(b.get("step"), str) else None)
        except ValueError as e:
            return 400, {"error": str(e)}
        return 200, dict(m.preview(done, st), done=done, sample_state=st)
    if action not in m.ACTIONS:
        return 400, {"error": "unknown action"}
    step = body.get("step") if isinstance(body, dict) else None
    try:
        m.change(action, step if isinstance(step, str) else None)
    except ValueError as e:
        return 400, {"error": str(e)}
    ctx.log("setup guide: %s%s" % (action, " " + step if isinstance(step, str) and step in m.KINDS else ""))
    return 200, dict(m.status(), ok=True)
