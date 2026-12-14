"""Forgot password: approved self-reset (13 Dec 2026, roadmap item 27; design in docs/designs/review-2026-12.md section 4).

A listener who forgot their password asks on the sign-in page. The listener page (sonoweb) hands the request to this module
over the local channel (dashboard/server.py /internal/pwreset/*, the proxy token, loopback only). An admin approves or denies
it with one tap in Admin > Listeners. The listener then sets a new password on the same device; this module sets it in
Navidrome with the service admin the dashboard already uses. Nobody relays a password, and the listener page never holds
Navidrome admin rights.

What is stored (dashboard/password-resets.json, git-ignored, hidden from the file browser by its name): per request a random
id, the login asked for, the Navidrome id and listener uid when the login is a listener, a SHA-256 hash of the device secret
(the secret itself lives only in the requesting browser's HttpOnly cookie), a hash of the network address (for the daily limit,
never shown), a short device description ("Firefox on Windows"), the network kind (tailnet, home network, internet), times and
who decided. Never a password.

Rules (the design's section 4):
  * the answer to a request is the same whether or not the login exists; an unknown login, an admin account or the owner gets a
    decoy request that is never shown to an admin and never approved, so nobody can probe which names exist;
  * one open request per account: a new one replaces the old (the admin is told about the new one);
  * at most 3 requests per login and 10 per network address in 24 hours (counted the same for decoys);
  * a waiting request expires after 7 days, and the admins get one reminder after 24 hours;
  * after approval the device has 24 hours to set the password; the secret is single use;
  * the push to the alert targets (ntfy, webhook) carries no link and no secret, so a leaked notification approves nothing.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STORE = Path(os.environ.get("SONO_PWRESET_STORE") or HERE / "password-resets.json")

WAIT_S = 7 * 86400            # a waiting request expires after 7 days
REMIND_S = 86400              # one reminder to the admins after 24 hours
SET_S = 86400                 # after approval, 24 hours to set the new password
KEEP_S = 30 * 86400           # finished requests are kept 30 days for the record, then dropped
PER_LOGIN_DAY = 3
PER_NET_DAY = 10
OPEN = ("waiting", "approved")
_LOCK = threading.Lock()


class Refused(Exception):
    """A request the caller should answer with this message and HTTP code (never says whether an account exists)."""
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def _h(s):
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()


def _load():
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("requests"), list) else {"requests": []}
    except (OSError, ValueError):
        return {"requests": []}


def _save(d):
    tmp = STORE.with_name(STORE.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(STORE)


def _sweep(d, now):
    """Expire what ran out and drop what is old. -> True when anything changed."""
    changed = False
    keep = []
    for r in d["requests"]:
        if r["state"] == "waiting" and now - r["created"] > WAIT_S:
            r.update(state="expired", ended=now); changed = True
        elif r["state"] == "approved" and now - (r.get("decided") or r["created"]) > SET_S:
            r.update(state="expired", ended=now); changed = True
        if r["state"] not in OPEN and now - (r.get("ended") or r.get("decided") or r["created"]) > KEEP_S:
            changed = True
            continue
        keep.append(r)
    d["requests"] = keep
    return changed


# ---- the real world, swappable in tests ------------------------------------------------------------------------------------
def _adm():
    """users-admin.py (hyphenated name) as a module."""
    import importlib.util
    import common as c
    spec = importlib.util.spec_from_file_location("users_admin_pwreset", c.NAV / "users-admin.py")
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    return A


def _resolve(login):
    """A listener account for this login -> {"nd_id", "uid", "display", "login"}, or None for anyone else (unknown, admin,
    owner). Raises Refused(503) when Navidrome can't be asked, which says nothing about the login."""
    import users as U
    A = _adm()
    rows, api = A.account_preflight(None)
    if api is None or A.blocking(rows):
        raise Refused(503, "The music server isn't answering. Try again in a few minutes.")
    acct = next((u for u in api.users() if str(u.get("userName", "")).lower() == login.lower()), None)
    if not acct or acct.get("isAdmin"):
        return None
    rec = next((r for r in U._records() if r.get("nd_user_id") == acct.get("id")), None)
    if not rec or rec["uid"] == U.OWNER_UID:
        return None
    return {"nd_id": acct["id"], "uid": rec["uid"], "display": rec.get("display") or rec["uid"], "login": acct["userName"]}


def _set_password(nd_id, uid, password):
    A = _adm()
    rows, api = A.account_preflight(None)
    if api is None or A.blocking(rows):
        raise Refused(503, "The music server isn't answering. Try again in a few minutes.")
    A.backup_ndb("selfreset-%s" % uid)
    A.set_password(api, nd_id, password)


def _min_length():
    try:
        return int(getattr(_adm(), "MIN_PASSWORD", 12))
    except Exception:
        return 12


def _notify(title, text, level="warn"):
    def go():
        try:
            import health_alerts
            health_alerts.send(health_alerts.targets(), title, text, level)
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()


HOOKS = {"resolve": _resolve, "set_password": _set_password, "min_length": _min_length, "notify": _notify,
         "now": time.time}


def _when(t):
    return time.strftime("%a %H:%M", time.localtime(t))


def _who(r):
    return "%s (%s)" % (r["display"], r["login"]) if r.get("display") and r["display"] != r["login"] else r["login"]


def _from(r):
    return "%s, %s" % (r.get("device") or "an unknown browser", {"tailnet": "on your tailnet", "home": "on the home network",
                                                                 "internet": "from the internet"}.get(r.get("net"), "network unknown"))


# ---- the listener's side (through sonoweb) ----------------------------------------------------------------------------------
def request(login, device="", net="", addr=""):
    """A new reset request. -> {"secret"} for the requesting browser's cookie. The same answer whether or not the login is a
    listener. Raises Refused for limits (which count decoys too, so they reveal nothing) or when Navidrome can't be asked."""
    login = str(login or "").strip()[:64]
    if not login:
        raise Refused(400, "Enter your username.")
    now = HOOKS["now"]()
    net_key = _h("net:" + str(addr))[:24]
    with _LOCK:
        d = _load()
        _sweep(d, now)
        day = [r for r in d["requests"] if now - r["created"] < 86400]
        if sum(1 for r in day if r.get("net_key") == net_key) >= PER_NET_DAY:
            _save(d)
            raise Refused(429, "Too many reset requests from here today. Try again tomorrow, or ask an admin directly.")
        if sum(1 for r in day if r["login_key"] == login.lower()) >= PER_LOGIN_DAY:
            _save(d)
            raise Refused(429, "Too many reset requests for this username today. Try again tomorrow, or ask an admin directly.")
    acct = HOOKS["resolve"](login)                     # outside the lock: it talks to Navidrome
    secret = secrets.token_urlsafe(32)
    r = {"id": secrets.token_hex(6), "login_key": login.lower(), "login": login, "created": now, "state": "waiting",
         "hash": _h(secret), "net_key": net_key, "device": str(device or "")[:60], "net": net if net in ("tailnet", "home", "internet") else "",
         "decoy": acct is None}
    if acct:
        r.update(login=acct["login"], nd_id=acct["nd_id"], uid=acct["uid"], display=acct["display"])
    replaced = False
    with _LOCK:
        d = _load()
        for o in d["requests"]:
            if o["state"] in OPEN and o["login_key"] == r["login_key"]:
                o.update(state="replaced", ended=now)
                replaced = replaced or not o.get("decoy")
        d["requests"].append(r)
        _save(d)
    if acct:
        HOOKS["notify"]("Password reset request",
                        "%s asked to reset their password from %s, %s.%s Check with them, then approve or deny it in "
                        "Admin > Listeners." % (_who(r), _from(r), _when(now), " It replaces their earlier request." if replaced else ""))
    return {"secret": secret}


def _mine(d, secret):
    h = _h(secret or "")
    return next((r for r in reversed(d["requests"]) if hmac.compare_digest(r["hash"], h)), None) if secret else None


def status(secret):
    """What the device holding this secret should show. -> {"state": none|waiting|approved|denied|expired|done, "login",
    "min_length"}. A decoy reads "waiting" until it expires, like a real request nobody has answered."""
    now = HOOKS["now"]()
    with _LOCK:
        d = _load()
        if _sweep(d, now):
            _save(d)
        r = _mine(d, secret)
    if not r or r["state"] == "replaced":
        return {"state": "none"}
    out = {"state": r["state"], "login": r["login"], "asked": r["created"]}
    if r["state"] == "approved":
        out.update(min_length=HOOKS["min_length"](), until=(r.get("decided") or now) + SET_S)
    return out


def cancel(secret):
    now = HOOKS["now"]()
    with _LOCK:
        d = _load()
        r = _mine(d, secret)
        if r and r["state"] in OPEN:
            r.update(state="cancelled", ended=now)
            _save(d)
            return True
    return False


def complete(secret, password, min_length=None):
    """Set the new password for an approved request. -> {"nd_id", "login", "display"}. The secret is spent on success."""
    now = HOOKS["now"]()
    if not isinstance(password, str) or not password:
        raise Refused(400, "Enter a new password.")
    need = max(int(min_length or 0), HOOKS["min_length"]())
    if len(password) < need:
        raise Refused(400, "Your new password needs at least %d characters." % need)
    if len(password) > 128:
        raise Refused(400, "That password is too long. Keep it under 128 characters.")
    with _LOCK:
        d = _load()
        _sweep(d, now)
        r = _mine(d, secret)
        if not r or r["state"] != "approved" or r.get("decoy"):
            _save(d)
            raise Refused(403, "This reset isn't approved, or it ran out. Ask again from the sign-in page.")
        if password.strip().lower() == r["login"].strip().lower():
            raise Refused(400, "Your password can't be your username.")
        r["state"] = "setting"                          # nobody else can spend it while Navidrome is being asked
        _save(d)
    try:
        HOOKS["set_password"](r["nd_id"], r["uid"], password)
    except Exception as e:
        with _LOCK:
            d = _load()
            x = next((y for y in d["requests"] if y["id"] == r["id"]), None)
            if x and x["state"] == "setting":
                x["state"] = "approved"
                _save(d)
        if isinstance(e, Refused):
            raise
        raise Refused(503, "Navidrome didn't take the new password. Try again in a minute.")
    with _LOCK:
        d = _load()
        x = next((y for y in d["requests"] if y["id"] == r["id"]), None)
        if x:
            x.update(state="done", ended=now, hash="")
            _save(d)
    HOOKS["notify"]("Password changed", "%s set a new password after an approved reset, %s." % (_who(r), _when(now)), "ok")
    return {"nd_id": r["nd_id"], "login": r["login"], "display": r.get("display") or r["login"]}


# ---- the admin's side (Admin > Listeners) ----------------------------------------------------------------------------------
def pending():
    """Open real requests for the Listeners page, newest first. Decoys never show."""
    now = HOOKS["now"]()
    with _LOCK:
        d = _load()
        if _sweep(d, now):
            _save(d)
        rows = [r for r in d["requests"] if r["state"] in OPEN and not r.get("decoy")]
    rows.sort(key=lambda r: -r["created"])
    return [{"id": r["id"], "uid": r.get("uid"), "display": r.get("display") or r["login"], "login": r["login"],
             "state": r["state"], "asked": r["created"], "device": r.get("device") or "", "net": r.get("net") or "",
             "from": _from(r), "decided_by": r.get("decided_by"), "until": (r.get("decided") or now) + SET_S
             if r["state"] == "approved" else r["created"] + WAIT_S} for r in rows]


def decide(rid, approve, who):
    """Approve or deny one waiting request. -> the request's row as pending() shows it (or the ended state)."""
    now = HOOKS["now"]()
    with _LOCK:
        d = _load()
        _sweep(d, now)
        r = next((x for x in d["requests"] if x["id"] == str(rid) and not x.get("decoy")), None)
        if not r:
            _save(d)
            raise Refused(404, "That reset request is gone (it was replaced, cancelled or ran out).")
        if r["state"] != "waiting" and not (r["state"] == "approved" and not approve):
            _save(d)
            raise Refused(409, "That request was already %s." % r["state"])
        r.update(state="approved" if approve else "denied", decided=now, decided_by=str(who or "admin")[:64])
        if not approve:
            r["ended"] = now
        _save(d)
    return {"id": r["id"], "state": r["state"], "display": r.get("display") or r["login"], "login": r["login"]}


def remind():
    """One reminder per request that has waited 24 hours. Called by the dashboard's timer. -> how many went out."""
    now = HOOKS["now"]()
    due = []
    with _LOCK:
        d = _load()
        changed = _sweep(d, now)
        for r in d["requests"]:
            if r["state"] == "waiting" and not r.get("decoy") and not r.get("reminded") and now - r["created"] >= REMIND_S:
                r["reminded"] = now
                due.append(r)
        if due or changed:
            _save(d)
    for r in due:
        HOOKS["notify"]("Password reset still waiting", "%s asked to reset their password %s and is still waiting. Approve or "
                        "deny it in Admin > Listeners; it runs out after 7 days." % (_who(r), _when(r["created"])))
    return len(due)


def start_timer(every=1800):
    def loop():
        while True:
            time.sleep(every)
            try:
                remind()
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()
