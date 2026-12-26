"""The dashboard's side of forgot password (14 Dec 2026, roadmap item 27; spec: docs/designs/forgot-password-27.md).

The listener page (sonoweb) is the only caller: POST /api/reset/<op> with the proxy token and X-Sonomill-Reset: 1, which the
Admin tab's proxy never passes on (sonoweb/adminproxy.forward builds its headers from scratch). The dashboard holds the
Navidrome service admin, so the account lookup and the password write happen here, never in the listener page.

  request      {login, device_hash, net, device, blocked}   same answer for every name; decoys for unknown, blocked and admin
  status       {device_hash}                                 waiting / approved (+until) / denied / expired / superseded / none
  finish       {device_hash, new, min_len}                    the approved device sets the new password (navidrome.db backed up)
  pending_for  {nd_id}                                        open requests for a signed-in listener's "Was it you?" note
  answer       {nd_id, id, mine}                              No denies at once; Yes is only shown to the admin

Alerts go to Settings > Services and keys targets and never carry a link, a code or a password: the admin approves on
Listeners > People, which also says when an alert didn't go out and lists requests for names without an account (25 Dec 2026).
The requester is told neither. Passwords are never logged or kept."""
import importlib.util
import sys
import threading
from pathlib import Path

import resetreq as R

HERE = Path(__file__).resolve().parent
NAV = HERE.parent
TITLE = "Sonomill password reset"
ADMIN = None            # tests put a stand-in for users-admin.py here
ALERT = None            # tests put a function(title, text) here
_adm_cache = {"mt": None, "mod": None}


def _adm():
    if ADMIN is not None:
        return ADMIN
    if str(NAV) not in sys.path:
        sys.path.append(str(NAV))
    import sonomill.accounts
    f = Path(sonomill.accounts.__file__).with_name("admin.py")   # in the package: a pipx or Docker home folder has no sonomill/ of its own
    mt = f.stat().st_mtime
    if _adm_cache["mt"] != mt:
        spec = importlib.util.spec_from_file_location("users_admin_reset", f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _adm_cache.update(mt=mt, mod=m)
    return _adm_cache["mod"]


def _alert(text, rid=None, log=None, capped=False):
    """One push, in the background. With rid, what came of it is kept on that request, for the Password resets card. capped:
    only while the day's alerts for names without an account last; looked up in the background too, so that the answer to the
    browser takes as long for every name (spec, A3)."""
    def go():
        if capped and not R.decoy_alert_ok():
            res = "enough for today"
        elif ALERT is not None:
            res = ALERT(TITLE, text) or "sent"
        else:
            import admin_alert
            res = admin_alert._send(TITLE, text)
        if rid:
            R.alerted(rid, res)
        if log:                                        # no login name: the log doesn't say which names exist
            log("reset: request recorded, phone alert: %s" % {"none": "none set up"}.get(res, res))
    if ALERT is not None:
        return go()
    threading.Thread(target=go, daemon=True).start()


def _alert_words(r):
    """Why the admin's phone stayed quiet, or "" when the alert went out (or is on its way)."""
    return {"failed": "The phone alert didn't go through.", "none": "No phone alerts are set up, so this only shows here."}.get(
        r.get("alert") or "", "")


def _remind(reminders):
    for r in reminders:
        _alert("%s's password reset request is still waiting (asked a day ago). Approve or deny it on Listeners > People. "
               "It expires 7 days after it was made." % r["login"])


def _device_words(dev):
    dev = dev if isinstance(dev, dict) else {}
    bits = [str(dev.get("browser") or "a browser")[:40]]
    if dev.get("os"):
        bits.append("on " + str(dev["os"])[:40])
    if dev.get("place"):
        bits.append("(" + str(dev["place"])[:60] + ")")
    if dev.get("new_device"):
        bits.append("a device that hasn't signed in before")
    return " ".join(bits)


def _clean_device(dev):
    dev = dev if isinstance(dev, dict) else {}
    out = {}
    for k in ("browser", "os", "place"):
        if isinstance(dev.get(k), str) and dev[k].strip():
            out[k] = dev[k].strip()[:60]
    out["new_device"] = bool(dev.get("new_device"))
    return out


def _account(login):
    """-> (nd_user or None, api). None when the login is unknown. Raises when Navidrome can't be read."""
    A = _adm()
    rows, api = A.account_preflight(None)
    if api is None or A.blocking(rows):
        raise RuntimeError("navidrome")
    want = str(login or "").strip().lower()
    for u in api.users():
        if str(u.get("userName", "")).strip().lower() == want:
            return u, api
    return None, api


def _dh(body):
    v = body.get("device_hash")
    return v if isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v) else None


WHY = {"unknown": "no account has that name", "blocked": "that login isn't allowed to sign in on the listener page"}


def request(body, log=None):
    login = str(body.get("login") or "").strip()[:64]
    dh = _dh(body)
    if not login or not dh:
        return 400, {"error": "bad request"}
    dev = _clean_device(body.get("device"))
    try:
        u, _api = _account(login)
    except Exception:
        return 503, {"error": "The music server isn't answering. Try again in a minute."}
    admin = bool(u and u.get("isAdmin"))
    decoy = bool(body.get("blocked")) or u is None or admin
    why = "blocked" if body.get("blocked") else "admin" if admin else "unknown"
    try:
        rec, rem = R.make(login, None if decoy else u.get("id"), dh, str(body.get("net") or ""), dev, decoy=decoy, why=why)
    except R.ResetError as e:
        if e.code == "limited":
            return 429, {"error": "limited"}
        raise
    _remind(rem)
    if why == "admin":
        _alert("Someone asked to reset the password of %s, an admin account, from %s. Admin passwords aren't reset this way: "
               "change it in Navidrome yourself if you need to. Nothing else happened." % (login, _device_words(dev)), rec["id"], log)
    elif not decoy:
        _alert("%s asked to reset their password from %s. Approve or deny it on Listeners > People." % (login, _device_words(dev)),
               rec["id"], log)
    else:
        # 25 Dec 2026: a mistyped name used to wait for days with nobody told. The browser still gets the same answer.
        _alert("Someone asked for a password reset as \"%s\" from %s, but %s. If you know who it was, tell them their username."
               % (login, _device_words(dev), WHY[why]), rec["id"], log, capped=True)
    return 200, {"ok": True, "id": None if decoy else rec["id"]}


def status(body):
    st, rem = R.status(_dh(body))
    _remind(rem)
    return 200, st


def finish(body, log=lambda m: None):
    dh = _dh(body)
    new = body.get("new")
    try:
        min_len = max(6, min(64, int(body.get("min_len") or 8)))
    except (TypeError, ValueError):
        min_len = 8
    if not dh or not isinstance(new, str) or not (min_len <= len(new) <= 128):
        return 400, {"error": "bad request"}
    try:
        rec, rem = R.claim(dh)
    except R.ResetError as e:
        return 409, {"error": e.code}
    _remind(rem)
    try:
        u, api = _account(rec["login"])
        if not u or u.get("id") != rec["nd_id"] or u.get("isAdmin"):
            R.deny(rec["id"], "Sonomill (the account changed after approval)")
            return 409, {"error": "not_approved"}
        if new.strip().lower() == str(u.get("userName", "")).strip().lower():
            R.release(rec["id"])
            return 400, {"error": "username"}
        A = _adm()
        A.backup_ndb("reset-%s" % rec["login"])
        if not R.holds(rec["id"]):                     # an admin set a password while this was running: theirs stays
            return 409, {"error": "set_by_admin"}
        A.set_password(api, rec["nd_id"], new, min_len=min_len)
    except SystemExit as e:
        R.release(rec["id"])
        log("reset: password write refused for %s (%s)" % (rec["login"], str(e)[:120]))
        return 400, {"error": "rejected"}
    except Exception as e:
        R.release(rec["id"])
        log("reset: password write failed for %s (%s)" % (rec["login"], type(e).__name__))
        return 503, {"error": "The music server isn't answering. Try again in a minute."}
    R.done(rec["id"])
    log("reset: password changed for %s (approved by %s)" % (rec["login"], rec.get("approved_by")))
    _alert("%s set a new password after the reset you approved. Their other devices were signed out." % rec["login"])
    return 200, {"ok": True, "nd_id": rec["nd_id"], "login": rec["login"]}


def pending_for(body):
    nd = body.get("nd_id")
    if not isinstance(nd, str) or not nd:
        return 400, {"error": "bad request"}
    rows, rem = R.pending_for(nd)
    _remind(rem)
    return 200, {"requests": [{"id": r["id"], "created": r["created"], "device": _device_words(r.get("device")),
                               "answered": bool(r.get("other_device"))} for r in rows]}


def answer(body):
    nd, rid = body.get("nd_id"), body.get("id")
    if not isinstance(nd, str) or not isinstance(rid, str) or not isinstance(body.get("mine"), bool):
        return 400, {"error": "bad request"}
    try:
        rec, rem = R.answer(rid, nd, body["mine"])
    except R.ResetError as e:
        return 409, {"error": e.code}
    _remind(rem)
    if not body["mine"]:
        _alert("%s said a password reset request for their account wasn't them, so it was denied. Nothing changed." % rec["login"])
    return 200, {"ok": True, "state": "denied" if not body["mine"] else "waiting"}


OPS = {"request": request, "status": status, "finish": finish, "pending_for": pending_for, "answer": answer}


def handle(op, body, log=lambda m: None):
    fn = OPS.get(op)
    if fn is None:
        return 404, {"error": "not found"}
    if fn in (finish, request):
        return fn(body, log)
    return fn(body)


def admin_rows():
    """The waiting requests for the Listeners > People card (also sends any reminder due)."""
    rows, rem = R.pending()
    _remind(rem)
    return [{"id": r["id"], "login": r["login"], "nd_id": r["nd_id"], "created": r["created"],
             "device": _device_words(r.get("device")), "alert": _alert_words(r),
             "other_device": (r.get("other_device") or {}).get("answer")} for r in rows]


def unmatched_rows():
    """Requests nobody can approve, with the reason, for the same card. A page of them at most."""
    rows, rem = R.unmatched()
    _remind(rem)
    return [{"id": r["id"], "login": r["login"], "created": r["created"], "device": _device_words(r.get("device")),
             "why": WHY.get(r.get("why"), "it is a mistyped, blocked or admin name")} for r in rows[:5]]
