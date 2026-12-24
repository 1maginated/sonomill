"""Roadmap 42d step 2 (19 Dec 2026): the "Daily - ListenBrainz" list (sonomill/listening/lb_list.py, written by
daily-mixes.py). The songs of the playlists ListenBrainz made for a listener that are in their library, Daily Jams first;
gone when they disconnect, set Taste sources to Off, or too few of the songs are here.
    python -m unittest tests.test_lb_list -v
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sonomill.listening import lb_list  # noqa: E402
from sonomill.listening import taste_sources as TS  # noqa: E402

NOW = 1_800_000_000.0


def lb_data(picks):
    return {"user": "ana", "fetched_at": NOW, "recent": [], "loved": [], "picks": picks, "lists": []}


PICKS = ([{"artist": "Tide", "title": "Blue Hour", "list": "weekly-jams"},
          {"artist": "Far Band", "title": "New Wave", "list": "weekly-exploration"}]
         + [{"artist": "Moth & Co", "title": "Song %d (Remastered 2011)" % i, "list": "daily-jams"} for i in range(5)]
         + [{"artist": "Stranger", "title": "Not Owned", "list": "weekly-jams"},
            {"artist": "Tide", "title": "Blue Hour", "list": "weekly-exploration"}])     # the same song twice

NAMES = {"FULL PLAYLIST V2/blue.mp3": ("Tide", "Blue Hour"),
         "FULL PLAYLIST V2/wave.mp3": ("Far Band", "New Wave"),
         "FULL PLAYLIST V2/other.mp3": ("Tide", "Low Tide")}
NAMES.update({"FULL PLAYLIST V2/moth%d.mp3" % i: ("Moth", "Song %d" % i) for i in range(5)})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.on = True
        for m in (mock.patch.object(TS, "folder", lambda uid=None: self.tmp / (uid or "u1")),
                  mock.patch.object(TS, "allowed", lambda source, cfg=None: self.on)):
            m.start()
            self.addCleanup(m.stop)

    def connect(self, uid="u2", picks=PICKS):
        TS.connect(uid, "listenbrainz", "ana", now=NOW - 10)
        TS.update(uid, "listenbrainz", now=NOW, fetch=lambda n, now, key: lb_data(picks))


class Plan(Base):
    def test_matches_in_order_daily_jams_first(self):
        self.connect()
        kind, rels = lb_list.plan("u2", NAMES)
        self.assertEqual(kind, "list")
        # Daily Jams (Moth, matched despite "& Co" and "(Remastered 2011)"), then Weekly Jams, then Exploration; each once
        self.assertEqual(rels, ["FULL PLAYLIST V2/moth%d.mp3" % i for i in range(5)]
                         + ["FULL PLAYLIST V2/blue.mp3", "FULL PLAYLIST V2/wave.mp3"])

    def test_off_when_not_connected_switched_off_or_level_off(self):
        calls = []
        self.assertEqual(lb_list.plan("u2", lambda: calls.append(1) or NAMES), ("off", []))
        self.assertEqual(calls, [], "no database read for a listener without ListenBrainz")
        self.connect()
        self.on = False
        self.assertEqual(lb_list.plan("u2", NAMES), ("off", []))
        self.on = True
        TS.set_level("u2", "off")
        self.assertEqual(lb_list.plan("u2", NAMES), ("off", []))
        TS.set_level("u2", "little")
        TS.disconnect("u2", "listenbrainz")
        self.assertEqual(lb_list.plan("u2", NAMES), ("off", []))

    def test_wait_before_first_fetch(self):
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        self.assertEqual(lb_list.state("u2")[0], "wait")
        self.assertEqual(lb_list.plan("u2", NAMES), ("wait", []))

    def test_too_few_songs_here(self):
        self.connect(picks=PICKS[:2])
        self.assertEqual(lb_list.plan("u2", NAMES), ("off", []))

    def test_copies_use_first_path_and_cap(self):
        names = {"b/x.mp3": ("A", "T"), "a/x.flac": ("A", "T")}
        self.assertEqual(lb_list.match([("A", "T")], names), ["a/x.flac"])
        many = {"s%03d.mp3" % i: ("A", "T%d" % i) for i in range(150)}
        self.assertEqual(len(lb_list.match([("A", "T%d" % i) for i in range(150)], many)), lb_list.MAX_SONGS)


class LibraryNames(unittest.TestCase):
    def test_reads_artist_title_by_song_key(self):
        con = sqlite3.connect(":memory:")
        con.execute("create table media_file (id text, path text, artist text, title text, missing int, library_id int)")
        con.executemany("insert into media_file values (?,?,?,?,?,?)", [
            ("1", "FULL PLAYLIST V2/aaa.mp3", "Tide", "Blue Hour", 0, 1),
            ("2", "FULL PLAYLIST V2/gone.mp3", "Gone", "Song", 1, 1),
            ("3", "other\\bbb.mp3", "Moth", "Song 1", 0, 1)])
        from sonomill.core import ndread
        with mock.patch.object(ndread, "lib_sql", lambda alias="", uid=None, con=None, own_only=False: (" library_id in (?) ", [1])):
            out = lb_list.library_names(["FULL PLAYLIST V2/aaa.mp3", "FULL PLAYLIST V2/gone.mp3", "Discovery/bbb.mp3"],
                                        lambda p: Path(p).stem, uid="u2", con=con)
        self.assertEqual(out, {"FULL PLAYLIST V2/aaa.mp3": ("Tide", "Blue Hour"), "Discovery/bbb.mp3": ("Moth", "Song 1")})


class DailyMixes(unittest.TestCase):
    """Runs the real daily-mixes.py on a temporary library and Navidrome database."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nd-writepath-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.nav, self.music = self.tmp / "nav", self.tmp / "music"
        self.lib = self.music / "library"
        main = self.lib / "FULL PLAYLIST V2"
        main.mkdir(parents=True)
        (self.nav / "digest").mkdir(parents=True)
        cache, rows = {}, []
        for i in range(30):
            f = main / ("song%07d.mp3" % i)
            f.write_bytes(b"\0" * (100 + i))
            st = f.stat()
            cache["FULL PLAYLIST V2/" + f.name] = [int(st.st_mtime), st.st_size, ["Phonk"]]
            rows.append((str(i), "/music/FULL PLAYLIST V2/" + f.name, "Artist %d" % i, "Title %d" % i, 0, 1))
        (self.tmp / "cache.json").write_text(json.dumps(cache), encoding="utf-8")
        nd = self.tmp / "nd"
        nd.mkdir()
        con = sqlite3.connect(str(nd / "navidrome.db"))
        con.execute("create table library (id int, path text)")
        con.execute("insert into library values (1, '/music')")
        con.execute("create table media_file (id text, path text, artist text, title text, missing int, library_id int)")
        con.executemany("insert into media_file values (?,?,?,?,?,?)", rows)
        con.commit()
        con.close()
        self.ndb = nd / "navidrome.db"
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"nav": str(self.nav), "music": str(self.music), "library": str(self.lib),
                                        "nd_data": str(nd), "ndb": str(self.ndb),
                                        "mixes": {"genre_mixes": [{"name": "Daily - Phonk", "genres": ["Phonk"]}]}}),
                            encoding="utf-8")
        self.taste = self.nav / "digest" / "taste"
        self.list = self.lib / "Daily - ListenBrainz.m3u8"

    def connect(self, picks, fetched=NOW):
        self.taste.mkdir(parents=True, exist_ok=True)
        (self.taste / "sources.json").write_text(json.dumps(
            {"level": "little", "sources": {"listenbrainz": {"user": "ana", "connected_at": NOW}}}), encoding="utf-8")
        (self.taste / "listenbrainz.json").write_text(json.dumps(lb_data(picks) | {"fetched_at": fetched}), encoding="utf-8")

    def run_mixes(self):
        env = dict(os.environ, SONO_CONFIG=str(self.cfg), SONO_NAV=str(self.nav), SONO_MUSIC=str(self.music),
                   SONO_LIB=str(self.lib), SONO_NDB=str(self.ndb), DISCOVERY="0", LOCALAPPDATA=str(self.tmp / "cache"),
                   PYTHONPATH=os.pathsep.join([str(ROOT)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])))
        env.pop("SONO_UID", None)
        r = subprocess.run([sys.executable, "-m", "sonomill.mixes.daily", "--library", str(self.lib),
                            "--state", str(self.tmp / "state.json"), "--cache", str(self.tmp / "cache.json"),
                            "--audio", str(self.tmp / "none.jsonl"), "--no-nsp", "--today", "2026-12-19"],
                           env=env, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return r.stdout

    def songs(self):
        return [l for l in self.list.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]

    def test_list_written_then_removed_on_disconnect(self):
        self.run_mixes()
        self.assertFalse(self.list.exists(), "no list without ListenBrainz")
        picks = ([{"artist": "Artist %d" % i, "title": "Title %d" % i, "list": "weekly-jams"} for i in (3, 1, 7)]
                 + [{"artist": "Artist %d" % i, "title": "Title %d" % i, "list": "daily-jams"} for i in (9, 2)]
                 + [{"artist": "Not", "title": "Here", "list": "daily-jams"}])
        self.connect(picks)
        out = self.run_mixes()
        self.assertIn("Daily - ListenBrainz: 5 songs", out)
        self.assertEqual(self.songs(), ["FULL PLAYLIST V2/song%07d.mp3" % i for i in (9, 2, 3, 1, 7)])
        self.assertIn("#PLAYLIST:Daily - ListenBrainz", self.list.read_text(encoding="utf-8"))
        # the next 8-minute run, same picks and day: nothing new to print
        self.assertNotIn("ListenBrainz", self.run_mixes())
        (self.taste / "sources.json").write_text(json.dumps({"level": "little", "sources": {}}), encoding="utf-8")
        self.assertIn("Daily - ListenBrainz: removed", self.run_mixes())
        self.assertFalse(self.list.exists())

    def test_waits_for_first_fetch(self):
        self.list.write_text("#EXTM3U\n#PLAYLIST:Daily - ListenBrainz\nFULL PLAYLIST V2/song0000001.mp3\n", encoding="utf-8")
        self.connect([], fetched=None)
        self.run_mixes()
        self.assertTrue(self.list.exists(), "a list is never removed before the first fetch has finished")


if __name__ == "__main__":
    unittest.main()
