r"""Roadmap 55 follow-up (22 Dec 2026): a better copy, a rename, and the Undo of either reach the listeners' own libraries
and the shared collections right away, not at the next library sync. Temp library, no Navidrome.
    python -m unittest tests.test_mirrors_follow -v
"""
import json
import os
import unittest
from unittest import mock

from test_listener_writes import ListenerCase

from sonomill.core import songkey  # noqa: E402
from sonomill.accounts import library as ll  # noqa: E402
from sonomill.accounts import shared as sc  # noqa: E402
from sonomill.ops import better_copy as BC  # noqa: E402
from sonomill.ops import list_paths, rename_apply  # noqa: E402


class FollowTest(ListenerCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"SONO_KEY_PINS": self.t("song-key-pins.json")})
        env.start()
        self.addCleanup(env.stop)
        songkey.pins(force=True)
        self.addCleanup(lambda: songkey.pins(force=True))
        self.a = self.song("_store/vidA.mp3")
        self.old = self.song("Albums/One/song.mp3", sidecar=True)
        self.song("Albums/One/other.mp3")
        self.playlist("u2", "Mix.m3u8", ["../../_store/vidA.mp3", "../../Albums/One/song.mp3"])
        self.playlist("u3", "Mine.m3u8", ["../../Albums/One/other.mp3"])
        ll.sync(True, log=lambda s: None)
        self.u2, self.u3 = (self.music / "listeners" / u for u in ("u2", "u3"))
        self.logs = []

    def files(self, root):
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())

    def lines(self, uid, name):
        return (self.music / "listeners" / uid / "_playlists" / uid / name).read_text(encoding="utf-8").splitlines()

    def follow(self, moves):
        list_paths.repoint(self.lib, moves)
        return ll.follow(self.lib, moves, log=self.logs.append)

    def replace(self, path, data):
        tmp = path.with_name("new.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    def test_a_new_file_at_the_same_path_is_linked_at_once(self):
        self.replace(self.a, b"the better copy")
        link = self.u2 / "songs/_store/vidA.mp3"
        self.assertFalse(os.path.samefile(link, self.a), "the listener still holds the old file")
        self.assertEqual(self.follow({"_store/vidA.mp3": "_store/vidA.mp3"}), 1)
        self.assertTrue(os.path.samefile(link, self.a))
        self.assertFalse((self.u3 / "songs/_store").exists(), "a song a listener doesn't have never reaches them")

    def test_a_new_name_replaces_the_old_one(self):
        new = self.lib / "Albums/One/song.flac"
        self.old.rename(new)
        self.assertEqual(self.follow({"Albums/One/song.mp3": "Albums/One/song.flac"}), 1)
        self.assertEqual(self.files(self.u2 / "songs"), ["Albums/One/song.flac", "Albums/One/song.lrc", "_store/vidA.mp3"])
        self.assertTrue(os.path.samefile(self.u2 / "songs/Albums/One/song.flac", new))
        self.assertIn("../../songs/Albums/One/song.flac", self.lines("u2", "Mix.m3u8"))
        self.assertEqual(self.files(self.u3 / "songs"), ["Albums/One/other.mp3"])

    def test_two_songs_trading_names_keep_their_own_files(self):
        self.playlist("u2", "Mix.m3u8", ["../../Albums/One/other.mp3", "../../Albums/One/song.mp3"])
        ll.sync(True, log=lambda s: None)
        other, keep = self.lib / "Albums/One/other.mp3", self.lib / "x.mp3"
        self.old.rename(keep)
        other.rename(self.old)
        keep.rename(other)
        self.follow({"Albums/One/song.mp3": "Albums/One/other.mp3", "Albums/One/other.mp3": "Albums/One/song.mp3"})
        for n in ("song", "other"):
            self.assertTrue(os.path.samefile(self.u2 / ("songs/Albums/One/%s.mp3" % n), self.lib / ("Albums/One/%s.mp3" % n)))

    def test_a_change_of_letter_case_keeps_the_song(self):
        self.old.rename(self.lib / "Albums/One/Song.mp3")
        self.follow({"Albums/One/song.mp3": "Albums/One/Song.mp3"})
        got = [f for f in self.files(self.u2 / "songs") if f.endswith("ong.mp3")]
        self.assertEqual(got, ["Albums/One/Song.mp3"])

    def test_nothing_happens_for_another_folder_or_with_one_listener(self):
        self.replace(self.a, b"new")
        moves = {"_store/vidA.mp3": "_store/vidA.mp3"}
        self.assertEqual(ll.follow(self.t("somewhere-else"), moves), 0)
        with mock.patch.dict(os.environ, {"SONO_MULTIUSER": "0"}):
            self.assertEqual(ll.follow(self.lib, moves), 0)

    def test_a_failure_waits_for_the_next_sync(self):
        self.replace(self.a, b"new")
        with mock.patch.object(ll, "_materialize", side_effect=PermissionError(13, "in use")):
            self.assertEqual(self.follow({"_store/vidA.mp3": "_store/vidA.mp3"}), 0)
        self.assertIn("u2's library follows at the next sync", self.logs[0])
        self.assertEqual(ll.sync(True, log=lambda s: None)["relinked"], 1)

    def test_a_sync_whose_plan_is_a_moment_old_carries_on(self):
        planned = ll.plan_user("u2")
        (self.u2 / "songs/Albums/One/song.mp3").unlink()
        self.replace(self.a, b"new")
        self.old.unlink()
        with mock.patch.object(ll, "plan_user", lambda uid: planned):
            total = ll.sync(True, only="u2", log=lambda s: None)
        self.assertEqual((total["relinked"], total["linked"], total["missing"]), (1, 0, 1))

    def test_a_shared_collection_follows_too(self):
        with mock.patch.object(sc, "collections", lambda: [{"id": "one", "slug": "one", "source": str(self.lib / "Albums")}]), \
                mock.patch.object(sc, "folder", lambda c: self.music / "listeners/_shared/one"), \
                mock.patch.object(sc, "write_lists") as lists:
            root = self.music / "listeners/_shared/one"
            (root / "One").mkdir(parents=True)
            os.link(self.old, root / "One/song.mp3")
            self.old.rename(self.lib / "Albums/One/new.mp3")
            self.follow({"Albums/One/song.mp3": "Albums/One/new.mp3", "_store/vidA.mp3": "_store/vidA.mp3"})
            self.assertEqual(self.files(root), ["One/new.mp3"])
            lists.assert_called_once()

    def test_a_rename_and_its_undo_leave_one_song(self):
        rows = {"rows": [{"status": "move", "from": "Albums/One/song.mp3", "to": "Artist/One/01 Song.mp3",
                          "with": ["Albums/One/song.lrc"]}]}
        self.assertEqual(rename_apply.apply(self.lib, rows, self.t("digest"))["moved"], 1)
        self.assertEqual(self.files(self.u2 / "songs"), ["Artist/One/01 Song.lrc", "Artist/One/01 Song.mp3", "_store/vidA.mp3"])
        self.assertIn("../../songs/Artist/One/01 Song.mp3", self.lines("u2", "Mix.m3u8"))
        self.assertEqual(rename_apply.undo(self.lib, self.t("digest"))["moved"], 1)
        self.assertEqual(self.files(self.u2 / "songs"), ["Albums/One/song.lrc", "Albums/One/song.mp3", "_store/vidA.mp3"])
        self.assertFalse((self.u2 / "songs/Artist").exists())

    def test_undoing_a_better_copy_reaches_the_listener(self):
        held = self.music / "duplicates-quarantine/run/_store/vidA.mp3"
        held.parent.mkdir(parents=True)
        self.a.rename(held)
        self.a.write_bytes(b"the better copy")
        self.follow({"_store/vidA.mp3": "_store/vidA.mp3"})
        rec = {"run": "run", "kind": BC.KIND, "status": "done", "kept": "Albums/One/song.mp3",
               "swaps": [{"old": "_store/vidA.mp3", "new": "_store/vidA.mp3", "to": str(held)}]}
        with mock.patch.object(BC, "_forget_loudness", lambda keys: None):
            self.assertTrue(BC.undo(rec, self.music / "run.json", self.lib)["ok"])
        self.assertEqual(json.loads((self.music / "run.json").read_text(encoding="utf-8"))["status"], "undone")
        self.assertTrue(os.path.samefile(self.u2 / "songs/_store/vidA.mp3", self.a))
        self.assertEqual(self.a.read_bytes(), b"audio _store/vidA.mp3")


if __name__ == "__main__":
    unittest.main()
