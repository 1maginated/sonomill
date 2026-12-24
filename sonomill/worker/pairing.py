r"""worker_pairing.py (14 Dec 2026, roadmap item 37): pair a Sonomill Worker with a short code instead of copying the token.

The owner presses "Pair a Worker" in Settings > Worker and gets a code such as K7QM-3XRD, good for 10 minutes and one use.
On the Worker computer, `install.ps1 -Server <this server>` asks for the code and sends it to POST /api/worker/pair on the
dashboard port. When the code matches, this server
  - creates the Worker token if there is none yet (worker/worker.token, the same file create-token.py makes),
  - remembers the Worker's address (the one the installer chose to listen on, else the request's) and port in config.json
    ("laptop_ip", "laptop_agent_port"), and the Worker's profile in the "worker" block when it sent one,
  - answers with the token, so the installer can store it. The token is never shown on a screen.
Only the code's SHA-256 is kept on disk. A wrong code counts against it: after 5 wrong tries it stops working. Requests
from outside a private network (LAN or Tailscale) are refused, and the dashboard limits how often anyone may try.

The answer travels over the dashboard's own connection: encrypted on Tailscale, plain HTTP on a home LAN, the same as
every other dashboard request there. Copying the token by hand (create-token.py, docs/WORKER-SETUP.md) still works.
Standard library only.
"""
import sonomill.worker  # noqa: F401,E402  (puts the app folder on the import path)
from pathlib import Path as _P
import sys as _sys
import collections, hashlib, hmac, ipaddress, json, os, re, secrets, threading, time
from sonomill.core.durable import replace_retry  # noqa: E402

TTL = 600
MAX_TRIES = 5
RATE = (10, 60)                     # at most 10 tries a minute from anywhere, so the code can't be guessed in a hurry
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I: easy to read out and type
_lock = threading.Lock()
_recent = collections.deque()


def _nav():
    import sonopaths
    return _P(sonopaths.NAV)


def _config_file():
    import sonopaths
    return _P(sonopaths.CONFIG_FILE)


def state_file():
    return _nav() / "worker" / "pairing.json"


def token_file():
    try:
        from sonomill.worker import client as laptop_ctl
        return _P(laptop_ctl.token_file())
    except Exception:
        return _nav() / "worker" / "worker.token"


def _read(path):
    try:
        d = json.loads(_P(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, data):
    path = _P(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    replace_retry(tmp, path)


def norm(code):
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


def _hash(code):
    return hashlib.sha256(("sonomill-pair:" + norm(code)).encode()).hexdigest()


def start(now=None):
    """A new code (replaces any waiting one). -> (code shown once, expires at)."""
    now = time.time() if now is None else now
    raw = "".join(secrets.choice(ALPHABET) for _ in range(8))
    code = raw[:4] + "-" + raw[4:]
    with _lock:
        st = _read(state_file())
        st["pending"] = {"hash": _hash(code), "expires": now + TTL, "tries": 0}
        _write(state_file(), st)
    return code, now + TTL


def cancel():
    with _lock:
        st = _read(state_file())
        if st.pop("pending", None) is not None:
            _write(state_file(), st)


def status(now=None):
    now = time.time() if now is None else now
    st = _read(state_file())
    p = st.get("pending") or {}
    waiting = bool(p) and p.get("expires", 0) > now and p.get("tries", 0) < MAX_TRIES
    return {"waiting": waiting, "expires": p.get("expires") if waiting else None, "last": st.get("last")}


def private_ip(ip):
    try:
        a = ipaddress.ip_address(str(ip))
    except ValueError:
        return False
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    if a.version != 4 or a.is_loopback or a.is_unspecified or a.is_multicast or a.is_link_local:
        return False
    return a.is_private or a in ipaddress.ip_network("100.64.0.0/10")


def _rate_ok(now):
    with _lock:
        while _recent and _recent[0] < now - RATE[1]:
            _recent.popleft()
        if len(_recent) >= RATE[0]:
            return False
        _recent.append(now)
        return True


def _ensure_token():
    f = token_file()
    try:
        t = f.read_text(encoding="utf-8").strip()
        if len(t) >= 40:
            return t
    except OSError:
        pass
    f.parent.mkdir(parents=True, exist_ok=True)
    t = secrets.token_urlsafe(48)
    fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as s:
        s.write(t + "\n")
    return t


def _remember(address, port, profile):
    """config.json: laptop_ip and laptop_agent_port (strings, as sonopaths reads them); worker.profile when sent."""
    from sonomill.core.config_lock import lock_config
    cfg = _config_file()
    with lock_config(cfg):
        raw = _read(cfg)
        raw["laptop_ip"] = address
        raw["laptop_agent_port"] = str(port)
        if profile in ("laptop", "desktop"):
            blk = dict(raw.get("worker") or {}) if isinstance(raw.get("worker"), dict) else {}
            blk["profile"] = profile
            raw["worker"] = blk
        _write(cfg, raw)
    # This process already read the old address; later jobs read the file again.
    for name, attrs in (("sonopaths", {"LAPTOP_IP": address, "LAPTOP_LMS": "http://%s:1234" % address}),
                        ("laptop_ctl", {"HOST": address, "PORT": port})):
        m = _sys.modules.get(name)
        if m is not None:
            for k, v in attrs.items():
                if hasattr(m, k):
                    setattr(m, k, v)
    try:
        from sonomill.worker import settings as worker_settings
        worker_settings._cache["v"] = None
    except Exception:
        pass


def redeem(code, client_ip, port, name="", profile="", address=None, now=None):
    """The Worker's request. -> (http status, answer). Never says whether a code exists, only that this one didn't work.
    address: the address the Worker will listen on, as the installer picked it. Used when it is private; otherwise the
    address the request came from (in Docker that is the container gateway, which is why the installer sends its own)."""
    now = time.time() if now is None else now
    if not private_ip(client_ip):
        return 403, {"error": "Pairing only works from a computer on your home network or Tailscale."}
    if not _rate_ok(now):
        return 429, {"error": "Too many tries. Wait a minute and try again."}
    try:
        port = int(port)
    except (TypeError, ValueError):
        return 400, {"error": "bad port"}
    if not 1024 <= port <= 65535:
        return 400, {"error": "the Worker's port must be between 1024 and 65535"}
    no = (401, {"error": "That code didn't work. Make a new one in Settings > AI and Worker on the server and try again."})
    if len(norm(code)) != 8:
        return no
    with _lock:
        st = _read(state_file())
        p = st.get("pending") or {}
        if not p or p.get("expires", 0) <= now or p.get("tries", 0) >= MAX_TRIES:
            return no
        if not hmac.compare_digest(p.get("hash", ""), _hash(code)):
            p["tries"] = p.get("tries", 0) + 1
            st["pending"] = p
            _write(state_file(), st)
            return no
        st.pop("pending", None)
        a = ipaddress.ip_address(str(address if address and private_ip(address) else client_ip))
        address = str(a.ipv4_mapped or a) if a.version == 6 else str(a)
        st["last"] = {"address": address, "port": port, "name": str(name or "")[:63], "at": now,
                      "profile": profile if profile in ("laptop", "desktop") else ""}
        _write(state_file(), st)
    token = _ensure_token()
    _remember(address, port, profile)
    return 200, {"ok": True, "token": token, "address": address, "port": port}
