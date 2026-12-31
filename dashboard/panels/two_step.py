"""Two-step sign-in (22 Dec 2026, roadmap 56): Settings > Sign-in and security. Who has it on, the switch that asks every admin for it,
and turning it off for someone who lost their phone and their recovery codes.

Reads the account list from Navidrome's database copy and sonoweb/twostep.py's store (never a key or a code). The switch
is config.json admin_web.require_two_step; the listener page (sonoweb/server.py) enforces it: an admin without two-step
sign-in keeps the listener page and gets the Admin tab back once they turn it on there. This dashboard's own address on
the server isn't behind that sign-in, so the switch can always be turned off here.

Actions, both ask first and tell the owner when they come from anywhere but this PC (admin_alert.py):
  require {on}   the switch
  off {id}       turn it off for one account. An admin on the listener page can't do this for their own account: there it
                 needs a code (You > Two-step sign-in), so a session left open can't remove the second step.
"""
import re
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

import admin_alert
from sonomill.settings import exposure as X
from sonoweb import twostep

ID = "two_step"
TITLE = "Two-step sign-in"
ORDER = 61
TTL = 20
PAGE, TAB, SLOT, ICON = "settings", "security", "main", "shield"
KEY = "admin_web.require_two_step"


def _accounts():
    """[{"id", "login", "name", "admin"}] of every Navidrome account."""
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    try:
        return [{"id": str(r[0]), "login": r[1], "name": r[2] or r[1], "admin": bool(r[3])}
                for r in con.execute("select id, user_name, name, is_admin from user")]
    finally:
        con.close()


def _owner_id():
    try:
        from sonomill.core import users as U
        return str(U.nd_user_id(U.OWNER_UID) or "")
    except Exception:
        return ""


def _service():
    """The scripts' own Navidrome login (lower case), which never signs in on the page, or ''."""
    try:
        from sonomill.accounts import navidrome as nd_admin
        k = nd_admin._read_key(nd_admin.SERVICE_KEYFILE)
        return str(k[0]).lower() if k else ""
    except Exception:
        return ""


def _people():
    owner, service, out = _owner_id(), _service(), []
    for a in _accounts():
        if service and a["login"].lower() == service:
            continue
        st = twostep.status(a["id"])
        out.append(dict(a, admin=a["admin"] or a["id"] == owner, on=st["on"], since=st["since"], recovery_left=st["recovery_left"]))
    return sorted(out, key=lambda p: (not p["admin"], str(p["name"]).lower()))


def _without(people):
    return [p for p in people if p["admin"] and not p["on"]]


def _locked():
    """The environment variable that sets the switch, or ''."""
    return X.locked().get(KEY) or ""


def get():
    err = problem = ""
    try:
        people = _people()
    except twostep.Unreadable as e:            # 31 Dec 2026: nobody can sign in on the listener page; this is where it says why
        people, problem = [], str(e)
    except Exception as e:
        people, err = [], type(e).__name__
    need = X.load()[KEY] is True
    without = _without(people)
    n = sum(1 for p in people if p["on"])
    summary = "%d of %d accounts have it on" % (n, len(people)) if people else \
        "its file on the server can't be read, so nobody can sign in on the listener page" if problem else "the account list can't be read right now"
    if need:
        summary += "; required for admins" + (", %d still without it" % len(without) if without else "")
    return {"status": "bad" if problem else "ok", "summary": summary,
            "data": {"people": people, "required": need, "locked": _locked(), "error": err, "problem": problem},
            "alerts": [{"level": "bad", "text": problem}] if problem else [],
            "blocks": [{"type": "text", "text": problem, "tone": "bad"}] if problem else [{"type": "kv", "items": [["Accounts with it on", str(n)], ["Required for admins", "yes" if need else "no"]]}]}


def _same_user(ctx, login):
    """True when a proxied admin (their login as sonoweb/adminproxy.py passes it) is this account."""
    return bool(getattr(ctx, "proxied", False)) and \
        str(getattr(ctx, "user", "") or "").lower() == re.sub(r"[^A-Za-z0-9_.@-]", "", str(login or ""))[:64].lower()


def act(action, body, ctx):
    try:
        return _act(action, body, ctx)
    except twostep.Unreadable as e:
        return 503, {"error": str(e)}


def _act(action, body, ctx):
    body = body if isinstance(body, dict) else {}
    if action == "require":
        on = body.get("on")
        if not isinstance(on, bool):
            return 400, {"error": "Say on or off."}
        if _locked():
            return 400, {"error": "This is set by %s in the environment; change it there." % _locked()}
        if (X.load()[KEY] is True) == on:
            return 200, {"ok": True, "message": "Nothing changed."}
        if on:
            try:
                names = [p["name"] for p in _without(_people())]
            except Exception:
                names = None
            who = ("I can't read the account list right now, so check who has it on first." if names is None else
                   "Every admin already has it on." if not names else
                   "%s %s it on yet: the Admin tab stays closed for them until they turn it on, under You on the listener page."
                   % (", ".join(names), "doesn't have" if len(names) == 1 else "don't have"))
            ctx.need_confirm(body, "Ask every admin for two-step sign-in? %s Nobody is signed out, and listeners aren't affected." % who)
        else:
            ctx.need_confirm(body, "Stop asking admins for two-step sign-in? Those who have it on keep it.")
        _s, errors = X.save({KEY: on})
        if errors:
            return 400, {"error": "; ".join(errors)}
        ctx.log("two-step sign-in for admins: %s" % ("required" if on else "not required"))
        admin_alert.notify(ctx, KEY)
        return 200, {"ok": True, "message": "Admins need two-step sign-in from now on. It applies within a minute." if on
                     else "Two-step sign-in is up to each admin again."}
    if action == "off":
        uid = body.get("id")
        if not isinstance(uid, str) or not uid or not twostep.is_on(uid):
            return 400, {"error": "Two-step sign-in isn't on for that account."}
        try:
            p = next((a for a in _accounts() if a["id"] == uid), None)
        except Exception:
            p = None
        name = (p or {}).get("name") or "this account"
        if _same_user(ctx, (p or {}).get("login")) or (getattr(ctx, "proxied", False) and p is None):
            return 400, {"error": "Your own two-step sign-in is turned off on the listener page, under You, with a code from your "
                                  "app or a recovery code."}
        ctx.need_confirm(body, "Turn off two-step sign-in for %s? Do this only when they lost their phone and their recovery "
                               "codes, and you know it's really them asking. They then sign in with the password alone and can "
                               "turn it on again." % name)
        twostep.disable(uid)
        ctx.log("two-step sign-in turned off for %s" % name)
        admin_alert.notify(ctx, "two-step sign-in (turned off for %s)" % name)
        return 200, {"ok": True, "message": "Two-step sign-in is off for %s." % name}
    return 404, {"error": "unknown action"}
