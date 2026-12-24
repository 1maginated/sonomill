r"""Admin split and owner asks of 30 Nov 2026: one login, My music for everyone, the server dashboard as Admin for Navidrome
admins (sonoweb/adminproxy.py + dashboard/server.py proxy gate), shared listening numbers (listenstats.py), genre browsing,
deleting playlist-box lists, and removable owner main/Gym sources with a question first.
Everything runs on temporary files, fake Navidrome answers and throw-away local servers.
    python -m unittest tests.test_adminsplit -v
"""
import http.client, json, sqlite3, sys, threading, time, types, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.listening import listenstats  # noqa: E402
from sonomill.core import users  # noqa: E402
from sonoweb import adminproxy, boxweb, mydash, ndclient, songsearch  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))   # one copy of the shared test modules under unittest and pytest
from test_mydash import HomeServerTest, HomeTemp, YT  # noqa: E402
from test_sonoweb import USER  # noqa: E402


class FakeDash(BaseHTTPRequestHandler):
    """Stands in for dashboard/server.py: records what the proxy sent and answers like the dashboard would."""
    seen = []

    def log_message(self, *a):
        pass

    def _answer(self):
        n = int(self.headers.get("Content-Length") or 0)
        FakeDash.seen.append({"method": self.command, "path": self.path, "headers": dict(self.headers),
                              "body": self.rfile.read(n) if n else b""})
        if self.path.startswith("/api/"):
            body, ctype = b'{"ok": true}', "application/json; charset=utf-8"
        else:
            body = (b'<html><head><link href="/app/css/a.css"></head><body><script type="module" src="/app/js/app.js">'
                    b"</script><script>fetch('/api/feed')</script></body></html>")
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _answer


class AdminProxyTest(HomeServerTest):
    def setUp(self):
        super().setUp()
        FakeDash.seen = []
        self.dash = ThreadingHTTPServer(("127.0.0.1", 0), FakeDash)
        threading.Thread(target=self.dash.serve_forever, daemon=True).start()
        self.set_cfg(admin_web={"enabled": True, "dashboard_port": self.dash.server_address[1]})
        self._tp = mock.patch.object(adminproxy, "TOKEN_FILE", self.tmp / "proxy.token")
        self._tp.start()

    def tearDown(self):
        self._tp.stop()
        self.dash.shutdown(); self.dash.server_close()
        super().tearDown()

    def raw(self, method, path, cookie=None, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    def test_only_admins_get_through(self):
        st, _d, r = self.raw("GET", "/sonomill/admin/")
        self.assertEqual((st, r.getheader("Location")), (303, "/sonomill/?admin"))  # not signed in: to the sign-in page, and back
        self.assertEqual(self.raw("GET", "/sonomill/admin/api/feed")[0], 401)
        ck, me = self.login("lis")
        self.assertFalse(me["admin_dashboard"])
        self.assertEqual(self.raw("GET", "/sonomill/admin/", ck)[0], 403)
        self.assertEqual(self.raw("GET", "/sonomill/admin/api/feed", ck)[0], 403)
        self.assertEqual(FakeDash.seen, [])                                        # nothing reached the dashboard

    def test_admin_page_is_rewritten_and_carries_the_token(self):
        ck, me = self.login("boss")
        self.assertTrue(me["admin_dashboard"])
        st, data, r = self.raw("GET", "/sonomill/admin/", ck)
        self.assertEqual(st, 200)
        html = data.decode()
        self.assertIn('/sonomill/admin/app/js/app.js', html)
        self.assertIn("fetch('/sonomill/admin/api/feed')", html)
        self.assertIn('/sonomill/admin/_sono.js', html)
        self.assertIsNone(r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        sent = FakeDash.seen[-1]["headers"]
        self.assertEqual(sent["X-Sonomill-Proxy"], (self.tmp / "proxy.token").read_text().strip())
        self.assertEqual(sent["X-Sonomill-User"], "boss")
        self.assertNotIn("Cookie", sent)                                           # the listener page session stays here
        st, js, _ = self.raw("GET", "/sonomill/admin/_sono.js", ck)
        self.assertIn(b"SONO_ADMIN", js)
        self.assertIn(b'"hideTabs": {}', js)                                    # 14 Dec 2026: the To do tab is gone, nothing to hide

    def test_posts_need_the_dashboard_header(self):
        ck, _ = self.login("boss")
        self.assertEqual(self.raw("POST", "/sonomill/admin/api/action/x/y", ck, body=b"{}")[0], 403)
        st, _d, _r = self.raw("POST", "/sonomill/admin/api/action/x/y", ck, {"X-Dash": "1", "Content-Type": "application/json"}, b"{}")
        self.assertEqual(st, 200)
        self.assertEqual((FakeDash.seen[-1]["method"], FakeDash.seen[-1]["path"]), ("POST", "/api/action/x/y"))

    def test_switched_off(self):
        self.set_cfg(admin_web={"enabled": False})
        ck, me = self.login("boss")
        self.assertFalse(me["admin_dashboard"])
        self.assertEqual(self.raw("GET", "/sonomill/admin/", ck)[0], 404)


class DashboardProxyGate(unittest.TestCase):
    """dashboard/server.py: a proxied request needs the token, is never "this PC", and owner-only areas are refused."""

    def setUp(self):
        import tempfile
        import server
        server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        self.server = server
        self.tmp = Path(tempfile.mkdtemp(prefix="dashproxy-"))
        (self.tmp / "proxy.token").write_text("T" * 43, encoding="ascii")
        self._p = mock.patch.object(server, "PROXY_TOKEN", self.tmp / "proxy.token")
        self._p.start()
        server._ptok.update(mt=None, v=None)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close()
        self._p.stop()

    def get(self, path, token):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        c.request("GET", path, headers={"Host": "127.0.0.1:%d" % self.httpd.server_address[1], "X-Sonomill-Proxy": token})
        r = c.getresponse(); r.read(); c.close()
        return r.status

    def test_token_and_deny_list(self):
        self.assertEqual(self.get("/app/nope.js", "wrong"), 403)
        self.assertEqual(self.get("/app/nope.js", "T" * 43), 404)                 # through the gate, then simply not found
        self.assertEqual(self.get("/legacy", "T" * 43), 404)            # 14 Dec 2026: the classic page is gone
        self.assertEqual(self.get("/api/panel/immich", "T" * 43), 404)            # 14 Dec 2026: the panel is gone (item 35)
        # 13 Dec 2026 (roadmap item 18, admins are owners): the rest of the owner's areas open to admins
        self.assertEqual(self.server.PROXY_DENY, ())
        self.assertEqual(self.server.PROXY_HIDDEN, set())

    def test_classic_cover_review_is_gone(self):
        """15 Dec 2026 (owner's decision): the classic cover review (/review, /api/review/*, panel review) was removed;
        Library > Cover review is the only one. The owner-only areas stay refused."""
        for p in ("/api/review/list", "/api/review/apply-status", "/review", "/api/panel/review"):
            self.assertEqual(self.get(p, "T" * 43), 404, p)
        self.assertEqual(self.get("/api/panel/immich", "T" * 43), 404)      # 14 Dec 2026: the Photos panel is gone (item 35)

    def test_proxied_is_never_local_and_hidden_entries_drop(self):
        h = self.server.Handler.__new__(self.server.Handler)
        h.client_address, h.headers, h._proxied = ("127.0.0.1", 1), {"Host": "127.0.0.1:4540"}, True
        self.assertFalse(h._is_local())
        self.assertTrue(h._is_tailnet())
        # 14 Dec 2026: no panel is hidden by name any more (Immich was removed); the mechanism still covers private panels
        with mock.patch.object(self.server, "PROXY_HIDDEN", {"secret"}):
            feed = {"events": [{"source": "secret", "text": "x"}, {"source": "serverhealth", "text": "y"}]}
            self.assertEqual(self.server.strip_hidden(feed), {"events": [{"source": "serverhealth", "text": "y"}]})
            feed = {"metrics": {"secret_up": {"value": True, "owner": "secret"}, "nav_up": {"value": True, "owner": "navidrome"}},
                    "quick": [{"id": "albums", "panel": "secret"}, {"id": "scan", "panel": "navidrome"}]}
            self.assertEqual(self.server.strip_hidden(feed), {"metrics": {"nav_up": {"value": True, "owner": "navidrome"}},
                             "quick": [{"id": "scan", "panel": "navidrome"}]})


class AdminWallpaperTest(DashboardProxyGate):
    """2 Dec 2026: wallpapers in the Admin tab. The path must follow the proxy prefix, and an admin's upload gets its own file."""

    def post(self, path, body, user="Alice B."):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        data = json.dumps(body).encode()
        c.request("POST", path, body=data, headers={"Host": "127.0.0.1:%d" % self.httpd.server_address[1], "X-Sonomill-Proxy": "T" * 43,
                                                    "X-Sonomill-User": user, "X-Dash": "1", "Content-Type": "application/json"})
        r = c.getresponse(); out = json.loads(r.read() or b"{}"); c.close()
        return r.status, out

    def test_wallpaper_path_follows_the_proxy_prefix(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "prefs.js").read_bytes()
        out = adminproxy.rewrite(js, "text/javascript", "/sonomill").decode()
        self.assertIn("const APP_BASE = '/sonomill/admin/app/';", out)
        self.assertIn(r"/^\/app\//.test(path)", out)                          # the stored path test is left alone

    def test_admin_upload_goes_to_their_own_file(self):
        import base64
        app = self.tmp / "app"; app.mkdir()
        (app / "user-backdrop.jpg").write_bytes(b"owner")
        jpeg = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"0" * 64).decode()
        with mock.patch.object(self.server, "STATIC_APP", app):
            code, out = self.post("/api/backdrop", {"image": jpeg})
            self.assertEqual(code, 200, out)
            self.assertTrue(out["url"].startswith("/app/user-backdrop-aliceb.jpg?v="), out)
            self.assertEqual((app / "user-backdrop.jpg").read_bytes(), b"owner")       # the owner's wallpaper is untouched
            self.assertTrue((app / "user-backdrop-aliceb.jpg").exists())
            code, out = self.post("/api/backdrop", {"clear": True})
            self.assertEqual((code, out), (200, {"url": ""}))
            self.assertFalse((app / "user-backdrop-aliceb.jpg").exists())
            self.assertTrue((app / "user-backdrop.jpg").exists())
        self.assertEqual(self.server.backdrop_stem(None), "user-backdrop")
        self.assertEqual(self.server.backdrop_stem("../../x"), "user-backdrop-x")
        self.assertEqual(self.server.backdrop_stem("!!"), "user-backdrop-admin")


class ListenStatsTest(unittest.TestCase):
    def test_windows_from_one_query(self):
        con = sqlite3.connect(":memory:")
        con.execute("create table scrobbles (user_id text, media_file_id text, submission_time integer)")
        now = 1_800_000_000
        rows = [("a", "m", now - 2 * 86400), ("a", "m", now - 10 * 86400), ("a", "m", now - 100 * 86400), ("b", "m", now - 86400)]
        con.executemany("insert into scrobbles values (?,?,?)", rows)
        n = listenstats.nd_counts(con, now)
        self.assertEqual({k: n["a"][k] for k in ("plays_all", "plays_14d", "plays_7d")}, {"plays_all": 3, "plays_14d": 2, "plays_7d": 1})
        self.assertEqual(n["b"]["plays_all"], 1)


class MyMusicNumbersTest(HomeTemp):
    def test_numbers_are_the_shared_helper_and_own_only(self):
        with mock.patch.object(listenstats, "numbers", return_value={"plays_all": 5}) as num:
            o = mydash.overview(dict(USER))
        self.assertEqual(o["numbers"], {"plays_all": 5})
        self.assertEqual(num.call_args.args[0], "u7")

    def test_source_counts_for_a_listener(self):
        self.assertEqual(listenstats.source_counts("u8", mydash._srcmod()), (3, 1))   # ids u8main, u8p2 and x; x on disk
        self.assertEqual(listenstats.source_counts("u1", mydash._srcmod()), (None, None))


class OwnerSourcesTest(HomeTemp):
    def test_owner_main_is_removable_after_a_question(self):
        q = mydash.remove_source("u1", "main", dry=True)
        self.assertIn("main playlist sync", q)
        self.assertEqual([s["id"] for s in self.rec("u1")["sources"]], ["main"])   # the question writes nothing
        self.assertTrue(mydash.sources("u1")[0]["removable"])
        mydash.remove_source("u1", "main")
        self.assertEqual(self.rec("u1")["sources"], [])
        from sonomill.fetch import sources
        with mock.patch.object(users, "owner", return_value=self.rec("u1")):
            self.assertEqual(sources.owner_sync_roles(), [])

    def test_owner_roles_default_keeps_both(self):
        from sonomill.fetch import sources
        with mock.patch.object(sources.sonopaths, "SCHEDULER", "builtin"):
            self.assertEqual(sources.owner_sync_roles(), [])              # roadmap 73: no playlist is special there
        p = mock.patch.object(sources.sonopaths, "SCHEDULER", "windows")
        p.start()
        self.addCleanup(p.stop)
        with mock.patch.object(users, "owner", return_value={"sources": [{"id": "gym", "role": "gym"}]}):
            self.assertEqual(sources.owner_sync_roles(), ["gym"])
        with mock.patch.object(users, "owner", return_value=users._normalise({"uid": "u1"}, True)):
            self.assertEqual(sources.owner_sync_roles(), ["main", "gym"])          # unreadable users.json: today's behaviour

    def test_add_asks_first_and_owner_youtube_uses_cookies(self):
        q = mydash.add_source("u7", "youtube", YT, "Gym", dry=True)
        self.assertIn("Add 'Gym'", q)
        self.assertEqual(len(self.rec("u7")["sources"]), 1)
        fake = types.SimpleNamespace(mirror_name=lambda uid, n, *args: "YouTube - " + n, PLATFORMS={"youtube": object},
                                     meta=lambda u, s: {}, membership=lambda u, s: [], _on_disk=lambda v: False)
        import sonopaths
        with mock.patch.object(mydash, "_srcmod", return_value=fake), mock.patch.object(sonopaths, "LIB", self.tmp):
            self.assertIn("cookies", mydash.add_source("u1", "youtube", YT, "Road trip", dry=True))
            mydash.add_source("u1", "youtube", YT, "Road trip")
        new = self.rec("u1")["sources"][-1]
        self.assertEqual((new["role"], new["cookies"]), ("extra", True))


class ServerAsksFirstTest(HomeServerTest):
    def test_source_add_and_remove_need_confirmed(self):
        ck, _ = self.login("lis")
        st, d, _ = self.call("POST", "/api/home/source/add", {"platform": "youtube", "link": YT, "name": "New"}, cookie=ck)
        self.assertEqual((st, d["ok"]), (200, False))
        self.assertIn("Add 'New'", d["confirm"])
        self.assertEqual(len(self.rec("u7")["sources"]), 1)
        st, d, _ = self.call("POST", "/api/home/source/add", {"platform": "youtube", "link": YT, "name": "New", "confirmed": True}, cookie=ck)
        self.assertTrue(d["ok"])
        sid = self.rec("u7")["sources"][-1]["id"]
        st, d, _ = self.call("POST", "/api/home/source/remove", {"id": sid}, cookie=ck)
        self.assertIn("confirm", d)
        st, d, _ = self.call("POST", "/api/home/source/remove", {"id": sid, "confirmed": True}, cookie=ck)
        self.assertTrue(d["ok"])
        self.assertEqual(len(self.rec("u7")["sources"]), 1)


class GenreAndBoxTest(HomeServerTest):
    def setUp(self):
        super().setUp()
        self._m.pop(2).stop()           # the base class's plain Subsonic.call mock: these tests check who calls, so autospec

    def test_genres_and_genre_songs_as_the_listener(self):
        calls = []

        def fake(sub, view, **kw):
            calls.append((sub.user["username"], view, kw))
            if view == "getGenres.view":
                return {"genres": {"genre": [{"value": "Rock", "songCount": 3}, {"value": "Jazz", "songCount": 9},
                                             {"value": "Empty", "songCount": 0}]}}
            return {"songsByGenre": {"song": [{"id": "s1", "title": "T", "artist": "A", "genre": "Jazz"}]}}
        ck, _ = self.login("lis")
        with mock.patch.object(ndclient.Subsonic, "call", autospec=True, side_effect=fake):
            st, d, _ = self.call("GET", "/api/genres", cookie=ck)
            self.assertEqual([g["genre"] for g in d["genres"]], ["Jazz", "Rock"])
            st, d, _ = self.call("GET", "/api/search/genre?g=Jazz&offset=50", cookie=ck)
        self.assertEqual(d["songs"][0]["id"], "s1")
        self.assertEqual(calls[-1], ("lis", "getSongsByGenre.view", {"genre": "Jazz", "count": 50, "offset": 50}))
        self.assertEqual(self.call("GET", "/api/genres")[0], 401)

    def test_box_delete_only_own_box_lists(self):
        lists = {"p1": {"id": "p1", "name": "[Box] Mine", "owner": "lis"}, "p2": {"id": "p2", "name": "[Box] Theirs", "owner": "lis2"},
                 "p3": {"id": "p3", "name": "Daily Mix 1", "owner": "lis"}}
        deleted = []

        def fake(sub, view, **kw):
            if view == "getPlaylist.view":
                return {"playlist": lists[kw["id"]]}
            if view == "deletePlaylist.view":
                deleted.append((sub.user["username"], kw["id"])); return {}
            return {"playlists": {"playlist": list(lists.values())}}
        user = dict(USER, salt="s", token="t")
        with mock.patch.object(ndclient.Subsonic, "call", autospec=True, side_effect=fake):
            self.assertEqual([x["id"] for x in boxweb.own_lists(user)], ["p1"])
            for bad in ("p2", "p3", "../x"):
                with self.assertRaises(ValueError):
                    boxweb.delete_list(user, bad)
            self.assertEqual(boxweb.delete_list(user, "p1"), "[Box] Mine")
        self.assertEqual(deleted, [("lis", "p1")])


# These classes reuse HomeTemp / HomeServerTest for their set-up only; their own tests run in tests.test_mydash.
for _cls in (AdminProxyTest, ServerAsksFirstTest, GenreAndBoxTest, MyMusicNumbersTest, OwnerSourcesTest):
    for _base in (HomeServerTest, HomeTemp):
        for _name in dir(_base):
            if _name.startswith("test") and _name not in _cls.__dict__ and _name not in {
                    k for c in _cls.__mro__ if c not in (HomeServerTest, HomeTemp) for k in c.__dict__}:
                setattr(_cls, _name, None)
del HomeServerTest, HomeTemp


if __name__ == "__main__":
    unittest.main()
