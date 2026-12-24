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
        radio = types.SimpleNamespace(read_plays=lambda uid=None: [], WINDOW_DAYS=14, HALF_LIFE=3.0,
                                      pick_seeds=lambda plays, now, n=None: ([("pppppppppp1", 2.0)], [], 0))
        with mock.patch.object(sonomill.mixes, "radio", radio, create=True), \
             mock.patch.object(eng, "_starred_ids", return_value=["sssssssssss"]), \
             mock.patch.object(eng, "_playlist_adds", return_value=[]), mock.patch.object(eng, "_browser_songs", return_value=[]), \
             mock.patch.object(eng, "taste_groups", return_value={}):
            got = eng.seed_ladder(0, n=5, kept=[A, "not-an-id"])
        self.assertEqual([(v, r) for v, _w, r in got], [("pppppppppp1", "plays"), (A, "kept"), ("sssssssssss", "stars")])


class SettlesAt(unittest.TestCase):
    TUE = dt.datetime(2026, 12, 22, 2, 50, tzinfo=dt.timezone(dt.timedelta(hours=-4)))

    def at(self, now, **job):
        return choices.settles_at(now, dict({"name": "discovery-weekly", "weekly": "mon 03:05"}, **job))

    def test_the_next_weekly_run(self):
        self.assertEqual(self.at(self.TUE).isoformat(), "2026-12-28T03:05:00-04:00")
        self.assertEqual(self.at(self.TUE, weekly="tue 03:05").day, 22)
        self.assertEqual(self.at(self.TUE, weekly="tue 02:00").day, 29)
        self.assertEqual(self.at(self.TUE, weekly="fri,wed 03:05").day, 23)

    def test_no_date_when_there_is_none(self):
        self.assertIsNone(self.at(self.TUE, enabled=False))
        self.assertIsNone(self.at(self.TUE, weekly=None, daily="03:05"))
        self.assertIsNone(choices.settles_at(self.TUE, {}))

    def test_the_shipped_schedule_and_the_admins_change(self):
        from sonomill.ops import scheduler
        tmp = Path(tempfile.mkdtemp(prefix="disc-sched-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.object(scheduler, "USER_FILE", tmp / "schedule.json"):
            self.assertEqual(choices.settles_at(self.TUE).isoformat(), "2026-12-28T03:05:00-04:00")
            (tmp / "schedule.json").write_text(json.dumps({"jobs": {"discovery-weekly": {"weekly": "sat 04:30"}}}), encoding="utf-8")
            self.assertEqual(choices.settles_at(self.TUE).isoformat(), "2026-12-26T04:30:00-04:00")
            (tmp / "schedule.json").write_text(json.dumps({"jobs": {"discovery-weekly": {"daily": "04:30"}}}), encoding="utf-8")
            self.assertIsNone(choices.settles_at(self.TUE))


class ListenerPage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="disc-page-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from sonomill.core import users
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
        self.assertEqual([(p["id"], p["title"], p["hidden"], p["days_left"]) for p in d["dropped"]], [(B, "Song B", True, 12)])
        self.assertGreater(d["settles_at"], dt.datetime.now().timestamp())
        self.mydash.discovery_choose("u7", B, "none")
        back = self.mydash.discovery("u7")
        self.assertEqual(({p["id"] for p in back["picks"]}, back["dropped"]), ({A, B}, []))

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_card_lists_what_can_be_taken_back(self):
        import subprocess
        self.mydash.discovery_choose("u7", B, "drop")
        d = self.mydash.discovery("u7")
        js = (Path(self.mydash.__file__).parent / "static" / "home.js").read_text(encoding="utf-8")
        script = ("const any = () => new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : any(), set: () => true, apply: () => any()});\n"
                  "const window = {}, document = {querySelector: () => null, querySelectorAll: () => [], getElementById: () => null,"
                  " createElement: any(), body: any(), addEventListener() {}};\n"
                  "%s\nconsole.log(window.SonoDiscovery._card(%s));" % (js, json.dumps(d)))

        def node(text):                 # from a file: Windows takes no command line as long as this page's script
            f = self.tmp / "card.js"
            f.write_text(text, encoding="utf-8")
            return subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30, encoding="utf-8")
        out = node(script)
        self.assertEqual(out.returncode, 0, out.stderr)
        picks, gone = out.stdout.split("<details data-dgone>")
        self.assertIn("Song A", picks)
        self.assertNotIn("Song B", picks)
        self.assertIn("Not for me (1)", gone)
        self.assertRegex(gone, r"until the weekly check on \w+")
        self.assertRegex(gone, r'(?s)data-dpick="%s".*data-dchoice="none"' % B)
        self.assertNotIn("Not for me (", node(script.replace('"hidden": true', '"hidden": false')).stdout)

    def test_a_choice_keeps_the_open_lists_and_the_place_on_the_page(self):
        js = (Path(self.mydash.__file__).parent / "static" / "home.js").read_text(encoding="utf-8")
        redraw = js.split("const redraw = ", 1)[1].split("box.addEventListener", 1)[0]
        for part in ("data-dmore", "data-dgone", "el.open = true", "window.scrollTo(x, y)", "preventScroll: true"):
            self.assertIn(part, redraw)

    def test_play_serves_only_own_trial_file(self):
        self.assertEqual(self.mydash.discovery_file("u7", A), str((self.trials / (A + ".mp3")).resolve()))   # Windows: long path
        with self.assertRaises(ValueError):
            self.mydash.discovery_file("u7", B)          # on trial, but not downloaded yet
        for vid in (C, "../../../x", "zzzzzzzzzzz"):
            with self.assertRaises(ValueError):
                self.mydash.discovery_file("u7", vid)

    def test_the_song_navidrome_knows(self):
        """Navidrome's id of a pick, from this listener's own library only, and how long counts as a listen."""
        import sqlite3
        from sonomill.core import ndread
        db = self.tmp / "nd.db"
        with sqlite3.connect(db) as con:
            con.execute("create table media_file (id, path, duration, missing, library_id)")
            con.executemany("insert into media_file values (?,?,?,?,?)", [
                ("other", "trial/%s.mp3" % A, 200, 0, 1), ("mine", "trial/%s.mp3" % A, 200, 0, 7), ("gone", "trial/%s.mp3" % B, 200, 1, 7),
                ("near", "trial/x%s.mp3" % C, 200, 0, 7), ("long", "trial/longlonglon.mp3", 3000, 0, 7)])
        con.close()
        with mock.patch.object(ndread, "connect", lambda *a, **k: sqlite3.connect(db)), mock.patch.object(ndread, "library_ids", lambda *a: [7]):
            self.assertEqual(self.mydash.discovery_song("u7", A), ("mine", 100))
            self.assertEqual(self.mydash.discovery_song("u7", "longlonglon"), ("long", 240))
            self.assertIsNone(self.mydash.discovery_song("u7", B))
            self.assertIsNone(self.mydash.discovery_song("u7", C), "another song whose file name only ends the same")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_only_time_really_heard_counts(self):
        import subprocess
        js = (Path(self.mydash.__file__).parent / "static" / "home.js").read_text(encoding="utf-8")
        fn = "function heard(" + js.split("  function heard(", 1)[1].split("\n  }\n", 1)[0] + "\n}\n"
        f = self.tmp / "heard.js"
        f.write_text(fn + """const run = (ats, length) => { const d = { at: 0, s: 0, wait: 0, told: false }; for (const t of ats) if (heard(d, t, length)) return t; return null; };
const secs = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
console.log(JSON.stringify([run(secs(1, 200), 200), run(secs(1, 900), 900), run([...secs(1, 20), ...secs(150, 200)], 200), run(secs(1, 99), 200), run(secs(1, 50), NaN)]));""", encoding="utf-8")
        out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(out.stdout or "null"), [100, 240, None, None, None], out.stderr)


if __name__ == "__main__":
    unittest.main()
