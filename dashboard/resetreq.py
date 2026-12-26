"""Forgot password requests (14 Dec 2026, roadmap item 27; spec: docs/designs/forgot-password-27.md).

A listener asks on their own device, an admin approves with one tap on Listeners > People, and the listener sets the new
password on that same device. This module only keeps the requests; the dashboard's /api/reset/* routes and the Listeners
panel call it, and the listener page (sonoweb) is the only caller of those routes.

What is kept, in password-resets.json beside users.json (owner-only file, written atomically):
  * the SHA-256 of the device secret (the secret itself lives only in that browser's HttpOnly cookie);
  * the login, its Navidrome id (none for a decoy), when, the state, and a short device description for the admin;
  * a hash of the network address, only to count the daily limit.
Never a password, a cookie or a full address. Records are dropped 8 days after they were made.

States: waiting -> approved -> finishing -> done, or denied, expired, superseded, set_by_admin (an admin gave the login a new
password, which closes the request). A decoy (unknown, blocked or admin login) stays "waiting" until it expires and can never be
approved, so the requester can't tell which names exist; the admin can, through unmatched().
"""
import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path
from sonomill.core.durable import replace_retry

WAIT_S = 7 * 86400            # a request waits for an admin this long
REMIND_S = 86400              # one reminder alert after this long
FINISH_S = 86400              # after approval, the device has this long to set the new password
FINISHING_S = 600             # a "finishing" record left by a crash goes back to approved after this long
KEEP_S = 8 * 86400            # records are dropped after this long
PER_LOGIN_DAY = 3
PER_NET_DAY = 10
DECOY_ALERTS_DAY = 3          # phone alerts for names without an account: a few a day, the rest only show on the page
OPEN = ("waiting", "approved", "finishing")

PATH = None                   # tests set this; otherwise beside users.json
_LOCK = threading.Lock()


class ResetError(Exception):
    """code: "limited", "not_found", "not_approved", "expired", "not_waiting", "decoy", "set_by_admin"."""
    def __init__(self, code, msg=""):
        super().__init__(msg or code)
        self.code = code


def _path():
    if PATH:
        return Path(PATH)
    env = os.environ.get("SONO_RESETS")
    if env:
        return Path(env)
    try:
        from sonomill.core import users
        return Path(users.CONFIG).parent / "password-resets.json"
    except Exception:
        return Path(__file__).resolve().parent.parent / "password-resets.json"


def device_hash(secret):
    return hashlib.sha256(("sonomill-reset:" + str(secret)).encode("utf-8")).hexdigest()


def net_hash(key):
    return hashlib.sha256(("sonomill-reset-net:" + str(key)).encode("utf-8")).hexdigest()[:24]


def new_secret():
    return secrets.token_urlsafe(32)


def _load():
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("requests"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"requests": []}


def _save(d):
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    replace_retry(tmp, p)


def _sweep(d, now):
    """Expiry and clean-up, in place. -> the records that now need their one reminder (marked reminded)."""
    remind = []
    keep = []
    for r in d["requests"]:
        if now - r["created"] > KEEP_S:
            continue
        st = r["state"]
        if st == "waiting" and now - r["created"] > WAIT_S:
            r["state"] = "expired"
        elif st == "finishing" and now - r.get("finishing_at", now) > FINISHING_S:
            r["state"] = "approved"
            st = "approved"
        if r["state"] == "approved" and now - (r.get("approved_at") or now) > FINISH_S:
            r["state"] = "expired"
        if (r["state"] == "waiting" and not r.get("decoy") and not r.get("reminded")
                and now - r["created"] >= REMIND_S):
            r["reminded"] = True
            remind.append(dict(r))
        keep.append(r)
    d["requests"] = keep
    return remind


def _public(r):
    """What the admin card and the alerts may show (no hashes)."""
    return {k: r.get(k) for k in ("id", "login", "nd_id", "created", "state", "device", "approved_by", "approved_at",
                                  "other_device", "reminded", "why", "alert")}


def _with(fn, now=None):
    now = time.time() if now is None else now
    with _LOCK:
        d = _load()
        reminders = _sweep(d, now)
        out = fn(d, now)
        _save(d)
    return out, [_public(r) for r in reminders]


def make(login, nd_id, device_secret_hash, net_key, device=None, decoy=False, now=None, why=None):
    """A new request. nd_id None or decoy True makes a decoy; why says what kind ("unknown", "blocked", "admin"), for
    the admin (requests from before 25 Dec 2026 have none). Raises ResetError("limited") over the daily caps (decoys count).
    -> (record, reminders)."""
    login = str(login or "").strip().lower()[:64]

    def go(d, now):
        day = [r for r in d["requests"] if now - r["created"] < 86400]
        nh = net_hash(net_key)
        if (sum(1 for r in day if r["login"] == login) >= PER_LOGIN_DAY
                or sum(1 for r in day if r.get("net") == nh) >= PER_NET_DAY):
            raise ResetError("limited")
        for r in d["requests"]:
            if r["login"] == login and r["state"] in OPEN:
                r["state"] = "superseded"
        rec = {"id": secrets.token_hex(8), "login": login, "nd_id": None if decoy else nd_id,
               "decoy": bool(decoy or not nd_id), "device_hash": device_secret_hash, "net": nh, "created": now,
               "state": "waiting", "device": dict(device or {}), "approved_by": None, "approved_at": None,
               "other_device": None, "reminded": False, "why": (why or "unknown") if decoy or not nd_id else None,
               "alert": None}
        d["requests"].append(rec)
        return _public(rec)
    return _with(go, now)


def _by_device(d, dh):
    mine = [r for r in d["requests"] if r.get("device_hash") == dh]
    return mine[-1] if mine else None


def status(dh, now=None):
    """The state of this device's newest request ("none" when it has none). A decoy reads "waiting" until it expires."""
    def go(d, now):
        r = _by_device(d, dh) if dh else None
        if not r:
            return {"state": "none"}
        st = "approved" if r["state"] == "finishing" else r["state"]
        out = {"state": st, "login": r["login"]}       # what this browser typed itself, so a typo can be seen; same for a decoy
        if st not in OPEN:
            out["at"] = r.get("approved_at") or r["created"]
        if st == "approved":
            out["until"] = r["approved_at"] + FINISH_S
        return out
    return _with(go, now)


def pending(now=None):
    """Waiting, real requests, oldest first, for the admin card."""
    return _with(lambda d, now: [_public(r) for r in d["requests"] if r["state"] == "waiting" and not r.get("decoy")], now)


def unmatched(now=None):
    """Waiting requests nobody can approve (a name without an account, a blocked one), newest first, for the admin card.
    An admin account's request had its own alert and isn't listed."""
    return _with(lambda d, now: [_public(r) for r in reversed(d["requests"]) if r["state"] == "waiting" and r.get("decoy")
                                 and r.get("why") != "admin" and not r.get("hidden")], now)


def hide(rid, now=None):
    """The admin has seen a request nobody can approve. Its browser isn't told: a decoy reads "waiting" until it expires."""
    def go(d, now):
        r = _find(d, rid)
        if not r.get("decoy"):
            raise ResetError("not_waiting")
        r["hidden"] = True
        return _public(r)
    return _with(go, now)


def decoy_alert_ok(now=None):
    """True while today's phone alerts for names without an account aren't used up. Counts this one."""
    def go(d, now):
        n = [t for t in d.get("decoy_alerts") or [] if now - t < 86400]
        ok = len(n) < DECOY_ALERTS_DAY
        d["decoy_alerts"] = n + [now] if ok else n
        return ok
    return _with(go, now)[0]


def alerted(rid, result, now=None):
    """What came of the phone alert: "sent", "failed" or "none" (no phone alerts set up)."""
    def go(d, now):
        for r in d["requests"]:
            if r["id"] == rid:
                r["alert"] = result
    _with(go, now)


def open_for(nd_id, now=None):
    """Every request of this account that could still change its password, approved ones included."""
    return _with(lambda d, now: [_public(r) for r in d["requests"]
                                 if nd_id and r.get("nd_id") == nd_id and r["state"] in OPEN], now)[0]


def close_for(nd_id, by, now=None):
    """An admin gave this account a new password: close its open requests, so the browser that asked says so and can't put
    another password over it. -> how many."""
    def go(d, now):
        mine = [r for r in d["requests"] if nd_id and r.get("nd_id") == nd_id and r["state"] in OPEN]
        for r in mine:
            r.update(state="set_by_admin", approved_by=str(by)[:64], approved_at=now)
        return len(mine)
    return _with(go, now)[0]


def holds(rid, now=None):
    """False when a finish that had started was closed meanwhile (close_for)."""
    return _with(lambda d, now: any(r["id"] == rid and r["state"] == "finishing" for r in d["requests"]), now)[0]


def pending_for(nd_id, now=None):
    """Waiting, real requests for this Navidrome account (the signed-in "Was it you?" note)."""
    return _with(lambda d, now: [_public(r) for r in d["requests"]
                                 if r["state"] == "waiting" and not r.get("decoy") and r.get("nd_id") == nd_id], now)


def _find(d, rid):
    for r in d["requests"]:
        if r["id"] == rid:
            return r
    raise ResetError("not_found")


def approve(rid, by, now=None):
    def go(d, now):
        r = _find(d, rid)
        if r.get("decoy"):
            raise ResetError("decoy")
        if r["state"] != "waiting":
            raise ResetError("not_waiting")
        r.update(state="approved", approved_by=str(by)[:64], approved_at=now)
        return _public(r)
    return _with(go, now)


def deny(rid, by, now=None):
    def go(d, now):
        r = _find(d, rid)
        if r["state"] not in ("waiting", "approved"):
            raise ResetError("not_waiting")
        r.update(state="denied", approved_by=str(by)[:64], approved_at=now)
        return _public(r)
    return _with(go, now)


def answer(rid, nd_id, mine, now=None):
    """The account's other signed-in device answers "Was it you?". No denies at once; Yes is only shown to the admin.
    It never approves: a stolen signed-in device must not be able to finish a takeover (spec, A1)."""
    def go(d, now):
        r = _find(d, rid)
        if r.get("decoy") or r.get("nd_id") != nd_id:
            raise ResetError("not_found")
        if r["state"] != "waiting":
            raise ResetError("not_waiting")
        if mine:
            r["other_device"] = {"answer": "yes", "at": now}
        else:
            r.update(state="denied", approved_by="the listener (another device)", approved_at=now,
                     other_device={"answer": "no", "at": now})
        return _public(r)
    return _with(go, now)


def claim(dh, now=None):
    """Start finishing: this device's request must be approved and inside its window. Marks it "finishing" so a second
    finish can't run at the same time. -> the record (with nd_id). Then call done() or release()."""
    def go(d, now):
        r = _by_device(d, dh) if dh else None
        if not r:
            raise ResetError("not_found")
        if r["state"] == "expired":
            raise ResetError("expired")
        if r["state"] == "set_by_admin":
            raise ResetError("set_by_admin")
        if r["state"] != "approved" or r.get("decoy"):
            raise ResetError("not_approved")
        r.update(state="finishing", finishing_at=now)
        return _public(r)
    return _with(go, now)


def done(rid, now=None):
    def go(d, now):
        r = _find(d, rid)
        dh = r.get("device_hash")
        for x in d["requests"]:                # an older request from the same device must not show up again
            if dh and x.get("device_hash") == dh:
                x["device_hash"] = None
        r.update(state="done", done_at=now, device_hash=None)
        return _public(r)
    return _with(go, now)


def release(rid, now=None):
    """The password write failed: back to approved, so the device can try again inside its window."""
    def go(d, now):
        r = _find(d, rid)
        if r["state"] == "finishing":
            r["state"] = "approved"
        return _public(r)
    return _with(go, now)


def sweep(now=None):
    """Run expiry; -> the reminders due now (each sent once)."""
    return _with(lambda d, now: None, now)[1]
