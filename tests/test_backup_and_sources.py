"""1 Jan 2027: a backup without Navidrome's database says so, and a playlist read that broke off isn't taken as the whole playlist."""
import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from sonomill.core import users
from sonomill.fetch import sources
from sonomill.ops import backup, feedhealth, playlist_sync as P
from tests.test_backup_alerts import BackupTest as _Backup

IDS = ["%011d" % i for i in range(300)]


class NoNavidrome(_Backup):
    """The fake restic of test_backup_alerts, on a server where Navidrome's database can't be found."""
    def test_a_backup_without_navidromes_database_is_a_warning(self):
        (self.nd / "backup" / "navidrome_backup_2026.db").unlink()
        self.assertEqual(backup.run(), 0, "the rest is still saved")
        st = backup.read_status()
        self.assertTrue(st["ok"] and st["no_navidrome"])
        self.assertIn("database wasn't found", st["message"])
        row = backup.health_row()
        self.assertEqual((row["level"], row["sig"]), ("warn", "no-navidrome"))
        self.assertIsNone(feedhealth._own_backup_age_h(), "Navidrome's row must not say its database is in this backup")

    def test_with_the_database_nothing_is_said(self):
        self.assertEqual(backup.run(), 0)
        self.assertFalse(backup.read_status()["no_navidrome"])
        self.assertIsNotNone(feedhealth._own_backup_age_h())


for _name in [n for n in dir(_Backup) if n.startswith("test_")]:          # only the two above run here
    setattr(NoNavidrome, _name, None)
del _Backup


class ReadGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-guard-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for p in (mock.patch.object(sources, "SOURCES_DIR", self.tmp), mock.patch.object(users, "dir", lambda uid: self.tmp / uid)):
            p.start()
            self.addCleanup(p.stop)
        self.assertTrue(self.read(IDS))

    def read(self, ids, **k):
        return sources.accept("u7", "p1", ids, **k)[0]

    def test_two_different_short_reads_of_one_length_are_not_a_repeat(self):
        self.assertFalse(self.read(IDS[:100]))
        self.assertFalse(self.read(IDS[100:200]))
        self.assertEqual(len(sources.membership("u7", "p1")), 300)
        self.assertTrue(self.read(IDS[100:200]))

    def test_a_read_that_broke_off_waits_a_day(self):
        now = [1_800_000_000]
        with mock.patch.object(sources.time, "time", lambda: now[0]):
            self.assertFalse(self.read(IDS[:299], cut=True), "nearly whole, and still without a song")
            now[0] += 8 * 60
            self.assertFalse(self.read(IDS[:299], cut=True), "YouTube stopping at the same place again is no proof")
            now[0] += 86400
            self.assertTrue(self.read(IDS[:299], cut=True), "but it isn't held for good")

    def test_a_broken_read_with_every_song_is_fine(self):
        self.assertTrue(self.read(["newnewnew00"] + IDS, cut=True))

    def test_a_whole_read_ends_the_wait(self):
        self.assertFalse(self.read(IDS[:299], cut=True))
        self.assertTrue(self.read(IDS[:299]))
        self.assertNotIn("held", sources.meta("u7", "p1"))

    def test_youtubes_reader_tells_when_it_ended_with_an_error(self):
        for code in (0, 1):
            r = types.SimpleNamespace(stdout="%s|A\n%s|B\n" % tuple(IDS[:2]), stderr="", returncode=code)
            y = sources.YouTubePlaylist("x")
            with mock.patch.object(sources.subprocess, "run", lambda *a, **k: r):
                self.assertEqual(y.read()[0], IDS[:2])
            self.assertEqual(y.cut_short, bool(code))


class ListNames(unittest.TestCase):
    def test_a_list_keeps_its_name_when_the_one_before_it_is_removed(self):
        tmp = Path(tempfile.mkdtemp(prefix="sono-names-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        srcs = [{"id": "a", "name": "Rock/Pop"}, {"id": "b", "name": "Rock:Pop"}]
        with mock.patch.object(sources.sonopaths, "LIB", tmp), mock.patch.object(users, "dir", lambda uid: tmp / "users" / uid), \
                mock.patch.object(users, "get", lambda uid: {"sources": srcs}):
            was = sources.mirror_name("u9", "Rock:Pop", "b")
            self.assertTrue(was.startswith("Rock_Pop ~"))
            (tmp / "_playlists" / "u9").mkdir(parents=True)
            (tmp / "_playlists" / "u9" / (was + ".m3u8")).write_text("#EXTM3U\n", encoding="utf-8")
            srcs.pop(0)
            self.assertEqual(sources.mirror_name("u9", "Rock:Pop", "b"), was)


class Deezer(unittest.TestCase):
    def read(self, *versions):
        data = [{"id": i, "title": "Song " + v, "title_short": "Song", "title_version": v, "artist": {"name": "Band"}, "duration": 200}
                for i, v in enumerate(versions)]
        return [(t["id"], t["title"]) for t in P.read_deezer("1", get=lambda url: {"data": data}, sleep=lambda s: None)]

    def test_another_recording_keeps_its_version(self):
        self.assertEqual(self.read("(Live)", "(Nova Remix)"), [("deezer:0:v", "Song (Live)"), ("deezer:1:v", "Song (Nova Remix)")])

    def test_the_same_recording_does_not(self):
        same = ("", "(Remastered 2011)", "(Radio Edit)", "(feat. Live Band)", "(Original Mix)")
        self.assertEqual(self.read(*same), [("deezer:%d" % i, "Song") for i in range(len(same))])

    def test_a_live_track_is_matched_to_the_live_song(self):
        row = lambda v, t: {"ext_id": v, "artist": "Band", "title": t, "duration": 200}
        found = [row("studio00000", "Song"), row("live0000000", "Song (Live)")]
        t = {"artist": "Band", "title": "Song (Live)", "duration": 200}
        self.assertEqual(P.best_match(t, lambda q, n: found), "live0000000")

    def test_a_cut_list_says_so(self):
        n = {"matched": 10, "missed": 0, "waiting": 0}
        self.assertIn("only the first 5,000 songs", P.note("deezer", P.MAX_TRACKS, n))
        self.assertNotIn("only the first", P.note("deezer", 40, n))

    def test_two_runs_keep_each_others_matches(self):
        tmp = Path(tempfile.mkdtemp(prefix="sono-cache-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        f = tmp / "m.json"
        P.save_cache(f, {"a": {"v": "1", "at": 10}})
        mine = P.load_cache(f)
        P.save_cache(f, {"a": {"v": "2", "at": 20}, "b": {"v": "3", "at": 20}})          # another run, meanwhile
        mine["c"] = {"v": "4", "at": 15}
        P.save_cache(f, mine)
        self.assertEqual({k: v["v"] for k, v in json.loads(f.read_text(encoding="utf-8")).items()}, {"a": "2", "b": "3", "c": "4"})


if __name__ == "__main__":
    unittest.main()
