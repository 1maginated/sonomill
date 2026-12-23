r"""ndlogin.py (15 Dec 2026, roadmap 44b): check a Navidrome login and save the one Sonomill's own jobs use.

set-nd-login.py does this from a terminal. The Admin tab's Get started guide ("This is me") does it from the dashboard
(listeners.py action link_me), so a new admin never needs a command line, and the password never goes on one.

    sign_in(url, user, password)   -> ("ok" | "refused" | "down", {"id", "isAdmin", ...}) from Navidrome's own sign-in
    save_key(user, password, path) writes navidrome-login.key: two lines (user name, password), mode 600, atomic
    key_user(path)                 -> the user name in that key file, or "" (the password is never read back out)
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import sonopaths
from sonomill.core.durable import replace_retry  # noqa: E402

KEY_FILE = sonopaths.NAV / "navidrome-login.key"


def sign_in(url, user, password, timeout=10):
    """Check a login with Navidrome's own sign-in (a JSON POST, so the password is never in an address or a log).

    -> ("ok", {"id", "name", "username", "isAdmin"}) | ("refused", {}) for a wrong user or password | ("down", {}) when
    Navidrome can't be reached. Navidrome's tokens in the answer are dropped, never kept. (No Subsonic ping here: its token
    is an MD5 of the password, which code scanning rightly flags, and this answer already says whether the login works.)"""
    req = urllib.request.Request(url.rstrip("/") + "/auth/login", method="POST",
                                 data=json.dumps({"username": user, "password": password}).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return ("refused", {}) if e.code in (401, 403) else ("down", {})
    except Exception:
        return "down", {}
    if not isinstance(d, dict) or not d.get("id"):
        return "down", {}
    return "ok", {k: d.get(k) for k in ("id", "name", "username", "isAdmin")}


def save_key(user, password, path=None):
    target = Path(path) if path else KEY_FILE
    if not user or "\n" in user or "\r" in user or not password or "\n" in password or "\r" in password:
        raise ValueError("a user name and a password, each on one line")
    tmp = target.with_name(target.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(user + "\n" + password + "\n")
    replace_retry(tmp, target)
    return target


def key_user(path=None):
    try:
        return (Path(path) if path else KEY_FILE).read_text(encoding="utf-8-sig").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""
