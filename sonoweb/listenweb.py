"""Browser listens on the listener page (23 Dec 2026, roadmap 81; steps for people in docs/BROWSER-LISTENS.md).

GET  /api/me/listens   what You > Count what you play on YouTube shows: ready, off or down, and the last song heard from this
                       listener's own browser. Never the token.
POST /api/me/listens   {"action": "show"}: this listener's own token, for the card's two boxes. The uid comes from the
                       signed-in session only, so nobody can ask for someone else's.
POST /listen/          Web Scrobbler sends plays here, with the listener's token. This page passes them on to the listen
                       receiver, so the address a browser already opens this page at is also the one that takes its plays, and
                       nobody has to publish a second port. Only plays pass: never the receiver's plugin or similar-songs
                       paths, and without a known token the receiver refuses them.
"""
import http.client
import json
import threading
import time
import urllib.parse
import urllib.request

import sonopaths

MOUNT = "/listen"
PATHS = (MOUNT, MOUNT + "/", MOUNT + "/1", MOUNT + "/1/", MOUNT + "/1/submit-listens")
MAX_BODY = 500_000                 # the receiver's own limit
BAD_MAX, BAD_S = 30, 600           # wrong tokens from one address in 10 minutes; apart from the sign-in counter, so an old
MAX_CLIENTS = 500                  # token in a forgotten browser can't lock its owner out of signing in
TAIL = 256_000
_LOCK = threading.Lock()
_BAD = {}
_PAGE = {"t": 0.0, "v": None}
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type",
        "Access-Control-Allow-Methods": "POST, OPTIONS"}     # no cookie is read here, only the token in the header


def receiver():
    from sonomill.ops import bridge
    return bridge.receiver_base(sonopaths.NAV, tailscale_ip=sonopaths.TAILSCALE_IP)


def receiver_up(timeout=2):
    try:
        with urllib.request.urlopen(receiver() + "/health", timeout=timeout) as r:
            return r.status == 200
    except (OSError, ValueError, http.client.HTTPException):
        return False


# ---- plays on their way to the receiver ------------------------------------------------------------------------------
def _bad(ip, add=False):
    now = time.time()
    with _LOCK:
        for k in [k for k, v in _BAD.items() if now - v[-1] > BAD_S]:
            _BAD.pop(k)
        if add:
            if ip not in _BAD and len(_BAD) >= MAX_CLIENTS:
                _BAD.pop(min(_BAD, key=lambda k: _BAD[k][-1]))
            _BAD[ip] = (_BAD.get(ip, []) + [now])[-BAD_MAX:]
        return len([t for t in _BAD.get(ip, []) if now - t <= BAD_S]) >= BAD_MAX


def take(handler, client, api_error):
    """One request from Web Scrobbler. -> (status, answer)."""
    n = handler._content_length(MAX_BODY)
    data = handler.rfile.read(n) if n else b""
    if len(data) != n or not n:
        raise api_error(400, "Bad request.")
    if _bad(client):
        raise api_error(429, "Too many plays with a wrong token. Copy your token again from this page, then wait 10 minutes.")
    auth = handler.headers.get("Authorization") or ""
    if not auth.startswith("Token ") or len(auth) > 512:
        _bad(client, add=True)
        raise api_error(401, "The token is missing.")
    u = urllib.parse.urlsplit(receiver())
    con = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=10)
    try:
        con.request("POST", "/", body=data, headers={"Authorization": auth, "Content-Type": "application/json"})
        r = con.getresponse()
        code, raw = r.status, r.read(65536)
    except (OSError, http.client.HTTPException):
        raise api_error(502, "Sonomill isn't collecting browser plays right now.")
    finally:
        con.close()
    if code == 401:
        _bad(client, add=True)
    try:
        return code, json.loads(raw or b"{}")
    except ValueError:
        return code, {}


# ---- the card on the You page ----------------------------------------------------------------------------------------
def _heard(uid, digest=None):
    """The newest song this listener's browser sent: started (playing: True) or counted. -> {title, artist, at, counted} or None."""
    from sonomill.core import users
    digest = digest or sonopaths.DIGEST
    row = None
    try:
        with open(digest / "youtube-listens.jsonl", "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - TAIL))
            lines = f.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in reversed(lines):
        try:
            r = json.loads(line)
            if (r.get("user") or users.OWNER_UID) == uid:
                row = {"title": r.get("title") or "", "artist": r.get("artist") or "", "at": int(r.get("received") or 0), "counted": True}
                break
        except (ValueError, TypeError, AttributeError):
            continue
    try:
        p = json.loads((digest / "browser-nowplaying.json").read_text(encoding="utf-8")).get(uid) or {}
        if p.get("title") and int(p.get("at") or 0) > (row or {}).get("at", 0):
            row = {"title": p["title"], "artist": p.get("artist") or "", "at": int(p["at"]), "counted": False}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return row


def _public(handler, web):
    """The page's lasting public address, if it has one: the one an admin entered, or on a direct *.ts.net:port address the
    Tailscale link it came from (the direct path comes and goes)."""
    if str(web.get("public_url") or "").startswith("https://"):
        return web["public_url"].rstrip("/") + "/"
    name, _, port = (handler.headers.get("Host") or "").lower().partition(":")
    if not name.endswith(".ts.net") or not port:
        return None
    if time.time() - _PAGE["t"] > 600:
        try:
            from sonomill.ops import funnelstat
            _PAGE.update(v=funnelstat.status().get("page"), t=time.time())
        except Exception:
            _PAGE.update(v=None, t=time.time())
    return _PAGE["v"]


def lasting(handler, web):
    """Where to put this page on a home screen or a taskbar, since an installed page keeps its address (roadmap 79f): You on the lasting
    address, or None when there is none. The browser compares it with where it is. ?funnel keeps the page from moving on by itself."""
    at = _public(handler, web)
    return at and at + ("?funnel" if (urllib.parse.urlsplit(at).hostname or "").endswith(".ts.net") else "") + "#/you"


def view(handler, session, web, admin):
    from sonomill.core import users
    uid = session["user"]["uid"]
    owner = uid == users.OWNER_UID
    out = {"state": "ready", "admin": bool(admin), "heard": _heard(uid), "public": _public(handler, web)}
    if not owner and not users.listen_token(uid):
        out["state"] = "off"
    elif not receiver_up() or not users.listen_token(uid):
        out["state"] = "down"
    return out


def post(session, body, api_error, log):
    from sonomill.core import users
    if not isinstance(body, dict) or body.get("action") != "show":
        raise api_error(400, "Unknown action.")
    uid = session["user"]["uid"]
    tok = users.listen_token(uid)
    if not tok:
        raise api_error(409, "Browser listens aren't switched on for you yet.")
    log("listens %s: token shown to its own listener" % uid)          # the token itself is never logged
    return {"token": tok}
