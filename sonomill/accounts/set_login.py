r"""set-nd-login.py (30 Nov 2026, packaging): saves the Navidrome login the scripts use, on any OS (set-nd-login.ps1 is the
Windows original, not in the public export).

    python set-nd-login.py              the owner's listening account -> navidrome-login.key
    python set-nd-login.py --service    the service admin only the scripts use -> navidrome-service.key (MU-02)
    In Docker:  docker compose exec -it scheduler python set-nd-login.py

The key file holds two lines, the user name and the password, like the .ps1 writes. It is git-ignored (*.key), never
exported, readable only by you on Linux/macOS (mode 600). The login is checked against Navidrome (Subsonic ping) before it is
saved; a wrong one is not written. SONO_ND_USER / SONO_ND_PASS skip the prompts (scripted installs, tests).
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, getpass, hashlib, json, os, secrets, sys, urllib.parse, urllib.request
from pathlib import Path

import sonopaths


def ping(url, user, password, timeout=10):
    salt = secrets.token_hex(6)
    q = urllib.parse.urlencode({"u": user, "t": hashlib.md5((password + salt).encode("utf-8")).hexdigest(), "s": salt,
                                "v": "1.16.1", "c": "sonomill", "f": "json"})
    with urllib.request.urlopen(url.rstrip("/") + "/rest/ping.view?" + q, timeout=timeout) as r:
        d = json.loads(r.read().decode("utf-8")).get("subsonic-response", {})
    return d.get("status") == "ok", (d.get("error") or {}).get("message", "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--service", action="store_true", help="the scripts' service admin instead of your own account")
    ap.add_argument("--url", default=sonopaths.NAVIDROME_URL)
    a = ap.parse_args(argv)
    target = sonopaths.NAV / ("navidrome-service.key" if a.service else "navidrome-login.key")
    user = os.environ.get("SONO_ND_USER") or input("Navidrome user name: ").strip()
    password = os.environ.get("SONO_ND_PASS") or getpass.getpass("Password (not shown): ")
    try:
        ok, why = ping(a.url, user, password)
    except Exception as e:
        print("Could not reach Navidrome at %s: %s" % (a.url, e))
        return 2
    if not ok:
        print("Navidrome refused that login (%s); nothing saved." % (why or "wrong user or password"))
        return 1
    tmp = target.with_name(target.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(user + "\n" + password + "\n")
    os.replace(tmp, target)
    print("Saved the login for %s in %s." % (user, target.name))
    if not a.service:
        fill_owner_id(a.url, user, password)
    return 0


def fill_owner_id(url, user, password):
    """1 Dec 2026 (fresh-install test): users.json wants the owner's Navidrome user id, which Navidrome's pages never show.
    Navidrome's own sign-in returns it: print it, and put it into users.json when u1 still has the example's placeholder."""
    try:
        req = urllib.request.Request(url.rstrip("/") + "/auth/login", method="POST",
                                     data=json.dumps({"username": user, "password": password}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            nd_id = json.loads(r.read().decode("utf-8")).get("id") or ""
    except Exception:
        return
    if not nd_id:
        return
    print("Your Navidrome user id is %s." % nd_id)
    f = sonopaths.NAV / "users.json"
    try:
        raw = json.loads(f.read_text(encoding="utf-8-sig"))
        u1 = next(u for u in raw.get("users", []) if u.get("uid") == "u1")
    except Exception:
        return
    if str(u1.get("nd_user_id") or "").startswith("PASTE-"):
        u1["nd_user_id"] = nd_id
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, f)
        print("Saved it in users.json as the owner's (u1) nd_user_id.")


if __name__ == "__main__":
    sys.exit(main())
