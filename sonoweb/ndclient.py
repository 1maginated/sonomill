"""Navidrome sign-in and Subsonic calls as the signed-in listener (30 Nov 2026).

Sign-in uses Navidrome's own /auth/login, so Navidrome checks the password and its limiter still applies. The password is
never stored: the session keeps only what Navidrome hands back (user id, name, admin flag, and the Subsonic salt + token
pair, which is what every Subsonic client keeps too). Navidrome admins are Sonomill admins.
"""
import json, urllib.error, urllib.parse, urllib.request

API_VERSION = "1.16.1"
CLIENT = "sonomill-web"


class NDError(Exception):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def _url():
    import sonopaths
    return sonopaths.NAVIDROME_URL.rstrip("/")


def _open(req, timeout):                        # replaced in tests
    return urllib.request.urlopen(req, timeout=timeout)


def _auth_login(base, username, password, timeout):
    """Navidrome's /auth/login answer as it comes (it also carries the UI's JWT, which only change_password uses)."""
    body = json.dumps({"username": username, "password": password}).encode("utf-8")
    req = urllib.request.Request(base + "/auth/login", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with _open(req, timeout) as r:
            d = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise NDError("wrong" if e.code in (401, 403) else "navidrome http %d" % e.code, e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise NDError("navidrome unreachable: %s" % type(e).__name__) from None
    if not isinstance(d, dict) or not d.get("id") or not d.get("subsonicToken"):
        raise NDError("wrong", 401)
    return d


def _user(d, username):
    return {"id": d["id"], "username": d.get("username") or username, "name": d.get("name") or username,
            "is_admin": bool(d.get("isAdmin")), "salt": d.get("subsonicSalt"), "token": d.get("subsonicToken")}


def login(username, password, base=None, timeout=15):
    """-> {"id", "username", "name", "is_admin", "salt", "token"}; NDError("wrong", 401) on a bad login."""
    base = (base or _url()).rstrip("/")
    return _user(_auth_login(base, username, password, timeout), username)


# The fields of Navidrome's user record that go back on a save. Navidrome's PUT /api/user/{id} writes the whole record, so
# leaving one out would wipe it (name, email, the scrobble filter), and for an admin a missing isAdmin means a demotion.
_USER_FIELDS = ("id", "userName", "name", "email", "isAdmin", "scrobbleFilter")


def _api(base, jwt, method, path, body, timeout):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-ND-Authorization": "Bearer " + jwt})
    with _open(req, timeout) as r:
        return json.loads(r.read() or b"{}")


def change_password(username, current, new, base=None, timeout=15):
    """10 Dec 2026: change a user's own Navidrome password, the way Navidrome's own profile page does it.

    1. /auth/login with the current password (Navidrome checks it, and its own login limiter applies);
    2. GET /api/user/{id} with the JWT that login returned (a user may read only their own record);
    3. PUT /api/user/{id} with that record plus currentPassword and password (Navidrome checks currentPassword again,
       and bumps the user's token epoch so every Navidrome UI session issued before the change stops working);
    4. /auth/login with the new password, for a fresh Subsonic salt + token (the old token was md5(old password + salt)).
    -> the same dict as login(). NDError: ("wrong", 401) current password wrong; ("editing_off", 403) Navidrome's
    EnableUserEditing is off; ("rejected", 400) Navidrome refused the record for another reason; ("changed_relogin_failed", 200) the change went through but step 4 failed; anything else
    is the server not answering. The JWT is used for these calls only and never returned or kept."""
    base = (base or _url()).rstrip("/")
    d = _auth_login(base, username, current, timeout)
    uid, jwt = d["id"], d.get("token") or ""
    if not jwt:
        raise NDError("navidrome gave no session token")
    path = "/api/user/" + urllib.parse.quote(str(uid), safe="")
    try:
        rec = _api(base, jwt, "GET", path, None, timeout)
        body = {k: rec.get(k) for k in _USER_FIELDS if k in rec}
        body.update(id=uid, currentPassword=current, password=new)
        _api(base, jwt, "PUT", path, body, timeout)
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise NDError("editing_off", 403) from None
        if e.code == 400:
            try:
                why = e.read(4096).decode("utf-8", "replace")
            except Exception:
                why = ""
            raise NDError("wrong" if "currentPassword" in why else "rejected", 401 if "currentPassword" in why else 400) from None
        if e.code == 401:
            raise NDError("wrong", 401) from None
        raise NDError("navidrome http %d" % e.code, e.code) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise NDError("navidrome unreachable: %s" % type(e).__name__) from None
    try:
        return _user(_auth_login(base, username, new, timeout), username)
    except NDError:
        raise NDError("changed_relogin_failed", 200) from None


class Subsonic:
    """Subsonic calls as one user (salt + token auth). Only read calls plus star, scrobble (a Discovery pick
    heard on the page) and playlist writes are used."""

    def __init__(self, user, base=None, timeout=20):
        self.user, self.base, self.timeout = user, (base or _url()).rstrip("/"), timeout

    def _params(self, extra):
        p = [("u", self.user["username"]), ("t", self.user["token"]), ("s", self.user["salt"]),
             ("v", API_VERSION), ("c", CLIENT), ("f", "json")]
        for k, v in (extra or {}).items():
            for one in (v if isinstance(v, (list, tuple)) else [v]):
                p.append((k, str(one)))
        return urllib.parse.urlencode(p)

    def url(self, view, **extra):
        return "%s/rest/%s?%s" % (self.base, view, self._params(extra))

    def call(self, view, **extra):
        req = urllib.request.Request(self.url(view, **extra))
        try:
            with _open(req, self.timeout) as r:
                d = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise NDError("subsonic http %d" % e.code, e.code) from None
        except (urllib.error.URLError, OSError) as e:
            raise NDError("navidrome unreachable: %s" % type(e).__name__) from None
        resp = d.get("subsonic-response") or {}
        if resp.get("status") != "ok":
            err = resp.get("error") or {}
            raise NDError(err.get("message") or "subsonic error", err.get("code"))
        return resp

    def ping(self):
        return self.call("ping.view")

    def search(self, q, songs=20, artists=5, albums=5):
        r = self.call("search3.view", query=q, songCount=songs, artistCount=artists, albumCount=albums)
        return r.get("searchResult3") or {}

    def star(self, ids):
        if ids:
            self.call("star.view", id=list(ids))

    def playlists(self):
        return (self.call("getPlaylists.view").get("playlists") or {}).get("playlist") or []
