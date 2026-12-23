r"""A shared collection's optional playlist (roadmap item 48d step 3, 17 Dec 2026).

A collection can put one playlist of all its songs in each person's library, off by default, with one person's own
setting winning. The list sits inside the collection's mirror (_playlists/<uid>/<name>.m3u), so every line points at
a song of the same library; lists nobody should have are deleted, and so are their Navidrome playlists.
Temp folders and an in-memory database only.
"""
import json, sqlite3, unittest
from pathlib import Path
from unittest import mock

from test_shared_collections import CollectionCase, Ctx, P, _Confirm

from sonomill.accounts import library as ll  # noqa: E402
from sonomill.accounts import shared as sc  # noqa: E402


class SettingTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old country", str(self.src), listeners=["u2", "u3"])

    def test_off_by_default_for_old_and_new_records(self):
        self.assertFalse(self.rec["playlist"])
        data = json.loads(sc.store().read_text(encoding="utf-8"))
        for c in data["collections"]:
            c.pop("playlist"); c.pop("playlists")
        sc.store().write_text(json.dumps(data), encoding="utf-8")
        c = sc.load()["collections"][0]
        self.assertEqual((c["playlist"], c["playlists"]), (False, {}), "a step 2 file reads as off")

    def test_collection_switch_and_one_persons_own(self):
        sc.set_playlist("old-country", True)
        sc.set_playlist("old-country", False, "u3")
        c = sc.load()["collections"][0]
        self.assertEqual((sc.playlist_on(c, "u2"), sc.playlist_on(c, "u3")), (True, False))
        sc.set_playlist("old-country", "same", "u3")
        self.assertTrue(sc.playlist_on(sc.load()["collections"][0], "u3"))

    def test_refusals(self):
        for args in (("old-country", "yes"), ("old-country", "same"), ("old-country", True, "u9"),
                     ("old-country", "maybe", "u2"), ("nope", True)):
            with self.subTest(args), self.assertRaises(sc.Refused):
                sc.set_playlist(*args)


class ListsTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old: country?", str(self.src), listeners=["u2", "u3"], playlist=True)
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        self.root = sc.folder(self.rec)

    def test_each_person_gets_a_list_of_every_song_in_the_same_library(self):
        written, removed = sc.write_lists(apply=True, log=self.logs.append)
        self.assertEqual((written, removed), (2, 0))
        f = self.root / "_playlists" / "u2" / "Old country.m3u"
        lines = f.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:2], ["#EXTM3U", "#PLAYLIST:Old: country?"])
        self.assertEqual(lines[2:], ["../../Hank/1957/01 Song.flac", "../../Hank/1957/02 Other.mp3"], "songs only")
        for line in lines[2:]:
            self.assertTrue((f.parent / line).resolve().is_file(), line)
        self.assertTrue((self.root / "_playlists" / "u3" / "Old country.m3u").is_file())
        self.assertEqual(sc.write_lists(apply=True, log=self.logs.append), (0, 0), "a second run writes nothing")

    def test_off_or_switched_off_removes_the_list(self):
        sc.write_lists(apply=True, log=self.logs.append)
        sc.set_playlist(self.rec["id"], False, "u3")
        sc.set_member(self.rec["id"], "u2", False)
        self.assertEqual(sc.write_lists(apply=True, log=self.logs.append), (0, 2))
        self.assertFalse((self.root / "_playlists" / "u2").exists())
        self.assertFalse((self.root / "_playlists" / "u3").exists())

    def test_dry_run_writes_nothing(self):
        self.assertEqual(sc.write_lists(apply=False, log=self.logs.append), (2, 0))
        self.assertFalse((self.root / "_playlists").exists())

    def test_the_mirror_keeps_the_lists_and_skips_a_source_lists_folder(self):
        sc.write_lists(apply=True, log=self.logs.append)
        self.track("_playlists/stray.mp3")
        out = sc.mirror(self.rec, apply=True, log=self.logs.append)
        self.assertEqual(out["removed"], 0, "Sonomill's lists are not mirror leftovers")
        self.assertTrue((self.root / "_playlists" / "u2" / "Old country.m3u").is_file())
        self.assertFalse((self.root / "_playlists" / "stray.mp3").exists(), "the admin's own _playlists folder stays out")
        self.assertNotIn("_playlists/stray.mp3", sc.songs_of(self.rec))

    def test_nightly_listener_sync_writes_them(self):
        ll.sync(apply=True, log=self.logs.append)
        self.assertTrue((self.root / "_playlists" / "u2" / "Old country.m3u").is_file())

    def test_not_mirrored_yet_gets_no_list(self):
        jazz = Path(self.t("Jazz"))
        jazz.mkdir()
        rec = sc.add("Jazz", str(jazz), listeners=["u2"], playlist=True)
        want, _stale = sc.plan_lists()
        self.assertFalse(any(rec["slug"] in str(p) for p in want))


class PruneTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old country", str(self.src), listeners=["u2"], playlist=True)
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        sc.write_lists(apply=True, log=self.logs.append)
        self.con = sqlite3.connect(":memory:")
        self.con.execute("create table playlist (id text, path text)")
        self.con.executemany("insert into playlist values (?, ?)", [
            ("keep", "/listeners/_shared/old-country/_playlists/u2/Old country.m3u"),
            ("gone", "/listeners/_shared/old-country/_playlists/u3/Old country.m3u"),
            ("other", "/listeners/u2/_playlists/u2/Daily.m3u8"),
            ("song-dir", "/listeners/_shared/old-country/Hank/list.m3u")])
        self.api = mock.Mock()

    def test_deletes_only_playlists_whose_list_is_gone(self):
        self.assertEqual(sc.prune_playlists(self.api, self.con, apply=True, log=self.logs.append), 1)
        self.api._raw.assert_called_once_with("DELETE", "/api/playlist/gone")

    def test_dry_run_and_removing_a_collection(self):
        self.assertEqual(sc.prune_playlists(self.api, self.con, apply=False, log=self.logs.append), 1)
        self.api._raw.assert_not_called()
        self.assertEqual(sc.prune_playlists(self.api, self.con, apply=True, log=self.logs.append, keep=set()), 2)


class PanelListTest(CollectionCase):
    def setUp(self):
        super().setUp()
        sc.add("Old country", str(self.src), listeners=["u2", "u3"])
        self.ctx, self.ran = Ctx(), []
        p = mock.patch.object(P, "_run", lambda args, timeout=120: (self.ran.append(args), (0, ["ok"]))[1])
        p.start(); self.addCleanup(p.stop)

    def test_collection_switch_asks_then_saves_and_writes(self):
        with self.assertRaises(_Confirm) as e:
            P.act("playlist", {"id": "old-country", "value": "on"}, self.ctx)
        self.assertIn("playlist with every song", str(e.exception))
        self.assertFalse(sc.load()["collections"][0]["playlist"], "nothing saved before the yes")
        code, out = P.act("playlist", {"id": "old-country", "value": "on", "confirmed": True}, self.ctx)
        self.assertEqual((code, out["ok"]), (200, True))
        self.assertTrue(sc.load()["collections"][0]["playlist"])
        self.assertEqual(self.ran, [["lists", "--apply"]])
        self.assertEqual(P.act("playlist", {"id": "old-country", "value": "on"}, self.ctx)[1]["message"], "Nothing changed.")

    def test_one_person_and_back(self):
        P.act("playlist", {"id": "old-country", "uid": "u3", "value": "on", "confirmed": True}, self.ctx)
        self.assertEqual(sc.load()["collections"][0]["playlists"], {"u3": True})
        with self.assertRaises(_Confirm) as e:
            P.act("playlist", {"id": "old-country", "value": "on"}, self.ctx)
        self.assertIn("keep their own choice", str(e.exception))
        P.act("playlist", {"id": "old-country", "uid": "u3", "value": "same", "confirmed": True}, self.ctx)
        self.assertEqual(sc.load()["collections"][0]["playlists"], {})

    def test_bad_values_and_get(self):
        self.assertEqual(P.act("playlist", {"id": "old-country", "value": "same"}, self.ctx)[0], 400)
        self.assertEqual(P.act("playlist", {"id": "old-country", "uid": "u2", "value": "maybe"}, self.ctx)[0], 400)
        sc.set_playlist("old-country", False, "u2")
        col = P.get()["data"]["collections"][0]
        self.assertEqual((col["playlist"], col["playlists"]), (False, {"u2": False}))

    def test_add_with_playlist(self):
        sc.forget("old-country")
        with mock.patch.object(P, "_start", lambda *a: None):
            P.act("add", {"name": "Old country", "source": str(self.src), "listeners": ["u2"], "playlist": True,
                          "confirmed": True}, self.ctx)
        self.assertTrue(sc.load()["collections"][0]["playlist"])


if __name__ == "__main__":
    unittest.main()
