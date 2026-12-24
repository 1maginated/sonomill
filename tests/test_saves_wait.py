r"""Saves wait for a file another program holds (22 Dec 2026: Windows refused one save of the weekly Discovery check, so a
song was moved out and stayed "on trial"). One helper for all of them, and a check that stopped half way is put right.
    python -m unittest tests.test_saves_wait -v
"""
import datetime as dt, json, os, re, shutil, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.core import durable  # noqa: E402
from sonomill.discovery import choices, engine as E  # noqa: E402

A, B, C, D = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd"


class Held:
    """os.replace that is refused the first n times."""
    def __init__(self, n):
        self.n, self.real = n, os.replace

    def __call__(self, a, b):
        if self.n > 0:
            self.n -= 1
            raise PermissionError(13, "Access is denied")
        return self.real(a, b)


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-saves-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.slept, me, real = [], threading.get_ident(), durable.time.sleep
        # only this test's own waits: a background thread of an earlier test (the Worker's reaper sleeps 120 s) shares time.sleep
        p = mock.patch.object(durable.time, "sleep", lambda s: self.slept.append(s) if threading.get_ident() == me else real(s))
        p.start()
        self.addCleanup(p.stop)


class Helper(Folder):
    def test_another_threads_sleep_is_not_counted(self):
        t = threading.Thread(target=lambda: durable.time.sleep(0.001))
        t.start(); t.join()
        self.assertEqual(self.slept, [])

    def test_a_held_file_is_waited_for(self):
        src, dst = self.tmp / "a.tmp", self.tmp / "a.json"
        src.write_text("new"); dst.write_text("old")
        with mock.patch.object(durable, "_waits", lambda: durable.WAITS), mock.patch.object(durable.os, "replace", Held(4)):
            durable.replace_retry(src, dst)
        self.assertEqual(dst.read_text(), "new")
        self.assertEqual(self.slept, list(durable.WAITS[:4]))

    def test_it_gives_up_and_says_so(self):
        with mock.patch.object(durable.os, "replace", Held(99)):
            with self.assertRaises(PermissionError):
                durable.replace_retry(self.tmp / "a", self.tmp / "b")
        self.assertEqual(self.slept, list(durable._waits()))
        self.assertLess(sum(durable.WAITS), 10)

    def test_other_errors_are_not_waited_for(self):
        with self.assertRaises(FileNotFoundError):
            durable.replace_retry(self.tmp / "missing", self.tmp / "b")
        with self.assertRaises(FileNotFoundError):
            durable.read_text_retry(self.tmp / "missing")
        self.assertEqual(self.slept, [])

    def test_every_save_uses_it(self):
        """A plain os.replace in new code would bring the bug back. These few have their own way: the installer's copies, log
        files that are only renamed when they can be, and loops that wait already."""
        own = {"sonomill/home.py": 2, "sonomill/core/durable.py": 1, "sonomill/core/ndread.py": 1,
               "sonomill/listening/digest.py": 1, "sonomill/lyrics/sync.py": 1,
               "sonomill/audio/embed_songs.py": 1, "sonomill/audio/embed_opening.py": 1, "sonomill/audio/talkclass.py": 1,
               "sonomill/mixes/brain_lists.py": 1, "dashboard/panels/talk.py": 1}
        found = {}
        for part in ("sonomill", "dashboard", "sonoweb"):
            for p in (ROOT / part).rglob("*.py"):
                n = len(re.findall(r"^\s*(?:.*; )?(?:os|tmp)\.replace\(", p.read_text(encoding="utf-8"), re.M))
                if n:
                    found[p.relative_to(ROOT).as_posix()] = n
        self.assertEqual({k: v for k, v in found.items() if v > own.get(k, 0)}, {},
                         "save with sonomill.core.durable.replace_retry(tmp, path)")


class HalfDone(Folder):
    def setUp(self):
        super().setUp()
        t = self.tmp
        names = dict(DIGEST_DIR=t / "state", STATE_FILE=t / "state" / "state.json", STATE_LOCK_FILE=t / "state" / "state.lock",
                     TRIAL_DIR=t / "trial", KEEP_DIR=t / "keep", REMOVED_DIR=t / "removed")
        for k, v in names.items():
            p = mock.patch.object(E, k, v)
            p.start()
            self.addCleanup(p.stop)
        for d in ("state", "trial", "keep", "removed"):
            (t / d).mkdir()
        track = lambda n: {"status": "trial", "artist": "Art", "title": "Song " + n, "added": "2026-12-01T03:05:00-04:00"}
        E.STATE_FILE.write_text(json.dumps({"tracks": {A: track("A"), B: track("B")}, "cooldown": [], "weeks": {}}))
        for v in (A, B):
            (t / "trial" / (v + ".mp3")).write_bytes(b"ID3")
        for p in (mock.patch.object(E, "refresh_db_copy", lambda: True), mock.patch.dict(os.environ, {"DISCOVERY": ""}),
                  mock.patch.object(E.DiscoveryEngine, "judge", lambda s, vid: ("removed", "Failed: 0 plays")
                                    if s.state["tracks"][vid]["status"] == "trial" else ("trial", ""))):
            p.start()
            self.addCleanup(p.stop)

    def judge(self, *args):
        with mock.patch.object(sys, "argv", ["discovery.py", "judge", "--now", "2026-12-21T03:05:00-04:00", *args]), \
                mock.patch.object(sys, "stdout", mock.MagicMock()):
            return E.main()

    def state(self):
        return json.loads(E.STATE_FILE.read_text())

    def test_a_short_hold_does_not_stop_the_check(self):
        with mock.patch.object(durable.os, "replace", Held(2)):
            self.judge("--apply")
        self.assertEqual({t["status"] for t in self.state()["tracks"].values()}, {"removed"})

    def test_the_next_check_records_what_a_stopped_one_moved(self):
        with mock.patch.object(durable.os, "replace", Held(99)), self.assertRaises(PermissionError):
            self.judge("--apply")
        self.assertTrue((E.REMOVED_DIR / (A + ".mp3")).exists())
        self.assertEqual(self.state()["tracks"][A]["status"], "trial")        # what the live server was left with
        self.judge("--apply")
        s = self.state()
        self.assertEqual([s["tracks"][v]["status"] for v in (A, B)], ["removed", "removed"])
        self.assertIn("earlier check", s["tracks"][A]["reason"])
        self.assertEqual(sorted(c["video_id"] for c in s["cooldown"]), [A, B])       # neither is suggested again for a year

    def test_a_look_changes_nothing(self):
        shutil.move(E.TRIAL_DIR / (A + ".mp3"), E.REMOVED_DIR / (A + ".mp3"))
        before = E.STATE_FILE.read_text()
        self.judge()
        self.assertEqual(E.STATE_FILE.read_text(), before)

    def test_only_a_song_whose_file_moved_is_settled(self):
        now = dt.datetime(2026, 12, 21, tzinfo=dt.timezone.utc)
        for v, d in ((A, E.KEEP_DIR), (B, E.REMOVED_DIR)):
            (d / (v + ".mp3")).write_bytes(b"ID3")
        (E.TRIAL_DIR / (A + ".mp3")).unlink()                                 # A: kept. B: a copy in both places stays on trial
        state = {"tracks": {A: {"status": "trial"}, B: {"status": "trial"}, C: {"status": "trial"}, D: {"status": "planned"}}}
        self.assertEqual(E.settle_moved(state, now, {A: "keep"}), [A])
        self.assertEqual({v: t["status"] for v, t in state["tracks"].items()},
                         {A: "kept", B: "trial", C: "trial", D: "planned"})
        self.assertEqual(state["tracks"][A]["choice"], "keep")

    def database(self, *paths):
        import sqlite3
        db = self.tmp / "nd.db"
        con = sqlite3.connect(db)
        con.execute("create table media_file (path text, missing int)")
        con.executemany("insert into media_file values (?, ?)", [p[:2] for p in paths])
        con.commit()
        con.close()
        tracks = [(artist, title, None, path) for path, _missing, artist, title in ((tuple(p) + ("", ""))[:4] for p in paths)]
        for where, k, v in ((E, "DB_COPY", db), (E, "LIBRARY_DIR", self.tmp),
                            (E.DiscoveryEngine, "get_library_tracks", lambda engine: tracks)):
            p = mock.patch.object(where, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_a_song_whose_file_was_cleaned_up_ends_its_trial(self):
        """Three trials on the live server had no file since 20 November: each check decided, moved nothing and recorded nothing."""
        (E.KEEP_DIR / (C + ".mp3")).write_bytes(b"ID3")
        for v in (A, B):
            (E.TRIAL_DIR / (v + ".mp3")).unlink()
        (self.tmp / "Albums").mkdir()
        (self.tmp / "Albums" / (B + ".mp3")).write_bytes(b"ID3")
        self.database(("trial/%s.mp3" % A, 0), ("Albums/%s.mp3" % B, 0), ("keep/%s.mp3" % C, 0, "Else", "Other"))   # A: Navidrome hasn't noticed yet
        self.judge("--apply")
        s = self.state()
        self.assertEqual([s["tracks"][v]["status"] for v in (A, B)], ["removed", "kept"])
        self.assertIn("isn't in your library", s["tracks"][A]["reason"])
        self.assertIn("another folder", s["tracks"][B]["reason"])
        self.assertEqual([c["video_id"] for c in s["cooldown"]], [A])

    def test_a_song_the_library_has_from_another_video_is_kept(self):
        """The clean-up of 20 November kept the other copy, so "isn't in your library" and a year's wait were both wrong."""
        for v in (A, B):
            (E.TRIAL_DIR / (v + ".mp3")).unlink()
        for v in (C, D):
            (E.KEEP_DIR / (v + ".mp3")).write_bytes(b"ID3")
        state = self.state()
        for v, title in ((A, "Paper Lantern"), (B, "Midnight Drive")):
            state["tracks"][v]["title"] = title
        E.STATE_FILE.write_text(json.dumps(state))
        self.database(("keep/%s.mp3" % C, 0, "Art", "Paper Lantern (Official Video)"),
                      ("keep/%s.mp3" % D, 0, "Art", "Midnight Drive (Slowed)"))
        before = E.STATE_FILE.read_text()
        self.judge()
        self.assertEqual(E.STATE_FILE.read_text(), before)
        self.judge("--apply")
        s = self.state()
        self.assertEqual([s["tracks"][v]["status"] for v in (A, B)], ["kept", "removed"])       # another version is another song
        self.assertIn("another video", s["tracks"][A]["reason"])
        self.assertEqual([c["video_id"] for c in s["cooldown"]], [B])

    def test_the_same_song_on_another_trial_does_not_count(self):
        (E.TRIAL_DIR / (A + ".mp3")).unlink()
        (E.KEEP_DIR / (C + ".mp3")).write_bytes(b"ID3")
        state = self.state()
        state["tracks"][B]["title"] = "Song A"
        E.STATE_FILE.write_text(json.dumps(state))
        self.database(("trial/%s.mp3" % B, 0, "Art", "Song A"), ("keep/%s.mp3" % C, 0, "Else", "Other"))
        self.judge("--apply")
        self.assertEqual(self.state()["tracks"][A]["status"], "removed")

    def test_a_library_that_can_not_be_read_ends_no_trial(self):
        (E.TRIAL_DIR / (A + ".mp3")).unlink()
        (E.KEEP_DIR / (C + ".mp3")).write_bytes(b"ID3")
        self.database(("keep/%s.mp3" % C, 0, "Art", "Song A"))
        with mock.patch.object(E.DiscoveryEngine, "get_library_tracks", side_effect=OSError("busy")):
            self.judge("--apply")
        self.assertEqual(self.state()["tracks"][A]["status"], "trial")

    def test_a_missing_drive_ends_no_trial(self):
        for v in (A, B):
            (E.TRIAL_DIR / (v + ".mp3")).unlink()
        self.database(("x.mp3", 0))
        self.judge("--apply")                                                  # the song folder is empty: the drive isn't there
        self.assertEqual({t["status"] for t in self.state()["tracks"].values()}, {"trial"})
        (E.KEEP_DIR / (C + ".mp3")).write_bytes(b"ID3")
        with mock.patch.object(E, "DB_COPY", self.tmp / "none.db"):
            self.judge("--apply")
        self.assertEqual({t["status"] for t in self.state()["tracks"].values()}, {"trial"})

    def test_a_recorded_playlist_add_is_not_written_again(self):
        now = dt.datetime(2026, 12, 21, tzinfo=dt.timezone.utc)
        self.assertEqual(E.promote_to_main_playlist(A, now), 0)
        first = E.STATE_FILE.read_bytes()
        self.assertEqual(self.state()["tracks"][A]["status"], "kept")
        with mock.patch.object(E, "save_discovery_state", side_effect=AssertionError("written again")):
            self.assertEqual(E.promote_to_main_playlist(A, now + dt.timedelta(minutes=8)), 0)
        self.assertEqual(E.STATE_FILE.read_bytes(), first)

    def test_a_choice_waits_too(self):
        with mock.patch.object(durable.os, "replace", Held(2)):
            choices.choose(E.DIGEST_DIR, A, "keep")
        self.assertEqual(choices.pending(E.DIGEST_DIR), {A: "keep"})


if __name__ == "__main__":
    unittest.main()
