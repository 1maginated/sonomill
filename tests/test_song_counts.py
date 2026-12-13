r"""Playlist song counts (roadmap item 21, bug 1, 13 Dec 2026).

The listener page showed 0 songs for the owner's main and Gym playlists (the main sync never saved a count) and for any
playlist not read yet, and a listener playlist's count included private and deleted placeholders. Now:
  - sources.accept() stores the playable count as "count" (the full read as "count_all"); the membership keeps every id
  - the main sync (sync.py; sync.ps1 the same way) writes music/owner-playlist-counts.json after every read
  - mydash.sources() takes one count per card from those, and None (not 0) when a playlist was never read
Temporary folders only; no network, no yt-dlp, nothing on the live server.
    python -m unittest tests.test_song_counts -v
"""
import json, os, shutil, sys, tempfile, time, types, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["SONO_SYNC_WAIT"] = "0"

import sources  # noqa: E402
import users  # noqa: E402
from sonoweb import mydash  # noqa: E402

A, B, C, D = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd"


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-counts-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class AcceptCountTest(Tmp):
    def test_count_is_the_playable_number_and_membership_keeps_every_id(self):
        with mock.patch.object(sources, "SOURCES_DIR", self.tmp), \
                mock.patch.object(users, "dir", lambda uid: self.tmp / uid):
            ok, _ = sources.accept("u7", "p1", [A, B, C], playable=2)
            self.assertTrue(ok)
            m = sources.meta("u7", "p1")
            self.assertEqual((m["count"], m["count_all"]), (2, 3))
            self.assertEqual(sources.membership("u7", "p1"), [A, B, C])

    def test_without_playable_the_count_stays_the_read_length(self):
        with mock.patch.object(sources, "SOURCES_DIR", self.tmp), \
                mock.patch.object(users, "dir", lambda uid: self.tmp / uid):
            sources.accept("u7", "p1", [A, B])
            self.assertEqual(sources.meta("u7", "p1")["count"], 2)

    def test_refresh_passes_the_playable_count(self):
        seen = {}

        class Obj:
            def read(self):
                return [A, B, C], [A, C], "ok"

        def fake_accept(uid, sid, ids, dry=False, playable=None):
            seen["playable"] = playable
            return True, "ok"
        with mock.patch.object(sources, "own_sources", lambda uid: [{"id": "p1"}]), \
                mock.patch.object(sources, "source_obj", lambda uid, src: Obj()), \
                mock.patch.object(sources, "accept", fake_accept):
            sources.refresh("u7", log=lambda *a: None)
        self.assertEqual(seen["playable"], 2)


class OwnerCountsTest(Tmp):
    def test_save_merges_and_counts_downloaded(self):
        p = self.tmp / "owner-playlist-counts.json"
        out = sources.save_owner_counts({"main": [A, B, B, "not-an-id"], "gym": [C]}, {A, C}, p)
        self.assertEqual((out["main"]["count"], out["main"]["downloaded"]), (2, 1))
        self.assertEqual((out["gym"]["count"], out["gym"]["downloaded"]), (1, 1))
        sources.save_owner_counts({"main": [A], "gym": []}, set(), p)      # Gym not read this run: keeps its numbers
        got = sources.owner_counts(p)
        self.assertEqual(got["main"]["count"], 1)
        self.assertEqual(got["gym"]["count"], 1)

    def test_reads_the_windows_sync_file_with_a_bom(self):
        p = self.tmp / "owner-playlist-counts.json"
        p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"main": {"read": 1, "count": 5, "downloaded": 4}}).encode())
        self.assertEqual(sources.owner_counts(p)["main"]["count"], 5)

    def test_missing_or_broken_file_is_empty(self):
        self.assertEqual(sources.owner_counts(self.tmp / "nope.json"), {})
        bad = self.tmp / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        self.assertEqual(sources.owner_counts(bad), {})


class SyncWritesCountsTest(unittest.TestCase):
    def setUp(self):
        from test_sync_py import SyncPyTest
        self.t = SyncPyTest("test_dry_run_writes_nothing")
        self.t.setUp()

    def tearDown(self):
        self.t.tearDown()

    def test_a_run_saves_both_counts(self):
        from test_sync_py import IDS, GYM
        self.assertEqual(self.t.run_sync(), 0)
        got = sources.owner_counts(self.t.sync.MUSIC / "owner-playlist-counts.json")
        self.assertEqual(got["main"]["count"], len(IDS))
        self.assertEqual(got["main"]["downloaded"], len(IDS))
        self.assertEqual(got["gym"]["count"], len(GYM))
        self.assertEqual(got["gym"]["downloaded"], self.t.sync.GYM_CAP)

    def test_a_dry_run_saves_nothing(self):
        self.t.run_sync(dry=True)
        self.assertFalse((self.t.sync.MUSIC / "owner-playlist-counts.json").exists())

    def test_sync_ps1_writes_the_same_file(self):
        text = (ROOT / "sync.ps1").read_text(encoding="utf-8")
        self.assertIn("owner-playlist-counts.json", text)
        for key in ("read = $now", "count = $u.Count", "downloaded ="):
            self.assertIn(key, text)


def fake_sm(counts=None, meta=None, ids=None):
    m = types.SimpleNamespace(PLATFORMS={"youtube": object})
    m.meta = lambda uid, sid: dict(meta or {})
    m.membership = lambda uid, sid: list(ids or [])
    m._on_disk = lambda vid: vid == A
    m.owner_counts = lambda: dict(counts or {})
    return m


class CardTest(unittest.TestCase):
    def setUp(self):
        self.u = types.SimpleNamespace(OWNER_UID="u1", source_url=lambda uid, sid: "https://example.invalid/list")
        self.u.get = lambda uid: {"sources": [{"platform": "youtube", "id": "main", "role": "main"},
                                              {"platform": "youtube", "id": "gym", "role": "gym"}]} if uid == "u1" else \
            {"sources": [{"platform": "youtube", "id": "p1", "role": "extra", "name": "Mine"}]}

    def cards(self, uid, sm):
        with mock.patch.object(mydash, "_users", lambda: self.u), mock.patch.object(mydash, "_srcmod", lambda: sm):
            return {c["id"]: c for c in mydash.sources(uid)}

    def test_owner_main_uses_the_sync_count(self):
        c = self.cards("u1", fake_sm(counts={"main": {"read": int(time.time()) - 60, "count": 412, "downloaded": 400}}))
        self.assertEqual((c["main"]["songs"], c["main"]["downloaded"], c["main"]["state"]), (412, 400, "ok"))
        self.assertIn("412 songs", c["main"]["text"])
        self.assertIsNone(c["gym"]["songs"], "Gym never read: no number, not 0")
        self.assertEqual(c["gym"]["state"], "waiting")
        self.assertIn("Not read yet", c["gym"]["text"])

    def test_old_owner_read_warns(self):
        c = self.cards("u1", fake_sm(counts={"main": {"read": int(time.time()) - 40 * 3600, "count": 3}}))
        self.assertEqual(c["main"]["state"], "warn")
        self.assertIsNone(c["main"]["downloaded"])

    def test_listener_card_uses_the_playable_count(self):
        c = self.cards("u7", fake_sm(meta={"accepted": time.time(), "count": 2, "count_all": 3}, ids=[A, B, C]))["p1"]
        self.assertEqual((c["songs"], c["downloaded"]), (2, 1))
        self.assertIn("2 songs", c["text"])

    def test_listener_card_not_read_yet_has_no_number(self):
        c = self.cards("u7", fake_sm())["p1"]
        self.assertIsNone(c["songs"])
        self.assertIsNone(c["downloaded"])
        self.assertEqual(c["state"], "waiting")


if __name__ == "__main__":
    unittest.main()
