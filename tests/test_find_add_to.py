r"""Find page "Add to" (14 Dec 2026, roadmap item 40): add a song on the server to one of your own playlists, a new one or
your liked songs, always with your own Navidrome login (sonoweb/playlistweb.py).
    python -m unittest tests.test_find_add_to -v
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonoweb import ndclient, playlistweb as P  # noqa: E402

USER = {"id": "nd-lis", "username": "lis", "is_admin": False}


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


class FakeSub:
    """Navidrome as one listener sees it."""
    def __init__(self, user, *a, **k):
        self.user = user
        self.calls = FakeSub.calls

    lists = []
    songs = {}
    entries = {}
    calls = []
    down = False

    def playlists(self):
        if FakeSub.down:
            raise ndclient.NDError("navidrome unreachable: OSError")
        return [dict(p) for p in FakeSub.lists]

    def star(self, ids):
        self.calls.append(("star", list(ids)))

    def call(self, view, **kw):
        self.calls.append((view, kw))
        if view == "getSong.view":
            if kw["id"] not in FakeSub.songs:
                raise ndclient.NDError("not found", 70)
            return {"song": FakeSub.songs[kw["id"]]}
        if view == "getPlaylist.view":
            return {"playlist": {"entry": [{"id": i} for i in FakeSub.entries.get(kw["id"], [])]}}
        return {}


class AddTo(unittest.TestCase):
    def setUp(self):
        FakeSub.lists = [{"id": "p1", "name": "Road trip", "owner": "lis", "songCount": 4},
                         {"id": "p2", "name": "Daily Mix 1", "owner": "lis", "songCount": 30},
                         {"id": "p3", "name": "Sonomill - Starter", "owner": "lis", "songCount": 9},
                         {"id": "p4", "name": "[box] rainy", "owner": "lis", "songCount": 9},
                         {"id": "p9", "name": "Their list", "owner": "lis2", "songCount": 2}]
        FakeSub.songs = {"s1": {"id": "s1", "title": "Song One"}}
        FakeSub.entries = {"p1": ["s0"]}
        FakeSub.calls = []
        FakeSub.down = False
        self._m = mock.patch.object(ndclient, "Subsonic", FakeSub)
        self._m.start()
        self.s = {"user": dict(USER)}

    def tearDown(self):
        self._m.stop()

    def test_only_own_hand_made_lists_are_offered(self):
        self.assertEqual(P.mine(self.s, Err)["playlists"], [{"id": "p1", "name": "Road trip", "songs": 4}])

    def test_add_to_own_list(self):
        r = P.add(self.s, {"song": "s1", "playlist": "p1"}, Err)
        self.assertTrue(r["ok"])
        self.assertIn(("updatePlaylist.view", {"playlistId": "p1", "songIdToAdd": "s1"}), FakeSub.calls)

    def test_already_there_is_not_added_twice(self):
        FakeSub.entries["p1"].append("s1")
        r = P.add(self.s, {"song": "s1", "playlist": "p1"}, Err)
        self.assertTrue(r["already"])
        self.assertFalse(any(c[0] == "updatePlaylist.view" for c in FakeSub.calls))

    def test_someone_elses_or_sonomill_list_is_refused(self):
        for pid in ("p9", "p2", "p3", "p4", "nope"):
            with self.assertRaises(Err) as e:
                P.add(self.s, {"song": "s1", "playlist": pid}, Err)
            self.assertEqual(e.exception.code, 403, pid)
        self.assertFalse(any(c[0] == "updatePlaylist.view" for c in FakeSub.calls))

    def test_liked(self):
        P.add(self.s, {"song": "s1", "playlist": "liked"}, Err)
        self.assertIn(("star", ["s1"]), FakeSub.calls)

    def test_song_outside_their_library(self):
        with self.assertRaises(Err) as e:
            P.add(self.s, {"song": "zz", "playlist": "p1"}, Err)
        self.assertEqual(e.exception.code, 404)

    def test_bad_ids_never_reach_navidrome(self):
        for body in ({"song": "../x", "playlist": "p1"}, {"song": "s1", "playlist": "p1&x=1"}, {"song": "", "playlist": "p1"}):
            with self.assertRaises(Err):
                P.add(self.s, body, Err)
        self.assertEqual(FakeSub.calls, [])

    def test_new_playlist(self):
        r = P.new(self.s, {"song": "s1", "name": "  Late   night "}, Err)
        self.assertTrue(r["ok"])
        self.assertIn(("createPlaylist.view", {"name": "Late night", "songId": "s1"}), FakeSub.calls)

    def test_new_playlist_names(self):
        for name, code in (("", 400), ("x" * 61, 400), ("Daily Mix 9", 400), ("Sonomill - mine", 400), ("[box] x", 400),
                           ("road TRIP", 409)):
            with self.assertRaises(Err) as e:
                P.new(self.s, {"song": "s1", "name": name}, Err)
            self.assertEqual(e.exception.code, code, name)
        self.assertFalse(any(c[0] == "createPlaylist.view" for c in FakeSub.calls))

    def test_server_down(self):
        FakeSub.down = True
        with self.assertRaises(Err) as e:
            P.mine(self.s, Err)
        self.assertEqual(e.exception.code, 503)


class Routes(unittest.TestCase):
    """The routes need a session and the X-Sonomill header like every other POST."""

    def setUp(self):
        import threading
        from http.server import ThreadingHTTPServer
        from sonoweb import server
        self.server = server
        server.SESSIONS.clear()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_address[1]
        self._m = [mock.patch.object(ndclient, "Subsonic", FakeSub), mock.patch.object(server, "uid_for", return_value="u7")]
        for m in self._m:
            m.start()
        FakeSub.lists = [{"id": "p1", "name": "Road trip", "owner": "lis", "songCount": 4}]
        FakeSub.songs = {"s1": {"id": "s1", "title": "Song One"}}
        FakeSub.entries, FakeSub.calls, FakeSub.down = {}, [], False

    def tearDown(self):
        for m in self._m:
            m.stop()
        self.httpd.shutdown(); self.httpd.server_close()

    def call(self, method, path, body=None, cookie=None, header=True):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json"}
        if header:
            h["X-Sonomill"] = "1"
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse(); d = r.read(); c.close()
        return r.status, (json.loads(d) if d else {})

    def test_session_and_header(self):
        self.assertEqual(self.call("GET", "/sonomill/api/playlists/mine")[0], 401)
        self.assertEqual(self.call("POST", "/sonomill/api/playlists/add", {"song": "s1", "playlist": "p1"})[0], 401)
        sid = self.server.new_session(dict(USER, salt="s", token="t"))
        ck = "sonomill_sid=" + sid
        self.assertEqual(self.call("POST", "/sonomill/api/playlists/add", {"song": "s1", "playlist": "p1"}, ck, header=False)[0], 403)
        st, d = self.call("GET", "/sonomill/api/playlists/mine", cookie=ck)
        self.assertEqual((st, [p["id"] for p in d["playlists"]]), (200, ["p1"]))
        st, d = self.call("POST", "/sonomill/api/playlists/add", {"song": "s1", "playlist": "p1"}, ck)
        self.assertEqual(st, 200, d)
        self.assertIn("Road trip", d["message"])


if __name__ == "__main__":
    unittest.main()
