r"""Shared collections in mixes (roadmap item 48d step 2, 17 Dec 2026).

Each collection has a mix choice (never, played, like) and the admin can give one person another. ndread.lib_sql widens a
person's library by those choices, Daily Mixes reads the same collections' files, and listener_library.py keeps such a
song in a listener's list instead of dropping it. Temp folders and an in-memory database only.
"""
import importlib.util, json, sqlite3, sys, unittest
from pathlib import Path
from unittest import mock

from test_shared_collections import CollectionCase, Ctx, P, _Confirm

from sonomill.accounts import library as ll  # noqa: E402
from sonomill.core import ndread  # noqa: E402
from sonomill.accounts import shared as sc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def nd_id(uid=None, con=None):
    return "nd-" + (uid or "u1")


class ChoiceTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old country", str(self.src), listeners=["u2", "u3"])

    def test_default_is_never_for_old_and_new_records(self):
        self.assertEqual(self.rec["mix"], "never")
        self.assertEqual(sc.mix_choices("u2"), [])
        data = json.loads(sc.store().read_text(encoding="utf-8"))
        for c in data["collections"]:
            c.pop("mix"); c.pop("mixes")
        sc.store().write_text(json.dumps(data), encoding="utf-8")
        c = sc.load()["collections"][0]
        self.assertEqual((c["mix"], c["mixes"]), ("never", {}), "a step 1 file reads as never")

    def test_collection_choice_and_one_persons_own(self):
        sc.set_mix("old-country", "like")
        sc.set_mix("old-country", "played", "u3")
        self.assertEqual([(c["id"], m) for c, m in sc.mix_choices("u2")], [("old-country", "like")])
        self.assertEqual([(c["id"], m) for c, m in sc.mix_choices("u3")], [("old-country", "played")])
        self.assertEqual(sc.mix_choices("u4"), [], "not a member: nothing, whatever the choice")
        sc.set_mix("old-country", "same", "u3")
        self.assertEqual([m for _c, m in sc.mix_choices("u3")], ["like"])
        sc.set_mix("old-country", "never", "u2")
        self.assertEqual(sc.mix_choices("u2"), [])

    def test_refusals(self):
        for args in (("old-country", "sometimes"), ("old-country", "same"), ("old-country", "like", "u9"),
                     ("nope", "like")):
            with self.subTest(args), self.assertRaises(sc.Refused):
                sc.set_mix(*args)
        with self.assertRaises(sc.Refused):
            sc.add("Jazz", str(self.src), mix="often")

    def test_mix_files_like_and_played(self):
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        root = sc.folder(self.rec)
        sc.set_mix("old-country", "like")
        got = sorted(p.relative_to(root).as_posix() for p in sc.mix_files("u2"))
        self.assertEqual(got, ["Hank/1957/01 Song.flac", "Hank/1957/02 Other.mp3"], "songs only, no lyrics or covers")
        sc.set_mix("old-country", "played")
        self.assertEqual(sc.mix_files("u2"), {}, "played with nothing played gives nothing")
        played = {"/listeners/_shared/old-country/Hank/1957/02 Other.mp3"}
        self.assertEqual([p.name for p in sc.mix_files("u2", played)], ["02 Other.mp3"])


class LibSqlTest(CollectionCase):
    """The query a mix, stat or recommendation reads songs through."""
    def setUp(self):
        super().setUp()
        sc.add("Old country", str(self.src), listeners=["u2"])
        self.con = sqlite3.connect(":memory:")
        self.con.executescript("""
            create table library (id int, path text);
            create table media_file (id text, library_id int, path text, missing int default 0);
            create table scrobbles (media_file_id text, user_id text, submission_time int);
            create table annotation (item_id text, item_type text, user_id text, play_count int, starred int);
            insert into library values (1, '/music'), (5, '/listeners/u2'), (6, '/listeners/u3'),
                                       (9, '/listeners/_shared/old-country');
            insert into media_file values ('own', 5, 'songs/a.mp3', 0), ('c-played', 9, 'Hank/1957/02 Other.mp3', 0),
                                          ('c-liked', 9, 'Hank/1957/01 Song.flac', 0), ('c-new', 9, 'Hank/x.mp3', 0),
                                          ('other', 6, 'songs/b.mp3', 0);
            insert into scrobbles values ('c-played', 'nd-u2', 1), ('c-new', 'nd-u3', 1);
            insert into annotation values ('c-liked', 'media_file', 'nd-u2', 0, 1), ('c-new', 'media_file', 'nd-u2', 0, 0);
        """)
        p = mock.patch.object(ndread, "user_id", nd_id)
        p.start(); self.addCleanup(p.stop)

    def ids(self, uid, alias="", **kw):
        lib, args = ndread.lib_sql(alias, uid, self.con, **kw)
        frm = "media_file %s" % alias if alias else "media_file"
        return sorted(r[0] for r in self.con.execute("select %sid from %s where missing = 0 and%s" % (
            alias + "." if alias else "", frm, lib), args))

    def test_never_keeps_the_old_query(self):
        self.assertEqual(ndread.lib_sql("", "u2", self.con), (" library_id in (?) ", [5]))
        self.assertEqual(self.ids("u2"), ["own"])

    def test_like_adds_the_whole_collection(self):
        sc.set_mix("old-country", "like")
        self.assertEqual(self.ids("u2"), ["c-liked", "c-new", "c-played", "own"])
        self.assertEqual(self.ids("u2", "m"), ["c-liked", "c-new", "c-played", "own"], "with a table alias too")
        self.assertEqual(self.ids("u3"), ["other"], "someone without the collection gets nothing of it")
        self.assertEqual(self.ids("u2", own_only=True), ["own"])

    def test_played_adds_only_their_played_or_liked_songs(self):
        sc.set_mix("old-country", "played")
        self.assertEqual(self.ids("u2"), ["c-liked", "c-played", "own"], "another person's play and a 0-play row don't count")
        self.assertEqual(ndread.collection_played_paths("u2", self.con),
                         {"/listeners/_shared/old-country/Hank/1957/02 Other.mp3",
                          "/listeners/_shared/old-country/Hank/1957/01 Song.flac"})

    def test_collection_not_in_navidrome_yet_or_unreadable_file(self):
        sc.set_mix("old-country", "like")
        self.con.execute("delete from library where id = 9")
        self.assertEqual(self.ids("u2"), ["own"])
        sc.store().write_text("not json", encoding="utf-8")
        self.assertEqual(ndread.collection_libs("u2", self.con), (set(), set()), "fails closed to the own library")


class ListsTest(CollectionCase):
    """listener_library.plan_user keeps a collection song in a listener's list only when it may reach their mixes."""
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old country", str(self.src), listeners=["u2"])
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        self.song("_store/abc.mp3")
        self.playlist("u2", "Daily - Mix.m3u8", ["../../_store/abc.mp3",
                                                 "../../../listeners/_shared/old-country/Hank/1957/02 Other.mp3"])

    def lines(self, uid="u2"):
        _songs, lists, missing = ll.plan_user(uid)
        text = next(iter(lists.values()))
        return [l for l in text.splitlines() if l and not l.startswith("#")], missing

    def test_never_drops_it(self):
        self.assertEqual(self.lines(), (["../../songs/_store/abc.mp3"], 1))

    def test_like_keeps_it_pointing_at_the_shared_library(self):
        sc.set_mix("old-country", "like")
        self.assertEqual(self.lines(), (["../../songs/_store/abc.mp3",
                                         "../../../_shared/old-country/Hank/1957/02 Other.mp3"], 0))

    def test_not_a_member_drops_it(self):
        sc.set_mix("old-country", "like")
        sc.set_member("old-country", "u2", False)
        self.assertEqual(self.lines()[1], 1)


_spec = importlib.util.spec_from_file_location("daily_mixes_test", ROOT / "sonomill" / "mixes" / "daily.py")
DM = importlib.util.module_from_spec(_spec)
try:
    _spec.loader.exec_module(DM)
except (Exception, SystemExit) as e:  # pragma: no cover  (mutagen missing on a bare machine)
    DM = None
    _DM_ERR = e


@unittest.skipIf(DM is None, "daily-mixes.py needs its packages")
class DailyMixesTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old country", str(self.src), listeners=["u1", "u2"], mix="like")
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        for p in (mock.patch.object(DM, "read_any_genres", lambda p: ["Country"]),
                  mock.patch.object(ndread, "collection_played_paths", lambda uid=None, con=None: set())):
            p.start(); self.addCleanup(p.stop)
        self.cache = self.t("dm-cache.json")

    def test_owner_lines_reach_the_listeners_mount(self):
        got = DM.collection_songs(self.lib, "u1", dry=False, cache_path=self.cache)
        self.assertEqual(got, {"../listeners/_shared/old-country/Hank/1957/01 Song.flac": ["Country"],
                               "../listeners/_shared/old-country/Hank/1957/02 Other.mp3": ["Country"]},
                         "every format Daily Mixes reads (48a), as a path from /music")

    def test_listener_lines_resolve_on_this_computer(self):
        got = DM.collection_songs(self.lib, "u2", dry=False, cache_path=self.cache)
        line = next(l for l in got if l.endswith(".mp3"))
        target = (self.lib / "_playlists" / "u2" / ("../../" + line)).resolve()
        self.assertTrue(target.samefile(sc.folder(self.rec) / "Hank/1957/02 Other.mp3"))

    def test_never_or_no_collection_adds_nothing(self):
        sc.set_mix("old-country", "never")
        self.assertEqual(DM.collection_songs(self.lib, "u2", dry=True, cache_path=self.cache), {})
        self.assertEqual(DM.collection_songs(self.lib, "u3", dry=True, cache_path=self.cache), {})


class PanelMixTest(CollectionCase):
    def setUp(self):
        super().setUp()
        sc.add("Old country", str(self.src), listeners=["u2", "u3"])
        self.ctx = Ctx()

    def test_collection_choice_asks_then_saves(self):
        with self.assertRaises(_Confirm) as e:
            P.act("mix", {"id": "old-country", "mode": "like"}, self.ctx)
        self.assertIn("like their own music", str(e.exception))
        self.assertEqual(sc.load()["collections"][0]["mix"], "never", "nothing saved before the yes")
        code, out = P.act("mix", {"id": "old-country", "mode": "like", "confirmed": True}, self.ctx)
        self.assertEqual((code, out["ok"]), (200, True))
        self.assertEqual(sc.load()["collections"][0]["mix"], "like")
        self.assertTrue(any("mixes like" in m for m in self.ctx.logs))

    def test_one_person_and_back_to_the_collection(self):
        P.act("mix", {"id": "old-country", "uid": "u3", "mode": "played", "confirmed": True}, self.ctx)
        self.assertEqual(sc.load()["collections"][0]["mixes"], {"u3": "played"})
        with self.assertRaises(_Confirm) as e:
            P.act("mix", {"id": "old-country", "mode": "like"}, self.ctx)
        self.assertIn("keep their own choice", str(e.exception))
        P.act("mix", {"id": "old-country", "uid": "u3", "mode": "same", "confirmed": True}, self.ctx)
        self.assertEqual(sc.load()["collections"][0]["mixes"], {})
        self.assertEqual(P.act("mix", {"id": "old-country", "uid": "u3", "mode": "same"}, self.ctx)[1]["message"],
                         "Nothing changed.")

    def test_bad_choice(self):
        self.assertEqual(P.act("mix", {"id": "old-country", "mode": "often"}, self.ctx)[0], 400)
        self.assertEqual(P.act("mix", {"id": "old-country", "uid": "u2", "mode": "often"}, self.ctx)[0], 400)

    def test_get_shows_choices(self):
        sc.set_mix("old-country", "played", "u2")
        col = P.get()["data"]["collections"][0]
        self.assertEqual((col["mix"], col["mixes"]), ("never", {"u2": "played"}))


if __name__ == "__main__":
    unittest.main()
