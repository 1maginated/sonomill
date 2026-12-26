r"""places.py - where two-step sign-in doesn't have to ask for a code again (26 Dec 2026, roadmap 56).

After the right password, an account with two-step sign-in is asked for a code only somewhere new. Somewhere familiar is

  a network    the visitor's public internet address (an IPv6 one by its /64, the block one home gets) or Tailscale address
  a browser    one holding a random secret in its own cookie (HttpOnly, one per account), so a phone whose address changes
               all day on mobile data isn't asked at every sign-in

Either becomes familiar for one account only, after the right password and then a code from the authenticator app, and only
when "Don't ask for a code here next time" was ticked. It stays so until nobody signed in from it for
listener_web.two_step_days days (30; 0 = a code at every sign-in). A recovery code signs in once and makes nothing familiar.

network_of() says None, never familiar, whenever the address may not be the visitor's own: a proxy or a published container
port that hides it, a proxy that isn't in listener_web.trusted_proxies, more proxies in front of the trusted one (Cloudflare
before nginx), or an address inside the home network. Everybody behind such an address would look like the same visitor.
At home without a public address each device has its own local one anyway, so the browser's cookie does that job.

What is kept, in two-step-places.secrets.json in Sonomill's home folder (mode 0600, not in the backup): per account, up to
MAX_PLACES keyed hashes with the day each was added and last used. A hash covers the account, this turning-on of two-step
sign-in, the password (through PBKDF2) and the address or the cookie's secret, with a key from two-step.key. So the file
holds no address and no secret, and a new password or turning two-step sign-in off makes every place strange again
by itself, whichever program did it (this page, the dashboard, the command line or Navidrome's own pages). A file that can't be read
means "nowhere is familiar": it asks for a code.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import time

from sonomill.core.config_lock import lock_config
from sonomill.core.durable import read_text_retry, replace_retry
from sonoweb import twostep

FILE = "two-step-places.secrets.json"
MAX_PLACES = 20                # per account; the one unused for longest goes first
DAY = 86400
_ROUNDS = 200_000
_TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
# headers a proxy uses to name the visitor
_HOP_HEADERS = ("X-Forwarded-For", "Forwarded", "X-Real-IP", "Via")
_NAMED_VISITOR = ("X-Real-IP", "CF-Connecting-IP", "True-Client-IP", "Fastly-Client-IP", "X-Client-IP")


def path():
    return twostep.store_path().with_name(FILE)


# ----------------------------------------------------------------------------------------------- which network is this
def network_of(peer, headers, client_ip, is_trusted, addr):
    """The visitor's network as text, or None when it can't be told apart from other people's. peer: the TCP peer; headers:
    the request's; the rest are sonoweb/server.py's own functions, so the address is the one its sign-in limiter counts."""
    xff = headers.get("X-Forwarded-For")
    if not is_trusted(peer) and any(headers.get(h) for h in _HOP_HEADERS):
        return None                                   # a proxy nobody listed: this is its address, not the visitor's
    a = addr(client_ip(peer, xff))
    if a is None or is_trusted(str(a)):
        return None                                   # the proxy itself
    if is_trusted(peer):
        if len(headers.get_all("X-Forwarded-For") or []) != 1:
            return None
        first = next((h for h in xff.split(",") if h.strip()), "")
        if addr(first) != a:
            return None                               # somebody before this address: it may be one more proxy
    for h in _NAMED_VISITOR:
        v = headers.get(h)
        if v and addr(v) != a:
            return None                               # another proxy says the visitor is somebody else
    if any(a.version == n.version and a in n for n in _TAILNET):      # one device on a tailnet; over Funnel it could only
        return None if headers.get("Tailscale-Funnel-Request") is not None else str(a)       # be Tailscale's own relay
    if not a.is_global or a.is_multicast:
        return None
    return str(ipaddress.ip_network("%s/64" % a, strict=False)) if a.version == 6 else str(a)


# ----------------------------------------------------------------------------------------------------------- the cookie
def cookie_name(uid):
    return "sonomill_known_" + hashlib.sha256(("sonomill-known:%s" % uid).encode("utf-8")).hexdigest()[:12]


def clean_secret(v):
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", v) else ""


# ----------------------------------------------------------------------------------------------------------- the store
def _load(strict=False):
    try:
        d = json.loads(read_text_retry(path()))
    except (OSError, ValueError):
        if strict:
            raise
        return {}
    users = d.get("users") if isinstance(d, dict) else None
    if not isinstance(users, dict):
        return {}
    ok = lambda e: isinstance(e, dict) and isinstance(e.get("h"), str) and all(
        isinstance(e.get(k), (int, float)) for k in ("added", "used"))
    return {u: [e for e in v if ok(e)] for u, v in users.items() if isinstance(v, list)}


def _save(users):
    p = path()
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "users": {u: v for u, v in users.items() if v}}, f, indent=1)
    replace_retry(str(tmp), str(p))


def _live(entries, days, now):
    return [e for e in entries if -DAY <= now - e["used"] <= days * DAY]


def password_key(uid, password):
    """Slow on purpose. Kept in memory for the few minutes between the password and the code, never written anywhere."""
    salt = hmac.new(twostep._server_key(), b"sonomill-2step-place-pw:" + str(uid).encode("utf-8"), hashlib.sha256).digest()
    return hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt, _ROUNDS)


def _hash(uid, pwkey, kind, value):
    turned_on = (twostep._load().get(str(uid)) or {}).get("key")
    if not turned_on or not value:
        return ""
    key = hmac.new(twostep._server_key(), b"sonomill-2step-place", hashlib.sha256).digest()
    msg = json.dumps([str(uid), turned_on, pwkey.hex(), kind, value]).encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def familiar(uid, pwkey, network, secret, days, now=None):
    """After the right password: "browser", "network" or None (ask for a code). Counts as a use of what matched."""
    if days <= 0:
        if _load():
            forget_all()                              # a code every time: raising the days again starts from nothing
        return None
    now = time.time() if now is None else now
    want = {"browser": _hash(uid, pwkey, "browser", clean_secret(secret)), "network": _hash(uid, pwkey, "network", network)}
    hit = [(k, e) for k, h in want.items() if h for e in _live(_load().get(str(uid), []), days, now)
           if hmac.compare_digest(e["h"], h)]
    if not hit:
        return None
    if any(now - e["used"] > DAY for _k, e in hit):   # written at most once a day per place
        try:
            with lock_config(path()):
                users = _load()
                for e in users.get(str(uid), []):
                    if any(e["h"] == x["h"] for _k, x in hit):
                        e["used"] = int(now)
                _save(users)
        except OSError:
            pass                                      # still familiar; the next sign-in tries again
    return hit[0][0]


def remember(uid, pwkey, network, days, now=None):
    """After the right password and a code from the app. -> the secret for this browser's cookie, always a fresh one, so a
    cookie somebody planted before never becomes familiar; "" when nothing is remembered."""
    if days <= 0:
        return ""
    now = int(time.time() if now is None else now)
    secret = secrets.token_urlsafe(32)
    new = [{"h": h, "kind": k, "added": now, "used": now} for k, h in
           (("browser", _hash(uid, pwkey, "browser", secret)), ("network", _hash(uid, pwkey, "network", network))) if h]
    if not new:
        return ""
    with lock_config(path()):
        users = _load()
        gone = {e["h"] for e in new}
        keep = [e for e in _live(users.get(str(uid), []), days, now) if e["h"] not in gone] + new
        users[str(uid)] = sorted(keep, key=lambda e: e["used"])[-MAX_PLACES:]
        _save(users)
    return secret


def count(uid, days, now=None):
    """{"browsers", "networks"} remembered for this account."""
    live = _live(_load().get(str(uid), []), days, time.time() if now is None else now)
    return {"browsers": sum(1 for e in live if e.get("kind") == "browser"),
            "networks": sum(1 for e in live if e.get("kind") == "network")}


def forget(uid):
    """Every place of one account. -> how many."""
    if not path().exists():
        return 0
    with lock_config(path()):
        try:
            users = _load(strict=True)
        except (OSError, ValueError):
            _save({})                                 # it can't be read, so nothing in it may stay
            return 0
        n = len(users.pop(str(uid), []))
        if n:
            _save(users)
    return n


def forget_all():
    if path().exists():
        with lock_config(path()):
            _save({})
