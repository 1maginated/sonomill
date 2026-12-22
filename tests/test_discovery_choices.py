r"""Keep / Not for me on Discovery picks (20 Dec 2026, roadmap item 68). Temporary folders only; no music file, state file
or database is touched.
  - choices.py: a choice is saved only for the listener's own trial songs, "none" takes it back, settled ones drop off;
  - the weekly judge settles a choice before any play count, and notes it on the track;
  - the next plan: a kept pick becomes a seed, a dropped pick's seed gives fewer picks and its artist is held back;
  - the listener page: a dropped pick leaves the card at once, Play serves only the listener's own trial file.
"""
import datetime as dt, json, os, shutil, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sonomill.mixes  # noqa: E402
from sonomill.discovery import choices  # noqa: E402
from sonomill.discovery import engine as eng  # noqa: E402

A, B, C = "aaaaaaaaaa1", "bbbbbbbbbb2", "ccccccccccc"
TZ = dt.timezone(dt.timedelta(hours=-4))


def write_state(d, tracks):
    d.mkdir(parents=True, exist_ok=True)
    (d / "state.json").write_text(json.dumps({"tracks": tracks}), encoding="utf-8")


class Choose(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="disc-choice-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        write_state(self.d, {A: {"status": "trial", "title": "Song A"}, B: {"status": "trial", "title": "Song B"},
                             C: {"status": "kept", "title": "Song C"}})

    def test_keep_drop_and_take_back(self):
        self.assertIn("for good", choices.choose(self.d, A, "keep", now=1))
        self.assertIn("gone from your lists", choices.choose(self.d, B, "drop", now=2))
        self.assertEqual(choices.pending(self.d), {A: "keep", B: "drop"})
        self.assertEqual(choices.dropped(self.d), {B})
        self.assertIn("back on trial", choices.choose(self.d, B, "none"))
        self.assertEqual(choices.pending(self.d), {A: "keep"})
        self.assertEqual(choices.dropped(self.d), set())

    def test_only_own_trial_songs(self):
        for vid in (C, "zzzzzzzzzzz", "../../etc", ""):
            with self.assertRaises(ValueError):
                choices.choose(self.d, vid, "keep")
        with self.assertRaises(ValueError):
            choices.choose(self.d, A, "delete")
        self.assertFalse((self.d / choices.FILE).exists())

    def test_settled_choices_stop_counting_and_drop_off(self):
        choices.choose(self.d, A, "drop")
        write_state(self.d, {A: {"status": "removed"}, B: {"status": "trial", "title": "Song B"}})
        self.assertEqual(choices.pending(self.d), {})            # the judge settled it
        choices.choose(self.d, B, "keep")
        self.assertEqual(set(choices.read(self.d)), {B})         # the old one is no longer kept in the file

    def test_unreadable_file_is_no_choice(self):
        (self.d / choices.FILE).write_text("{not json", encoding="utf-8")
        self.assertEqual(choices.pending(self.d), {})
        self.assertEqual(choices.dropped(self.d), set())


class DaysLeft(unittest.TestCase):
    def test_counts_calendar_days_and_rollover(self):
        now = dt.datetime(2026, 12, 20, 9, 0, tzinfo=TZ)
        t = {"added": "2026-12-14T03:05:00-04:00"}
        self.assertEqual(choices.days_left(t, now, 14), 8)
        self.assertEqual(choices.days_left(dict(t, rollover=True), now, 14), 15)
        self.assertEqual(choices.days_left({"added": "2026-11-01T03:05:00-04:00"}, now, 14), 0)
        self.assertIsNone(choices.days_left({}, now, 14))


class PlanSignals(unittest.TestCase):
    def test_recent_choices_only(self):
        now = dt.datetime(2026, 12, 20, tzinfo=TZ)
        recent, old = "2026-12-14T03:05:00-04:00", "2026-09-01T03:05:00-04:00"
        tracks = {
            A: {"choice": "keep", "decided": recent},
            C: {"choice": "keep", "decided": "2026-12-07T03:05:00-04:00"},
            B: {"choice": "drop", "decided": recent, "seed": "seed0000001", "artist": "Loud Band"},
            "ddddddddddd": {"choice": "drop", "decided": recent, "seed": "seed0000001", "artist": "Other"},
            "eeeeeeeeeee": {"choice": "drop", "decided": old, "seed": "seed0000002", "artist": "Old Band"},
            "fffffffffff": {"status": "kept", "decided": recent},          # kept by plays, not by a choice
        }
        s = choices.plan_signals(tracks, now)
        self.assertEqual(s["kept"], [A, C])                                # newest first
        self.assertEqual(s["seed_drops"], {"seed0000001": 2})
        self.assertEqual(s["artists"], {"Loud Band", "Other"})


class Judge(unittest.TestCase):
    def make(self, choice_map):
        e = eng.DiscoveryEngine.__new__(eng.DiscoveryEngine)
        e.now = dt.datetime(2026, 12, 20, tzinfo=TZ)
        e.state = {"tracks": {A: {"status": "trial", "added": "2026-12-14T00:00:00-04:00", "artist": "a", "title": "t"}}}
        e.choices = choice_map
        return e

    def test_choice_comes_before_any_score(self):
        boom = mock.patch.object(eng.DiscoveryEngine, "get_signals", side_effect=AssertionError("signals read"))
        with boom:
            self.assertEqual(self.make({A: "keep"}).judge(A), ("kept", "Kept by you"))
            self.assertEqual(self.make({A: "drop"}).judge(A), ("removed", "Not for you"))

    def test_no_choice_is_judged_as_before(self):
        e = self.make({})
        with mock.patch.object(eng.DiscoveryEngine, "get_signals", return_value={"scrobbles": 0, "days": set(), "starred": True, "skips": 0}):
            self.assertEqual(e.judge(A), ("kept", "Starred by user"))


class SeedLadder(unittest.TestCase):
    def test_kept_picks_seed_after_plays(self):
        radio = types.SimpleNamespace(read_plays=lambda uid=None: [], pick_seeds=lambda plays, now: ([("pppppppppp1", 2.0)], [], 0))
        with mock.patch.object(sonomill.mixes, "radio", radio, create=True), \
             mock.patch.object(eng, "_starred_ids", return_value=["sssssssssss"]), \
             mock.patch.object(eng, "_playlist_adds", return_value=[]):
            got = eng.seed_ladder(0, n=5, kept=[A, "not-an-id"])
        self.assertEqual([(v, r) for v, _w, r in got], [("pppppppppp1", "plays"), (A, "kept"), ("sssssssssss", "stars")])


class ListenerPage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="disc-page-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        import users
        from sonoweb import mydash
        self.mydash = mydash
        self.state = self.tmp / "state" / "u7"
        added = (dt.date.today() - dt.timedelta(days=2)).isoformat() + "T03:05:00"
        write_state(self.state / "discovery", {
            A: {"status": "trial", "artist": "Art A", "title": "Song A", "added": added},
            B: {"status": "trial", "artist": "Art B", "title": "Song B", "added": added},
            C: {"status": "kept", "artist": "Art C", "title": "Song C"}})
        self.trials = self.tmp / "trials"
        self.trials.mkdir()
        (self.trials / (A + ".mp3")).write_bytes(b"ID3")
        rec = {"uid": "u7", "features": {"discovery": True}, "budgets": {"trial_per_week": 10, "trial_days": 14}}
        for p in (mock.patch.object(users, "state_dir", side_effect=lambda uid=None: self.tmp / "state" / uid),
                  mock.patch.object(users, "trial_dir", side_effect=lambda uid=None: self.trials),
                  mock.patch.object(users, "get", side_effect=lambda uid: rec)):
            p.start()
            self.addCleanup(p.stop)

    def test_dropped_pick_leaves_the_card_kept_pick_shows(self):
        self.mydash.discovery_choose("u7", B, "drop")
        self.mydash.discovery_choose("u7", A, "keep")
        d = self.mydash.discovery("u7")
        self.assertEqual([(p["id"], p["kept"], p["days_left"]) for p in d["picks"]], [(A, True, 12)])
        self.assertEqual(d["trial_days"], 14)

    def test_play_serves_only_own_trial_file(self):
        self.assertEqual(self.mydash.discovery_file("u7", A), str((self.trials / (A + ".mp3")).resolve()))   # Windows: long path
        with self.assertRaises(ValueError):
            self.mydash.discovery_file("u7", B)          # on trial, but not downloaded yet
        for vid in (C, "../../../x", "zzzzzzzzzzz"):
            with self.assertRaises(ValueError):
                self.mydash.discovery_file("u7", vid)


if __name__ == "__main__":
    unittest.main()
