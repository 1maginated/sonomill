r"""Library > Following, "Get new releases by themselves" (roadmap 53 step 4, 21 Dec 2026): after a check, the releases of
artists set to auto are got without a press (sonomill/ops/release_get.auto_get), through Lidarr when its switch is on.
MusicBrainz, the search, the queue and Lidarr are stand-ins.
    python -m unittest tests.test_follow_auto -v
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

_spec = importlib.util.spec_from_file_location("panel_follow_auto_test", ROOT / "dashboard" / "panels" / "follow_artists.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

A1 = "11111111-1111-1111-1111-111111111111"
A2 = "22222222-2222-2222-2222-222222222222"
R = ["%s-1111-1111-1111-111111111111" % (c * 8) for c in "abcdef"]
T0 = 1797552000
DAY = 86400
OWNER = {"id": "nd1", "username": "milo", "uid": "u1", "is_admin": True}


def write(digest, artists, items):
    (digest / "follows.json").write_text(json.dumps({"artists": artists}), encoding="utf-8")
    (digest / "new-releases.json").write_text(json.dumps({"at": T0, "checked": 1, "failed": [], "items": items}),
                                              encoding="utf-8")


def artist(mbid, name, auto=False):
    a = {"id": mbid, "name": name, "about": "", "since": "2026-12-01", "added": "2026-12-01",
         "types": ["Album", "EP", "Single"], "seen": []}
    if auto:
        a["auto"] = True
    return a


def item(rg, artist_id, title, **kw):
    d = {"rg": rg, "artist": "Nova" if artist_id == A1 else "Other", "artist_id": artist_id, "title": title,
         "type": "Album", "date": "2026-12-18", "found": "2026-12-18", "have": False, "upcoming": False}
    d.update(kw)
    return d


def mb(path, params, max_age=None):
    return {"releases": [{"status": "Official", "date": "2026-12-18", "artist-credit": [{"name": "Nova"}],
                          "media": [{"tracks": [{"title": "Song %s" % params["release-group"][0], "length": 200000,
                                                 "recording": {"id": "r" + params["release-group"][0]}}]}]}]}


def search(q, n):
    return [{"source": "ytm", "ext_id": "AAAAAAAAAAA", "artist": "Nova", "title": q.split("Nova ")[-1], "duration": 200}]


class Clock:
    def __init__(self, t=T0, step=0):
        self.t, self.step = t, step

    def __call__(self):
        self.t += self.step
        return self.t


class SetAuto(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.d = Path(self.td.name)
        write(self.d, [artist(A1, "Nova")], [])

    def test_off_by_default_on_and_off_by_id_or_name(self):
        self.assertNotIn("auto", follow.load(self.d)["artists"][0])
        self.assertTrue(follow.set_auto(A1, True, self.d)["auto"])
        self.assertTrue(follow.load(self.d)["artists"][0]["auto"])
        follow.set_auto("nova", False, self.d)
        self.assertNotIn("auto", follow.load(self.d)["artists"][0])
        self.assertIsNone(follow.set_auto(A2, True, self.d))

    def test_new_follows_start_off(self):
        e = follow.add(mbid=A2, name="Other", digest=self.d, mb=lambda *a, **k: {}, clock=lambda: T0)
        self.assertNotIn("auto", e)


class AutoGet(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.d = Path(self.td.name)
        self.filed = []

    def submit(self, user, it):
        self.filed.append(it["title"])
        return True, {"state": "queued"}

    def run_auto(self, lidarr=None, clock=None, **kw):
        return release_get.auto_get(digest=self.d, mb=mb, search=search, submit=self.submit, user=OWNER, lidarr=lidarr,
                                    clock=clock or Clock(), log=lambda m: None, **kw)

    def items(self):
        return {i["rg"]: i for i in follow.load_report(self.d)["items"]}

    def test_only_auto_artists_releases_that_are_out_and_not_had(self):
        write(self.d, [artist(A1, "Nova", auto=True), artist(A2, "Other")], [
            item(R[0], A1, "Out"), item(R[1], A1, "Soon", upcoming=True), item(R[2], A1, "Have", have=True),
            item(R[3], A2, "Not auto"), item(R[4], A1, "Sent", lidarr={"at": T0, "msg": "x"}),
            item(R[5], A1, "Got", get={"at": T0, "tracks": 1, "requested": 1})])
        lines = self.run_auto()
        self.assertEqual(self.filed, ["Song a"])
        self.assertEqual(len(lines), 1)
        self.assertIn("By itself: Nova - Out", lines[0])
        got = self.items()[R[0]]
        self.assertTrue(got["auto"])
        self.assertEqual(got["get"]["requested"], 1)
        self.assertEqual(self.run_auto(), [])            # never twice
        self.assertEqual(self.filed, ["Song a"])

    def test_nobody_on_auto_does_nothing(self):
        write(self.d, [artist(A1, "Nova")], [item(R[0], A1, "Out")])
        self.assertEqual(self.run_auto(), [])
        self.assertEqual(self.filed, [])
        self.assertNotIn("auto", self.items()[R[0]])

    def test_a_few_per_run_and_the_rest_wait(self):
        write(self.d, [artist(A1, "Nova", auto=True)], [item(r, A1, "T%d" % n) for n, r in enumerate(R)])
        lines = self.run_auto()
        self.assertEqual(len(self.filed), release_get.AUTO_MAX)
        self.assertIn("3 more releases wait", lines[-1])
        self.run_auto()
        self.assertEqual(len(self.filed), 6)

    def test_time_budget_stops_new_releases(self):
        write(self.d, [artist(A1, "Nova", auto=True)], [item(r, A1, "T%d" % n) for n, r in enumerate(R[:3])])
        lines = self.run_auto(clock=Clock(step=60))      # each read of the clock moves a minute
        self.assertLess(len(self.filed), 3)
        self.assertIn("wait for the next check", lines[-1])

    def test_nothing_found_is_tried_again_after_two_days_three_times(self):
        write(self.d, [artist(A1, "Nova", auto=True)], [item(R[0], A1, "Out")])
        none = lambda q, n: []                                                     # noqa: E731
        go = lambda t: release_get.auto_get(digest=self.d, mb=mb, search=none, submit=self.submit, user=OWNER,  # noqa: E731
                                            lidarr=None, clock=Clock(t), log=lambda m: None)
        self.assertEqual(len(go(T0)), 1)
        self.assertEqual(go(T0 + DAY), [])                # too soon
        self.assertEqual(len(go(T0 + 2 * DAY)), 1)
        self.assertEqual(len(go(T0 + 4 * DAY)), 1)
        self.assertEqual(go(T0 + 9 * DAY), [])            # three tries, then it waits for a press
        self.assertEqual(self.items()[R[0]]["auto_tries"], 3)

    def test_lidarr_on_sends_there_instead(self):
        write(self.d, [artist(A1, "Nova", auto=True)], [item(R[0], A1, "Out"), item(R[1], A1, "Two")])
        sent = []
        lines = self.run_auto(lidarr=lambda rg: sent.append(rg) or "Lidarr is looking for it.")
        self.assertEqual(sent, [R[0], R[1]])
        self.assertEqual(self.filed, [])
        self.assertEqual(self.items()[R[0]]["lidarr"]["msg"], "Lidarr is looking for it.")
        self.assertIn("to Lidarr", lines[0])
        self.assertEqual(self.run_auto(lidarr=lambda rg: sent.append(rg)), [])

    def test_lidarr_down_leaves_the_rest(self):
        write(self.d, [artist(A1, "Nova", auto=True)], [item(R[0], A1, "Out"), item(R[1], A1, "Two")])

        def down(rg):
            raise OSError("refused")
        lines = self.run_auto(lidarr=down)
        self.assertEqual(len(lines), 1)
        self.assertIn("didn't take", lines[0])
        self.assertNotIn("lidarr", self.items()[R[0]])

    def test_default_reads_the_lidarr_switch(self):
        with mock.patch("sonomill.ops.lidarr.switch_on", return_value=False):
            self.assertIsNone(release_get._lidarr_default())


class Cli(unittest.TestCase):
    def test_check_then_auto(self):
        rep = {"checked": 1, "failed": [], "items": []}
        with mock.patch.object(follow, "check", return_value=rep), \
                mock.patch.object(release_get, "auto_get", return_value=["By itself: Nova - Out. All 1 song requested."]) as a:
            self.assertEqual(follow.main(["check"]), 0)
        a.assert_called_once_with()

    def test_auto_command(self):
        with mock.patch.object(follow, "set_auto", return_value={"name": "Nova", "auto": True}) as s:
            self.assertEqual(follow.main(["auto", "Nova", "on"]), 0)
        s.assert_called_once_with("Nova", True)
        with mock.patch.object(follow, "set_auto", return_value=None):
            self.assertEqual(follow.main(["auto", "Nobody", "off"]), 1)


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        raise AssertionError("the switch is for one artist and says what it does; it doesn't ask")

    def log(self, m):
        self.logs.append(m)


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        p = mock.patch.object(P.c, "DIGEST", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.td.cleanup)
        write(self.dir, [artist(A1, "Nova")], [])

    def test_switch(self):
        ctx = Ctx()
        self.assertEqual(P.act("auto", {"id": "x", "value": "on"}, ctx)[0], 400)
        self.assertEqual(P.act("auto", {"id": A1, "value": "maybe"}, ctx)[0], 400)
        self.assertEqual(P.act("auto", {"id": A2, "value": "on"}, ctx)[0], 404)
        code, r = P.act("auto", {"id": A1, "value": "on"}, ctx)
        self.assertEqual((code, r["auto"]), (200, True))
        self.assertIn("by themselves", r["message"])
        self.assertTrue(P.get()["data"]["artists"][0]["auto"])
        code, r = P.act("auto", {"id": A1, "value": "off"}, ctx)
        self.assertEqual((code, r["auto"]), (200, False))
        self.assertFalse(P.get()["data"]["artists"][0]["auto"])

    def test_page_has_the_switch(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "following.js").read_text(encoding="utf-8")
        self.assertIn("data-auto", js)
        self.assertIn("Get new releases by themselves", js)


if __name__ == "__main__":
    unittest.main()
