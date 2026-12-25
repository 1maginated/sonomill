r"""nd_admin.py (21 Nov 2026, multi-user slice 7, docs/MULTI_USER_PLAN.md 5.4): Navidrome's native API, for the one thing the
Subsonic API cannot do: give a playlist to another user.

Verified against Navidrome 0.64 (core/playlists/rest_adapter.go updatePlaylistEntity): an ADMIN may PUT /api/playlist/{id} with
"ownerId"; afterwards the admin may still update it through Subsonic (checkWritable lets admins write any playlist). A file
playlist keeps its stored owner when the file is re-imported (core/playlists/import.go), so one transfer is enough.

    python nd_admin.py claim [--apply]   give every playlist file under library\_playlists\<uid>\ to that user (dry run default)
    python nd_admin.py owners            playlists per owner (counts only, no names)
    python nd_admin.py demote-owner [--apply]    MU-02: the owner's account becomes a normal user (needs the service key)
    python nd_admin.py promote-owner [--apply]   MU-02 rollback: the owner's account is an admin again

Login: the same admin login the brain uses (ND_USER/ND_PASS or navidrome-login.key, set-nd-login.py). Nothing is printed
that holds a password or token. Writes only playlist ownership/visibility, and only with --apply.
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, json, os, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

import sonopaths
from sonomill.core import users

HERE = sonomill.accounts.app_folder()
KEYFILE = HERE / "navidrome-login.key"              # the owner's own login (Brain Radio's play queue needs it)
SERVICE_KEYFILE = HERE / "navidrome-service.key"    # MU-02: the service admin only the scripts use (python -m sonomill.accounts.set_login --service)
PLAYLISTS_ROOT = "_playlists"          # library\_playlists\<uid>\ holds other users' file playlists (daily-mixes.py)


def _read_key(path):
    if not path.exists():
        return None
    kl = [x.strip() for x in path.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    return (kl[0], kl[1]) if len(kl) >= 2 else None


def service_in_use():
    """MU-02: True once the service admin's key file exists; the owner's account is then (or is about to be) a normal user."""
    return _read_key(SERVICE_KEYFILE) is not None


def service_login():
    """The service admin's own login (navidrome-service.key) or None. Unlike admin_login(), never ND_USER/ND_PASS, which
    may name the owner's normal-user account since MU-02 (22 Nov 2026, for nowplaying_poll.py)."""
    return _read_key(SERVICE_KEYFILE)


def admin_login():
    """The login for admin work: ND_USER/ND_PASS, else the service admin (MU-02), else the owner's key (before MU-02)."""
    u, p = os.environ.get("ND_USER"), os.environ.get("ND_PASS")
    if u and p:
        return (u, p)
    return _read_key(SERVICE_KEYFILE) or _read_key(KEYFILE)


class NativeAPI:
    def __init__(self, url, user, pw, timeout=30):
        self.url, self.timeout = url.rstrip("/"), timeout
        self._cred = (user, pw)              # kept in memory only, to sign in again when the token expires (MU-07)
        self._login()

    def _login(self):
        r = self._raw("POST", "/auth/login", {"username": self._cred[0], "password": self._cred[1]}, auth=False, retry=False)
        self.token = r.get("token")
        self.is_admin = bool(r.get("isAdmin"))
        if not self.token:
            raise RuntimeError("native API login failed")

    def _raw(self, method, path, body=None, auth=True, retry=True):
        """23 Nov 2026 (MU-07): an expired token (HTTP 401) signs in once more and repeats the call."""
        try:
            return self._call(method, path, body, auth)
        except RuntimeError as e:
            if not (auth and retry and str(e).endswith("HTTP 401")):
                raise
        self._login()
        return self._call(method, path, body, auth)

    def _call(self, method, path, body=None, auth=True):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method, headers={"Content-Type": "application/json"})
        if auth:
            req.add_header("X-ND-Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                new = r.headers.get("X-ND-Authorization")
                if new and new.startswith("Bearer "):
                    self.token = new[7:]
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raise RuntimeError("%s %s -> HTTP %d" % (method, path, e.code)) from None

    def users(self):
        return self._raw("GET", "/api/user?_end=1000")

    # 24 Dec 2026 (roadmap 78i): one account, and the apps people play with ("players"). Admin only.
    def user(self, uid):
        return self._raw("GET", "/api/user/%s" % uid)

    def save_user(self, uid, record):
        """PUT /api/user/<id> writes the whole record: send what user() gave, with the changes in it."""
        return self._raw("PUT", "/api/user/%s" % uid, record)

    def players(self):
        return self._raw("GET", "/api/player?_end=10000")

    def save_player(self, pid, changes):
        """PUT /api/player/<id> writes only the fields that are sent."""
        return self._raw("PUT", "/api/player/%s" % pid, changes)

    def forget_player(self, pid):
        return self._raw("DELETE", "/api/player/%s" % pid)

    def transcodings(self):
        return self._raw("GET", "/api/transcoding?_end=1000")

    def playlists(self):
        return self._raw("GET", "/api/playlist?_end=10000")

    def playlist(self, pid):
        return self._raw("GET", "/api/playlist/%s" % pid)

    def plugins(self):
        """Navidrome 0.64+ plugin records (GET /api/plugin; 404 when plugins are off). Admin only."""
        return self._raw("GET", "/api/plugin")

    def rescan_plugins(self):
        """Make Navidrome look in its plugins folder again (POST /api/plugin/rescan, checked on 0.65.0)."""
        return self._raw("POST", "/api/plugin/rescan")

    def update_plugin(self, plugin_id, body):
        """PUT /api/plugin/<id> with only the fields to change: config (JSON text), allUsers, users, enabled."""
        return self._raw("PUT", "/api/plugin/%s" % plugin_id, body)

    def config(self):
        """Navidrome's own settings, read only. Admin only. The slash at the end belongs to the address: Navidrome's route is
        "/config/*", so without it the answer is 404 (seen on 0.65.0), the same as when DevUIShowConfig is off."""
        return self._raw("GET", "/api/config/")

    def libraries(self):
        return self._raw("GET", "/api/library?_end=1000")

    def save_library(self, lib_id, record):
        """PUT the whole record: Navidrome checks the name and the path of what it is sent. Admin only."""
        return self._raw("PUT", "/api/library/%d" % lib_id, record)

    def add_library(self, record):
        return self._raw("POST", "/api/library", record)

    def forget_missing(self, ids):
        """Take missing files out of Navidrome. Without any id Navidrome takes out all of them, so an empty list is refused."""
        if not ids:
            raise ValueError("no ids")
        return self._raw("DELETE", "/api/missing?" + urllib.parse.urlencode([("id", i) for i in ids]))

    # 25 Dec 2026 (roadmap 78k): radio stations, and share links (404 while sharing is off). Changing a station is for admins only.
    def radios(self):
        return self._raw("GET", "/api/radio?_end=1000")

    def add_radio(self, record):
        return self._raw("POST", "/api/radio", record)

    def save_radio(self, rid, record):
        return self._raw("PUT", "/api/radio/%s" % rid, record)

    def forget_radio(self, rid):
        return self._raw("DELETE", "/api/radio/%s" % rid)

    def shares(self):
        return self._raw("GET", "/api/share?_end=1000")

    def save_share(self, sid, record):
        """Navidrome writes the note and the download switch every time, sent or not; the last day only when it is sent."""
        return self._raw("PUT", "/api/share/%s" % sid, record)

    def forget_share(self, sid):
        return self._raw("DELETE", "/api/share/%s" % sid)

    def subsonic(self, endpoint, **params):
        """A call the way apps make it, for what only they can do (startScan, getScanStatus)."""
        from sonomill.discovery.recommend_apply import ND
        return ND(self.url, *self._cred).call(endpoint, **params)

    def set_owner(self, pid, owner_id, public=False):
        """Give playlist `pid` to Navidrome user `owner_id` (and set its visibility). Admin only."""
        if not self.is_admin:
            raise RuntimeError("only an admin can change a playlist's owner")
        cur = self.playlist(pid)
        body = dict(cur, ownerId=owner_id, public=bool(public))
        return self._raw("PUT", "/api/playlist/%s" % pid, body)


_SESSIONS = {}                 # (url, user) -> (time, NativeAPI)
_SESSION_LOCK = threading.Lock()
SESSION_S = 600


def session(url, user, pw):
    """23 Nov 2026 (MU-07): one signed-in session per process and login, reused for 10 minutes. Navidrome allows about 5
    sign-ins per 20 s from one address, and the Funnel makes every public login come from 127.0.0.1 too, so signing in on
    every call (7 call sites) tripped the limiter: all 6 lockouts of 20 to 22 Nov were ours. An expired token signs in
    again inside NativeAPI._raw."""
    key = (url.rstrip("/"), user)
    with _SESSION_LOCK:
        hit = _SESSIONS.get(key)
        if hit and time.time() - hit[0] < SESSION_S and hit[1]._cred == (user, pw):
            return hit[1]
        api = NativeAPI(url, user, pw)
        _SESSIONS[key] = (time.time(), api)
        return api


def connect(url=sonopaths.NAVIDROME_URL):
    lg = admin_login()
    if not lg:
        raise RuntimeError("no admin login (python -m sonomill.accounts.set_login)")
    return session(url, *lg)


def wanted_owners(con=None):
    """{playlist id: (uid, Navidrome user id)} for file playlists under library\\_playlists\\<uid>\\ that are not owned by
    that user yet. Reads a snapshot; users without a registry record or without nd_user_id are skipped."""
    from sonomill.core import ndread
    con = con or ndread.connect(row_factory=None)
    out = {}
    from sonomill.core import ndread
    owner_nd = users.nd_user_id(users.OWNER_UID, con)
    for pid, path, owner in con.execute("select id, path, owner_id from playlist where path != ''"):
        parts = str(path).replace("\\", "/").split("/")
        # MU-02: a list file in the owner's library outside _playlists (Daily mixes, FULL PLAYLIST V2.m3u8, the .nsp lists) is
        # the owner's. Once the owner is a normal user the scanner imports new ones as the service admin's. Inert today.
        if PLAYLISTS_ROOT not in parts and ndread.under(path, ndread.owner_path(con)):
            if owner_nd and owner != owner_nd:
                out[pid] = (users.OWNER_UID, owner_nd)
            continue
        if PLAYLISTS_ROOT not in parts:
            continue
        i = parts.index(PLAYLISTS_ROOT)
        if i + 2 >= len(parts):               # needs _playlists/<uid>/<file>
            continue
        uid = parts[i + 1]
        try:
            nd = users.get(uid).get("nd_user_id")
        except KeyError:
            continue
        if nd and owner != nd:
            out[pid] = (uid, nd)
    return out


def claim(apply=False, api=None, con=None, log=print):
    todo = wanted_owners(con)
    log("nd_admin claim: %d file playlist(s) to hand to their users%s" % (len(todo), "" if apply else " (dry run)"))
    if not apply or not todo:
        return len(todo)
    api = api or connect()
    done = 0
    for pid, (uid, nd) in todo.items():
        try:
            if api.playlist(pid).get("ownerId") == nd:     # the snapshot can lag the live database: already done
                continue
            api.set_owner(pid, nd, public=False); done += 1
        except Exception as e:
            log("  %s: %s" % (uid, e))
    log("  handed over %d of %d" % (done, len(todo)))
    return done


def set_owner_admin(make_admin, apply=False, log=print):
    """MU-02 (docs/MU-02_PLAN.md): make the owner's own account a normal user (or an admin again, the rollback). Runs only
    through the service admin's login, which must be an admin and must not be the owner's account."""
    if not service_in_use():
        raise SystemExit("no service admin key yet: create the account in Navidrome, then run python -m sonomill.accounts.set_login --service")
    api = connect()
    if not api.is_admin:
        raise SystemExit("the service login is not an admin in Navidrome")
    me = users.nd_user_id(users.OWNER_UID)
    svc = _read_key(SERVICE_KEYFILE)[0]
    acc = next((u for u in api.users() if u["id"] == me), None)
    if not acc:
        raise SystemExit("the owner's Navidrome account was not found")
    if acc.get("userName") == svc:
        raise SystemExit("the service key holds the owner's own login; it must be a separate account")
    log("owner account: admin %s -> %s%s" % (bool(acc.get("isAdmin")), bool(make_admin), "" if apply else " (dry run)"))
    if apply and bool(acc.get("isAdmin")) != bool(make_admin):
        api._raw("PUT", "/api/user/%s" % me, dict(acc, isAdmin=bool(make_admin)))
        log("done")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["claim", "owners", "demote-owner", "promote-owner"])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--if-login", action="store_true", help="exit quietly when no admin login is stored (task-wrapper)")
    a = ap.parse_args(argv)
    if a.cmd in ("demote-owner", "promote-owner"):
        set_owner_admin(a.cmd == "promote-owner", a.apply); return 0
    if a.cmd == "claim":
        if a.if_login and not admin_login():
            print("nd_admin claim: no admin login stored; nothing done"); return 0
        claim(apply=a.apply); return 0
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    for owner, n, files in con.execute("select owner_id, count(*), sum(path != '') from playlist group by owner_id"):
        uid = users.by_nd_id(owner, con) or "(not in users.json)"
        print("  %-20s %3d playlists (%d from files)" % (uid, n, files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
