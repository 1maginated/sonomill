r"""Forgot password on the listener page (14 Dec 2026, roadmap item 27; spec: docs/designs/forgot-password-27.md).

A listener who can't sign in asks for a reset here. An admin approves it with one tap on Listeners > People (an alert tells
them it's waiting), and the listener sets the new password on this same browser. Nobody passes a password around.

  POST /api/reset/request {username}      always the same answer, whatever the name; sets the device cookie
  GET  /api/reset/status                  this browser's request: waiting / approved / denied / expired / set_by_admin / none
  POST /api/reset/finish {new, confirm}   only after approval, only from the browser that asked, once
  GET  /api/me/reset                      signed in: open requests for my login ("Was it you?")
  POST /api/me/reset/answer {id, mine}    No denies it at once; Yes is only shown to the admin, it never approves

The device cookie (sonomill_reset, HttpOnly, SameSite=Strict, 8 days) holds a random secret; only its SHA-256 leaves this
page. Every request and finish counts on the address's sign-in limit, and the dashboard caps requests per login and per
network each day (decoys included). The dashboard does the Navidrome work (dashboard/resetapi.py), called through
adminproxy.call. Switch: listener_dashboard.password_reset. Passwords and secrets are never logged.
"""
import hashlib
import http.cookies
import re
import secrets

from sonoweb import adminproxy, settings as S

COOKIE = "sonomill_reset"
MAX_AGE = 8 * 86400
ASKED = ("If that login is on this server, the admin has been asked to approve a reset. Keep using this same browser: "
         "once it's approved you can set a new password here. Requests expire after 7 days.")


def device_hash(secret):
    """The same hash as dashboard/resetreq.device_hash (tests check they match)."""
    return hashlib.sha256(("sonomill-reset:" + str(secret)).encode("utf-8")).hexdigest()


def _secret(h):
    c = http.cookies.SimpleCookie(h.headers.get("Cookie") or "")
    v = c[COOKIE].value if COOKIE in c else ""
    return v if re.fullmatch(r"[A-Za-z0-9_-]{32,64}", v or "") else ""


def _cookie(h, value, age):
    return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s" % (COOKIE, value, age, "; Secure" if h._secure() else "")


def _browser(ua):
    ua = ua or ""
    for pat, name in ((r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/", "Firefox"), (r"Chrome/", "Chrome"),
                      (r"Safari/", "Safari")):
        if re.search(pat, ua):
            b = name
            break
    else:
        b = "a browser"
    for pat, name in ((r"iPhone|iPad", "iOS"), (r"Android", "Android"), (r"Windows", "Windows"), (r"Mac OS X", "macOS"),
                      (r"Linux", "Linux")):
        if re.search(pat, ua):
            return b, name
    return b, ""


def _place(srv, ip):
    """In words, never the address: what the admin needs to judge the request."""
    try:
        if srv.is_trusted(ip):
            return "on the server's own network"
        a = srv._addr(ip)
        import ipaddress
        if a is not None and any(a.version == ipaddress.ip_network(n).version and a in ipaddress.ip_network(n)
                                 for n in srv._TAILNET):
            return "over Tailscale"
    except Exception:
        pass
    return "from the internet"


def _on(srv, err):
    if not S.dash().get("password_reset", True):
        raise err(403, "Resetting a password here is switched off on this server. Ask the admin.")


def _fail_from_dashboard(code, out, err):
    if code == 429:
        raise err(429, "Too many reset requests today. Try again tomorrow, or ask the admin.")
    if code in (502, 503) or code >= 500:
        raise err(503, "The music server isn't answering. Try again in a minute.")


def request(h, srv, body, err):
    """-> (dict, extra headers)."""
    _on(srv, err)
    ip = h._ip()
    if not srv.fail_ok(ip):
        raise err(429, "Too many tries. Wait a few minutes and try again.")
    name = str(body.get("username") or "").strip()
    if not name or len(name) > 64:
        raise err(400, "Enter your username.")
    srv.fail_add(ip)                       # every request counts on the sign-in limit, so names can't be tried in bulk
    secret = secrets.token_urlsafe(32)
    b, os_ = _browser(h.headers.get("User-Agent"))
    code, out = adminproxy.call("request", {
        "login": name, "device_hash": device_hash(secret), "net": srv.limit_key(ip),
        "device": {"browser": b, "os": os_, "place": _place(srv, ip)}, "blocked": srv.is_blocked_login(name)})
    _fail_from_dashboard(code, out, err)
    if code != 200:
        raise err(400, "Enter your username.")
    srv.log("reset requested from %s" % ip)          # no login name: the log must not say which names exist
    return {"ok": True, "message": ASKED}, {"Set-Cookie": _cookie(h, secret, MAX_AGE)}


def status(h, srv, err):
    if not S.dash().get("password_reset", True):
        return {"enabled": False, "state": "none"}
    sec = _secret(h)
    if not sec:
        return {"enabled": True, "state": "none"}
    code, out = adminproxy.call("status", {"device_hash": device_hash(sec)})
    _fail_from_dashboard(code, out, err)
    st = out.get("state") if out.get("state") in ("waiting", "approved", "denied", "expired", "superseded", "done",
                                                              "set_by_admin") else "none"
    res = {"enabled": True, "state": st, "min_length": S.dash()["password_min_length"]}
    if st == "approved" and isinstance(out.get("until"), (int, float)):
        res["until"] = out["until"]
    if st != "none":                       # the name this browser typed, for every name alike: a typo shows (25 Dec 2026)
        res["login"] = str(out.get("login") or "")[:64]
    if isinstance(out.get("at"), (int, float)):
        res["at"] = out["at"]
    return res


def finish(h, srv, body, err):
    """-> (dict, extra headers)."""
    _on(srv, err)
    cfg = S.dash()
    ip = h._ip()
    if not srv.fail_ok(ip):
        raise err(429, "Too many tries. Wait a few minutes and try again.")
    sec = _secret(h)
    if not sec:
        raise err(409, "This browser has no approved reset. Ask for one from the sign-in page.")
    new = body.get("new")
    if not isinstance(new, str) or not new:
        raise err(400, "Enter a new password.")
    if len(new) < cfg["password_min_length"]:
        raise err(400, "Your new password needs at least %d characters." % cfg["password_min_length"])
    if len(new) > 128:
        raise err(400, "That password is too long. Keep it under 128 characters.")
    if body.get("confirm") != new:
        raise err(400, "The two new passwords don't match.")
    code, out = adminproxy.call("finish", {"device_hash": device_hash(sec), "new": new,
                                           "min_len": cfg["password_min_length"]})
    _fail_from_dashboard(code, out, err)
    if code == 409:
        srv.fail_add(ip)
        why = out.get("error")
        if why == "set_by_admin":
            raise err(409, "An admin just set a new password for you. Ask them for it, then sign in with it.")
        if why == "expired":
            raise err(409, "This reset has expired. Ask for a new one from the sign-in page.")
        raise err(409, "This reset isn't approved yet, or it was already used.")
    if code == 400 and out.get("error") == "username":
        raise err(400, "Your password can't be your username.")
    if code != 200 or not out.get("nd_id"):
        raise err(400, "Navidrome didn't accept that password. Try a different one.")
    n = srv.drop_user_sessions(out["nd_id"])
    srv.forget_places(out["nd_id"])
    srv.log("password reset finished from %s; %d session(s) signed out" % (ip, n))
    return ({"ok": True, "message": "Password changed. Sign in with your new password, and use it in your music apps too."},
            {"Set-Cookie": _cookie(h, "", 0)})


def mine(h, srv, s, err):
    if not S.dash().get("password_reset", True):
        return {"requests": []}
    code, out = adminproxy.call("pending_for", {"nd_id": str(s["user"]["id"])})
    if code != 200:
        return {"requests": []}
    rows = out.get("requests") if isinstance(out.get("requests"), list) else []
    return {"requests": [{"id": str(r.get("id")), "created": r.get("created"), "device": str(r.get("device") or "")[:160],
                          "answered": bool(r.get("answered"))} for r in rows if isinstance(r, dict)][:5]}


def answer(h, srv, s, body, err):
    _on(srv, err)
    rid = body.get("id")
    if not isinstance(rid, str) or not re.fullmatch(r"[0-9a-f]{16}", rid) or not isinstance(body.get("mine"), bool):
        raise err(400, "Bad request.")
    code, out = adminproxy.call("answer", {"nd_id": str(s["user"]["id"]), "id": rid, "mine": body["mine"]})
    _fail_from_dashboard(code, out, err)
    if code != 200:
        raise err(409, "That request is already closed.")
    srv.log("reset request answered by %s: %s" % (s["user"]["username"], "yes" if body["mine"] else "no, denied"))
    return {"ok": True, "message": ("Thanks. The admin still approves it." if body["mine"] else
                                     "Denied. Nobody can use that request now, and your password is unchanged.")}
