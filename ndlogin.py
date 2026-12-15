r"""ndlogin.py (15 Dec 2026, roadmap 44b): check a Navidrome login and save the one Sonomill's own jobs use.

set-nd-login.py does this from a terminal. The Admin tab's Get started guide ("This is me") does it from the dashboard
(listeners.py action link_me), so a new admin never needs a command line, and the password never goes on one.

    ping(url, user, password)      -> (ok, why)         Subsonic ping: is the login right?
    account(url, user, password)   -> {"id", "isAdmin", ...} from Navidrome's own sign-in, or {}
    save_key(user, password, path) writes navidrome-login.key: two lines (user name, password), mode 600, atomic
    key_user(path)                 -> the user name in that key file, or "" (the password is never read back out)
"""
import hashlib
import json
import os
import secrets
import urllib.parse
import urllib.request
from pathlib import Path

import sonopaths

KEY_FILE = sonopaths.NAV / "navidrome-login.key"


def ping(url, user, password, timeout=10):
    salt = secrets.token_hex(6)
    q = urllib.parse.urlencode({"u": user, "t": hashlib.md5((password + salt).encode("utf-8")).hexdigest(), "s": salt,
                                "v": "1.16.1", "c": "sonomill", "f": "json"})
    with urllib.request.urlopen(url.rstrip("/") + "/rest/ping.view?" + q, timeout=timeout) as r:
        d = json.loads(r.read().decode("utf-8")).get("subsonic-response", {})
    return d.get("status") == "ok", (d.get("error") or {}).get("message", "")


def account(url, user, password, timeout=10):
    """Navidrome's own sign-in answer (id, name, isAdmin) for this login, or {} when it can't be read. Nothing is kept."""
    req = urllib.request.Request(url.rstrip("/") + "/auth/login", method="POST",
                                 data=json.dumps({"username": user, "password": password}).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:
        return {}
    return {k: d.get(k) for k in ("id", "name", "username", "isAdmin")} if isinstance(d, dict) else {}


def save_key(user, password, path=None):
    target = Path(path) if path else KEY_FILE
    if not user or "\n" in user or "\r" in user or not password or "\n" in password or "\r" in password:
        raise ValueError("a user name and a password, each on one line")
    tmp = target.with_name(target.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(user + "\n" + password + "\n")
    os.replace(tmp, target)
    return target


def key_user(path=None):
    try:
        return (Path(path) if path else KEY_FILE).read_text(encoding="utf-8-sig").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""
