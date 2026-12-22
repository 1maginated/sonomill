r"""Library > Following, "Get it" (roadmap 53 step 3, 21 Dec 2026): a listed release's songs come from MusicBrainz, are
found on YouTube Music and filed in the request queue (sonomill/ops/release_get.py). MusicBrainz, the search and the
queue are stand-ins; the panel's background run is a fake process.
    python -m unittest tests.test_follow_get -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import follow, release_get  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_follow_get_test", ROOT / "dashboard" / "panels" / "follow_artists.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

A1 = "11111111-1111-1111-1111-111111111111"
R1 = "aaaaaaaa-1111-1111-1111-111111111111"
R2 = "bbbbbbbb-2222-2222-2222-222222222222"
T0 = 1797552000
OWNER = {"id": "nd1", "username": "milo", "uid": "u1", "is_admin": True}


def report(digest, *items):
    (digest / "new-releases.json").write_text(json.dumps({"at": T0, "checked": 1, "failed": [], "items": list(items)}),
                                              encoding="utf-8")


def item(rg, title, upcoming=False):
    return {"rg": rg, "artist": "Nova", "artist_id": A1, "title": title, "type": "Album", "date": "2026-12-18",
            "found": "2026-12-18", "have": False, "upcoming": upcoming}


def track(rid, title, ms, artist=None):
    t = {"title": title, "length": ms, "recording": {"id": rid, "title": title, "length": ms}}
    if artist:
        t["artist-credit"] = [{"name": artist[0], "joinphrase": " feat. "}, {"name": artist[1]}]
    return t


RELEASES = {"releases": [
    {"id": "late", "status": "Official", "date": "2026-12-20", "artist-credit": [{"name": "Nova"}],
     "media": [{"tracks": [track("x1", "Other", 100000)]}]},
    {"id": "first", "status": "Official", "date": "2026-12-18", "artist-credit": [{"name": "Nova"}],
     "media": [{"tracks": [track("r1", "Glass Rooms", 201000), track("r2", "Night Drive", 185000, ("Nova", "Kai"))]},
               {"tracks": [track("r3", "Lost Track (Remastered 2026)", 150000), track("r1", "Glass Rooms", 201000)]}]},
]}


def mb(path, params, max_age=None):
    assert path == "release" and params["release-group"] == R1
    return RELEASES


def search(q, n):
    rows = {
        "Nova Glass Rooms": [{"source": "ytm", "ext_id": "AAAAAAAAAAA", "artist": "Nova", "title": "Glass Rooms (Live)", "duration": 260},
                             {"source": "ytm", "ext_id": "BBBBBBBBBBB", "artist": "Nova", "title": "Glass Rooms", "duration": 202}],
        "Nova feat. Kai Night Drive": [{"source": "ytm", "ext_id": "CCCCCCCCCCC", "artist": "Nova, Kai", "title": "Night Drive", "duration": 185}],
    }
    return rows.get(q, [])


class Tracks(unittest.TestCase):
    def test_earliest_official_release_in_disc_order_without_repeats(self):
        t = release_get.release_tracks(R1, mb)
        self.assertEqual([x["id"] for x in t], ["r1", "r2", "r3"])
        self.assertEqual(t[1]["artist"], "Nova feat. Kai")
        self.assertEqual(t[0]["artist"], "Nova")
        self.assertEqual(t[0]["duration"], 201)

    def test_musicbrainz_down_and_no_tracks(self):
        self.assertIsNone(release_get.release_tracks(R1, lambda *a, **k: None))
        self.assertEqual(release_get.release_tracks(R1, lambda *a, **k: {"releases": [{"media": []}]}), [])


class Get(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.d = Path(self.td.name)
        report(self.d, item(R1, "Glass Rooms"), item(R2, "Soon", upcoming=True))
        self.filed = []

    def submit(self, user, it):
        self.filed.append((user["uid"], it["ext_id"], it["source"]))
        return True, {"state": "queued", "message": "ok"}

    def run_get(self, rg=R1, **kw):
        return release_get.get(rg, digest=self.d, mb=mb, search=search, submit=kw.pop("submit", self.submit), user=OWNER,
                               clock=lambda: T0, log=lambda m: None, **kw)

    def test_found_songs_go_to_the_queue_as_the_owner_and_the_release_remembers(self):
        res = self.run_get()
        self.assertEqual(self.filed, [("u1", "BBBBBBBBBBB", "ytm"), ("u1", "CCCCCCCCCCC", "ytm")])   # not the live one
        self.assertEqual((res["tracks"], res["requested"], res["missed"]), (3, 2, ["Lost Track (Remastered 2026)"]))
        self.assertIn("2 of 3 songs requested", res["msg"])
        got = {i["rg"]: i for i in follow.load_report(self.d)["items"]}[R1]["get"]
        self.assertEqual((got["requested"], got["tracks"], got["at"]), (2, 3, T0))

    def test_queue_refusal_is_said(self):
        res = self.run_get(submit=lambda u, it: (False, {"message": "Requests are switched off on this server."}))
        self.assertFalse(res["ok"])
        self.assertEqual(res["msg"], "Requests are switched off on this server.")

    def test_not_listed_or_not_out_yet(self):
        with self.assertRaises(ValueError):
            self.run_get(rg="cccccccc-3333-3333-3333-333333333333")
        with self.assertRaises(ValueError):
            self.run_get(rg=R2)
        self.assertEqual(self.filed, [])

    def test_musicbrainz_down_files_nothing(self):
        res = release_get.get(R1, digest=self.d, mb=lambda *a, **k: None, search=search, submit=self.submit, user=OWNER)
        self.assertFalse(res["ok"])
        self.assertEqual(self.filed, [])

    def test_a_failed_search_is_a_miss_not_a_crash(self):
        def boom(q, n):
            raise OSError("down")
        res = release_get.get(R1, digest=self.d, mb=mb, search=boom, submit=self.submit, user=OWNER, log=lambda m: None)
        self.assertEqual(res["requested"], 0)
        self.assertEqual(len(res["missed"]), 3)


class FakeProc:
    def __init__(self, *a, **k):
        self.args, self.done = a[0], False

    def poll(self):
        return 0 if self.done else None


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        raise AssertionError("Get it was pressed for one release; it doesn't ask again")

    def log(self, m):
        self.logs.append(m)


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        for p in (mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(P.subprocess, "Popen", FakeProc)):
            p.start()
            self.addCleanup(p.stop)
        P._job.update(p=None, t=0.0, rg="")
        self.addCleanup(P._job.update, p=None, t=0.0, rg="")
        self.addCleanup(self.td.cleanup)
        report(self.dir, item(R1, "Glass Rooms"), item(R2, "Soon", upcoming=True))

    def test_get_runs_one_release_in_the_background(self):
        ctx = Ctx()
        self.assertEqual(P.act("get", {"rg": "x"}, ctx)[0], 400)
        self.assertEqual(P.act("get", {"rg": R2}, ctx)[0], 400)                # not out yet
        self.assertEqual(P.act("get", {"rg": "cccccccc-3333-3333-3333-333333333333"}, ctx)[0], 404)
        code, r = P.act("get", {"rg": R1}, ctx)
        self.assertEqual(code, 200, r)
        self.assertEqual(P._job["p"].args[1:], ["-m", "sonomill.ops.follow", "get", R1])
        self.assertEqual(P.get()["data"]["getting"], R1)
        self.assertEqual(P.act("get", {"rg": R1}, ctx)[0], 409)
        self.assertEqual(P.act("check", {}, ctx)[0] in (400, 409), True)
        P._job["p"].done = True
        self.assertEqual(P.get()["data"]["getting"], "")

    def test_page_has_the_button(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "following.js").read_text(encoding="utf-8")
        self.assertIn("data-get", js)
        self.assertIn("'get'", js)


class Cli(unittest.TestCase):
    def test_get_command(self):
        with mock.patch.object(release_get, "get", return_value={"ok": True, "msg": "All 3 songs requested."}) as g:
            self.assertEqual(follow.main(["get", R1]), 0)
        g.assert_called_once_with(R1, only=None)


if __name__ == "__main__":
    unittest.main()
