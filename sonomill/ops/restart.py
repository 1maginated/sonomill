r"""Restart Sonomill (20 Dec 2026, roadmap item 64 step 1): which part of Sonomill can restart the dashboard and the
listener page on this install, and the request to it.

Nothing here stops a process. The dashboard only writes a request, and whatever started the services restarts them:

  scheduler   `sonomill run` (pipx, a service, or a plain checkout): Sonomill's own scheduler runs the dashboard and the
              listener page as services. It takes the request within a minute and restarts each service (scheduler.py).
  updater     Windows scheduled tasks ('Navidrome Dashboard', 'Sonomill Listener Page') or Docker on the host: the
              Sonomill Updater (updater.py) stops and starts them and checks they answer again. On Windows the dashboard
              starts the Updater task at once; otherwise its next tick (every 15 minutes) takes it.
  none        nothing here can restart them (a container with no updater on the host, a console window): the page says
              how to restart by hand.

Timed jobs are never stopped: a running sync or nightly job finishes, and the scheduler keeps its place.

Stop (23 Dec 2026, from the fresh-install test): once Sonomill runs without a window there is nothing to close, so the same
card can stop it where its own scheduler runs everything. Docker and Windows' own tasks stop it their own way, and the card
says how.
"""
import time
from datetime import datetime

import sonomill.ops  # noqa: F401  (puts the app folder on the import path for scheduler.py and updater.py)

HEARTBEAT_MAX_S = 180      # the scheduler writes a heartbeat every minute
UPDATER_SEEN_S = 3600      # the updater ticks every 15 minutes
SERVICES = ("dashboard", "listener-page")


def _scheduler():
    from sonomill.ops import scheduler
    return scheduler


def _updater():
    import updater
    return updater


def _age(stamp, now):
    try:
        return now - datetime.fromisoformat(str(stamp)).timestamp()
    except (TypeError, ValueError):
        return None


def route(now=None, sched_status=None, upd_state=None, upd_layout=None):
    """-> {"how": "scheduler" | "updater" | None, "why": text for the page}. The status arguments are for tests."""
    now = time.time() if now is None else now
    st = sched_status if sched_status is not None else (_scheduler().read_status() or {})
    jobs = st.get("jobs") or {}
    age = _age((jobs.get("_scheduler") or {}).get("heartbeat"), now)
    if st.get("services") and age is not None and age <= HEARTBEAT_MAX_S and any(
            (jobs.get(s) or {}).get("state") in ("running", "restarting") for s in SERVICES):
        return {"how": "scheduler", "why": "Sonomill's scheduler runs the dashboard and the listener page here; it "
                                           "restarts them within a minute."}
    lay = upd_layout or _updater().layout()
    us = upd_state if upd_state is not None else _updater().load()
    seen = us.get("seen_at")
    if lay in ("windows", "docker") and seen and 0 <= now - float(seen) <= UPDATER_SEEN_S:
        return {"how": "updater", "why": ("The Sonomill Updater restarts the dashboard and listener page tasks, and the listen receiver."
                                          if lay == "windows" else
                                          "The Sonomill Updater on the host restarts the containers at its next run, "
                                          "within 15 minutes.")}
    if lay in ("windows", "docker"):
        return {"how": None, "why": "The Sonomill Updater hasn't run in the last hour, so nothing here can restart "
                                    "Sonomill. Set it up as docs/UPDATING.md says, or restart it by hand."}
    if lay == "container":
        return {"how": None, "why": "Inside Docker, restart from the host: docker compose restart."}
    return {"how": None, "why": "Sonomill's scheduler isn't running the dashboard here, so it can't restart itself. "
                                "Start it with `sonomill run`, or `sonomill service install` to start it with the PC."}


def request(by="", now=None):
    """Ask whatever runs the services to restart them. -> (ok, message)."""
    r = route(now)
    if r["how"] == "scheduler":
        _scheduler().request_restart(by=by, now=now)
        return True, "Restarting. The dashboard goes away for a few seconds within the next minute, then comes back."
    if r["how"] == "updater":
        u = _updater()
        u.request_restart(by=by, now=now)
        if u.kick():
            return True, "Restarting now. The dashboard goes away for under a minute, then comes back."
        return True, "Asked the Sonomill Updater to restart the dashboard and the listener page at its next run, " \
                     "within 15 minutes."
    return False, r["why"]


def can_stop(now=None, sched_status=None, upd_layout=None):
    """-> {"ok": can the card stop Sonomill here?, "text": how to start it again, or how to stop it by hand}."""
    lay = upd_layout or _updater().layout()
    if lay in ("container", "docker"):
        return {"ok": False, "text": "To stop Sonomill, run docker compose stop on the host. docker compose up -d starts it again."}
    st = sched_status if sched_status is not None else (_scheduler().read_status() or {})
    if route(now, st, {}, lay)["how"] != "scheduler":
        return {"ok": False, "text": "Windows' scheduled tasks run Sonomill here, so stop it in Task Scheduler." if lay == "windows" else ""}
    import os
    return {"ok": True, "text": "To start it again, run sonomill start on the server%s." % (
        ", or click the Sonomill icon if you made one" if os.name == "nt" else "")}


def last(sched_status=None, upd_state=None):
    """The newest restart either side recorded: {"at", "by", "result", "message"} or None."""
    st = sched_status if sched_status is not None else (_scheduler().read_status() or {})
    us = upd_state if upd_state is not None else _updater().load()
    out = []
    s = (st.get("jobs") or {}).get("_scheduler") or {}
    if s.get("last_restart"):
        try:
            t = datetime.fromisoformat(s["last_restart"]).timestamp()
        except ValueError:
            t = 0
        out.append({"at": t, "by": s.get("restart_by") or "", "result": "done",
                    "message": "Restarted %s." % (", ".join(s.get("restarted") or []) or "the services")})
    u = us.get("last_restart") or {}
    if u.get("started_at"):
        out.append({"at": float(u["started_at"]), "by": u.get("by") or "", "result": u.get("result"),
                    "message": u.get("message") or ""})
    return max(out, key=lambda x: x["at"]) if out else None
