r"""set-nd-login.py (30 Nov 2026, packaging): saves the Navidrome login the scripts use, on any OS (set-nd-login.ps1 is the
Windows original, not in the public export).

    python -m sonomill.accounts.set_login              the owner's listening account -> navidrome-login.key
    python -m sonomill.accounts.set_login --service    the service admin only the scripts use -> navidrome-service.key (MU-02)
    In Docker:  docker compose exec -it scheduler python -m sonomill.accounts.set_login

The key file holds two lines, the user name and the password, like the .ps1 writes. It is git-ignored (*.key), never
exported, readable only by you on Linux/macOS (mode 600). The login is checked with Navidrome's own sign-in (login.py) before it is
saved; a wrong one is not written. SONO_ND_USER / SONO_ND_PASS skip the prompts (scripted installs, tests).
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, getpass, json, os, sys

import sonopaths
from sonomill.accounts import login
from sonomill.core.durable import replace_retry  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--service", action="store_true", help="the scripts' service admin instead of your own account")
    ap.add_argument("--url", default=sonopaths.NAVIDROME_URL)
    a = ap.parse_args(argv)
    target = sonopaths.NAV / ("navidrome-service.key" if a.service else "navidrome-login.key")
    user = os.environ.get("SONO_ND_USER") or input("Navidrome user name: ").strip()
    password = os.environ.get("SONO_ND_PASS") or getpass.getpass("Password (not shown): ")
    state, who = login.sign_in(a.url, user, password)
    if state == "down":
        print("Could not reach Navidrome at %s." % a.url)
        return 2
    if state != "ok":
        print("Navidrome refused that login (wrong user or password); nothing saved.")
        return 1
    try:
        login.save_key(user, password, target)
    except ValueError as e:
        print("Nothing saved: Navidrome's login needs %s." % e)
        return 1
    print("Saved the login for %s in %s." % (user, target.name))
    if not a.service:
        fill_owner_id(who["id"])
    return 0


def fill_owner_id(nd_id):
    """1 Dec 2026 (fresh-install test): users.json wants the owner's Navidrome user id, which Navidrome's pages never show.
    Navidrome's own sign-in returned it: print it, and put it into users.json when u1 still has the example's placeholder."""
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
        replace_retry(tmp, f)
        print("Saved it in users.json as the owner's (u1) nd_user_id.")


if __name__ == "__main__":
    sys.exit(main())
