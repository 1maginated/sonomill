r"""The listener page server (30 Nov 2026). Standard library only.

    python -m sonoweb.server [--host 127.0.0.1] [--port 4541] [--no-worker]

Listeners sign in with their Navidrome login (Navidrome checks the password; nothing here stores it). Navidrome admins
(and the owner) are Sonomill admins and get the Requests tab: approvals, limits and the request log. Everyone else sees
only their own onboarding, search, requests and quota.

Safety: binds to 127.0.0.1 by default (settings listener_web.host); to reach it from phones, put it behind HTTPS (Caddy)
or Tailscale. Session cookie is HttpOnly + SameSite=Strict (+ Secure behind HTTPS); every POST must carry the header
X-Sonomill: 1 (a browser on another site cannot add it without a CORS preflight, which this server never allows). A
request can only name a result this server returned to the same session (a token), never a raw URL. Preview audio is
served only for songs offered to that session. Failed sign-ins are limited per client address on top of Navidrome's own
limiter. Nothing secret is logged.
"""
import argparse, base64, hashlib, hmac, http.cookies, json, mimetypes, os, re, secrets, sys, threading, time, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonoweb import catalog, listenweb, ndclient, onboarding, places, reqqueue, settings as S, songsearch, staying, twostep   # noqa: E402
from sonomill.core import safepath   # noqa: E402  (11 Dec 2026, code scanning: static files go through safepath.inside)
from sonomill.core.durable import replace_retry  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
COOKIE = "sonomill_sid"
PREFIX = S.WEB_DEFAULTS["base_path"]   # the default publishing path; the live one is listener_web.base_path (base())
SESSIONS = {}          # sha256(cookie value) -> {"user", "t", "offers", "previews"}; the cookie itself is never kept
# 9 Dec 2026 (first-install rough edges): sign-ins used to live only in memory, so every restart (a container update, a
# reboot) signed everybody out. serve() points this at digest/sonoweb-sessions.json: user and sign-in time per session,
# keyed by a hash of the cookie, file mode 0600. None (tests, imports) keeps sessions in memory only.
SESSION_FILE = None
_SLOCK = threading.Lock()
FAILS = {}
LOG_FILE = None
MAX_SESSIONS = 2048
MAX_OFFERS_PER_SESSION = 500
MAX_PREVIEWS_PER_SESSION = 60
PREVIEW_TTL_S = 600
MAX_FAILED_CLIENTS = 4096
_LAST_STATE_SWEEP = 0.0
OWN_TS_NAMES = set()   # this server's *.ts.net names, as seen by /api/route through Tailscale (the direct page's ping CORS)


def header_value(v):
    """11 Dec 2026 (code scanning alerts 14-19): a response header value with any line break taken out, so nothing that came
    from a request (the publishing prefix, a proxied header) can start a header or a body of its own."""
    return str(v).replace("\r", "").replace("\n", "")


HOME_SLOW_MS = 2000      # 21 Dec 2026 (roadmap 69): a Home load slower than this is logged with each card's time


def home_timing(timing, slow_ms=HOME_SLOW_MS, logf=None):
    """The Server-Timing header for GET /api/home ("numbers;dur=12.3, stats;dur=0.4, ..."), so the browser's Network tab
    shows which card is slow; a slow load is also written to the log. Only card names and times: nothing about the
    listener. "total" is the whole load: some cards load side by side, so their times don't add up to it."""
    total = timing.get("total", sum(timing.values()))
    if total >= slow_ms:
        (logf or log)("slow Home load: %.0f ms (%s)" % (total, ", ".join("%s %.0f" % kv for kv in timing.items() if kv[0] != "total")))
    return ", ".join("%s;dur=%.1f" % (k, v) for k, v in timing.items() if re.match(r"^[a-z_]+$", k))


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        if LOG_FILE:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except OSError:
        pass


def uid_for(nd_id):
    """Sonomill uid for a Navidrome user id, or None (not a registered, enabled listener)."""
    try:
        from sonomill.core import users
        uid = users.by_nd_id(nd_id)
        if not uid:
            return None
        if uid != users.OWNER_UID and not users.multiuser():
            return None
        return uid if users.get(uid).get("enabled", True) else None
    except Exception:
        return None


def listener_now(user):
    """Keep a session's listener right while it lasts. 15 Dec 2026 (roadmap 44b): an admin who links their login to Owner from Get
    started is a listener from their next request. 30 Dec 2026: and somebody the admin took off the list or paused no longer is,
    now that a kept sign-in can last half a year. A users.json that can't be read changes nothing."""
    if not user.get("id"):
        return
    uid = uid_for(user["id"])
    if uid:
        user["uid"] = uid
    elif user.get("uid"):
        from sonomill.core import users
        if users.load_error() is None:
            user["uid"] = None


def not_listener_note(nd_id):
    """Why a signed-in Navidrome account isn't a Sonomill listener, in one sentence for the page (21 Dec 2026, onboarding
    testing 8: a listener the admin had added read "isn't set up ... yet" while multi-user was off)."""
    try:
        from sonomill.core import users
        uid = users.by_nd_id(nd_id) if nd_id else None
        if uid and uid != users.OWNER_UID and not users.multiuser():
            return ("The admin has added you, but Sonomill is switched to one listener on this server, so it isn't working for "
                    "you yet. Ask the admin to switch on multi-user (Settings > People).")
        if uid and not users.get(uid).get("enabled", True):
            return "Sonomill is paused for your login. Ask the admin if that's a mistake."
    except Exception:
        pass
    return "Your login isn't set up as a Sonomill listener yet. Ask the admin to add you."


def _key(sid):
    return hashlib.sha256(("sonomill-session:" + (sid or "")).encode("utf-8")).hexdigest()


# 9 Dec 2026 (login audit LOGIN-01): the saved sign-ins used to hold each listener's Subsonic salt + token in plain text. That
# pair works as their password on Navidrome's whole API until the password changes, and md5(password + salt) can be cracked
# offline back to the password itself. Now the pair is sealed with a key made from the session cookie, which only the browser
# holds (the file keeps a hash of it), so the file alone opens nothing. Standard library only: HMAC-SHA256 as the keystream
# (counter mode, random nonce per seal) and as the integrity tag (encrypt-then-MAC, separate keys).
SECRET_FIELDS = ("salt", "token")


def _seal_keys(sid):
    raw = (sid or "").encode("utf-8")
    return (hmac.new(raw, b"sonomill-seal-enc", hashlib.sha256).digest(),
            hmac.new(raw, b"sonomill-seal-mac", hashlib.sha256).digest())


def _stream(key, nonce, n):
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
        i += 1
    return out[:n]


def seal(sid, secret):
    """dict -> text that only the holder of this session cookie can open."""
    enc, mac = _seal_keys(sid)
    nonce = secrets.token_bytes(16)
    data = json.dumps(secret, separators=(",", ":")).encode("utf-8")
    ct = bytes(a ^ b for a, b in zip(data, _stream(enc, nonce, len(data))))
    tag = hmac.new(mac, nonce + ct, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(nonce + ct + tag).decode("ascii")


def unseal(sid, blob):
    """The dict seal() was given, or None (wrong cookie, damaged or forged text)."""
    try:
        raw = base64.urlsafe_b64decode(str(blob).encode("ascii"))
    except (ValueError, TypeError, UnicodeError):
        return None
    if len(raw) < 16 + 32 + 2:
        return None
    nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]
    enc, mac = _seal_keys(sid)
    if not hmac.compare_digest(tag, hmac.new(mac, nonce + ct, hashlib.sha256).digest()):
        return None
    try:
        out = json.loads(bytes(a ^ b for a, b in zip(ct, _stream(enc, nonce, len(ct)))).decode("utf-8"))
    except (ValueError, UnicodeError):
        return None
    return out if isinstance(out, dict) else None


def _save_sessions_locked():
    """Write the signed-in sessions (no offers or previews) to SESSION_FILE; caller holds _SLOCK. Never raises."""
    if not SESSION_FILE:
        return
    path = Path(SESSION_FILE)
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"v": 2, "sessions": {
            k: {"user": {f: x for f, x in v["user"].items() if f not in SECRET_FIELDS}, "t": v["t"], "sealed": v["sealed"],
                "kept": v["kept"], "seen": v["seen"], "device": v["device"], "pid": v["pid"]}
            for k, v in SESSIONS.items() if v.get("sealed")}})
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        try:
            os.chmod(str(tmp), 0o600)
        except OSError:
            pass
        replace_retry(str(tmp), str(path))
    except OSError as e:
        log("could not save sign-ins (%s)" % type(e).__name__)


def load_sessions():
    """Bring back the sign-ins saved before a restart; expired ones, and users no longer allowed, are dropped."""
    if not SESSION_FILE:
        return 0
    try:
        doc = json.loads(Path(SESSION_FILE).read_text(encoding="utf-8"))
        # a version 1 file (PR #91) holds the Subsonic pair in plain text: drop it, everyone signs in once more
        raw = (doc.get("sessions") or {}) if doc.get("v") == 2 else {}
    except (OSError, ValueError, AttributeError):
        raw = {}
    now, keep = time.time(), {}
    for k, v in raw.items() if isinstance(raw, dict) else ():
        try:
            user, t, sealed = dict(v["user"]), float(v["t"]), str(v["sealed"])
            # 30 Dec 2026: a file from before then has no "kept": those sign-ins end as they always did. checked 0 = tried with
            # Navidrome on the first request, like admin_checked below
            stay = dict(staying.fields(v.get("kept") is True, str(v.get("device") or ""), min(now, float(v.get("seen") or t)),
                                       v["pid"] if re.fullmatch(r"[0-9a-f]{12}", str(v.get("pid"))) else secrets.token_hex(6)), checked=0)
            if not re.fullmatch(r"[0-9a-f]{64}", k) or staying.over(dict(stay, t=t), now) or not user.get("id") or not user.get("username"):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        for f in SECRET_FIELDS:
            user.pop(f, None)
        user["uid"] = uid_for(user["id"])           # a listener switched off since then loses their listener features
        # "locked": the Subsonic pair is still sealed; get_session() opens it with the cookie on the first request
        # admin_checked 0: an admin session read back from disk is re-checked with Navidrome on its first admin request, so
        # an entry written into the file by someone else (LOGIN-06) cannot open the Admin tab with a made-up login
        keep[k] = {"user": user, "t": t, "offers": {}, "previews": {}, "sealed": sealed, "locked": True, "admin_checked": 0, **stay}
    keep = dict(sorted(keep.items(), key=lambda kv: kv[1]["t"])[-MAX_SESSIONS:])
    with _SLOCK:
        SESSIONS.clear()
        SESSIONS.update(keep)
        _save_sessions_locked()
    return len(keep)


def drop_session(sid):
    with _SLOCK:
        if SESSIONS.pop(_key(sid), None) is not None:
            _save_sessions_locked()


def new_session(nd_user, kept=False, device=""):
    sid = secrets.token_urlsafe(32)
    user = dict(nd_user, uid=uid_for(nd_user["id"]))
    now = time.time()
    with _SLOCK:
        _sweep_state_locked(now)
        while len(SESSIONS) >= MAX_SESSIONS:
            oldest = min(SESSIONS, key=lambda key: SESSIONS[key]["seen"])
            SESSIONS.pop(oldest, None)
        SESSIONS[_key(sid)] = {"user": user, "t": now, "offers": {}, "previews": {},
                               "sealed": seal(sid, {f: nd_user.get(f) for f in SECRET_FIELDS}),
                               **staying.fields(kept, device, now, secrets.token_hex(6))}
        _save_sessions_locked()
    return sid


def _sweep_state_locked(now):
    """Expire inactive sessions and their preview tokens periodically; caller holds _SLOCK."""
    global _LAST_STATE_SWEEP
    if now - _LAST_STATE_SWEEP < 60:
        return
    _LAST_STATE_SWEEP = now
    for sid, session in list(SESSIONS.items()):
        if staying.over(session, now):
            SESSIONS.pop(sid, None)
            continue
        previews = session["previews"]
        for key, entry in list(previews.items()):
            created = entry.get("t", now) if isinstance(entry, dict) else now
            if now - created > PREVIEW_TTL_S:
                previews.pop(key, None)


def get_session(sid):
    now = time.time()
    with _SLOCK:
        _sweep_state_locked(now)
        if not sid:
            return None
        s = SESSIONS.get(_key(sid))
        if not s:
            return None
        if staying.over(s, now):
            SESSIONS.pop(_key(sid), None)
            _save_sessions_locked()
            return None
        if s.get("locked"):                          # brought back from the file: open the sealed Subsonic pair
            secret = unseal(sid, s.get("sealed"))
            if not secret:
                SESSIONS.pop(_key(sid), None)
                _save_sessions_locked()
                return None
            s["user"].update({f: secret.get(f) for f in SECRET_FIELDS})
            s.pop("locked", None)
        if s.get("revoked"):
            return None
        if now - s["seen"] > staying.SEEN_EVERY:
            s["seen"] = now
            _save_sessions_locked()
        return s


def signed_in_as(sid):
    """The session of a browser's cookie, or None. 30 Dec 2026: a kept sign-in whose login no longer works ends here."""
    s = get_session(sid)
    if s and not staying.welcome(s, time.time(), is_blocked_login):
        log("kept sign-in of %s ended: that login no longer works" % s["user"].get("username"))
        drop_session(sid)
        return None
    return s


def offer(sess, item):
    """Remember an online result for this session and return its token (requests name tokens, never URLs)."""
    tok = secrets.token_urlsafe(9)
    with _SLOCK:
        if len(sess["offers"]) >= MAX_OFFERS_PER_SESSION:
            sess["offers"].pop(next(iter(sess["offers"])), None)
        sess["offers"][tok] = dict(item)
    return dict(item, token=tok, url=None)


def limit_key(ip):
    """9 Dec 2026 (login audit LOGIN-02): the sign-in limiter counts an IPv6 client by its /64, the block one home or one
    server gets, or a single attacker could take a fresh address from it for every few guesses."""
    import ipaddress
    a = _addr(ip)
    if a is not None and a.version == 6:
        return str(ipaddress.ip_network("%s/64" % a, strict=False))
    return str(a) if a is not None else str(ip)


def fail_ok(ip, lim=None):
    lim = S.web()["login_fails_per_10min"] if lim is None else lim
    now = time.time()
    ip = limit_key(ip)
    with _SLOCK:
        _expire_failures_locked(now)
        return len(FAILS.get(ip, [])) < lim


def fail_add(ip):
    now = time.time()
    ip = limit_key(ip)
    with _SLOCK:
        _expire_failures_locked(now)
        if ip not in FAILS and len(FAILS) >= MAX_FAILED_CLIENTS:
            oldest = min(FAILS, key=lambda key: FAILS[key][-1])
            FAILS.pop(oldest, None)
        FAILS.setdefault(ip, []).append(now)


# 21 Dec 2026 (roadmap 56): two-step sign-in. A password that works for an account with the second step on gets a ticket,
# not a session: the page then sends the ticket and a code to /api/login/code. A ticket lives TICKET_SECONDS, works only
# from the address that got it, takes TICKET_TRIES codes, and every wrong code also counts on that address's sign-in
# limit. Kept in memory only (keyed by a hash of the ticket), so a restart just means typing the password again.
TICKETS = {}
TICKET_SECONDS = 300
TICKET_TRIES = 5
ENROLL = {}                # Navidrome user id -> (key being set up, time); taken back after ENROLL_SECONDS
ENROLL_SECONDS = 900
_TLOCK = threading.Lock()


def _thash(t):
    return hashlib.sha256(("sonomill-2step-ticket:" + (t or "")).encode("utf-8")).hexdigest()


def ticket_new(user, ip, now=None, pwkey=None, kept=False):
    """pwkey: places.password_key() of the password just typed, for remembering the place once the code is right too."""
    now = time.time() if now is None else now
    t = secrets.token_urlsafe(32)
    with _TLOCK:
        for k, v in list(TICKETS.items()):
            if now - v["t"] > TICKET_SECONDS:
                TICKETS.pop(k, None)
        TICKETS[_thash(t)] = {"user": user, "t": now, "ip": ip, "tries": 0, "pwkey": pwkey, "kept": kept}
    return t


def ticket_get(t, ip, now=None):
    """The pending sign-in for this ticket and address, or None (unknown, expired, other address, out of tries)."""
    now = time.time() if now is None else now
    with _TLOCK:
        e = TICKETS.get(_thash(t))
        if e and (now - e["t"] > TICKET_SECONDS or e["tries"] >= TICKET_TRIES):
            TICKETS.pop(_thash(t), None)                     # spent: the password has to be typed again
            return None
        return e if e and e["ip"] == ip else None


def ticket_used(t):
    with _TLOCK:
        TICKETS.pop(_thash(t), None)


def fail_clear(key):
    with _SLOCK:
        FAILS.pop(limit_key(key), None)


def drop_user_sessions(nd_id):
    """10 Dec 2026: sign a Navidrome login out of this page everywhere (after a password change). -> how many."""
    with _SLOCK:
        gone = [k for k, v in SESSIONS.items() if v["user"].get("id") == nd_id]
        for k in gone:
            SESSIONS.pop(k, None)
        if gone:
            _save_sessions_locked()
    return len(gone)


def forget_places(nd_id):
    """26 Dec 2026: after a new password two-step sign-in asks for a code everywhere again. The old places stop matching by
    themselves (sonoweb/places.py); this takes them out of the file too."""
    try:
        places.forget(nd_id)
    except OSError as e:
        log("two-step: could not clear familiar places (%s)" % type(e).__name__)


def two_step_status(uid):
    """twostep.status() plus where no code is asked: {"places": {"browsers", "networks"}, "remember_days"}. 31 Dec 2026:
    {"unknown": True} when its file can't be read, so somebody who is signed in keeps the page and their music."""
    days = S.web()["two_step_days"]
    try:
        st = twostep.status(uid)
    except twostep.Unreadable:
        st = {"on": False, "since": None, "recovery_left": 0, "unknown": True}
    return dict(st, remember_days=days, places=places.count(uid, days) if st["on"] and days else {"browsers": 0, "networks": 0})


def player_choice(user):
    """The listener's player choices, or None while the admin has the player off: then nothing of it is loaded."""
    from sonoweb import playweb
    if not playweb.on(S.web()):
        return None
    from sonoweb import stationweb
    return stationweb.me(user, S.web())


def scripts_login():
    """The Navidrome login saved for Sonomill's own scripts (nd_admin's navidrome-login.key, the owner's), or ''."""
    try:
        from sonomill.accounts import navidrome as nd_admin
        k = nd_admin._read_key(nd_admin.KEYFILE)
        return str(k[0]) if k else ""
    except Exception:
        return ""


def _expire_failures_locked(now):
    cutoff = now - 600
    for ip, stamps in list(FAILS.items()):
        live = [stamp for stamp in stamps if stamp > cutoff]
        if live:
            FAILS[ip] = live
        else:
            FAILS.pop(ip, None)


_LABEL = re.compile(r"[a-z0-9-]{1,63}")


def ts_name(host):
    """A Tailscale machine name "machine.tailnet.ts.net" (no regex backtracking on long untrusted input)."""
    parts = (host or "").split(".") if len(host or "") <= 253 else []
    return len(parts) == 4 and parts[2:] == ["ts", "net"] and all(_LABEL.fullmatch(x) for x in parts[:2])


def base():
    """The publishing path (listener_web.base_path, SONO_WEB_BASE_PATH): "/sonomill" by default, "" = the root."""
    return S.web()["base_path"]


# 1 Dec 2026 (exposure): which peers may tell us the real client address, scheme and path prefix.
_WORDS = {"none": (), "loopback": ("127.0.0.0/8", "::1/128"),
          "private": ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")}
_NETS = {"key": None, "nets": ()}


def _local_subnets(route_file="/proc/net/route"):
    """The networks this machine sits on directly (Linux). In a container that is Docker's own network, where the host's
    published ports and proxy containers connect from, and not the home LAN (fresh-install test: "private" also believed a
    LAN client's made-up X-Forwarded-For)."""
    import ipaddress, socket, struct
    out = []
    try:
        with open(route_file, encoding="ascii") as f:
            next(f)
            for line in f:
                c = line.split()
                if len(c) > 7 and c[2] == "00000000" and c[1] != "00000000":
                    dest, mask = (socket.inet_ntoa(struct.pack("<L", int(x, 16))) for x in (c[1], c[7]))
                    out.append(str(ipaddress.ip_network("%s/%s" % (dest, mask), strict=False)))
    except (OSError, ValueError, StopIteration):
        pass
    return tuple(out)


def trusted_nets():
    import ipaddress
    items = tuple(S.web()["trusted_proxies"])
    if _NETS["key"] != items:
        nets = []
        for n, it in enumerate(items):
            word = it.lower()
            for x in (_WORDS["loopback"] + _local_subnets()) if word == "local" else _WORDS.get(word, (it,)):
                try:
                    nets.append(ipaddress.ip_network(x, strict=False))
                except ValueError:
                    # 14 Dec 2026 (code scanning): the entry's number, not its text, so no setting value lands in the log
                    log("listener_web.trusted_proxies: ignored entry %d (not an address or range)" % (n + 1))
        _NETS.update(key=items, nets=tuple(nets))
    return _NETS["nets"]


def _addr(s):
    """An ip_address from "1.2.3.4", "1.2.3.4:5678", "[::1]:80" or "::ffff:1.2.3.4"; None when it is not one."""
    import ipaddress
    s = (s or "").strip()
    if s.startswith("["):
        s = s[1:].split("]", 1)[0]
    elif s.count(":") == 1:
        s = s.split(":", 1)[0]
    try:
        a = ipaddress.ip_address(s.split("%", 1)[0])
    except ValueError:
        return None
    return a.ipv4_mapped or a if a.version == 6 else a


def is_trusted(ip):
    a = _addr(ip)
    return bool(a) and any(a.version == n.version and a in n for n in trusted_nets())


def client_ip(peer, xff):
    """The address the login limiter counts. Behind a trusted proxy: the rightmost X-Forwarded-For entry that is not itself
    a trusted proxy (entries to its left are whatever the client sent, so they are never believed). Otherwise the peer."""
    if not xff or not is_trusted(peer):
        return peer
    hops = [h.strip() for h in xff.split(",") if h.strip()]
    for h in reversed(hops):
        a = _addr(h)
        if a is None:
            return peer               # a malformed hop: count the proxy itself rather than a string the client chose
        if not is_trusted(str(a)):
            return str(a)
    return str(_addr(hops[0])) if hops else peer


def public_user(u):
    role = reqqueue.role(u)
    return {"username": u["username"], "name": u.get("name") or u["username"], "is_admin": role == "admin",
            "role": role, "listener": bool(u.get("uid"))}


STATIC_EXT = (".html", ".js", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff2", ".woff", ".txt",
              ".json", ".webmanifest")
_BACKUP_RE = re.compile(r"\.(bak|orig|old|tmp|swp)\b|~$", re.I)


def static_name_ok(name):
    """7 Dec 2026 (SEC-01): a file name the page may serve: known extension and no backup marker anywhere in it."""
    low = name.lower()
    return low.endswith(STATIC_EXT) and not _BACKUP_RE.search(low) and not low.startswith(".")


def service_login():
    """The Navidrome login the scripts use (nd_admin's service key file), or ''. Never the owner's own key."""
    try:
        from sonomill.accounts import navidrome as nd_admin
        k = nd_admin._read_key(nd_admin.SERVICE_KEYFILE)
        return str(k[0]) if k else ""
    except Exception:
        return ""


def is_blocked_login(name):
    """7 Dec 2026 (SEC-02): listener_web.blocked_logins plus the service account."""
    n = str(name or "").strip().lower()
    blocked = {str(x).strip().lower() for x in S.web()["blocked_logins"]}
    svc = service_login().strip().lower()
    if svc:
        blocked.add(svc)
    return bool(n) and n in blocked


_TAILNET = ("100.64.0.0/10", "fd7a:115c:a1e0::/48")
_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def admin_reach_ok(cfg, peer, headers):
    """7 Dec 2026 (SEC-10). cfg = S.admin(); peer = the TCP peer address; headers = the request headers."""
    import ipaddress
    a = _addr(peer)
    for r in cfg.get("allow_ranges") or []:
        try:
            if a is not None and a in ipaddress.ip_network(str(r), strict=False):
                return True
        except (ValueError, TypeError):
            continue
    mode = cfg.get("access") or "any"
    if mode == "any":
        return True
    host = (headers.get("Host") or "").strip().lower()
    host = host[1:host.find("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
    loop = a is not None and a.is_loopback
    ts_user = bool((headers.get("Tailscale-User-Login") or "").strip())
    funnel = headers.get("Tailscale-Funnel-Request") is not None
    if loop and host in _LOCAL_HOSTS and not ts_user and not funnel and not headers.get("X-Forwarded-For"):
        return True                                   # this machine itself
    if mode == "local":
        return False
    # tailnet: Tailscale Serve on this machine (it connects from loopback) for a tailnet device, or a direct tailnet peer
    if loop and ts_user and not funnel:
        return True
    return a is not None and not funnel and any(a in ipaddress.ip_network(n) for n in _TAILNET if a.version == ipaddress.ip_network(n).version)


def still_admin(sess, now=None):
    """7 Dec 2026 (SEC-05): re-ask Navidrome (as that user) whether this admin still is one, at most every
    admin_web.recheck_minutes. The owner (uid u1) is an admin by uid and needs no check. A failed check refuses."""
    u = sess["user"]
    if sess.get("revoked"):
        return False
    owner = u.get("uid") == "u1"
    if not u.get("is_admin") and not owner:
        return True
    mins = S.admin()["recheck_minutes"]
    now = now or time.time()
    last = sess.get("admin_checked", sess["t"])
    if last and (mins <= 0 or now - last < mins * 60):        # 0 = read back from disk: always checked once
        return True
    if owner:
        # 9 Dec 2026 (login audit LOGIN-03): the owner is an admin by uid, so the check above never ran for them and a stolen
        # owner session kept the Admin tab for the full session_hours even after a password change. Now the session's own
        # Subsonic login is tried: Navidrome turning it down (the password changed) ends the session; an outage does not.
        try:
            ndclient.Subsonic(u).call("ping.view")
            ok = True
        except ndclient.NDError as e:
            ok = e.code not in (40, 41, 44, 401, 403)
        except Exception:
            ok = True
        with _SLOCK:
            sess["admin_checked"] = now
            if not ok:
                sess["revoked"] = True
        if not ok:
            log("admin rights re-check: the owner session's login no longer works; signed out")
        return ok
    try:
        info = ndclient.Subsonic(u).call("getUser.view", username=u["username"]).get("user") or {}
        ok = bool(info.get("adminRole"))
    except ndclient.NDError as e:
        if e.code not in (40, 41, 44, 401, 403):
            return False
        ok = False
    except Exception:                                     # 25 Dec 2026 (roadmap 78m): no answer, as while Navidrome restarts: refused now,
        return False                                      # and asked again at the next request, so the admin isn't signed out by it
    with _SLOCK:
        sess["admin_checked"] = now
        if not ok:
            u["is_admin"] = False
    if not ok:
        log("admin rights re-check: %s is no longer an admin" % u.get("username"))
    return ok



TWO_STEP_FIRST = ("This server asks admins for two-step sign-in. Turn it on under You, Two-step sign-in, and the Admin tab "
                  "opens again.")


def setup_unfinished() -> bool:
    try:
        from sonomill.settings import admin_setup
        return admin_setup.unfinished()
    except Exception as e:                       # never in the way of a sign-in
        log("could not read the setup guide's state: %s" % type(e).__name__)
        return False


def needs_two_step(user) -> bool:
    """22 Dec 2026 (roadmap 56): True for an admin without two-step sign-in while admin_web.require_two_step is on. They
    keep the listener page, where they turn it on; everything that needs an admin waits until then. twostep.Unreadable when
    nobody can tell, and then the Admin tab stays closed too."""
    return bool(S.admin()["require_two_step"]) and reqqueue.role(user) == "admin" and not twostep.is_on(user.get("id"))


def asks_two_step(user) -> bool:
    """needs_two_step() for the page's own card: False while nobody can tell, the card then says why (two_step.unknown)."""
    try:
        return needs_two_step(user)
    except twostep.Unreadable:
        return False


def two_step_down(e) -> str:
    """31 Dec 2026: what the page says when two-step sign-in's file or key can't be read. The file's name and the repair are
    for the admin: in this log, and on the dashboard under Settings > Sign-in and security."""
    log("two-step: %s" % e)
    return ("Codes from an authenticator app can't be checked right now. One of your recovery codes still works. " if e.about_key else
            "Two-step sign-in can't be checked right now, so nobody can sign in here for the moment. ") + \
        "If it stays like this, tell the admin: the dashboard on the server says what to do, under Settings, Sign-in and security."


def admins_see_titles() -> bool:
    """20 Dec 2026 (roadmap 67): True unless the owner switched on "Hide listeners' song titles from admins"
    (users.json hide_listener_titles). Admin pages then list every listener's song titles, so listeners are told."""
    try:
        from sonomill.core import users
        raw = json.loads(Path(users.CONFIG).read_text(encoding="utf-8-sig"))
    except Exception:
        return True
    return not (isinstance(raw, dict) and raw.get("hide_listener_titles") is True)

class ApiError(Exception):
    def __init__(self, code, msg, **more):
        super().__init__(msg)
        self.code, self.msg, self.more = code, msg, more        # more: extra fields for the page


class Handler(BaseHTTPRequestHandler):
    server_timing = None             # 21 Dec 2026 (roadmap 69): set by GET /api/home
    timeout = 10

    server_version = "Sonomill"
    sys_version = ""

    def log_message(self, *a):
        pass

    # ---------------------------------------------------------------------------------- plumbing
    def _ip(self):
        return client_ip(self.client_address[0], self.headers.get("X-Forwarded-For"))

    def _via_proxy(self):
        return is_trusted(self.client_address[0])

    def _sid(self):
        c = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
        return c[COOKIE].value if COOKIE in c else None

    def _secure(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        return (self._via_proxy() and proto == "https") or host.endswith(".ts.net")

    def _fwd_prefix(self):
        """X-Forwarded-Prefix from a trusted proxy that strips the path before passing the request on (nginx, Traefik)."""
        if not self._via_proxy():
            return ""
        raw = (self.headers.get("X-Forwarded-Prefix") or "").split(",")[0].strip()
        p = S.base_path(raw) if raw else ""
        return p if raw.strip("/") and p == "/" + raw.strip().strip("/") else ""

    def _path(self):
        """The request path without the publishing prefix (listener_web.base_path). None = redirect to base() + "/"."""
        path = urllib.parse.urlsplit(self.path).path
        pre = base()
        self.prefix_used = ""
        if pre and path == pre:
            return None
        if pre and path.startswith(pre + "/"):
            self.prefix_used = pre
            return path[len(pre):]
        fwd = self._fwd_prefix()
        if fwd:
            self.prefix_used = fwd
        elif pre and (self.headers.get("Host") or "").split(":")[0].lower().endswith(".ts.net"):
            # 30 Nov 2026 (Admin tab stuck): Tailscale Serve/Funnel mounts this page at /sonomill but STRIPS that prefix before
            # proxying (it sends /admin/..., no X-Forwarded-Prefix). The browser still sees /sonomill/..., so absolute addresses
            # this server writes (the admin proxy's rewrite, redirects) must carry it, or they land on Navidrome at "/".
            self.prefix_used = pre
        return path

    def _send_raw(self, code, body, ctype, extra, stream=None):
        """The admin dashboard's answers (sonoweb/adminproxy.py): its own content type, no page CSP (the dashboard uses inline
        styles), but still no framing, no sniffing and no referrer. stream: copy an http.client response in chunks."""
        self.send_response(code)
        self.send_header("Content-Type", header_value(ctype))
        if stream is None:
            body = b"" if code in (204, 304) or body is None else body
            self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(header_value(k), header_value(v))
        if not any(k.lower() == "cache-control" for k in (extra or {})):   # adminproxy sets its own for /app/ files
            self.send_header("Cache-Control", "no-store" if not ctype.startswith(("image/", "font/", "video/")) else "private, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self._hsts()
        self.end_headers()
        if self.command == "HEAD":
            return
        if stream is None:
            if body:
                self.wfile.write(body)
            return
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            try:
                self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

    def _admin_reach_ok(self):
        """7 Dec 2026 (SEC-10): may this request open the Admin tab? admin_web.access = any | tailnet | local (+ allow_ranges).
        Only the TCP peer and Tailscale Serve's own headers count, never X-Forwarded-For (a Funnel visitor can send that).
        Tailscale Serve deletes client-supplied Tailscale-User-* / Tailscale-Funnel-Request headers, sets
        Tailscale-Funnel-Request on Funnel traffic and adds Tailscale-User-Login only for (untagged) tailnet devices."""
        return admin_reach_ok(S.admin(), self.client_address[0], self.headers)

    def _worker_pair(self, body):
        """16 Dec 2026 (owner's real run): POST /api/worker/pair from a Worker's installer (worker/install.ps1 -Server with
        this page's address). The one-time code from Settings > Worker is the check, as on the dashboard. Never over
        Funnel; the Worker's address is the one this page sees (X-Forwarded-For only from a trusted proxy such as
        Tailscale Serve), and the dashboard still refuses anything that isn't a home network or Tailscale address."""
        from sonoweb import adminproxy
        if self.headers.get("Tailscale-Funnel-Request") is not None:
            raise ApiError(403, "Pairing only works from a computer on your home network or Tailscale.")
        if not isinstance(body, dict):
            raise ApiError(400, "Bad request.")
        keep = {k: body.get(k) for k in ("code", "port", "name", "profile", "address") if k in body}
        code, out = adminproxy.pair(keep, self._ip())
        if code != 200:
            raise ApiError(code, str(out.get("error") or "Pairing didn't work."))
        return self._send(200, out)

    def _worker_self(self, body):
        """16 Dec 2026: POST /api/worker/self from the Worker window (worker/worker-window.pyw), which now uses the address the
        Worker was paired with, like this page's https address. The Worker's own token (Authorization) is the check, on the
        dashboard as before; this page only passes it on with the Worker's address. Never over Funnel."""
        from sonoweb import adminproxy
        if self.headers.get("Tailscale-Funnel-Request") is not None:
            raise ApiError(403, "The Worker window only works from a computer on your home network or Tailscale.")
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Bearer ") or len(auth) > 512:
            raise ApiError(401, "This Worker's token is missing. Pair it again from Settings > AI and Worker on the server.")
        if not isinstance(body, dict):
            raise ApiError(400, "Bad request.")
        keep = {k: body.get(k) for k in ("op", "minutes") if k in body}
        code, out = adminproxy.worker_self(keep, self._ip(), auth)
        if code != 200:
            raise ApiError(code, str(out.get("error") or "The server said no."))
        return self._send(200, out)

    def _admin_proxy(self, method, path, body=None):
        """/admin/...: the owner's dashboard for Navidrome admins (sonoweb/adminproxy.py)."""
        from sonoweb import adminproxy
        if not S.admin()["enabled"]:
            raise ApiError(404, "Not found.")
        sub = path[len(adminproxy.MOUNT):]
        if sub == "":
            self.send_response(308); self.send_header("Location", header_value(self.prefix_used + adminproxy.MOUNT + "/"))
            self.send_header("Content-Length", "0"); self.end_headers(); return
        page = method == "GET" and sub in ("/", "/index.html")
        if not self._admin_reach_ok():                 # 7 Dec 2026 (SEC-10): admin_web.access
            raise ApiError(403, "The admin dashboard can't be opened from this address. Use the server's Tailscale address.")
        s = signed_in_as(self._sid())
        if s and reqqueue.role(s["user"]) == "admin" and staying.stale(s, time.time()):
            s = None                                   # 30 Dec 2026: the password again, as when an ordinary sign-in is over
        if not s:
            if page:                                   # ?admin: the page comes back here after the sign-in (app.js signedIn)
                self.send_response(303); self.send_header("Location", header_value(self.prefix_used + "/?admin"))
                self.send_header("Content-Length", "0"); self.end_headers(); return
            raise ApiError(401, "Please sign in.")
        if reqqueue.role(s["user"]) != "admin" or not still_admin(s):
            raise ApiError(403, "Only admins can open the admin dashboard.")
        if needs_two_step(s["user"]):                  # 22 Dec 2026 (roadmap 56): the page opens on the card that turns it on
            if page:
                self.send_response(303); self.send_header("Location", header_value(self.prefix_used + "/?two-step"))
                self.send_header("Content-Length", "0"); self.end_headers(); return
            raise ApiError(403, TWO_STEP_FIRST)
        if method == "POST":
            if self.headers.get("X-Dash") != "1":
                raise ApiError(403, "Missing header.")
            log("admin %s: POST %s" % (s["user"]["username"], sub[:120]))
        return adminproxy.forward(self, method, sub, s["user"], body=body)

    def _hsts(self):
        """9 Dec 2026 (login audit LOGIN-05): over HTTPS, tell the browser never to try this host over plain HTTP."""
        if self._secure():
            self.send_header("Strict-Transport-Security", "max-age=31536000")

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", header_value(ctype))
        self.send_header("Content-Length", str(len(body)))
        if not any(k.lower() == "cache-control" for k in (extra or {})):     # 30 Nov 2026: covers sent two of these
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; media-src 'self'; "
                                                    "style-src 'self'; script-src 'self'; frame-ancestors 'none'; "
                                                    "base-uri 'self'; form-action 'self'; object-src 'none'")
        self._hsts()
        for k, v in (extra or {}).items():
            for one in v if isinstance(v, (list, tuple)) else (v,):       # two cookies are two headers
                self.send_header(header_value(k), header_value(one))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _content_length(self, limit):
        if self.headers.get("Transfer-Encoding"):
            raise ApiError(400, "Chunked requests are not supported.")
        values = self.headers.get_all("Content-Length") or []
        if len(values) > 1:
            raise ApiError(400, "Bad request.")
        raw = values[0].strip() if values else "0"
        if not re.fullmatch(r"[0-9]+", raw):
            raise ApiError(400, "Bad request.")
        n = int(raw)
        if n < 0:
            raise ApiError(400, "Bad request.")
        if n > limit:
            self._discard(n)
            raise ApiError(413, "Too much data.")
        return n

    def _discard(self, n, cap=32_000_000, seconds=3):
        """23 Dec 2026: take in a body that is refused for its size, and drop it. Left unread, it makes the computer reset the
        connection, and the sender sees "connection aborted" in place of the answer (a test on Windows caught it). Bounded in
        size and time, and the connection closes after the answer."""
        self.close_connection = True
        end, old = time.time() + seconds, self.connection.gettimeout()
        try:
            left = min(n, cap)
            while left > 0 and time.time() < end:
                self.connection.settimeout(max(0.1, end - time.time()))
                got = len(self.rfile.read1(min(65536, left)))
                if not got:
                    break
                left -= got
        except OSError:
            pass
        finally:
            self.connection.settimeout(old)

    def _body(self):
        n = self._content_length(65536)
        try:
            data = self.rfile.read(n) if n else b""
            if len(data) != n:
                raise ApiError(400, "Bad request.")
            return json.loads(data or b"{}")
        except ValueError:
            raise ApiError(400, "Bad request.")

    def _typed_lately(self, s):
        if staying.stale(s, time.time()):
            raise ApiError(403, staying.AGAIN)

    def _devices(self, body=None):
        """30 Dec 2026: You > Where you're signed in. body: end one or all others (sonoweb/staying.py)."""
        s = self._session()
        with _SLOCK:
            if body is not None:
                gone = staying.leaving(SESSIONS.values(), s, body, ApiError)
                for k in [k for k, v in SESSIONS.items() if any(v is x for x in gone)]:
                    SESSIONS.pop(k, None)
                if gone:
                    _save_sessions_locked()
            out = {"devices": staying.devices(SESSIONS.values(), s, time.time())}
        if body is not None:
            log("%s signed out on %d other device(s) from %s" % (s["user"]["username"], len(gone), self._ip()))
            out["message"] = "Signed out on %d device%s." % (len(gone), "" if len(gone) == 1 else "s") if gone else "That device was signed out already."
        return out

    def _session(self, admin=False, listener=False):
        s = signed_in_as(self._sid())
        if not s:
            raise ApiError(401, "Please sign in.", keep_days=S.web()["keep_days"])
        u = s["user"]
        listener_now(u)                                # uid_for() reads users.json (cached by its mtime)
        if admin and reqqueue.role(u) == "admin":
            self._typed_lately(s)
        if admin and (reqqueue.role(u) != "admin" or not still_admin(s)):
            raise ApiError(403, "Only admins can do that.")
        if admin and needs_two_step(u):
            raise ApiError(403, TWO_STEP_FIRST)
        if listener and not u.get("uid"):
            raise ApiError(403, not_listener_note(u.get("id")))
        return s

    def _q(self):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)

    # ---------------------------------------------------------------------------------- verbs
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self._path()
        if path is None:
            self.send_response(308); self.send_header("Location", header_value(base() + "/")); self.send_header("Content-Length", "0")
            self.end_headers(); return
        try:
            if path == "/admin" or path.startswith("/admin/"):           # 30 Nov 2026 (admin split)
                return self._admin_proxy("GET", path)
            if path in listenweb.PATHS:
                return self._send(200, {"message": "This address is for Web Scrobbler. Paste it there, under ListenBrainz."})
            if not path.startswith("/api/"):
                return self._static(path)
            if path == "/api/lastfm/done":                               # 25 Dec 2026 (roadmap 78j): back from Last.fm, no sign-in
                from sonoweb import appsweb
                code, page = appsweb.lastfm_done(self, sys.modules[__name__])
                return self._send(code, page, "text/html; charset=utf-8")
            self.server_timing = None                     # one handler serves many requests on a kept-alive connection
            body = self.route_get(path)
            return self._send(200, body, extra={"Server-Timing": self.server_timing} if self.server_timing else None)
        except ApiError as e:
            if path and path.startswith("/admin"):          # 30 Nov 2026: why the Admin tab stays on "Loading the dashboard"
                log("admin %s %d %s (%s)" % (self.command, e.code, path[:100], e.msg))
            return self._send(e.code, dict(e.more, error=e.msg))
        except twostep.Unreadable as e:                    # 31 Dec 2026: never "it's off"
            return self._send(503, {"error": two_step_down(e)})
        except _Streamed:
            return
        except _Ping:
            origin = self.headers.get("Origin") or ""
            # 9 Dec 2026 (login audit LOGIN-08): only this server's own Tailscale name, the one the page asked /api/route from
            ok = origin.startswith("https://") and ts_name(origin[8:]) and origin[8:] in OWN_TS_NAMES
            return self._send(200, {"sonomill": True}, extra={"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if ok else {"Vary": "Origin"})
        except Exception as e:
            log("GET %s: %s\n%s" % (path, e, traceback.format_exc()))
            return self._send(500, {"error": "Something went wrong on the server."})

    def do_OPTIONS(self):
        """Only for Web Scrobbler's address: a browser may ask first whether the add-on may send its token there."""
        ok = (self._path() or "") in listenweb.PATHS
        self._send(200 if ok else 404, {} if ok else {"error": "Not found."}, extra=listenweb.CORS if ok else None)

    def do_POST(self):
        path = self._path() or ""
        try:
            if path.startswith("/admin/"):                                # the dashboard's own POSTs (X-Dash checked there)
                n = self._content_length(8_000_000)
                data = self.rfile.read(n) if n else b""
                if len(data) != n:
                    raise ApiError(400, "Bad request.")
                return self._admin_proxy("POST", path, data)
            if path in listenweb.PATHS:                                   # 23 Dec 2026 (roadmap 81): Web Scrobbler, its own token
                code, out = listenweb.take(self, limit_key(self._ip()), ApiError)
                return self._send(code, out, extra=listenweb.CORS)
            if self.headers.get("X-Sonomill") != "1":
                self._discard(self._content_length(8_000_000))        # 23 Dec 2026: same reason, see _discard
                raise ApiError(403, "Missing header.")
            if path.startswith("/api/me/look/picture/") and not path.endswith("/remove"):
                return self._send(200, self._look_upload(path))       # 14 Dec 2026 (item 26): raw picture bytes, not JSON
            if path in ("/api/me/taste/youtube", "/api/me/taste/spotify"):   # items 42b and 42e: history uploads, own limits
                from sonoweb import tasteweb
                return self._send(200, tasteweb.upload(self, path.rsplit("/", 1)[1], S, ApiError, log))
            if path == "/api/home/playlist-file":                     # 23 Dec 2026 (item 52): playlists from a file, own limit
                from sonoweb import playlistfile
                return self._send(200, playlistfile.upload(self, S, ApiError, log))
            body = self._body()
            if path == "/api/login":
                return self._login(body)
            if path == "/api/me/devices":
                return self._send(200, self._devices(body))
            if path == "/api/me/password":
                return self._password(body)
            if path == "/api/login/code":                             # 21 Dec 2026 (roadmap 56): the second step
                return self._login_code(body)
            if path.startswith("/api/me/two-step/"):                   # 21 Dec 2026 (roadmap 56): turn it on or off
                return self._send(200, self._two_step(path.rsplit("/", 1)[1], body))
            if path == "/api/worker/pair":                            # 16 Dec 2026: a Worker's installer, no login
                return self._worker_pair(body)
            if path == "/api/worker/self":                            # 16 Dec 2026: the Worker window, its own token
                return self._worker_self(body)
            if path in ("/api/reset/request", "/api/reset/finish"):      # 14 Dec 2026 (item 27): forgot password
                from sonoweb import resetweb
                fn = resetweb.request if path.endswith("request") else resetweb.finish
                res, extra = fn(self, sys.modules[__name__], body, ApiError)
                return self._send(200, res, extra=extra)
            if path == "/api/me/reset/answer":
                from sonoweb import resetweb
                s = self._session()
                if body.get("mine") is True:
                    self._typed_lately(s)
                return self._send(200, resetweb.answer(self, sys.modules[__name__], s, body, ApiError))
            if path == "/api/logout":
                drop_session(self._sid())
                return self._send(200, {"ok": True}, extra={"Set-Cookie": "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict%s" % (
                    COOKIE, "; Secure" if self._secure() else "")})
            return self._send(200, self.route_post(path, body))
        except ApiError as e:
            if path and path.startswith("/admin"):          # 30 Nov 2026: why the Admin tab stays on "Loading the dashboard"
                log("admin %s %d %s (%s)" % (self.command, e.code, path[:100], e.msg))
            return self._send(e.code, dict(e.more, error=e.msg))
        except twostep.Unreadable as e:                    # 31 Dec 2026: never "it's off"
            return self._send(503, {"error": two_step_down(e)})
        except Exception as e:
            log("POST %s: %s\n%s" % (path, e, traceback.format_exc()))
            return self._send(500, {"error": "Something went wrong on the server."})

    def _static(self, path):
        rel = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        if rel.startswith("static/"):
            rel = rel[len("static/"):]
        # 7 Dec 2026 (SEC-01/SEC-08): only real page files: inside static/ (a path check, not a string prefix), with a known
        # extension, and never a backup copy (app.js.bak-port-..., *.orig, *~) left behind by a hand port.
        # 11 Dec 2026 (code scanning alerts 39-41): the inside-static check is safepath.inside, which the scanner can follow.
        ps = safepath.inside(STATIC, rel)
        if not ps:
            return self._send(404, {"error": "Not found."})
        p = Path(ps)
        if not p.is_file() or not static_name_ok(p.name):
            return self._send(404, {"error": "Not found."})
        ctype = "application/manifest+json" if p.suffix == ".webmanifest" else mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        # 30 Nov 2026: was no-store, so every visit fetched every file again over Funnel. Now the browser keeps them and
        # asks "changed?" each time (no-cache + ETag): an unchanged file costs one tiny 304, an edit still shows at once.
        data = p.read_bytes()
        if p.suffix == ".webmanifest" and "Android" in (self.headers.get("User-Agent") or ""):
            # 2 Jan 2027 (roadmap 79f): on a computer a second start brings the open window to the front. Android already keeps to one, and
            # whether a shared song reaches the page that way was never tried on a phone, so there it opens the page as before.
            data = json.dumps({k: v for k, v in json.loads(data).items() if k != "launch_handler"}).encode()
        if rel == "index.html":
            # 1 Dec 2026 (fresh-install test): Tailscale answers https://pc.ts.net/sonomill (no slash) with this page, and the
            # browser then resolved "static/app.js" to /static/app.js on Navidrome. A <base> naming the publishing path makes
            # every relative address right whatever the browser shows (prefix_used is a checked path, never a URL).
            data = data.replace(b"<head>", b'<head>\n<base href="%s/">' % self.prefix_used.encode("ascii"), 1)
        etag = '"%s"' % hashlib.sha1(data).hexdigest()[:20]
        cache = {"Cache-Control": "private, no-cache", "ETag": etag}
        if etag in (self.headers.get("If-None-Match") or ""):
            return self._not_modified(cache)
        return self._send(200, data, ctype, extra=cache)

    def _not_modified(self, headers):
        self.send_response(304)
        for k, v in headers.items():
            self.send_header(header_value(k), header_value(v))
        self.end_headers()

    def _login(self, body):
        ip = self._ip()
        if not fail_ok(ip):
            raise ApiError(429, "Too many tries. Wait a few minutes and try again.")
        name, pw = str(body.get("username") or "").strip(), str(body.get("password") or "")
        if not name or not pw:
            raise ApiError(400, "Enter your username and password.")
        try:
            u = ndclient.login(name, pw)
        except ndclient.NDError as e:
            if e.code in (401, 403):
                fail_add(ip)
                log("sign-in refused from %s: Navidrome said the username or password is wrong" % ip)
                raise ApiError(401, "That username or password didn't work. It's the same login as your music app.")
            if e.code == 429:                          # Navidrome's own limit, by default 5 sign-ins in 20 seconds per address
                log("sign-in from %s: Navidrome allows no more sign-ins for the moment" % ip)
                raise ApiError(429, "Navidrome is getting too many sign-ins at once. Your password may be fine: wait half a "
                                    "minute and try again.")
            log("sign-in from %s: no answer from Navidrome (%s)" % (ip, e))
            raise ApiError(503, "The music server isn't answering. Try again in a minute.")
        # 7 Dec 2026 (SEC-02): the scripts' service account and the blocked logins never sign in here. 22 Dec 2026: only
        # somebody with the right password is told so; it used to read as a wrong password, which nobody could solve.
        if is_blocked_login(name) or is_blocked_login(u["username"]):
            fail_add(ip)
            log("sign-in refused for a blocked login from %s" % ip)
            raise ApiError(403, "That password is right, but this account isn't allowed to sign in here. It is either the one "
                                "Sonomill's own jobs use or on the blocked list. Use your own account, or ask the admin.")
        if twostep.is_on(u["id"]):                     # 21 Dec 2026 (roadmap 56): the password was right; now the code
            days, pwkey, known = S.web()["two_step_days"], None, None
            try:                                       # 26 Dec 2026: no code where this account typed one before
                pwkey = places.password_key(u["id"], pw) if days else None
                known = places.familiar(u["id"], pwkey, self._network(), self._known_secret(u["id"]), days)
            except Exception as e:                     # never a reason to skip the code
                log("two-step: could not look up familiar places (%s)" % type(e).__name__)
            if known:
                log("sign-in %s from %s: no code asked, a familiar %s" % (u["username"], ip, known))
                return self._signed_in(u, ip, self._known_cookie(u["id"], self._known_secret(u["id"]), days) if known == "browser" else None,
                                       kept=self._keep(body))
            log("sign-in %s from %s: password ok, waiting for the second step" % (u["username"], ip))
            return self._send(200, {"step": "code", "two_step": True, "ticket": ticket_new(u, ip, pwkey=pwkey, kept=self._keep(body)), "remember_days": days})
        return self._signed_in(u, ip, kept=self._keep(body))

    @staticmethod
    def _keep(body):
        return body.get("keep") is True and S.web()["keep_days"] > 0

    def _network(self):
        """This visitor's network for sonoweb/places.py, or None when the address may not be their own."""
        return places.network_of(self.client_address[0], self.headers, client_ip, is_trusted, _addr)

    def _known_secret(self, uid):
        c, name = http.cookies.SimpleCookie(self.headers.get("Cookie") or ""), places.cookie_name(uid)
        return places.clean_secret(c[name].value) if name in c else ""

    def _known_cookie(self, uid, secret, days):
        return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s" % (
            places.cookie_name(uid), secret, days * 86400, "; Secure" if self._secure() else "")

    def _login_code(self, body):
        """21 Dec 2026 (roadmap 56): POST /api/login/code {ticket, code, remember}: the second step. remember true (26 Dec
        2026): no code next time from this network or browser; an app code only, a recovery code remembers nothing. code is
        the authenticator app's 6 digits or one of the account's recovery codes (used up when it works). Wrong codes count on the ticket and on
        the address's sign-in limit; after TICKET_TRIES the password has to be typed again."""
        ip = self._ip()
        if not fail_ok(ip):
            raise ApiError(429, "Too many tries. Wait a few minutes and try again.")
        t, code = str(body.get("ticket") or ""), str(body.get("code") or "").strip()
        e = ticket_get(t, ip) if t else None
        if e is None:
            raise ApiError(401, "That sign-in timed out. Type your password again.")
        if not code or len(code) > 40:
            raise ApiError(400, "Enter the 6-digit code from your authenticator app.")
        kind = twostep.check(e["user"]["id"], code)
        if not kind:
            with _TLOCK:
                e["tries"] += 1
            fail_add(ip)
            log("sign-in %s from %s: wrong second-step code" % (e["user"]["username"], ip))
            raise ApiError(401, "That code didn't work. Type the newest code from your app." if e["tries"] < TICKET_TRIES
                           else "That code didn't work. Type your password again.")
        ticket_used(t)
        if kind == "recovery":
            log("sign-in %s from %s used a recovery code (%d left)" % (
                e["user"]["username"], ip, twostep.status(e["user"]["id"])["recovery_left"]))
        cookie, days, uid = None, S.web()["two_step_days"], e["user"]["id"]
        if kind == "code" and body.get("remember") is True and days and e.get("pwkey"):
            try:
                secret = places.remember(uid, e["pwkey"], self._network(), days)
                cookie = self._known_cookie(uid, secret, days) if secret else None
            except Exception as x:                     # the sign-in is right either way; the next one asks again
                log("two-step: could not remember this place (%s)" % type(x).__name__)
        return self._signed_in(e["user"], ip, cookie, kept=e["kept"])

    def _cookie(self, sid, kept):
        return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s" % (COOKIE, sid, staying.cookie_age(kept), "; Secure" if self._secure() else "")

    def _signed_in(self, u, ip, known_cookie=None, kept=False):
        old = self._sid()
        if old:                                        # a new sign-in replaces the session this browser had
            drop_session(old)
        sid = new_session(u, kept, staying.browser(self.headers.get("User-Agent")))
        log("sign-in %s from %s%s" % (u["username"], ip, ", kept on this device" if kept else ""))
        cookie = self._cookie(sid, kept)
        sess = get_session(sid)
        me = self._me(sess)
        # 24 Dec 2026 (roadmap 86): on a new install an admin starts in Admin > Get started, not on their own empty pages
        me["setup_first"] = bool(me["admin_dashboard"] and self._admin_reach_ok() and setup_unfinished())
        return self._send(200, me, extra={"Set-Cookie": [cookie] + ([known_cookie] if known_cookie else [])})

    def _password(self, body):
        """10 Dec 2026: POST /api/me/password {current, new, confirm?}: change your own Navidrome password.
        Security: needs a session and the X-Sonomill header (with the SameSite=Strict cookie, no other site can send it);
        Navidrome itself checks the current password; wrong guesses are limited per login (listener_dashboard.
        password_tries_per_10min) and also count on the address's sign-in limit, so a stolen session can't be used to guess
        at the password. A wrong guess never signs you out. On success every session of this login on this page ends,
        and this browser gets a new cookie. Passwords are never logged, stored or sent back."""
        cfg = S.dash()
        s = self._session()
        u = s["user"]
        if not cfg["password_change"]:
            raise ApiError(403, "Changing your password here is switched off on this server. Ask the admin.")
        ip, acct = self._ip(), "pw:" + str(u["id"])
        if not fail_ok(acct, cfg["password_tries_per_10min"]) or not fail_ok(ip):
            raise ApiError(429, "Too many tries. Wait 10 minutes and try again.")
        cur, new = body.get("current"), body.get("new")
        if not isinstance(cur, str) or not cur:
            raise ApiError(400, "Enter your current password.")
        if not isinstance(new, str):
            raise ApiError(400, "Enter a new password.")
        if len(new) < cfg["password_min_length"]:
            raise ApiError(400, "Your new password needs at least %d characters." % cfg["password_min_length"])
        if len(new) > 128:
            raise ApiError(400, "That password is too long. Keep it under 128 characters.")
        if "confirm" in body and body.get("confirm") != new:
            raise ApiError(400, "The two new passwords don't match.")
        if new == cur:
            raise ApiError(400, "Pick a password that's different from your current one.")
        if new.strip().lower() == str(u["username"]).strip().lower():
            raise ApiError(400, "Your password can't be your username.")
        if is_blocked_login(u["username"]):
            raise ApiError(403, "This login can't be changed here.")
        try:
            nu = ndclient.change_password(u["username"], cur, new)
        except ndclient.NDError as e:
            msg = str(e)
            if msg == "wrong":
                fail_add(acct); fail_add(ip)
                log("password change refused for %s from %s (wrong current password)" % (u["username"], ip))
                raise ApiError(401, "Your current password isn't right.")
            if msg == "editing_off":
                raise ApiError(403, "Navidrome on this server doesn't let people change their own password. Ask the admin.")
            if msg == "rejected":
                raise ApiError(400, "Navidrome didn't accept that change. Try a different password.")
            if msg == "changed_relogin_failed":
                n = drop_user_sessions(u["id"])
                forget_places(u["id"])
                log("password changed for %s from %s; %d session(s) signed out" % (u["username"], ip, n))
                return self._send(200, {"ok": True, "sign_in_again": True, "signed_out": max(0, n - 1),
                                        "message": "Password changed. Sign in again with your new password."},
                                  extra={"Set-Cookie": "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict" % COOKIE})
            raise ApiError(503, "The music server isn't answering. Try again in a minute.")
        n = drop_user_sessions(u["id"])
        forget_places(u["id"])
        fail_clear(acct)
        sid = new_session(nu, s["kept"], s["device"])
        log("password changed for %s from %s; %d other session(s) signed out" % (u["username"], ip, max(0, n - 1)))
        cookie = self._cookie(sid, s["kept"])
        others = max(0, n - 1)
        msg = "Password changed. Sign in to your music apps with the new one." + (
            " You were signed out on %d other device%s." % (others, "" if others == 1 else "s") if others else "")
        return self._send(200, {"ok": True, "signed_out": others, "message": msg}, extra={"Set-Cookie": cookie})

    def _two_step(self, action, body):
        """21 Dec 2026 (roadmap 56): the You page's Two-step sign-in card, for the signed-in account only.
        start: a new key (QR code and text), kept in memory until confirm; confirm {code}: turn it on with a code from
        the app, answer the recovery codes once; off {code} and recovery {code}: need a current code or a recovery code,
        so a session left open on a shared computer can't remove the second step; forget: every familiar network and browser
        (no code needed, it only asks for more codes). Wrong codes are limited per account and
        count on the address's sign-in limit."""
        s = self._session()
        u = s["user"]
        uid, ip, acct = str(u["id"]), self._ip(), "2s:" + str(u["id"])
        if action == "start":
            self._typed_lately(s)                      # or whoever holds an old kept sign-in could lock its owner out
            if twostep.is_on(uid):
                raise ApiError(400, "Two-step sign-in is already on.")
            key = twostep.new_secret()
            with _TLOCK:
                ENROLL[uid] = (key, time.time())
            return {"ok": True, "key": key, "uri": twostep.otpauth_uri(key, u["username"])}
        if action == "forget":                         # 26 Dec 2026
            n = places.forget(uid)
            log("two-step: %d familiar place(s) forgotten for %s from %s" % (n, u["username"], ip))
            return {"ok": True, "status": two_step_status(uid), "message": "Forgotten. The next sign-in asks for a code, wherever it is."}
        if action not in ("confirm", "off", "recovery"):
            raise ApiError(404, "Not found.")
        if not fail_ok(acct, 6) or not fail_ok(ip):
            raise ApiError(429, "Too many tries. Wait 10 minutes and try again.")
        code = str(body.get("code") or "").strip()
        if not code or len(code) > 40:
            raise ApiError(400, "Enter the 6-digit code from your authenticator app.")
        if action == "confirm":
            with _TLOCK:
                key, t0 = ENROLL.get(uid, (None, 0))
            if not key or time.time() - t0 > ENROLL_SECONDS:
                raise ApiError(400, "That setup timed out. Press Turn on again for a new QR code.")
            try:
                codes = twostep.enable(uid, u["username"], key, code)
            except ValueError as e:
                fail_add(acct); fail_add(ip)
                raise ApiError(400, str(e))
            with _TLOCK:
                ENROLL.pop(uid, None)
            fail_clear(acct)
            log("two-step sign-in on for %s from %s" % (u["username"], ip))
            return {"ok": True, "recovery": codes, "status": two_step_status(uid),
                    "message": "Two-step sign-in is on. Keep the recovery codes somewhere safe: each works once."}
        if not twostep.check(uid, code):
            fail_add(acct); fail_add(ip)
            raise ApiError(401, "That code didn't work. Type the newest code from your app, or a recovery code.")
        fail_clear(acct)
        if action == "off":
            twostep.disable(uid)
            log("two-step sign-in off for %s from %s" % (u["username"], ip))
            return {"ok": True, "status": two_step_status(uid), "message": "Two-step sign-in is off. You can remove Sonomill from your authenticator app."}
        codes = twostep.new_recovery_codes(uid)
        log("new recovery codes for %s from %s" % (u["username"], ip))
        return {"ok": True, "recovery": codes, "status": two_step_status(uid),
                "message": "New recovery codes. The old ones no longer work."}

    def _look_upload(self, path):
        """14 Dec 2026 (item 26): POST /api/me/look/picture/<desktop|mobile> with the picture's bytes as the body. The
        session's own account only; lookweb re-encodes it (no EXIF or GPS kept) and enforces the per-account cap."""
        from sonoweb import lookweb
        s = self._session()
        n = self._content_length(lookweb.MAX_UPLOAD)
        raw = self.rfile.read(n) if n else b""
        if len(raw) != n:
            raise ApiError(400, "Bad request.")
        try:
            v = lookweb.put_picture(s["user"], path.rsplit("/", 1)[1], raw, S.dash())
        except lookweb.LookError as e:
            raise ApiError(e.code, e.msg)
        log("wallpaper kept on the account of %s (%d KB sent)" % (s["user"].get("username"), n // 1000))
        return {"ok": True, "version": v}

    def _look(self, method, path, body=None):
        """14 Dec 2026 (item 26): the look kept on the account (sonoweb/lookweb.py)."""
        from sonoweb import lookweb
        s = self._session()
        try:
            if path == "/api/me/look":
                return lookweb.get(s["user"], S.dash()) if method == "GET" else lookweb.save(s["user"], body, S.dash())
            which = path[len("/api/me/look/picture/"):]
            if method == "POST" and which.endswith("/remove"):
                lookweb.remove_picture(s["user"], which[:-len("/remove")])
                return lookweb.get(s["user"], S.dash())
            p = lookweb.picture_path(s["user"], which) if method == "GET" else None
        except lookweb.LookError as e:
            raise ApiError(e.code, e.msg)
        if not p:
            raise ApiError(404, "Not found.")
        data = p.read_bytes()
        etag = '"%s"' % hashlib.sha1(data).hexdigest()[:20]
        cache = {"Cache-Control": "private, no-cache", "ETag": etag}
        if etag in (self.headers.get("If-None-Match") or ""):
            self._not_modified(cache)
        else:
            self._send(200, data, "image/jpeg", extra=cache)
        raise _Streamed()

    def _me(self, s):
        u = s["user"]
        st = onboarding.state(u) if u.get("uid") else {"done": True, "picks": {}}
        # 30 Nov 2026 fix: listeners who already have plays, sources or songs never get the setup on their own;
        # they can still open it from You > Your starting picks > Pick again
        done = st["done"] or (not st.get("started") and onboarding.has_history(u))
        req = S.requests()
        return {"user": public_user(u), "admin_dashboard": bool(S.admin()["enabled"] and reqqueue.role(u) == "admin"),
                "admin_again": reqqueue.role(u) == "admin" and staying.stale(s, time.time()),   # 30 Dec 2026: Admin asks for the password
                "keep_days": S.web()["keep_days"],
                "admin_two_step": asks_two_step(u),         # 22 Dec 2026 (roadmap 56): the You page's card says so
                 "onboarding": {"enabled": S.onboarding()["enabled"], "done": done},
                "admins_see_titles": admins_see_titles(),     # 20 Dec 2026 (roadmap 67): the You page says so
                "requests": {"enabled": req["enabled"] and (req["who"] != "off" or reqqueue.role(u) == "admin"),
                             "youtube_music": req["youtube_music"], "soundcloud": req["soundcloud"], "albums": req["albums"],
                             "max_minutes": req["max_minutes"]},
                "two_step": two_step_status(u["id"]) if u.get("id") else {"on": False},   # 21 Dec 2026 (roadmap 56)
                "listener_note": "" if u.get("uid") else not_listener_note(u.get("id")),
                "player": player_choice(u),                   # 30 Dec 2026 (roadmap 79d): None while the player is off
                "password_change": {"enabled": S.dash()["password_change"], "min_length": S.dash()["password_min_length"],
                                    "scripts_login": bool(u["username"]) and scripts_login().strip().lower() == u["username"].strip().lower()}}

    # ---------------------------------------------------------------------------------- GET routes
    def route_get(self, path):
        if path == "/api/box" or path.startswith("/api/box/"):       # describe-a-playlist box (sonoweb/boxweb.py)
            from sonoweb import boxweb
            return boxweb.route_get(self, path, ApiError)
        q = self._q()
        one = lambda k, d="": (q.get(k) or [d])[0]
        if path == "/api/route":                                      # 30 Nov 2026: direct page route, no sign-in needed
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            if self._via_proxy() and ts_name(host) and len(OWN_TS_NAMES) < 8:
                OWN_TS_NAMES.add(host)
            return direct_route(self.headers.get("Host") or "")
        if path == "/api/install":                                    # 2 Jan 2027 (roadmap 79f): an app keeps the address it was made at
            self._session()
            return {"at": listenweb.lasting(self, S.web())}
        if path == "/api/ping":                                       # the probe from the Funnel page (CORS for that page only)
            raise _Ping()
        if path == "/api/reset/status":                               # 14 Dec 2026 (item 27): no sign-in needed
            from sonoweb import resetweb
            return resetweb.status(self, sys.modules[__name__], ApiError)
        if path == "/api/me/reset":
            from sonoweb import resetweb
            return resetweb.mine(self, sys.modules[__name__], self._session(), ApiError)
        if path == "/api/home/rows":                                  # 31 Dec 2026 (roadmap 79e): Home on a page that plays music
            from sonoweb import homerows, playweb
            s = self._session(listener=True)
            if not playweb.on(S.web()):
                raise ApiError(404, "The player is off.")
            return homerows.rows(s["user"], ApiError)
        if path == "/api/home":                                       # 30 Nov 2026 (#17): the listener's own dashboard
            s = self._session(listener=True)
            if not S.dash()["enabled"]:
                return {"enabled": False}
            from sonoweb import mydash
            timing = {}
            sub, asked = ndclient.Subsonic(s["user"]), [k for k in one("late").split(",") if k in mydash.LATE]
            # 22 Dec 2026 (roadmap 69): the page's second question, for the parts its first answer named as late
            out = mydash.late(s["user"], sub, asked, timing=timing) if asked else \
                mydash.overview(s["user"], sub, timing=timing, wait=mydash.FIRST_ANSWER_S)
            out = dict(out, enabled=True)
            self.server_timing = home_timing(timing)
            return out
        if path == "/api/home/lookback":                              # 25 Dec 2026 (roadmap 83): their own month and year
            s = self._session(listener=True)
            if not S.dash()["enabled"]:
                raise ApiError(403, "The Home tab is switched off on this server.")
            from sonoweb import lookbackweb
            try:
                return lookbackweb.view(s["user"]["uid"], one("period")[:10])
            except ValueError as e:
                raise ApiError(404, str(e))
        if path == "/api/me":
            return self._me(self._session())
        if path == "/api/me/look" or path.startswith("/api/me/look/picture/"):     # 14 Dec 2026 (item 26)
            return self._look("GET", path)
        if path == "/api/me/taste":                                   # 15 Dec 2026 (item 42a): taste sources
            from sonoweb import tasteweb
            return tasteweb.get(self, S, ApiError)
        if path == "/api/me/listens":                                 # 23 Dec 2026 (roadmap 81): count YouTube plays
            s = self._session(listener=True)
            return listenweb.view(self, s, S.web(), reqqueue.role(s["user"]) == "admin")
        if path == "/api/me/devices":                                 # 30 Dec 2026 (roadmap 79d): where you're signed in
            return self._devices()
        if path == "/api/me/apps":                                    # 25 Dec 2026 (roadmap 78j): your music apps
            from sonoweb import appsweb
            return appsweb.get(self, sys.modules[__name__], ApiError)
        if path == "/api/onboarding/genres":
            s = self._session(listener=True)
            return onboarding.genres(s["user"])
        if path == "/api/onboarding/artist_search":
            s = self._session(listener=True)
            term = one("q").strip()[:80]
            songs, online = onboarding.pool(s["user"])
            local = [a for a in catalog.artists_for(songs, [], limit=2000, min_songs=1)
                     if catalog._fold(term) in catalog._fold(a["artist"])][:8] if term and not online else []
            ext = []
            if term and songsearch.allowed(s["user"]["id"]):
                try:
                    hits = songsearch._ytmusic().search(term, filter="artists", limit=6)
                    ext = [{"artist": h.get("artist") or h.get("title"), "online": True,
                            "thumb": songsearch._thumb(h.get("thumbnails"))} for h in hits[:6] if h.get("artist") or h.get("title")]
                except Exception:
                    ext = []
            names = {catalog._fold(a["artist"]) for a in local}
            return {"server": local, "online": [a for a in ext if catalog._fold(a["artist"]) not in names]}
        if path.startswith("/api/library/"):                          # 30 Dec 2026 (roadmap 79): songs, artists and albums
            from sonoweb import shelf
            return shelf.route_get(self._session(listener=True)["user"], path, one, ApiError)
        if path.startswith("/api/play/"):                             # 29 Dec 2026 (roadmap 79d): the player
            from sonoweb import playweb, stationweb
            s = self._session(listener=True)
            if not playweb.on(S.web()):
                raise ApiError(404, "The player is off.")
            if not path.startswith("/api/play/song/"):                # what the station can choose from
                return stationweb.route_get(s["user"], path, ApiError)
            playweb.send_song(self, s["user"], path.rsplit("/", 1)[1], ApiError, header_value)
            raise _Streamed()
        if path.startswith("/api/preview/"):
            s = self._session(listener=True)
            with _SLOCK:
                entry = s["previews"].get(path.rsplit("/", 1)[1])
                f = entry.get("file") if isinstance(entry, dict) else entry
            if not f or not os.path.isfile(f):
                raise ApiError(404, "Not found.")
            self._stream_file(f)
            raise _Streamed()
        if path.startswith("/api/cover/"):
            s = self._session()
            cid = path.rsplit("/", 1)[1]
            if not re.match(r"^[A-Za-z0-9_-]{1,80}$", cid):
                raise ApiError(400, "Bad id.")
            if cid.startswith("yt-"):                                 # 25 Dec 2026 (roadmap 83b): a played song that isn't in the library
                s = self._session(listener=True)
                from sonoweb import lookbackweb
                try:
                    data = lookbackweb.cover(s["user"]["uid"], cid)
                except ValueError:
                    data = None
                if not data:
                    raise ApiError(404, "No cover.")
                self._send(200, data, "image/jpeg", extra={"Cache-Control": "private, max-age=86400"})
                raise _Streamed()
            if cid.startswith("ph-"):                                 # 1 Jan 2027 (roadmap 79): an artist's photo
                from sonoweb import photos
                data = photos.picture(cid)
                if not data:
                    raise ApiError(404, "No photo.")
                self._send(200, data, "image/jpeg", extra={"Cache-Control": "private, max-age=2592000, immutable"})   # a new photo has a new id
                raise _Streamed()
            self._proxy_cover(s, cid, 800 if one("size") == "800" else 300)
            raise _Streamed()
        if path == "/api/search":
            s = self._session()
            term = one("q").strip()[:120]
            if not term:
                return {"server": []}
            try:
                return {"server": songsearch.server_songs(ndclient.Subsonic(s["user"]), term)}
            except ndclient.NDError:
                raise ApiError(503, "The music server isn't answering. Try again in a minute.")
        if path == "/api/playlists/mine":                             # 14 Dec 2026 (item 40): Find's "Add to" picker
            from sonoweb import playlistweb
            return playlistweb.mine(self._session(), ApiError)
        if path == "/api/playlists/tracks":                           # 14 Dec 2026 (item 28): a mix's tracklist, own login
            from sonoweb import playlistweb
            return playlistweb.tracks(self._session(), one("id"), ApiError)
        if path == "/api/genres":                                     # 30 Nov 2026: browse your library by genre
            s = self._session()
            try:
                return {"genres": songsearch.server_genres(ndclient.Subsonic(s["user"]))}
            except ndclient.NDError:
                raise ApiError(503, "The music server isn't answering. Try again in a minute.")
        if path == "/api/search/genre":
            s = self._session()
            g = one("g").strip()[:80]
            try:
                off = max(0, min(int(one("offset", "0") or 0), 100000))
            except ValueError:
                off = 0
            if not g:
                return {"songs": []}
            try:
                return {"genre": g, "offset": off, "songs": songsearch.genre_songs(ndclient.Subsonic(s["user"]), g, off)}
            except ndclient.NDError:
                raise ApiError(503, "The music server isn't answering. Try again in a minute.")
        if path == "/api/search/online":
            s = self._session(listener=True)
            term, src = one("q").strip()[:120], one("src", "ytm")
            if not term:
                return {"get": [], "here": []}
            if not songsearch.allowed(s["user"]["id"]):
                raise ApiError(429, "That's a lot of searches. Wait a minute and try again.")
            res = songsearch.online(term, src)
            local = catalog.load(s["user"]["uid"], "own")
            get, here = songsearch.fold(res, local)
            return {"get": [offer(s, r) for r in get], "here": [dict(r, url=None) for r in here]}
        if path == "/api/search/artist":
            s = self._session(listener=True)
            term = one("q").strip()[:80]
            if not term or not songsearch.allowed(s["user"]["id"]):
                return {"artist": "", "songs": []}
            name, songs = songsearch.artist_top(term)
            get, _here = songsearch.fold(songs, catalog.load(s["user"]["uid"], "own"))
            return {"artist": name, "songs": [offer(s, r) for r in get]}
        if path == "/api/search/albums":                              # 21 Dec 2026 (roadmap 40b): any album, from MusicBrainz
            s = self._session(listener=True)
            term = one("q").strip()[:120]
            if not term or not S.requests()["albums"]:
                return {"get": [], "here": []}
            if not songsearch.allowed(s["user"]["id"]):
                raise ApiError(429, "That's a lot of searches. Wait a minute and try again.")
            from sonoweb import albums
            try:
                rows = albums.search(term)
            except albums.NoAnswer as e:               # not the same as "no albums found"
                raise ApiError(503, str(e))
            try:
                have = albums.server_albums(ndclient.Subsonic(s["user"]), term)
            except ndclient.NDError:
                have = []
            get, here = albums.fold_here(rows, have)
            return {"get": [offer(s, r) for r in get], "here": [offer(s, r) for r in here]}   # here: often only some of its songs
        if path == "/api/search/album":                               # 29 Dec 2026: what's on one album that search found
            s = self._session(listener=True)
            item = s["offers"].get(one("token"))
            if not item or item.get("source") != "mb" or not S.requests()["albums"]:
                raise ApiError(400, "That result has expired. Search again.")
            if not songsearch.allowed(s["user"]["id"]):
                raise ApiError(429, "That's a lot of searches. Wait a minute and try again.")
            from sonoweb import albums
            try:
                songs = albums.tracks(item["ext_id"])
            except albums.NoAnswer as e:
                raise ApiError(503, str(e))
            item["tracks"] = songs                                    # a request may only name songs from this list
            have = albums.owned(songs, catalog.load(s["user"]["uid"], "own"))
            asked = reqqueue.asked_songs(s["user"], item["ext_id"])
            return {"songs": [{"id": t["id"], "title": t["title"], "duration": t["duration"], "here": t["id"] in have,
                               "artist": "" if albums.fold(t["artist"]) == albums.fold(item.get("artist")) else t["artist"],
                               "state": asked.get(t["id"], "")} for t in songs]}
        if path == "/api/requests/album":                             # 29 Dec 2026: an album under On the way, opened
            s = self._session(listener=True)
            from sonoweb import albums
            try:
                got = reqqueue.album_view(s["user"], int(one("id", "0") or 0))
            except ValueError:
                raise ApiError(400, "Bad id.")
            except albums.NoAnswer as e:
                raise ApiError(503, str(e))
            if got is None:
                raise ApiError(404, "Not found.")
            return got
        if path == "/api/requests":
            s = self._session()
            u = s["user"]
            self._star_ready(u)
            con = reqqueue.connect()
            try:
                return {"mine": reqqueue.mine(u, con) if u.get("uid") else [],
                        "quota": reqqueue.quota_left(con, u), "role": reqqueue.role(u)}
            finally:
                con.close()
        if path == "/api/admin/requests":
            self._session(admin=True)
            states = [x for x in one("state").split(",") if x in reqqueue.STATES]
            con = reqqueue.connect()
            try:
                return {"requests": reqqueue.all_requests(con, states or None), "status": reqqueue.status(con)}
            finally:
                con.close()
        if path == "/api/admin/log":
            self._session(admin=True)
            return {"log": reqqueue.log_rows(limit=200)}
        if path == "/api/admin/settings":
            self._session(admin=True)
            return {"requests": {k: S.requests()[k] for k in S.EDITABLE["requests"]},
                    "onboarding": {k: S.onboarding()[k] for k in S.EDITABLE["onboarding"]}}
        raise ApiError(404, "Not found.")

    # ---------------------------------------------------------------------------------- POST routes
    def route_post(self, path, body):
        if path == "/api/me/look" or (path.startswith("/api/me/look/picture/") and path.endswith("/remove")):  # item 26
            return self._look("POST", path, body)
        if path == "/api/me/taste":                                   # 15 Dec 2026 (item 42a): taste sources
            from sonoweb import tasteweb
            return tasteweb.post(self, body, S, ApiError, log)
        if path == "/api/me/listens":                                 # 23 Dec 2026 (roadmap 81)
            return listenweb.post(self._session(listener=True), body, ApiError, log)
        if path == "/api/me/apps":                                    # 25 Dec 2026 (roadmap 78j)
            from sonoweb import appsweb
            return appsweb.post(self, sys.modules[__name__], body, ApiError)
        if path.startswith("/api/box/"):                              # describe-a-playlist box (sonoweb/boxweb.py)
            from sonoweb import boxweb
            return boxweb.route_post(self, path, body, ApiError)
        if path in ("/api/playlists/add", "/api/playlists/new"):     # 14 Dec 2026 (item 40): Find's "Add to", own login
            from sonoweb import playlistweb
            fn = playlistweb.add if path.endswith("add") else playlistweb.new
            return fn(self._session(), body, ApiError, log)
        if path == "/api/playlists/copy":                             # 14 Dec 2026 (item 28): "Keep a copy" of a mix, own login
            from sonoweb import playlistweb
            return playlistweb.copy(self._session(), body, ApiError, log)
        if path == "/api/playlists/takeout":                          # 30 Dec 2026 (roadmap 79): a song out of a list of your own
            from sonoweb import playlistweb
            return playlistweb.takeout(self._session(), body, ApiError, log)
        if path == "/api/playlists/feedback":                         # 14 Dec 2026 (item 28b): more or less like this mix
            from sonoweb import playlistweb
            return playlistweb.feedback(self._session(), body, ApiError, log)
        if path == "/api/playlists/refresh":                          # 15 Dec 2026 (item 28c): Refresh now on a Daily mix
            from sonoweb import playlistweb
            return playlistweb.refresh(self._session(), body, ApiError, log)
        if path == "/api/home/rows":                                  # 31 Dec 2026 (roadmap 79e)
            from sonoweb import homerows, playweb
            if not playweb.on(S.web()):
                raise ApiError(404, "The player is off.")
            return homerows.save(self._session(listener=True)["user"], body, ApiError)
        if path.startswith("/api/home/"):                            # 30 Nov 2026 (#17): always the session's own uid
            s = self._session(listener=True)
            if not S.dash()["enabled"]:
                raise ApiError(403, "The Home tab is switched off on this server.")
            from sonoweb import mydash
            uid = s["user"]["uid"]
            try:
                if path == "/api/home/prefs":
                    changes = {k: body[k] for k in ("discovery", "discovery_per_week", "onboarding_pool", "tempo_in_mixes", "video_mixes", "lookback") + mydash.RADAR_KEYS if k in body}
                    msg = mydash.save_prefs(uid, changes)
                    log("home prefs by %s: %s" % (s["user"]["username"], ", ".join(sorted(changes))))
                    return {"ok": True, "message": msg, "prefs": mydash.prefs(uid)}
                # 30 Nov 2026: adds and removes are asked first; the page sends the same call again with confirmed: true
                if path == "/api/home/source/add":
                    args = (uid, str(body.get("platform") or ""), str(body.get("link") or "")[:400], str(body.get("name") or "")[:80])
                    if body.get("confirmed") is not True:
                        return {"ok": False, "confirm": mydash.add_source(*args, dry=True)}
                    msg = mydash.add_source(*args)
                    log("home source added by %s (%s)" % (s["user"]["username"], body.get("platform")))
                    return {"ok": True, "message": msg, "sources": mydash.sources(uid)}
                if path == "/api/home/love":                         # 8 Dec 2026 (Front room): heart a song, own login
                    sid = str(body.get("id") or "")
                    if not re.match(r"^[A-Za-z0-9_-]{1,80}$", sid):
                        raise ValueError("That song can't be loved.")
                    try:
                        ndclient.Subsonic(s["user"]).call("unstar.view" if body.get("on") is False else "star.view", id=sid)
                    except ndclient.NDError:
                        raise ApiError(503, "The music server isn't answering. Try again in a minute.")
                    from sonoweb import shelf
                    shelf.loved(s["user"], sid, body.get("on") is not False)
                    return {"ok": True, "message": "Taken out of your loved songs." if body.get("on") is False else "Added to your loved songs, in your music apps too."}
                if path == "/api/home/discovery/choose":             # 20 Dec 2026 (item 68): Keep / Not for me on a pick
                    choice = str(body.get("choice") or "")
                    msg = mydash.discovery_choose(uid, str(body.get("id") or "")[:20], choice)
                    log("discovery %s by %s" % (choice, s["user"]["username"]))
                    return {"ok": True, "message": msg}
                if path == "/api/home/discovery/play":               # 20 Dec 2026 (item 68): Play a pick on this page
                    vid = str(body.get("id") or "")[:20]
                    f = mydash.discovery_file(uid, vid)
                    with _SLOCK:
                        while len(s["previews"]) >= MAX_PREVIEWS_PER_SESSION:
                            s["previews"].pop(next(iter(s["previews"])), None)
                        key = secrets.token_urlsafe(9)
                        s["previews"][key] = {"file": f, "t": time.time(), "pick": vid}
                    return {"ok": True, "preview": key}
                if path == "/api/home/discovery/played":             # 23 Dec 2026: a pick heard here counts as a listen
                    return self._pick_played(s, uid, str(body.get("preview") or ""))
                if path == "/api/home/lookback/seen":                # 25 Dec 2026 (roadmap 83)
                    from sonoweb import lookbackweb
                    lookbackweb.seen(uid, str(body.get("period") or "")[:10])
                    return {"ok": True}
                if path == "/api/home/lookback/story":               # 25 Dec 2026 (roadmap 83b): watched, or put away
                    from sonoweb import lookbackweb
                    lookbackweb.story_mark(uid, str(body.get("period") or "")[:10], str(body.get("state") or ""))
                    return {"ok": True}
                if path == "/api/home/lookback/playlist":
                    from sonoweb import lookbackweb
                    return lookbackweb.playlist(s, str(body.get("period") or "")[:10], ApiError, log)
                if path == "/api/home/source/remove":
                    if body.get("confirmed") is not True:
                        return {"ok": False, "confirm": mydash.remove_source(uid, str(body.get("id") or "")[:20], dry=True)}
                    msg = mydash.remove_source(uid, str(body.get("id") or "")[:20])
                    log("home source removed by %s" % s["user"]["username"])
                    return {"ok": True, "message": msg, "sources": mydash.sources(uid)}
            except ValueError as e:
                raise ApiError(400, str(e))
            raise ApiError(404, "Not found.")
        if path == "/api/onboarding/artists":
            s = self._session(listener=True)
            return onboarding.artists(s["user"], [str(g) for g in (body.get("genres") or [])][:30])
        if path.startswith("/api/play/"):                             # 29 Dec 2026 (roadmap 79d): the player's reports, station and choices
            from sonoweb import playweb, stationweb
            if not playweb.on(S.web()):
                raise ApiError(404, "The player is off.")
            return stationweb.route_post(self._session(listener=True)["user"], path, body, ApiError)
        if path == "/api/onboarding/previews":
            s = self._session(listener=True)
            items = onboarding.previews(s["user"], [str(g) for g in (body.get("genres") or [])][:30],
                                        [str(a) for a in (body.get("artists") or [])][:60])
            out = []
            with _SLOCK:
                for it in items[:MAX_PREVIEWS_PER_SESSION]:
                    while len(s["previews"]) >= MAX_PREVIEWS_PER_SESSION:
                        s["previews"].pop(next(iter(s["previews"])), None)
                    key = secrets.token_urlsafe(9)
                    s["previews"][key] = {"file": it.pop("file"), "t": time.time()}
                    out.append(dict(it, preview=key))
            return {"previews": out, "seconds": S.onboarding()["preview_seconds"]}
        if path == "/api/onboarding/finish":
            s = self._session(listener=True)
            u = s["user"]
            picks = {k: body.get(k) for k in ("genres", "artists", "online_artists", "kept", "skipped", "wish")}
            if body.get("skip") or not any(picks.get(k) for k in ("genres", "artists", "online_artists", "kept")):
                log("onboarding skipped by %s" % u["username"])          # nothing picked: write nothing (no mix, no taste)
                return onboarding.skip(u)
            starter = []
            per = S.onboarding()["starter_requests_per_artist"]
            for name in (picks.get("online_artists") or [])[:10]:
                _n, songs = songsearch.artist_top(str(name)[:80], n=per)
                get, _h = songsearch.fold(songs, catalog.load(u["uid"], "own"))
                starter += get[:per]
            res = onboarding.finish(u, picks, starter_requests=starter)
            log("onboarding finished by %s: %d in mix, %d requests" % (u["username"], res["mix"], res["requests"]))
            return res
        if path == "/api/onboarding/reset":
            s = self._session(listener=True)
            onboarding.reset(s["user"])
            return {"ok": True, "message": "Your starting picks are cleared. Your real listening stays."}
        if path == "/api/request":
            s = self._session(listener=True)
            item = s["offers"].get(str(body.get("token") or ""))
            if not item:
                raise ApiError(400, "That result has expired. Search again.")
            item = dict(item, long=bool(body.get("long")))
            ok, res = reqqueue.submit(s["user"], item)
            return dict(res, ok=ok)
        if path == "/api/search/link":                                # 24 Dec 2026 (roadmap 84b): a pasted link; POST keeps it out of proxy logs
            s = self._session(listener=True)
            from sonoweb import songlink
            if not songsearch.allowed(s["user"]["id"]):
                raise ApiError(429, "That's a lot of searches. Wait a minute and try again.")
            try:
                got = songlink.find(str(body.get("text") or ""))
            except songlink.Ask as e:
                return {"ask": str(e), "get": [], "here": []}
            local, song = catalog.load(s["user"]["uid"], "own"), got["song"]
            get, here = songsearch.fold(got["results"], local)
            hit = song["artist"] and catalog.find_local(local, song["artist"], song["title"], song["duration"])
            if hit and not any(r.get("best") for r in here):       # they have the song, from another upload than the one found
                here = [dict(song, best=True)] + [r for r in here if r.get("nd_id") != hit["nd_id"]]
                get = [dict(r, best=False) for r in get]
            return {"song": song, "get": [offer(s, r) for r in get], "here": [dict(r, url=None) for r in here]}
        if path == "/api/request/album":                              # 21 Dec 2026 (roadmap 40b)
            s = self._session(listener=True)
            item = s["offers"].get(str(body.get("token") or ""))
            if not item or item.get("source") != "mb" or not S.requests()["albums"]:
                raise ApiError(400, "That result has expired. Search again.")
            songs = body.get("songs")                                  # 29 Dec 2026: the chosen songs; none named = the whole album
            if songs is not None and (not isinstance(songs, list) or not item.get("tracks")):
                raise ApiError(400, "Open the album's songs again, then choose.")
            ok, res = reqqueue.submit_album(s["user"], item, tracks=item.get("tracks"),
                                            songs=None if songs is None else [str(x) for x in songs[:200]])
            return dict(res, ok=ok)
        if path == "/api/request/bulk":
            s = self._session(listener=True)
            u = s["user"]
            raw_tokens = body.get("tokens") or []
            if not isinstance(raw_tokens, list):
                raise ApiError(400, "Those results have expired. Search again.")
            seen_tokens, seen_items, items = set(), set(), []
            for raw in raw_tokens[:100]:
                token = str(raw)
                if token in seen_tokens:
                    continue
                seen_tokens.add(token)
                item = s["offers"].get(token)
                if not item:
                    continue
                key = reqqueue.item_key(item)
                if key in seen_items:
                    continue
                seen_items.add(key)
                items.append(item)
                if len(items) >= 10:
                    break
            if not items:
                raise ApiError(400, "Those results have expired. Search again.")
            con = reqqueue.connect()
            try:
                q = reqqueue.quota_left(con, u)
                if q["bulk"] is not None and q["bulk"] <= 0:
                    return {"ok": False, "message": "You've used today's album or top 10 request. Try again tomorrow."}
                if q["day"] is not None and q["day"] < len(items):
                    return {"ok": False, "message": "That's %d songs and you have %d requests left today."
                            % (len(items), q["day"])}
                reqqueue._log(con, u["username"], "bulk", "%d songs" % len(items))
                con.commit()
                n = sum(1 for it in items if reqqueue.submit(u, it, kind="bulk", con=con)[0])
            finally:
                con.close()
            return {"ok": n > 0, "message": "Requested %d songs." % n}
        if path == "/api/admin/decide":
            s = self._session(admin=True)
            ok, msg = reqqueue.decide(s["user"], int(body.get("id") or 0), bool(body.get("approve")),
                                      str(body.get("reason") or "")[:200])
            return {"ok": ok, "message": msg}
        if path == "/api/admin/settings":
            s = self._session(admin=True)
            block = str(body.get("block") or "")
            if block not in S.EDITABLE:
                raise ApiError(400, "Unknown settings block.")
            new = S.save_block(block, body.get("changes") or {})
            reqqueue._log_simple(s["user"]["username"], "settings", "%s: %s" % (block, ", ".join(sorted((body.get("changes") or {}).keys()))))
            return {"ok": True, "message": "Saved.", block: {k: new[k] for k in S.EDITABLE[block]}}
        raise ApiError(404, "Not found.")

    # ---------------------------------------------------------------------------------- helpers
    def _stream_file(self, f):
        size = os.path.getsize(f)
        start, end = 0, size - 1
        rng = self.headers.get("Range") or ""
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
        code = 200
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416); self.send_header("Content-Range", "bytes */%d" % size); self.end_headers(); return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", header_value(mimetypes.guess_type(f)[0] or "audio/mpeg"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "private, max-age=600")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(f, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return
                left -= len(chunk)

    def _pick_played(self, s, uid, key):
        """Tell Navidrome, as this listener, that they heard a Discovery pick on this page. Until 23 Dec 2026 nothing did, so the
        weekly check could drop a song they only played here. Once per Play, and only after enough time to have heard it."""
        from sonoweb import mydash
        with _SLOCK:
            e = s["previews"].get(key)
            if not isinstance(e, dict) or not e.get("pick") or e.get("counted"):
                return {"ok": True, "counted": False}
        song = mydash.discovery_song(uid, e["pick"])
        if not song or time.time() - e["t"] < song[1] * .9:
            return {"ok": True, "counted": False}
        with _SLOCK:
            if e.get("counted"):
                return {"ok": True, "counted": False}
            e["counted"] = True
        try:
            ndclient.Subsonic(s["user"]).call("scrobble.view", id=song[0], time=int(e["t"] * 1000), submission="true")
        except ndclient.NDError:
            e["counted"] = False                       # the page asks again
            raise ApiError(503, "The music server isn't answering. Try again in a minute.")
        return {"ok": True, "counted": True}

    def _proxy_cover(self, s, cid, size=300):
        import urllib.request
        sub = ndclient.Subsonic(s["user"])
        try:
            with ndclient._open(urllib.request.Request(sub.url("getCoverArt.view", id=cid, size=size)), 15) as r:
                data, ctype = r.read(), r.headers.get("Content-Type") or "image/jpeg"
        except Exception:
            raise ApiError(404, "No cover.")
        if not ctype.startswith("image/"):
            raise ApiError(404, "No cover.")
        self._send(200, data, ctype, extra={"Cache-Control": "private, max-age=86400"})

    def _star_ready(self, u):
        """Star requested songs that are now in the person's library (starring needs their own login)."""
        if not u.get("uid"):
            return
        try:
            pend = reqqueue.to_star(u)
            if not pend:
                return
            from sonomill.core import ndread
            con = ndread.connect(row_factory=None, wait=False)          # a page waits for this; a new song gets its star next time
            try:
                lib, args = ndread.lib_sql("", u["uid"], con, own_only=True)   # their requests land in their own library
                ids, done = [], []
                for rid, f in pend:
                    name = Path(f).name
                    row = con.execute("select id from media_file where missing = 0 and path like ? and" + lib,
                                      ["%" + name] + args).fetchone()
                    if row:
                        ids.append(row[0]); done.append(rid)
            finally:
                con.close()
            if ids:
                ndclient.Subsonic(u).star(ids)
                reqqueue.mark_starred(u, done)
        except Exception as e:
            log("star for %s: %s" % (u.get("username"), e))


class _Streamed(Exception):
    pass


class _Ping(Exception):
    pass


def direct_route(host):
    """30 Nov 2026: where the page can go instead of Funnel. The same direct path the songs use (publicpath.py, MU-08):
    only while direct-on.flag exists (Direct Flag Sync checks it every minute) and the port file holds a number. The
    browser still probes it before moving, so a path that is up for this PC but not for the phone is never used."""
    out = {"direct": None}
    if not S.web().get("direct_page", True) or not host.split(":")[0].endswith(".ts.net"):
        return out
    try:
        from sonomill.ops import publicpath
        name, port = publicpath._host(), publicpath.PORT_FILE.read_text(encoding="utf-8").strip()
        if name and re.fullmatch(r"[0-9]{2,5}", port) and publicpath.FLAG.exists():
            out["direct"] = "https://%s:%s%s/" % (name, port, base())
    except Exception:
        pass
    return out


class Server(ThreadingHTTPServer):
    """30 Nov 2026 (Admin tab stuck on "Loading the dashboard"): Tailscale Funnel/Serve opens one backend connection per
    request the phone multiplexes over HTTP/2, so the dashboard's ~60 modules arrive at once. The socketserver default
    listen backlog of 5 refused the overflow, Tailscale answered those with an empty 502, and one failed module import
    stopped the whole page. A deep backlog lets the burst queue instead (measured: 36 of 80 refused before, 0 after)."""
    request_queue_size = 256
    daemon_threads = True
    max_handlers = 16

    def __init__(self, *args, **kwargs):
        self._handler_slots = threading.BoundedSemaphore(self.max_handlers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._handler_slots.acquire(timeout=2):
            try:
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._handler_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._handler_slots.release()

    def handle_error(self, request, client_address):
        """8 Dec 2026 (PRE-09): a browser or Tailscale closing a connection early is normal; it printed a BrokenPipe traceback
        for every such request. Real errors still go to the default handler."""
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def serve(host=None, port=None, worker=True):
    global LOG_FILE
    cfg = S.web()
    host, port = host or cfg["host"], int(port or cfg["port"])
    try:
        import sonopaths
        LOG_FILE = sonopaths.DIGEST / "sonoweb.log"
    except Exception:
        LOG_FILE = None
    global SESSION_FILE
    try:
        import sonopaths
        SESSION_FILE = Path(os.environ.get("SONO_WEB_SESSIONS") or (sonopaths.DIGEST / "sonoweb-sessions.json"))
        n = load_sessions()
        if n:
            log("kept %d sign-in(s) from before the restart" % n)
    except Exception as e:
        SESSION_FILE = None
        log("sign-ins stay in memory only (%s)" % type(e).__name__)
    if worker:
        stop = threading.Event()
        threading.Thread(target=reqqueue.worker_loop, kwargs={"stop": stop, "log": log}, daemon=True).start()
    httpd = Server((host, port), Handler)
    log("listening on %s:%d" % (host, port))
    print("Sonomill listener page on http://%s:%d/" % (host, port))
    httpd.serve_forever()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonoweb.server")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-worker", action="store_true", help="do not run the download worker in this process")
    a = ap.parse_args(argv)
    if not S.web()["enabled"]:
        print("the listener page is switched off (listener_web.enabled in dashboard\\config.json)")
        return 3
    serve(a.host, a.port, worker=not a.no_worker)
    return 0


if __name__ == "__main__":
    sys.exit(main())
