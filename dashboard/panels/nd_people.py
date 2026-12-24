"""Each person's Navidrome account and their apps (24 Dec 2026, roadmap 78i), drawn on their card on Listeners > People by
static/app/js/pages/personaccount.js. The logic lives in sonomill/accounts/people.py. Actions, by the account's login:
person {"login", "name", "email"}, admin {"login", "on": bool} and forget_app {"login", "id"} ask first;
app {"login", "id", "bitrate"?, "format"?, "plays"?} is done at once, because one more pick puts it back.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

import admin_alert  # noqa: E402

ID = "nd_people"
TITLE = "Accounts and apps"
ORDER = 61
TTL = 15
PAGE, TAB, SLOT, ICON = "listeners", "people", "main", "users"


def get():
    from sonomill.accounts import people as S
    d = {"accounts": [], "formats": [], "bitrates": list(S.BITRATES), "error": ""}
    try:
        d.update(S.overview())
    except S.Refused as e:
        d["error"] = str(e)
    except Exception as e:
        d["error"] = "Navidrome didn't answer (%s). Try again in a minute." % type(e).__name__
    n = len(d["accounts"])
    return {"data": d, "status": "info" if d["error"] else "ok", "summary": d["error"] or "%d account%s in Navidrome" % (n, "" if n == 1 else "s"), "alerts": []}


def act(action, body, ctx):
    from sonomill.accounts import people as S
    try:
        return _act(S, action, body, ctx)
    except S.Refused as e:
        return 400, {"error": str(e)}
    except RuntimeError as e:
        return 502, {"error": "Navidrome refused it (%s)." % e}
    except OSError as e:
        return 502, {"error": "Navidrome didn't answer (%s)." % type(e).__name__}


def _done(message):
    return 200, {"ok": True, "message": message, "data": get()["data"]}


def _act(S, action, body, ctx):
    login = body.get("login")
    if action == "person":
        said, do = S.person(login, body.get("name"), body.get("email"))
        if not do:
            return _done("Nothing changed.")
        ctx.need_confirm(body, "Change %s?" % said)
        do()
        ctx.log("Navidrome account %s: name or email changed" % login)
        return _done("Saved. Their pages show it the next time they sign in.")
    if action == "admin":
        on = body.get("on")
        if not isinstance(on, bool):
            return 400, {"error": "Say on or off."}
        acc, after, do = S.admin(login, on)
        if not do:
            return _done("Nothing changed.")
        who = S.shown(acc)
        ctx.need_confirm(body, _give(who, acc) if on else _take(S, who, acc, after, ctx))
        do()
        ctx.log("Navidrome account %s: admin %s" % (login, "on" if on else "off"))
        admin_alert.notify(ctx, "who is an admin (%s: %s)" % (who, "yes" if on else "no"))
        return _done("%s is an admin now." % who if on else "%s isn't an admin any more." % who)
    if action == "app":
        name = S.app(login, body.get("id"), body.get("bitrate"), body.get("format"), body.get("plays"))
        ctx.log("Navidrome account %s: settings of the app %s changed" % (login, name))
        return _done("Saved. It counts from the next song.")
    if action == "forget_app":
        one, who, do = S.forget_app(login, body.get("id"))
        ctx.need_confirm(body, "Take %s off %s's list? %s" % (one["name"], who, "It signs in with a key of its own, and that key stops working." if one["key"] else
                                                               "It comes back by itself, without a limit, when somebody uses it again."))
        do()
        ctx.log("Navidrome account %s: the app %s taken off the list" % (login, one["name"]))
        return _done("Taken off the list.")
    return 400, {"error": "unknown action"}


def _two_step():
    """True when admins need two-step sign-in."""
    try:
        from sonomill.settings import exposure as X
        return X.load()["admin_web.require_two_step"] is True
    except Exception:
        return False


def _give(who, acc):
    from sonoweb import twostep
    first = ""
    if _two_step():
        try:
            first = "" if twostep.is_on(str(acc["id"])) else " They have to turn on two-step sign-in first."
        except Exception:
            pass
    return ("Make %s an admin? Admins can change everything here, and in Navidrome they see everybody's music, other people's own libraries too. "
            "The Admin tab opens for them the next time they sign in.%s" % (who, first))


def _take(S, who, acc, after, ctx):
    names = after["libraries"]
    sees = "Afterwards they only see their own library and the collections shared with them." if names is None else \
        "Afterwards they see %s in Navidrome." % " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    if S._uids().get(acc["id"]) == S.users.OWNER_UID:
        sees += " In Sonomill they stay an admin, because this install is theirs."
    elif getattr(ctx, "proxied", False) and str(getattr(ctx, "user", "") or "").lower() == str(acc.get("userName") or "").lower():
        sees += " This is the account you are using now, so the Admin tab closes for you."
    return "Take the admin right away from %s? %s" % (who, sees)
