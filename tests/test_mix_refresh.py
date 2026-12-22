r"""Roadmap item 28c (15 Dec 2026): "Refresh now" on a Daily mix. The listener page writes a request (mixrefresh.py),
daily-mixes.py draws that mix again today with today's songs held back, a few times a day at most.
    python -m unittest tests.test_mix_refresh -v
"""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from sonomill.mixes import refresh as MR  # noqa: E402
from sonoweb import mydash, ndclient, playlistweb as P  # noqa: E402
from test_mix_tracklist import Err, FakeSub  # noqa: E402


def ts(y, mo, d, h=12, mi=0):
    return datetime(y, mo, d, h, mi).timestamp()


NOON = ts(2026, 12, 15)


class Requests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = str(Path(self.tmp.name) / "u" / "mix-refresh.json")

    def ask(self, name="Daily - Pop", now=NOON, handled=None):
        return MR.request("u1", name, now=now, p=self.p, handled=handled)

    def test_which_lists(self):
        self.assertTrue(MR.refreshable("Daily - Pop"))
        self.assertTrue(MR.refreshable("Daily - Wild Card"))
        self.assertTrue(MR.refreshable("Daily - Hype"))
        self.assertFalse(MR.refreshable("Daily - Radio"))
        self.assertFalse(MR.refreshable("Daily - Discovery"))
        self.assertFalse(MR.refreshable("Road trip"))

    def test_request_is_saved_and_counted(self):
        ok, msg, left = self.ask()
        self.assertTrue(ok, msg)
        self.assertEqual(left, MR.LIMIT - 1)
        self.assertEqual(MR.pending(p=self.p), {"Daily - Pop": NOON})
        self.assertEqual(MR.left(now=NOON, p=self.p), MR.LIMIT - 1)

    def test_same_mix_twice_while_pending_is_refused_without_counting(self):
        self.ask()
        ok, msg, left = self.ask(now=NOON + 60)
        self.assertFalse(ok)
        self.assertIn("already", msg)
        self.assertEqual(left, MR.LIMIT - 1)

    def test_handled_request_lets_the_same_mix_go_again(self):
        self.ask()
        ok, _m, _l = self.ask(now=NOON + 600, handled={"Daily - Pop": NOON})
        self.assertTrue(ok)

    def test_daily_limit(self):
        for i in range(MR.LIMIT):
            self.assertTrue(self.ask("Daily - Mix %d" % i, now=NOON + i)[0])
        ok, msg, left = self.ask("Daily - Another", now=NOON + 10)
        self.assertFalse(ok)
        self.assertEqual(left, 0)
        self.assertIn("4 AM", msg)

    def test_the_count_starts_again_at_4_am(self):
        for i in range(MR.LIMIT):
            self.ask("Daily - Mix %d" % i, now=ts(2026, 12, 15, 3, 50) + i)       # still the 14th's day
        self.assertEqual(MR.left(now=ts(2026, 12, 15, 3, 59), p=self.p), 0)
        self.assertEqual(MR.left(now=ts(2026, 12, 15, 4, 1), p=self.p), MR.LIMIT)

    def test_radio_refused(self):
        self.assertFalse(self.ask("Daily - Radio")[0])
        self.assertEqual(MR.requests(p=self.p), [])

    def test_old_requests_are_dropped_on_write(self):
        self.ask("Daily - Old", now=NOON - 3 * 86400)
        self.ask("Daily - New", now=NOON)
        self.assertEqual([r["name"] for r in MR.requests(p=self.p)], ["Daily - New"])

    def test_broken_file_reads_as_empty(self):
        Path(self.p).parent.mkdir(parents=True)
        Path(self.p).write_text("{nope", encoding="utf-8")
        self.assertEqual(MR.left(now=NOON, p=self.p), MR.LIMIT)
        self.assertTrue(self.ask()[0])


def load_daily_mixes():
    """daily-mixes.py needs mutagen only to read tags; pick_tracks doesn't, so a stand-in lets this run anywhere."""
    fake = {}
    if "mutagen" not in sys.modules:
        try:
            import mutagen  # noqa: F401
        except ImportError:
            m, id3 = types.ModuleType("mutagen"), types.ModuleType("mutagen.id3")
            id3.ID3 = object
            m.id3 = id3
            fake = {"mutagen": m, "mutagen.id3": id3}
    with mock.patch.dict(sys.modules, fake):
        spec = importlib.util.spec_from_file_location("daily_mixes_for_refresh", ROOT / "sonomill" / "mixes" / "daily.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


class Redraw(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dm = load_daily_mixes()

    def setUp(self):
        self.pool = ["FULL PLAYLIST V2/s%02d.mp3" % i for i in range(30)]
        self.today = date(2026, 12, 15)
        self.state = {"mixes": {}, "history": {}}

    def pick(self, refresh=None, force=False):
        return self.dm.pick_tracks("Daily - Pop", self.pool, 10, 3, self.today, self.state, force, "Daily - Pop",
                                   families={}, refresh=refresh)

    def test_without_a_request_the_day_keeps_its_list(self):
        a = self.pick()[0]
        b, _t, new = self.pick()
        self.assertEqual(a, b)
        self.assertFalse(new)

    def test_a_request_today_draws_new_songs(self):
        first = self.pick()[0]
        second, _t, new = self.pick(refresh={"Daily - Pop": NOON})
        self.assertTrue(new)
        self.assertEqual(len(second), 10)
        self.assertFalse(set(first) & set(second), "today's songs are held back while others are left")
        self.assertEqual(self.state["mixes"]["Daily - Pop"]["refreshes"], 1)
        self.assertEqual(self.state["refreshed"], {"Daily - Pop": NOON})
        self.assertEqual(set(self.state["history"]["Daily - Pop"]["2026-12-15"]), set(first) | set(second))

    def test_the_same_request_is_handled_once(self):
        self.pick()
        second = self.pick(refresh={"Daily - Pop": NOON})[0]
        again, _t, new = self.pick(refresh=MR.pending(handled=self.state["refreshed"], p="/nonexistent"))
        self.assertEqual(second, again)
        self.assertFalse(new)

    def test_a_second_refresh_draws_again(self):
        self.pick()
        b = self.pick(refresh={"Daily - Pop": NOON})[0]
        c = self.pick(refresh={"Daily - Pop": NOON + 900})[0]
        self.assertNotEqual(set(b), set(c))
        self.assertEqual(self.state["mixes"]["Daily - Pop"]["refreshes"], 2)

    def test_a_small_pool_still_fills_the_mix(self):
        self.pool = self.pool[:12]
        self.pick()
        self.assertEqual(len(self.pick(refresh={"Daily - Pop": NOON})[0]), 10)

    def test_yesterdays_request_does_not_redraw_today(self):
        self.pick()
        before = list(self.state["mixes"]["Daily - Pop"]["tracks"])
        tracks, _t, new = self.pick(refresh={"Daily - Pop": ts(2026, 12, 14, 20)})
        self.assertEqual(tracks, before)
        self.assertFalse(new)
        self.assertIn("Daily - Pop", self.state["refreshed"])

    def test_other_mixes_are_untouched(self):
        self.pick()
        before = list(self.state["mixes"]["Daily - Pop"]["tracks"])
        self.assertEqual(self.pick(refresh={"Daily - Rock": NOON})[0], before)


class Kind(unittest.TestCase):
    def test_daily_mixes_count_as_daily(self):
        self.assertEqual(mydash._kind("Daily - Pop"), "daily")
        self.assertEqual(mydash._kind("Daily - Wild Card"), "daily")
        self.assertEqual(mydash._kind("Daily - Discovery"), "discovery")
        self.assertEqual(mydash._kind("Daily Mix 1"), "daily")
        self.assertEqual(mydash._kind("Road trip"), "other")

    def test_copy_of_a_daily_mix_gets_a_name_sonomill_never_remakes(self):
        self.assertEqual(P._kind(P.copy_name("Daily - Pop", today="15 Dec")), "other")


class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = str(Path(self.tmp.name) / "mix-refresh.json")
        FakeSub.lists = [{"id": "dp", "name": "Daily - Pop", "owner": "lis", "songCount": 3},
                         {"id": "dr", "name": "Daily - Radio", "owner": "lis", "songCount": 3},
                         {"id": "p1", "name": "Road trip", "owner": "lis", "songCount": 1}]
        FakeSub.plays = {"dp": [1, 2, 3], "dr": [4, 5, 6], "p1": [1]}
        FakeSub.calls, FakeSub.down = [], False
        patches = [mock.patch.object(ndclient, "Subsonic", FakeSub), mock.patch.object(MR, "path", lambda uid: self.p),
                   mock.patch.object(MR, "handled", lambda uid=None: {})]
        for m in patches:
            m.start()
            self.addCleanup(m.stop)
        self.s = {"user": {"id": "nd-lis", "username": "lis", "is_admin": False, "uid": "u1"}}

    def test_tracks_say_whether_it_can_refresh(self):
        self.assertEqual(P.tracks(self.s, "dp", Err)["refresh"], {"left": MR.LIMIT, "pending": False})
        self.assertIsNone(P.tracks(self.s, "dr", Err)["refresh"])
        self.assertIsNone(P.tracks(self.s, "p1", Err)["refresh"])

    def test_refresh_writes_a_request(self):
        r = P.refresh(self.s, {"playlist": "dp"}, Err)
        self.assertTrue(r["ok"])
        self.assertEqual(r["left"], MR.LIMIT - 1)
        self.assertEqual(json.loads(Path(self.p).read_text(encoding="utf-8"))["requests"][0]["name"], "Daily - Pop")
        self.assertEqual(P.tracks(self.s, "dp", Err)["refresh"]["pending"], True)

    def test_refresh_refuses_other_lists(self):
        for pid in ("dr", "p1"):
            with self.assertRaises(Err) as e:
                P.refresh(self.s, {"playlist": pid}, Err)
            self.assertEqual(e.exception.code, 400)

    def test_refresh_needs_a_listener(self):
        self.s["user"].pop("uid")
        with self.assertRaises(Err):
            P.refresh(self.s, {"playlist": "dp"}, Err)

    def test_limit_answers_429(self):
        for i in range(MR.LIMIT):
            MR.request("u1", "Daily - Mix %d" % i, p=self.p)
        with self.assertRaises(Err) as e:
            P.refresh(self.s, {"playlist": "dp"}, Err)
        self.assertEqual(e.exception.code, 429)

    def test_page_has_the_button(self):
        js = (ROOT / "sonoweb/static/mixes.js").read_text(encoding="utf-8")
        self.assertIn("/api/playlists/refresh", js)
        self.assertIn("Refresh now", js)
        srv = (ROOT / "sonoweb/server.py").read_text(encoding="utf-8")
        self.assertIn('"/api/playlists/refresh"', srv)


if __name__ == "__main__":
    unittest.main()
