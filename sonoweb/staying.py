r"""Staying signed in on a listener's own device (roadmap 79d, 30 Dec 2026).

A sign-in ends listener_web.session_hours after the password was typed (72), used or not. That is too short for a player that is
opened every day, so the sign-in form has a box, "Keep me signed in on this device", never ticked beforehand. With it the sign-in
lasts until the device wasn't used for listener_web.keep_days days (30; 0 takes the box away), and never longer than MAX_DAYS.

What a kept sign-in can't do once session_hours are over, until the password is typed again (stale()):
    - open the Admin tab or decide about requests
    - set up two-step sign-in, or answer "that password reset was me"
Changing the password, apps' passwords and turning two-step sign-in off ask for the password or a code every time, as before.

What ends it, for a lost or shared device:
    - You > Where you're signed in: any device, or all others at once
    - a new password, set here, by a reset or by an admin. One set in Navidrome itself is noticed within a day: the kept sign-in's
      own login is tried once a day, as is a login that was deleted. A login the admin blocks is out at once.
    - Sign out on the device itself

The cookie is as before: HttpOnly, SameSite=Strict, Secure over HTTPS. The server keeps only its hash.
"""
import re

from sonoweb import ndclient, settings as S

DAY = 86400
MAX_DAYS = 180
SEEN_EVERY = 3600                   # how exactly "last used" is kept
CHECK_EVERY, CHECK_AGAIN = DAY, 600
AGAIN = "You signed in on this device a while ago. Type your password again to do that: sign out and in again."


def fields(kept, browser, now, pid):
    return {"kept": bool(kept), "seen": now, "device": browser[:60], "pid": pid, "checked": now}


def cookie_age(kept):
    return MAX_DAYS * DAY if kept else S.web()["session_hours"] * 3600


def over(s, now):
    """Has this sign-in ended by itself? Taking the box away (keep_days 0) turns kept sign-ins into ordinary ones."""
    w = S.web()
    if s.get("kept") and w["keep_days"]:
        return now - s.get("seen", s["t"]) > w["keep_days"] * DAY or now - s["t"] > MAX_DAYS * DAY
    return now - s["t"] > w["session_hours"] * 3600


def stale(s, now):
    """A kept sign-in whose password was typed longer ago than an ordinary one lasts."""
    return bool(s.get("kept")) and now - s["t"] > S.web()["session_hours"] * 3600


def welcome(s, now, blocked):
    """Does a kept sign-in's own login still work? Asked once a day; while Navidrome doesn't answer nobody is signed out."""
    if not s.get("kept"):
        return True
    if blocked(s["user"].get("username")):
        return False
    if now - s.get("checked", 0) < CHECK_EVERY:
        return True
    s["checked"] = now
    try:
        ndclient.Subsonic(s["user"]).call("ping.view")
    except ndclient.NDError as e:
        if e.code in (40, 41, 44, 401, 403):
            return False
        s["checked"] = now - CHECK_EVERY + CHECK_AGAIN
    except Exception:
        s["checked"] = now - CHECK_EVERY + CHECK_AGAIN
    return True


def browser(agent):
    from sonoweb import resetweb
    name, system = resetweb._browser(agent)
    return ("%s on %s" % (name, system) if system else name).replace("a browser", "Browser")


def devices(sessions, mine, now):
    """This listener's sign-ins for the You page, this device first, then the one used last."""
    rows = [{"id": s["pid"], "device": s.get("device") or "Browser", "since": int(s["t"]), "seen": int(s.get("seen", s["t"])),
             "kept": bool(s.get("kept")), "here": s is mine}
            for s in sessions if s["user"].get("id") == mine["user"].get("id") and not over(s, now)]
    return sorted(rows, key=lambda r: (not r["here"], -r["seen"]))


def leaving(sessions, mine, body, error):
    """The sign-ins to end: {"id"} for one, {"others": true} for all but this one."""
    theirs = [s for s in sessions if s["user"].get("id") == mine["user"].get("id") and s is not mine]
    if body.get("others") is True:
        return theirs
    pid = body.get("id")
    if not isinstance(pid, str) or not re.fullmatch(r"[0-9a-f]{12}", pid):
        raise error(400, "Bad request.")
    return [s for s in theirs if s["pid"] == pid]
