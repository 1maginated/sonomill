"""Your music apps on the listener page (25 Dec 2026, roadmap 78j; plan docs/designs/listener-apps-78j.md).

What Navidrome's own website offers each person about their own account, so nobody has to open it for that:

GET  /api/me/apps   {"open": false}, or everything the card shows while it is open.
POST /api/me/apps   {"action": "open", "password"}      sign in to Navidrome once more, for MINUTES
                    {"action": "close"}
                    {"action": "quality", "id", "bitrate"}          a limit on one app's sound quality (0 = none)
                    {"action": "add", "name"} -> {"key"}            a password for one app, returned this once
                    {"action": "remove", "id"}                      end that app password
                    {"action": "code" | "approve", "code"}          Quick Connect: who asks, then let them in
                    {"action": "listenbrainz", "token"} | {"action": "listenbrainz_off"}
                    {"action": "lastfm"} -> {"key", "link"} | {"action": "lastfm_check"} | {"action": "lastfm_off"}
GET  /api/lastfm/done?uid=&token=    where Last.fm sends the browser back to. No sign-in: Navidrome checks its own signed uid.

Navidrome lets only the owner of an account do these, and only through a sign-in of its website (a JWT), which this page doesn't
keep. So the card asks for the password, and the JWT stays in this process's memory for MINUTES, sealed with the session
cookie like the Subsonic pair. It is never saved, logged or sent to the browser.
An admin's JWT could do far more, so nothing here takes a path or an account from the browser: the addresses are the ones
below, and an app is looked up among the signed-in person's own before it is changed.
"""
import html
import json
import re
import secrets
import string
import time
import urllib.error
import urllib.parse
import urllib.request

from sonoweb import ndclient

MINUTES = 10
QUALITIES = (320, 192, 128, 96, 64)
KEY_PREFIX, KEY_CHARS = "nds_", string.ascii_letters + string.digits       # Navidrome's own shape for a key: nds_ and 22 of these
MAX_KEYS = 25
LAST_TRIES = 20                                                             # bad returns from Last.fm per address in 10 minutes
CLOSED = "Type your password again to carry on."
DOWN = "The music server isn't answering. Try again in a minute."


class Closed(Exception):
    """Navidrome no longer takes this sign-in."""


# ---- Navidrome, as the person themselves ---------------------------------------------------------------------------------
def _call(jwt, method, path, body=None, timeout=20):
    """-> the answer. NDError(text, code) when Navidrome says no; Closed when the sign-in is over."""
    req = urllib.request.Request(ndclient._url() + path, data=None if body is None else json.dumps(body).encode("utf-8"), method=method,
                                 headers={"Content-Type": "application/json", "X-ND-Authorization": "Bearer " + jwt})
    try:
        with ndclient._open(req, timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise Closed() from None
        try:
            why = e.read(2000).decode("utf-8", "replace")
        except (OSError, ValueError, AttributeError):
            why = ""
        raise ndclient.NDError(why, e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise ndclient.NDError("no answer: %s" % type(e).__name__) from None
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def _optional(jwt, path):
    """An address that isn't there when the service is switched off in Navidrome -> None."""
    try:
        d = _call(jwt, "GET", path)
    except ndclient.NDError:
        return None
    return d if isinstance(d, dict) else None


def _jellyfin():
    """May apps made for Jellyfin sign in with a code? Navidrome answers this one without a sign-in."""
    try:
        with ndclient._open(urllib.request.Request(ndclient._url() + "/jellyfin/QuickConnect/Enabled"), 5) as r:
            return json.loads(r.read(200) or b"null") is True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _mine(jwt, nd_id):
    """Navidrome's records of this person's own apps. An admin's list holds everybody's, so it is cut down here."""
    from sonomill.accounts import people
    rows = _call(jwt, "GET", "/api/player?_end=10000")
    return [p for p in rows if isinstance(p, dict) and p.get("userId") == nd_id and str(p.get("client") or "").lower() not in people.OURS] \
        if isinstance(rows, list) else []


def _show(p):
    from sonomill.accounts import people
    a = people._app(p)
    return {k: a[k] for k in ("id", "name", "device", "bitrate", "key", "seen")}


# ---- open for a few minutes ----------------------------------------------------------------------------------------------
def _jwt(handler, server, s):
    o = s.get("apps_open") or {}
    if not o or time.time() > o.get("until", 0):
        s.pop("apps_open", None)
        return None
    return (server.unseal(handler._sid(), o.get("sealed")) or {}).get("jwt")


def _open(handler, server, s, body, ApiError):
    """The same limits as changing the password: a borrowed session can't be used to guess at it."""
    u, ip = s["user"], handler._ip()
    acct, lim = "pw:" + str(u["id"]), server.S.dash()["password_tries_per_10min"]
    if not server.fail_ok(acct, lim) or not server.fail_ok(ip):
        raise ApiError(429, "Too many tries. Wait 10 minutes and try again.")
    pw = body.get("password")
    if not isinstance(pw, str) or not pw or len(pw) > 1000:
        raise ApiError(400, "Enter your password.")
    try:
        d = ndclient._auth_login(ndclient._url(), u["username"], pw, 15)
    except ndclient.NDError as e:
        if e.code in (401, 403):
            server.fail_add(acct); server.fail_add(ip)
            server.log("your music apps: wrong password for %s from %s" % (u["username"], ip))
            raise ApiError(403, "That password isn't right.")
        if e.code == 429:
            raise ApiError(429, "Navidrome is getting too many sign-ins at once. Wait half a minute and try again.")
        raise ApiError(503, DOWN)
    if d["id"] != u["id"] or not d.get("token"):
        raise ApiError(503, DOWN)
    server.fail_clear(acct)
    s["apps_open"] = {"sealed": server.seal(handler._sid(), {"jwt": d["token"]}), "until": time.time() + MINUTES * 60}
    return d["token"]


# ---- what the card shows -------------------------------------------------------------------------------------------------
def _view(jwt, s):
    lb, fm = _optional(jwt, "/api/listenbrainz/link"), _optional(jwt, "/api/lastfm/link")
    apps = sorted((_show(p) for p in _mine(jwt, s["user"]["id"])), key=lambda a: a["seen"] or "9", reverse=True)      # a new one first
    return {"open": True, "minutes": MINUTES, "username": s["user"]["username"], "apps": apps, "qualities": list(QUALITIES), "code": _jellyfin(),
            "listenbrainz": None if lb is None else {"on": bool(lb.get("status"))},
            # without the server's own Last.fm key there is nothing to connect to
            "lastfm": None if fm is None or not (fm.get("apiKey") or fm.get("status")) else {"on": bool(fm.get("status"))}}


def get(handler, server, ApiError):
    s = handler._session()
    jwt = _jwt(handler, server, s)
    if not jwt:
        return {"open": False}
    try:
        return _view(jwt, s)
    except Closed:
        s.pop("apps_open", None)
        return {"open": False}
    except ndclient.NDError:
        raise ApiError(503, DOWN)


# ---- the actions ---------------------------------------------------------------------------------------------------------
def _own(jwt, s, body, ApiError):
    p = next((p for p in _mine(jwt, s["user"]["id"]) if p.get("id") and str(p["id"]) == str(body.get("id") or "")), None)
    if not p:
        raise ApiError(404, "That app isn't there any more.")
    return p, "/api/player/" + urllib.parse.quote(str(p["id"]), safe="")


def _quality(jwt, s, body, ApiError):
    n = body.get("bitrate")
    if isinstance(n, bool) or n not in (0,) + QUALITIES:
        raise ApiError(400, "Pick one of the sound qualities in the list.")
    p, path = _own(jwt, s, body, ApiError)
    _call(jwt, "PUT", path, {"maxBitRate": n})
    return {"message": "Saved. %s uses it from the next song on." % _show(p)["name"]}


def _add(jwt, s, body, ApiError):
    name = str(body.get("name") or "").strip()
    if not name or len(name) > 60 or any(ord(c) < 32 or c in "<>" for c in name):
        raise ApiError(400, "Give the app a name of up to 60 ordinary characters.")
    mine = [_show(p) for p in _mine(jwt, s["user"]["id"])]
    if any(a["key"] and a["name"].lower() == name.lower() for a in mine):
        raise ApiError(409, "You already have an app password with that name. Remove that one first, or pick another name.")
    if sum(1 for a in mine if a["key"]) >= MAX_KEYS:
        raise ApiError(409, "That's %d app passwords. Remove one you don't use first." % MAX_KEYS)
    key = KEY_PREFIX + "".join(secrets.choice(KEY_CHARS) for _ in range(22))
    _call(jwt, "POST", "/api/player", {"name": name, "apiKey": key, "scrobbleEnabled": True})
    return {"key": key}


def _remove(jwt, s, body, ApiError):
    p, path = _own(jwt, s, body, ApiError)
    if not p.get("hasApiKey"):                       # it signs in with the person's own password, so it would be back at the next song
        raise ApiError(400, "That app uses your own password. Change your password to sign it out.")
    _call(jwt, "DELETE", path)
    return {"message": "%s can't sign in with that password any more." % _show(p)["name"]}


def _code(body, ApiError):
    code = re.sub(r"[\s-]", "", str(body.get("code") or ""))
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ApiError(400, "The code is the 6 digits the app shows.")
    return code


def _device(d):
    return {"app": str(d.get("appName") or "An app")[:80], "device": str(d.get("deviceName") or "")[:80]}


def _quick(jwt, body, ApiError):
    code, approve = _code(body, ApiError), body["action"] == "approve"
    try:
        d = _call(jwt, "POST", "/api/quickconnect/authorize", {"code": code}) if approve else _call(jwt, "GET", "/api/quickconnect?code=" + code)
    except ndclient.NDError as e:
        if e.code in (404, 409):
            raise ApiError(404, "No app is waiting with that code. It works once and for 10 minutes, so ask the app for a new one.")
        if e.code == 429:
            raise ApiError(429, "Too many codes in a row. Wait a minute and try again.")
        raise
    return dict(_device(d), code=code) if not approve else {"message": "%s is signed in as you." % _device(d)["app"]}


def _listenbrainz(jwt, body, ApiError):
    tok = str(body.get("token") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9-]{8,100}", tok):
        raise ApiError(400, "That doesn't look like a ListenBrainz user token.")
    try:
        _call(jwt, "PUT", "/api/listenbrainz/link", {"token": tok})
    except ndclient.NDError as e:
        if e.code == 400:
            raise ApiError(400, "ListenBrainz doesn't know that token. Copy it again from your ListenBrainz settings.")
        if e.code:
            raise ApiError(502, "Navidrome couldn't reach ListenBrainz. Try again in a minute.")
        raise
    return {"message": "Connected. Your plays go to ListenBrainz from now on."}


def _lastfm(jwt, ApiError):
    d = _call(jwt, "GET", "/api/lastfm/link")
    if not d.get("apiKey") or not d.get("linkToken"):
        raise ApiError(409, "Last.fm isn't set up on this server. Ask the admin.")
    return {"key": str(d["apiKey"]), "link": str(d["linkToken"])}


def post(handler, server, body, ApiError):
    s, body = handler._session(), body if isinstance(body, dict) else {}
    act, who = str(body.get("action") or ""), s["user"]["username"]
    if act == "close":
        s.pop("apps_open", None)
        return {"open": False}
    try:
        if act == "open":
            return _view(_open(handler, server, s, body, ApiError), s)
        jwt = _jwt(handler, server, s)
        if not jwt:
            raise Closed()
        if act in ("code", "approve"):
            out = _quick(jwt, body, ApiError)
        elif act == "lastfm":
            return _lastfm(jwt, ApiError)
        elif act == "lastfm_check":
            return {"on": bool((_optional(jwt, "/api/lastfm/link") or {}).get("status"))}
        elif act in ("quality", "add", "remove"):
            out = {"quality": _quality, "add": _add, "remove": _remove}[act](jwt, s, body, ApiError)
        elif act == "listenbrainz":
            out = _listenbrainz(jwt, body, ApiError)
        elif act in ("listenbrainz_off", "lastfm_off"):
            _call(jwt, "DELETE", "/api/%s/link" % act[:-4])
            out = {"message": "Off. New plays stay on this server."}
        else:
            raise ApiError(400, "Unknown action.")
        if act != "code":
            server.log("your music apps: %s by %s" % (act, who))             # never a key, a code or a token
        if act == "code":
            return out
        try:
            return dict(out, view=_view(jwt, s))
        except (Closed, ndclient.NDError):                                   # it was done; a new app password must still reach its owner
            return dict(out, view=None)
    except Closed:
        s.pop("apps_open", None)
        raise ApiError(409, CLOSED)
    except ndclient.NDError as e:
        server.log("your music apps: %s by %s failed (Navidrome %s)" % (act, who, e.code or "gave no answer"))
        raise ApiError(503 if not e.code or e.code >= 500 else 502, DOWN if not e.code or e.code >= 500 else "Navidrome didn't accept that. Nothing was changed.")


# ---- back from Last.fm ---------------------------------------------------------------------------------------------------
PAGE = """<!doctype html>
<html lang="en"><head><base href="%s/"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title><link rel="stylesheet" href="static/tokens.css"><link rel="stylesheet" href="static/glass.css"><link rel="stylesheet" href="static/style.css"></head>
<body><main id="app"><section class="card glass thick narrow"><h1>%s</h1><p class="muted">%s</p></section></main></body></html>"""


def lastfm_done(handler, server):
    """-> (status, page). The browser comes from another site, so there is no session cookie. What counts is the uid: Navidrome signed
    it for the person who pressed Connect, it lasts five minutes, and Navidrome checks it before it asks Last.fm anything."""
    q, who = handler._q(), "lfm:" + str(server.limit_key(handler._ip()))
    uid, token = (q.get("uid") or [""])[0], (q.get("token") or [""])[0]
    ok = False
    if server.fail_ok(who, LAST_TRIES) and re.fullmatch(r"[A-Za-z0-9_.-]{20,2000}", uid) and re.fullmatch(r"[A-Za-z0-9_-]{10,100}", token):
        try:
            with ndclient._open(urllib.request.Request("%s/api/lastfm/link/callback?%s" % (
                    ndclient._url(), urllib.parse.urlencode({"uid": uid, "token": token}))), 20) as r:
                ok = r.status == 200
        except (urllib.error.URLError, OSError):
            ok = False
    if not ok:
        server.fail_add(who)
    head, text = ("Last.fm is connected", "You can close this tab. Your plays go to Last.fm from now on.") if ok else \
        ("Last.fm isn't connected yet", "Close this tab, then press Connect again on your You page. The link from Last.fm lasts five minutes.")
    return 200 if ok else 400, PAGE % (html.escape(handler.prefix_used, quote=True), head, head, text)
