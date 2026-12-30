r"""You > Your music apps on the listener page (25 Dec 2026, roadmap 78j; sonoweb/appsweb.py, static/apps.js).

The page can be public, and an admin's Navidrome sign-in can do anything, so these pin the rules: the password is asked for
again and guesses are limited, Navidrome's sign-in is never saved, logged or sent to the browser and ends by itself, nobody
sees or changes an app that isn't their own, and an app password is given out once.
FakeND answers the way Navidrome 0.65.0 and 0.66.0 do (persistence/player_repository.go, server/nativeapi/quickconnect.go,
adapters/lastfm and listenbrainz/auth_router.go). Nothing here talks to a real one.
    python -m unittest tests.test_listener_apps -v
"""
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonoweb import appsweb, ndclient  # noqa: E402
from tests import test_sonoweb as TS  # noqa: E402  (module import, so its own tests don't run twice)

ND_IDS = {"lis": TS.USER["id"], "boss": TS.ADMIN["id"]}


def player(pid, owner, client, agent="", key=False, name="", **kw):
    return dict({"id": pid, "userId": owner, "client": client, "userAgent": agent, "hasApiKey": key, "name": name or "%s [%s]" % (client, agent),
                 "ip": "10.0.0.9", "maxBitRate": 0, "transcodingId": "", "scrobbleEnabled": True, "reportRealPath": False,
                 "lastSeen": "2026-12-24T20:00:00Z"}, **kw)


class FakeND:
    """Navidrome as far as this card uses it."""

    def __init__(self):
        lis, boss = ND_IDS["lis"], ND_IDS["boss"]
        self.players = [player("p1", lis, "AmpSonic", "iPhone"), player("p2", lis, "sonomill-web"), player("p3", boss, "Symfonium", "Android"),
                        player("p4", lis, "Feishin", "Windows NT", key=True, name="Work PC", lastSeen="2026-12-01T00:00:00Z")]
        self.keys, self.codes = {"p4": "nds_" + "a" * 22}, {"123456": {"appName": "Finamp", "appVersion": "0.9", "deviceName": "Pixel 9"}}
        self.lb, self.fm, self.jelly, self.fm_key, self.down, self.old = {}, set(), True, "server-key", False, set()
        self.seen, self.approved = [], []

    def no(self, url, code, text=b"{}"):
        raise urllib.error.HTTPError(url, code, "no", {}, io.BytesIO(text))

    def __call__(self, req, timeout):
        url, m = req.full_url, req.get_method()
        u = urllib.parse.urlsplit(url)
        path, q, body = u.path, dict(urllib.parse.parse_qsl(u.query)), json.loads(req.data) if req.data else None
        self.seen.append((m, path, body))
        if self.down:
            raise urllib.error.URLError("down")
        out = lambda d: self._answer(d)
        if path == "/auth/login":
            if body["password"] != "pw" or body["username"] not in ND_IDS:
                self.no(url, 401)
            return out({"id": ND_IDS[body["username"]], "username": body["username"], "name": "x", "isAdmin": body["username"] == "boss",
                        "subsonicSalt": "s", "subsonicToken": "t", "token": "jwt-" + body["username"]})
        if path == "/jellyfin/QuickConnect/Enabled":
            return out(True) if self.jelly else self.no(url, 404)
        if path == "/api/lastfm/link/callback":
            if q.get("uid") != "signed-link-token-for-" + ND_IDS["lis"]:
                self.no(url, 400)
            self.fm.add(ND_IDS["lis"])
            return out({})
        who = (req.get_header("X-nd-authorization") or "").replace("Bearer jwt-", "")
        if who not in ND_IDS or who in self.old:
            self.no(url, 401)
        me, admin = ND_IDS[who], who == "boss"
        if path == "/api/player" and m == "GET":
            return out([p for p in self.players if admin or p["userId"] == me])           # an admin gets everybody's
        if path == "/api/player" and m == "POST":
            if not re.fullmatch(r"nds_[0-9A-Za-z]{22}", body.get("apiKey") or ""):
                self.no(url, 400)
            pid = "n%d" % len(self.players)
            self.players.append(player(pid, me, "", key=True, name=body["name"], scrobbleEnabled=body.get("scrobbleEnabled", False), lastSeen="0001-01-01T00:00:00Z"))
            self.keys[pid] = body["apiKey"]
            return out({"id": pid})
        if path.startswith("/api/player/"):
            p = next((p for p in self.players if p["id"] == path.rsplit("/", 1)[1] and (admin or p["userId"] == me)), None)
            if not p:
                self.no(url, 404)
            if m == "DELETE":
                self.players.remove(p)
            else:
                p.update(body)
            return out({"id": p["id"]})
        if path == "/api/quickconnect" and self.jelly:
            return out(self.codes[q["code"]]) if q["code"] in self.codes else self.no(url, 404, b"Unknown code")
        if path == "/api/quickconnect/authorize" and self.jelly:
            if body["code"] not in self.codes:
                self.no(url, 404, b"Unknown code")
            self.approved.append(me)
            return out(self.codes.pop(body["code"]))
        if path == "/api/listenbrainz/link":
            if m == "PUT":
                if body["token"] != "good-token-1":
                    self.no(url, 400, b'{"error":"Invalid token"}')
                self.lb[me] = body["token"]
            if m == "DELETE":
                self.lb.pop(me, None)
            return out({"status": me in self.lb})
        if path == "/api/lastfm/link":
            if m == "DELETE":
                self.fm.discard(me)
            return out({"apiKey": self.fm_key, "status": me in self.fm, "linkToken": "signed-link-token-for-" + me})
        self.no(url, 404)

    @staticmethod
    def _answer(d):
        r = io.BytesIO(json.dumps(d).encode())
        r.status = 200
        return r


class Apps(TS.ServerTest):
    def setUp(self):
        super().setUp()
        self.nd, self.lines = FakeND(), []
        self._extra = [mock.patch.object(ndclient, "_open", side_effect=self.nd), mock.patch.object(self.server, "log", side_effect=self.lines.append)]
        for m in self._extra:
            m.start()

    def tearDown(self):
        for m in self._extra:
            m.stop()
        super().tearDown()

    def act(self, ck, action, **kw):
        st, d, _ = self.call("POST", "/api/me/apps", dict(kw, action=action), cookie=ck)
        return st, d

    def open(self, name="lis"):
        ck, _ = self.login(name)
        st, d = self.act(ck, "open", password="pw")
        self.assertEqual(st, 200, d)
        return ck, d

    # ---- opening it
    def test_closed_until_the_password_is_typed(self):
        self.assertEqual(self.call("GET", "/api/me/apps")[0], 401)
        ck, _ = self.login()
        self.assertEqual(self.call("GET", "/api/me/apps", cookie=ck)[1], {"open": False})
        for a, kw in (("add", {"name": "TV"}), ("remove", {"id": "p4"}), ("approve", {"code": "123456"}), ("listenbrainz", {"token": "good-token-1"}), ("lastfm", {})):
            self.assertEqual(self.act(ck, a, **kw)[0], 409, a)
        self.assertEqual(self.nd.seen, [])
        self.assertEqual(self.call("POST", "/api/me/apps", {"action": "open", "password": "pw"}, cookie=ck, header=False)[0], 403)
        self.assertTrue(self.act(ck, "open", password="pw")[1]["open"])
        self.assertTrue(self.call("GET", "/api/me/apps", cookie=ck)[1]["open"])

    def test_wrong_passwords_are_limited_and_shared_with_the_password_card(self):
        self.set_cfg(listener_dashboard={"password_tries_per_10min": 3})
        ck, _ = self.login()
        for _ in range(3):
            self.assertEqual(self.act(ck, "open", password="guess")[0], 403)
        self.assertEqual(self.act(ck, "open", password="pw")[0], 429)
        self.assertEqual(self.call("POST", "/api/me/password", {"current": "pw", "new": "brand-new-pass"}, cookie=ck)[0], 429)
        self.assertEqual(self.call("GET", "/api/me", cookie=ck)[0], 200)

    def test_it_ends_by_itself_and_on_close_and_when_navidrome_says_so(self):
        ck, _ = self.open()
        now = time.time()
        with mock.patch.object(appsweb.time, "time", return_value=now + appsweb.MINUTES * 60 + 5):
            self.assertEqual(self.call("GET", "/api/me/apps", cookie=ck)[1], {"open": False})
        self.assertEqual(self.act(ck, "add", name="TV")[0], 409)
        self.act(ck, "open", password="pw")
        self.act(ck, "close")
        self.assertEqual(self.act(ck, "add", name="TV")[0], 409)
        self.act(ck, "open", password="pw")
        self.nd.old.add("lis")                                                   # the password was changed somewhere else
        st, d = self.act(ck, "add", name="TV")
        self.assertEqual((st, d["error"]), (409, appsweb.CLOSED))
        self.assertEqual(self.call("GET", "/api/me/apps", cookie=ck)[1], {"open": False})

    def test_the_sign_in_is_sealed_and_never_saved_logged_or_sent(self):
        f = Path(tempfile.mkdtemp()) / "sessions.json"
        with mock.patch.object(self.server, "SESSION_FILE", str(f)):
            ck, d = self.open()
            self.server.new_session({"id": "x", "username": "x", "name": "x", "salt": "s", "token": "t"})      # writes the file again
        _st, more = self.act(ck, "add", name="TV")
        everywhere = [f.read_text(encoding="utf-8"), json.dumps(d), json.dumps(more), " ".join(self.lines), repr(list(self.server.SESSIONS.values()))]
        for text in everywhere:
            self.assertNotIn("jwt-lis", text)
        self.assertNotIn("apps_open", everywhere[0])
        self.assertNotIn(more["key"], " ".join(self.lines))

    # ---- whose apps
    def test_only_their_own_apps_even_for_an_admin(self):
        _ck, d = self.open()
        self.assertEqual([a["name"] for a in d["apps"]], ["AmpSonic", "Work PC"])                 # newest first, Sonomill's own calls left out
        self.assertEqual(set(d["apps"][0]), {"id", "name", "device", "bitrate", "key", "seen"})   # no address, no agent, no owner
        self.assertNotIn("10.0.0.9", json.dumps(d))
        ck, d = self.open("boss")
        self.assertEqual([a["name"] for a in d["apps"]], ["Symfonium"])
        before = json.dumps(self.nd.players)
        for a, kw in (("quality", {"id": "p1", "bitrate": 128}), ("remove", {"id": "p4"})):
            self.assertEqual(self.act(ck, a, **kw)[0], 404, a)
        self.assertEqual(json.dumps(self.nd.players), before)

    def test_quality(self):
        ck, _ = self.open()
        st, d = self.act(ck, "quality", id="p1", bitrate=128)
        self.assertEqual((st, d["view"]["apps"][0]["bitrate"]), (200, 128))
        self.assertIn(("PUT", "/api/player/p1", {"maxBitRate": 128}), self.nd.seen)                # nothing else about the app is touched
        self.assertEqual(self.act(ck, "quality", id="p1", bitrate=0)[1]["view"]["apps"][0]["bitrate"], 0)
        for bad in (True, 5, "128", None):
            self.assertEqual(self.act(ck, "quality", id="p1", bitrate=bad)[0], 400)

    # ---- a password for one app
    def test_an_app_password_is_given_once(self):
        ck, _ = self.open()
        st, d = self.act(ck, "add", name=" Kitchen tablet ")
        self.assertEqual(st, 200, d)
        self.assertRegex(d["key"], r"^nds_[0-9A-Za-z]{22}$")
        new = next(p for p in self.nd.players if p["name"] == "Kitchen tablet")
        self.assertEqual((new["userId"], new["scrobbleEnabled"], self.nd.keys[new["id"]]), (ND_IDS["lis"], True, d["key"]))
        self.assertNotIn(d["key"], json.dumps(d["view"]))
        self.assertNotIn(d["key"], json.dumps(self.call("GET", "/api/me/apps", cookie=ck)[1]))
        shown = next(a for a in d["view"]["apps"] if a["name"] == "Kitchen tablet")
        self.assertEqual((shown["key"], shown["seen"]), (True, ""))
        self.assertEqual(d["view"]["apps"][0], shown)                            # not at the end, among the old ones
        self.assertEqual(self.act(ck, "add", name="kitchen TABLET")[0], 409)
        for bad in ("", " ", "x" * 61, "a\nb", "<b>"):
            self.assertEqual(self.act(ck, "add", name=bad)[0], 400, bad)
        self.assertEqual(self.act(ck, "remove", id=new["id"])[0], 200)
        self.assertNotIn(new, self.nd.players)

    def test_a_new_password_arrives_even_when_navidrome_stops_right_after(self):
        ck, _ = self.open()
        with mock.patch.object(appsweb, "_view", side_effect=ndclient.NDError("gone")):
            st, d = self.act(ck, "add", name="TV")
        self.assertEqual((st, d["view"]), (200, None))
        self.assertIn(d["key"], self.nd.keys.values())

    def test_no_end_of_app_passwords(self):
        ck, _ = self.open()
        with mock.patch.object(appsweb, "MAX_KEYS", 1):
            self.assertEqual(self.act(ck, "add", name="TV")[0], 409)

    def test_an_app_on_the_persons_own_password_is_not_removed(self):
        ck, _ = self.open()                                                      # it would be back at the next song, so "removed" would be a lie
        st, d = self.act(ck, "remove", id="p1")
        self.assertEqual(st, 400)
        self.assertIn("own password", d["error"])
        self.assertTrue([p for p in self.nd.players if p["id"] == "p1"])

    # ---- a code from a Jellyfin app
    def test_a_code_names_the_app_before_it_is_let_in(self):
        ck, d = self.open()
        self.assertTrue(d["code"])
        st, d = self.act(ck, "code", code="123 456")
        self.assertEqual((st, d), (200, {"app": "Finamp", "device": "Pixel 9", "code": "123456"}))
        self.assertEqual(self.nd.approved, [])
        st, d = self.act(ck, "approve", code="123456")
        self.assertEqual((st, self.nd.approved), (200, [ND_IDS["lis"]]))
        self.assertEqual(self.act(ck, "code", code="123456")[0], 404)
        for bad in ("", "12345", "1234567", "abcdef"):
            self.assertEqual(self.act(ck, "code", code=bad)[0], 400)

    def test_no_code_while_jellyfin_apps_are_off(self):
        self.nd.jelly = False
        self.assertFalse(self.open()[1]["code"])

    # ---- sending plays on
    def test_listenbrainz(self):
        ck, d = self.open()
        self.assertEqual(d["listenbrainz"], {"on": False})
        st, d = self.act(ck, "listenbrainz", token="wrong-token")
        self.assertEqual(st, 400)
        self.assertIn("doesn't know that token", d["error"])
        self.assertEqual(self.act(ck, "listenbrainz", token="a b")[0], 400)
        st, d = self.act(ck, "listenbrainz", token=" good-token-1 ")
        self.assertEqual((st, d["view"]["listenbrainz"]), (200, {"on": True}))
        self.assertNotIn("good-token-1", json.dumps(d) + " ".join(self.lines))
        self.assertEqual(self.act(ck, "listenbrainz_off")[1]["view"]["listenbrainz"], {"on": False})

    def test_lastfm_comes_back_to_this_page(self):
        ck, d = self.open()
        self.assertEqual(d["lastfm"], {"on": False})
        st, d = self.act(ck, "lastfm")
        self.assertEqual((st, d["key"]), (200, "server-key"))
        self.assertEqual(self.act(ck, "lastfm_check")[1], {"on": False})
        q = urllib.parse.urlencode({"uid": d["link"], "token": "from-lastfm-1"})
        st, page, _ = self.call("GET", "/api/lastfm/done?" + q, header=False)              # another site sent the browser: no cookie
        self.assertEqual(st, 200)
        self.assertIn(b"Last.fm is connected", page)
        self.assertEqual(self.act(ck, "lastfm_check")[1], {"on": True})
        self.assertEqual(self.act(ck, "lastfm_off")[1]["view"]["lastfm"], {"on": False})

    def test_a_made_up_return_from_lastfm(self):
        n = len(self.nd.seen)
        for q in ("", "uid=short&token=from-lastfm-1", "uid=" + "a" * 40 + "&token=<script>alert(1)</script>"):
            st, page, _ = self.call("GET", "/api/lastfm/done?" + q, header=False)
            self.assertEqual(st, 400)
            self.assertNotIn(b"<script", page)
        self.assertEqual(len(self.nd.seen), n)                                             # none of these reached Navidrome
        for _ in range(appsweb.LAST_TRIES):
            self.call("GET", "/api/lastfm/done?uid=%s&token=from-lastfm-1" % ("b" * 40), header=False)
        self.assertEqual(len(self.nd.seen), n + appsweb.LAST_TRIES - 3)                    # then Navidrome is left alone
        self.login()                                                                       # and signing in still works
        self.assertEqual(self.nd.fm, set())

    def test_services_navidrome_has_off_are_not_shown(self):
        real = self.nd.__class__.__call__

        def without(req, timeout):
            if "/api/listenbrainz" in req.full_url:
                self.nd.no(req.full_url, 404)
            return real(self.nd, req, timeout)
        self.nd.fm_key = ""
        with mock.patch.object(ndclient, "_open", side_effect=without):
            _ck, d = self.open()
        self.assertEqual((d["listenbrainz"], d["lastfm"]), (None, None))

    def test_navidrome_not_answering(self):
        ck, _ = self.open()
        self.nd.down = True
        self.assertEqual(self.act(ck, "add", name="TV")[0], 503)
        self.assertEqual(self.call("GET", "/api/me/apps", cookie=ck)[0], 503)
        self.assertEqual(self.act(ck, "nonsense")[0], 400)


class Card(unittest.TestCase):
    """The page's own script, run in Node."""

    def run_js(self, expr):
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        js = (ROOT / "sonoweb" / "static" / "apps.js").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.js"
            f.write_text("const window = {};\n%s\nconst S = window.SonoApps, now = Date.parse('2026-12-25T12:00:00Z');\nconsole.log(JSON.stringify(%s));" % (js, expr), encoding="utf-8")
            r = subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    VIEW = {"open": True, "minutes": 10, "username": "sam", "qualities": [320, 192, 128, 96, 64], "code": True, "listenbrainz": {"on": False}, "lastfm": None,
            "apps": [{"id": "p%d" % i, "name": "App %d <b>" % i, "device": "iPhone", "bitrate": 256 if i == 0 else 0, "key": i == 1, "seen": "2026-12-24T12:00:00Z"} for i in range(7)]}

    def test_closed(self):
        out = self.run_js("S._html(null, S._fresh('Closed after 10 minutes.'), now)")
        self.assertIn('type="password"', out)
        self.assertIn("Closed after 10 minutes.", out)
        self.assertNotIn("data-add", out)

    def test_open(self):
        out = self.run_js("S._html(%s, S._fresh(), now)" % json.dumps(self.VIEW))
        self.assertIn("App 0 &lt;b&gt;", out)
        self.assertNotIn("<b>App 0 <b>", out)
        self.assertIn("Show 2 older apps", out)
        self.assertEqual(out.count("data-remove"), 1)                       # only the one with its own password
        self.assertIn('value="256" selected', out)                          # a limit an admin set stays in the list
        self.assertIn("Up to 128 kbps, 1 MB a minute", out)
        self.assertIn("ListenBrainz", out)
        self.assertNotIn("Last.fm", out)
        off = self.run_js("S._html(%s, S._fresh(), now)" % json.dumps(dict(self.VIEW, code=False, listenbrainz=None)))
        self.assertNotIn("Sign in with a code", off)
        self.assertNotIn("Send your plays on", off)

    def test_lastfm_address(self):
        url = self.run_js("S._lastfm('https://home.example/sonomill/', 'k', 'a.b-c')")
        cb = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["cb"][0]
        self.assertEqual(cb, "https://home.example/sonomill/api/lastfm/done?uid=a.b-c")

    def test_when(self):
        self.assertEqual(self.run_js("['', '2026-12-25T09:00:00Z', '2026-12-24T09:00:00Z', '2026-12-05T09:00:00Z'].map((t) => S._seen(t, now))"),
                         ["not used yet", "used in the last day", "used yesterday", "used 20 days ago"])

    def test_where_it_stands(self):
        st = ROOT / "sonoweb" / "static"
        html = (st / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("static/account.js"), html.index("static/apps.js"))
        self.assertLess(html.index("static/apps.js"), html.index("static/home.js"))
        self.assertIn('SonoApps.render(document.getElementById("appsSlot") || el, me)', (st / "account.js").read_text(encoding="utf-8"))
        self.assertNotIn("style=", (st / "apps.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
