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


def login(username, password, base=None, timeout=15):
    """-> {"id", "username", "name", "is_admin", "salt", "token"}; NDError("wrong", 401) on a bad login."""
    base = (base or _url()).rstrip("/")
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
    if not d.get("id") or not d.get("subsonicToken"):
        raise NDError("wrong", 401)
    return {"id": d["id"], "username": d.get("username") or username, "name": d.get("name") or username,
            "is_admin": bool(d.get("isAdmin")), "salt": d.get("subsonicSalt"), "token": d.get("subsonicToken")}


class Subsonic:
    """Subsonic calls as one user (salt + token auth). Only read calls plus star and playlist writes are used."""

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
