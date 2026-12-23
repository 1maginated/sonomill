"""A new install has no sound data (sonomill/core/sounddata.py). Found 23 Dec 2026: from the first play on, the nightly digest, the
brain and the curator crashed on the empty table, so the nightly job was reported as failed every night. These run the real scripts
against a small made-up Navidrome database, in a temporary folder."""
import json, os, sqlite3, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import _fixtures as F  # noqa: F401  (puts the repo on the import path)
import numpy as np

from sonomill.core import sounddata
from sonomill.discovery import recommend, similar

SCHEMA = """
create table user(id text primary key, user_name text, name text, is_admin bool);
create table library(id integer primary key, name text, path text);
create table user_library(user_id text, library_id integer);
create table media_file(id text primary key, path text, title text, artist text, album text, duration real, lyrics text,
                        missing bool default 0, library_id integer default 1, genre text, created_at text);
create table scrobbles(media_file_id text, user_id text, submission_time integer);
create table annotation(user_id text, item_id text, item_type text, play_count integer, play_date text, rating integer, starred bool);
create table playlist(id text primary key, name text, path text, rules text, song_count integer, owner_id text);
create table playlist_tracks(id integer, playlist_id text, media_file_id text);
insert into user values('nd-me', 'me', 'Me', 1);
insert into library values(1, 'Music', '/music');
insert into user_library values('nd-me', 1);
"""


class Nightly(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        t = Path(self._t.name)
        (t / "nd").mkdir(); (t / "music" / "library" / "Main Playlist").mkdir(parents=True); (t / "dashboard").mkdir()
        (t / "users.json").write_text(json.dumps({"version": 1, "multiuser": False, "users": [
            {"uid": "u1", "display": "Me", "role": "owner", "enabled": True, "nd_user_id": "nd-me", "sources": []}]}), encoding="utf-8")
        con = sqlite3.connect(t / "nd" / "navidrome.db")
        con.executescript(SCHEMA)
        now = time.time()
        for i in range(30):
            con.execute("insert into media_file(id, path, title, artist, duration, lyrics) values(?,?,?,?,200,'[]')",
                        ("nd%d" % i, "Main Playlist/vid%08d.mp3" % i, "Song %d" % i, "Artist %d" % (i % 7)))
            con.execute("insert into scrobbles values(?, 'nd-me', ?)", ("nd%d" % i, int(now - 3600 * (i + 1))))
        con.commit(); con.close()
        self.t = t
        self.env = dict(os.environ, SONO_NAV=str(t), SONO_MUSIC=str(t / "music"), SONO_ND_DATA=str(t / "nd"), SONO_AI=str(t / "ai"),
                        SONO_CONFIG=str(t / "dashboard" / "config.json"), SONO_USERS=str(t / "users.json"), LOCALAPPDATA=str(t),   # its own snapshot
                        PYTHONIOENCODING="utf-8")

    def run_step(self, module, *args):
        return subprocess.run([sys.executable, "-m", module, *args], cwd=F.REPO, env=self.env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=180)

    def test_no_step_of_the_nightly_job_fails(self):
        ok = {s["name"]: s.get("ok_exits") or [0] for j in json.loads(Path(F.REPO, "schedule.default.json").read_text(
            encoding="utf-8"))["jobs"] if j["name"] == "nightly-digest" for s in j["steps"]}
        for step, module, args in (("digest", "sonomill.listening.digest", ()), ("brain", "sonomill.mixes.brain", ("--build",)),
                                   ("curator", "sonomill.discovery.curator", ("--no-llm",))):
            with self.subTest(step):
                r = self.run_step(module, *args)
                self.assertIn(r.returncode, ok[step], r.stdout[-500:] + r.stderr[-1500:])
                self.assertNotIn("Traceback", r.stderr)
        d = json.loads((self.t / "digest" / "digest.json").read_text(encoding="utf-8"))
        self.assertEqual(d["history"]["plays"], 30)          # the rest of the digest is there
        self.assertIn("no song has sound data", d["clusters"]["error"])


class NoVectors(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        p = mock.patch.object(similar, "CACHE", Path(self._t.name))
        p.start(); self.addCleanup(p.stop)

    def test_an_empty_table_is_empty_not_a_crash(self):
        ids, mats = similar.build(list(similar.MODELS))
        self.assertEqual((ids, {m.shape for m in mats.values()}), ([], {(0, 1)}))

    def test_two_models_with_no_song_in_common(self):
        for m, i in zip(similar.MODELS, "ab"):
            np.savez(Path(self._t.name) / ("full-%s.npz" % m), ids=np.array([i]), vecs=np.ones((1, 4), dtype=np.float32))
        self.assertEqual(similar.build(list(similar.MODELS))[0], [])

    def test_the_brain_says_not_ready(self):
        with mock.patch.object(similar, "pick_models", return_value=({m: 0.5 for m in similar.MODELS}, "")):
            with self.assertRaises(recommend.NoHistoryYet):      # what brain.py and curator.py exit 3 on
                recommend.vector_data()


class Wording(unittest.TestCase):
    def setUp(self):
        dash = os.path.join(F.REPO, "dashboard")
        for p in (dash, os.path.join(dash, "panels")):
            if p not in sys.path:
                sys.path.append(p)
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        p = mock.patch("sonopaths.AI", Path(self._t.name))
        p.start(); self.addCleanup(p.stop)

    def make_data(self):
        (Path(self._t.name) / "embed-cache").mkdir()
        (Path(self._t.name) / "embed-cache" / sounddata.FILES[0]).write_bytes(b"x")

    def test_features_that_need_it_say_so_until_it_is_there(self):
        import listeners
        def saying():
            return {r["id"] for r in listeners.feature_rows() if sounddata.WHY in r["help"]}
        self.assertEqual(saying(), set(listeners.NEEDS_SOUND))
        self.assertNotIn("mixes", saying())
        self.make_data()
        self.assertEqual(saying(), set())

    def test_taste_sources_card(self):
        from sonomill.listening import taste_sources
        with mock.patch.object(taste_sources, "load", return_value={"level": "little", "sources": {}}), \
                mock.patch.object(taste_sources, "waiting", return_value={}):
            self.assertFalse(taste_sources.view("u1", {})["steers_mixes"])
            self.make_data()
            self.assertTrue(taste_sources.view("u1", {})["steers_mixes"])

    def test_brain_playlists_card(self):
        import brain_slate
        with mock.patch.object(brain_slate.c, "DIGEST", Path(self._t.name)):
            d = brain_slate.get()
            self.assertEqual(d["status"], "info")
            self.assertIn(sounddata.WHY, d["blocks"][0]["text"])
            self.make_data()
            self.assertEqual(brain_slate.get()["summary"], "no slate yet")


if __name__ == "__main__":
    unittest.main()
