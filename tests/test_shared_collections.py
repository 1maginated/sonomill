r"""Shared collections (roadmap item 48d step 1, 17 Dec 2026): shared_collections.py and its hooks in listener_library.py.

An admin shares a folder with chosen listeners: Sonomill mirrors it into listeners\_shared\<slug>\, makes one Navidrome
library for it and grants that library to the people switched on, next to their own library. Everything runs in temp
folders with the fake Navidrome from test_listener_writes; nothing touches a real library, users.json or Navidrome.
"""
import importlib.util, json, os, sqlite3, sys, unittest
from pathlib import Path
from unittest import mock

from _fixtures import TempCase  # noqa: F401  (puts the repo on sys.path)
from test_listener_writes import FakeNative, ListenerCase

from sonomill.accounts import library as ll  # noqa: E402
from sonomill.accounts import navidrome as nd_admin  # noqa: E402
from sonomill.accounts import shared as sc  # noqa: E402


class Native(FakeNative):
    """FakeNative plus DELETE /api/library/<id>."""
    def _raw(self, method, path, body=None):
        parts = path.strip("/").split("/")
        if method == "DELETE" and parts[:2] == ["api", "library"]:
            self.calls.append((method, path, body))
            self.libs = [l for l in self.libs if str(l["id"]) != parts[2]]
            return {}
        return super()._raw(method, path, body)


class CollectionCase(ListenerCase):
    def setUp(self):
        super().setUp()
        self.src = Path(self.t("Old country"))
        self.track("Hank/1957/01 Song.flac", lyrics=True)
        self.track("Hank/1957/02 Other.mp3")
        (self.src / "Hank" / "1957" / "cover.jpg").write_bytes(b"jpg")
        (self.src / "Hank" / "notes.nfo").write_text("not music", encoding="utf-8")
        self.logs = []

    def track(self, rel, lyrics=False):
        p = self.src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"audio " + rel.encode("utf-8"))
        if lyrics:
            p.with_suffix(".lrc").write_text("[00:01.00] words", encoding="utf-8")
        return p


class AddTest(CollectionCase):
    def test_saves_next_to_users_json(self):
        rec = sc.add("Old country", str(self.src), listeners=["u2"])
        self.assertEqual(sc.store(), self.cfg.parent / "shared-collections.json")
        saved = json.loads(sc.store().read_text(encoding="utf-8"))["collections"][0]
        self.assertEqual((saved["slug"], saved["listeners"]), ("old-country", ["u2"]))
        self.assertEqual(sorted(saved["decided"]), ["u1", "u2", "u3", "u4"], "everyone registered has a value already")
        self.assertEqual(rec["source"], str(self.src.resolve()))
        self.assertFalse(rec["new_listeners"])

    def test_refusals(self):
        bad = {"": "", "relative": "music", "missing": self.t("nowhere")}
        for why, src in bad.items():
            with self.subTest(why), self.assertRaises(sc.Refused):
                sc.add("Old country", src)
        (self.lib / "_store" / "x").mkdir(parents=True)
        (self.music / "listeners" / "u2").mkdir(parents=True)
        for src in (self.lib, self.lib / "_store", self.lib / "_store" / "x", self.music / "listeners",
                    self.music / "listeners" / "u2"):
            with self.subTest(str(src)), self.assertRaises(sc.Refused):
                sc.add("Old country", str(src))
        for name in ("", "x" * 61):
            with self.assertRaises(sc.Refused):
                sc.add(name, str(self.src))
        with self.assertRaises(sc.Refused):
            sc.add("Old country", str(self.src), listeners=["u9"])
        self.assertFalse(sc.store().exists(), "nothing saved after a refusal")

    def test_a_library_subfolder_is_fine_and_names_stay_unique(self):
        jazz = self.lib / "Jazz"
        jazz.mkdir()
        sc.add("Jazz", str(jazz))
        with self.assertRaises(sc.Refused):
            sc.add("jazz", str(self.src))
        with self.assertRaises(sc.Refused):
            sc.add("Jazz again", str(jazz))
        self.assertEqual(sc.add("Jazz!", str(self.src))["slug"], "jazz-2")

    def test_switches(self):
        sc.add("Old country", str(self.src))
        sc.set_member("old-country", "u3", True)
        sc.set_member("old-country", "u1", True)
        sc.set_member("old-country", "u3", False)
        self.assertEqual([c["id"] for c in sc.member_of("u1")], ["old-country"])
        self.assertEqual(sc.member_of("u3"), [])
        with self.assertRaises(sc.Refused):
            sc.set_member("old-country", "u9", True)
        sc.set_new_listeners("old-country", True)
        self.assertTrue(sc.load()["collections"][0]["new_listeners"])
        sc.forget("old-country")
        self.assertEqual(sc.collections(), [])


class SettleTest(CollectionCase):
    def setUp(self):
        super().setUp()
        sc.add("Old country", str(self.src), listeners=["u2"], new_listeners=True)
        jazz = Path(self.t("Jazz")); jazz.mkdir()
        sc.add("Jazz", str(jazz), listeners=[])
        data = sc.load()
        for c in data["collections"]:
            c["decided"].remove("u3")                  # as if u3 registered after both collections
        sc.save(data)

    def test_new_listener_gets_only_collections_that_say_so(self):
        self.assertEqual(sc.settle("u3", apply=False), ["Old country"])
        self.assertEqual(sc.member_of("u3"), [], "dry run saves nothing")
        self.assertEqual(sc.settle("u3"), ["Old country"])
        self.assertEqual([c["name"] for c in sc.member_of("u3")], ["Old country"])
        self.assertEqual(sc.settle("u3"), [], "settled once")

    def test_existing_listener_switched_off_stays_off(self):
        sc.set_member("old-country", "u2", False)
        self.assertEqual(sc.settle("u2"), [])
        self.assertEqual(sc.member_of("u2"), [])


class MirrorTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.rec = sc.add("Old country", str(self.src), listeners=["u2"])
        self.root = self.music / "listeners" / "_shared" / "old-country"

    def test_dry_run_writes_nothing(self):
        out = sc.mirror(self.rec, apply=False, log=self.logs.append)
        self.assertEqual((out["files"], out["linked"]), (4, 4))
        self.assertFalse(self.root.exists())

    def test_links_songs_lyrics_and_covers_only(self):
        out = sc.mirror(self.rec, apply=True, log=self.logs.append)
        got = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(got, ["Hank/1957/01 Song.flac", "Hank/1957/01 Song.lrc", "Hank/1957/02 Other.mp3", "Hank/1957/cover.jpg"])
        self.assertEqual(out["linked"], 4)
        self.assertTrue(os.path.samefile(self.root / "Hank/1957/01 Song.flac", self.src / "Hank/1957/01 Song.flac"))
        self.assertEqual(sc.mirror(self.rec, apply=True, log=self.logs.append)["linked"], 0, "second run changes nothing")

    def test_follows_the_folder_and_never_writes_to_it(self):
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        before = sorted(p.relative_to(self.src).as_posix() for p in self.src.rglob("*"))
        (self.src / "Hank/1957/02 Other.mp3").unlink()
        self.track("Patsy/Crazy.m4a")
        out = sc.mirror(self.rec, apply=True, log=self.logs.append)
        self.assertEqual((out["linked"], out["removed"]), (1, 1))
        self.assertFalse((self.root / "Hank/1957/02 Other.mp3").exists())
        self.assertTrue((self.root / "Patsy/Crazy.m4a").exists())
        after = sorted(p.relative_to(self.src).as_posix() for p in self.src.rglob("*"))
        self.assertEqual(set(before) ^ set(after), {"Hank/1957/02 Other.mp3", "Patsy", "Patsy/Crazy.m4a"})

    def test_missing_folder_leaves_the_mirror(self):
        sc.mirror(self.rec, apply=True, log=self.logs.append)
        rec = dict(self.rec, source=self.t("gone"))
        out = sc.mirror(rec, apply=True, log=self.logs.append)
        self.assertTrue(out["missing_source"])
        self.assertTrue((self.root / "Hank/1957/02 Other.mp3").exists())


class GrantTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.api = Native(libs=[{"id": 1, "path": "/music"}, {"id": 5, "path": "/listeners/u2"},
                                {"id": 6, "path": "/listeners/u3"}],
                          grants={"nd-owner": [1], "nd-u2": [5], "nd-u3": [6]}, admins={"nd-svc"})
        p = mock.patch.object(nd_admin, "connect", lambda *a, **k: self.api)
        p.start()
        self.addCleanup(p.stop)
        sc.add("Old country", str(self.src), listeners=["u2", "u1"])

    def test_sync_dry_run_writes_nothing(self):
        out = sc.sync(apply=False, log=self.logs.append)
        self.assertEqual(self.api.writes(), [])
        self.assertEqual(out["granted"], [], "no library yet, so nobody to grant")
        self.assertTrue(any("would create" in l for l in self.logs))

    def test_sync_makes_the_library_and_grants_only_the_people_switched_on(self):
        sc.sync(apply=True, log=self.logs.append)
        lib = next(l for l in self.api.libs if l["path"] == "/listeners/_shared/old-country")
        self.assertEqual(lib["name"], "Old country")
        self.assertEqual(self.api.grants["nd-u2"], sorted([5, lib["id"]]))
        self.assertEqual(self.api.grants["nd-owner"], sorted([1, lib["id"]]))
        self.assertEqual(self.api.grants["nd-u3"], [6], "u3's switch is off")
        n = len(self.api.writes())
        sc.sync(apply=True, log=self.logs.append)
        self.assertEqual(len(self.api.writes()), n, "second run writes nothing")
        sc.set_member("old-country", "u2", False)
        sc.grant_all(self.api, apply=True, log=self.logs.append)
        self.assertEqual(self.api.grants["nd-u2"], [5], "switching off takes the library away again")

    def test_listener_setup_keeps_their_collections(self):
        sc.sync(apply=True, log=self.logs.append)
        lid = next(l["id"] for l in self.api.libs if l["path"] == "/listeners/_shared/old-country")
        self.api.grants["nd-owner"] = [1, 5]          # a stray grant setup must take away, keeping the collection
        ll.setup("u2", apply=True, log=self.logs.append)
        self.assertEqual(self.api.grants["nd-u2"], sorted([5, lid]))
        self.assertEqual(self.api.grants["nd-owner"], sorted([1, lid]))

    def test_new_listener_setup_settles_their_switch(self):
        sc.set_new_listeners("old-country", True)
        data = sc.load()
        data["collections"][0]["decided"].remove("u3")
        sc.save(data)
        sc.sync(apply=True, log=self.logs.append)
        ll.setup("u3", apply=True, log=self.logs.append)
        lid = next(l["id"] for l in self.api.libs if l["path"] == "/listeners/_shared/old-country")
        self.assertEqual(self.api.grants["nd-u3"], sorted([6, lid]))
        self.assertTrue(any("shared collections for u3: Old country" in l for l in self.logs))

    def test_delete_library(self):
        sc.sync(apply=True, log=self.logs.append)
        rec = sc.forget("old-country")
        sc.grant_all(self.api, apply=True, log=self.logs.append)
        self.assertTrue(sc.delete_library(self.api, rec, apply=True, log=self.logs.append))
        self.assertFalse(any(l["path"].startswith("/listeners/_shared/") for l in self.api.libs))
        self.assertEqual(self.api.grants["nd-u2"], [5])


class RemoveTest(GrantTest):
    def test_remove_takes_everything_but_the_folder(self):
        sc.sync(apply=True, log=self.logs.append)
        root = self.music / "listeners" / "_shared" / "old-country"
        self.assertTrue(root.is_dir())
        sc.remove("old-country", apply=False, log=self.logs.append, api=self.api)
        self.assertTrue(root.is_dir(), "dry run")
        self.assertEqual(len(sc.collections()), 1)
        sc.remove("old-country", apply=True, log=self.logs.append, api=self.api)
        self.assertFalse(root.exists())
        self.assertEqual(sc.collections(), [])
        self.assertEqual((self.api.grants["nd-u2"], self.api.grants["nd-owner"]), ([5], [1]))
        self.assertFalse(any(l["path"].startswith("/listeners/_shared/") for l in self.api.libs))
        self.assertTrue((self.src / "Hank/1957/01 Song.flac").is_file(), "the admin's folder stays")


class CheckTest(CollectionCase):
    """listener_library.check: a collection switched on is not a leak; one switched off is."""
    def setUp(self):
        super().setUp()
        self.api = Native(libs=[{"id": 1, "path": "/music"}, {"id": 5, "path": "/listeners/u2"},
                                {"id": 6, "path": "/listeners/u3"}, {"id": 7, "path": "/listeners/u4"},
                                {"id": 9, "path": "/listeners/_shared/old-country"}],
                          grants={"nd-owner": [1], "nd-u2": [5, 9], "nd-u3": [6], "nd-u4": [7]}, admins={"nd-svc"})
        self.api.users = lambda: [{"id": n, "isAdmin": n == "nd-svc"} for n in ("nd-owner", "nd-u2", "nd-u3", "nd-u4", "nd-svc")]
        sc.add("Old country", str(self.src), listeners=["u2"])
        self.con = sqlite3.connect(":memory:")
        self.con.executescript("""
            create table media_file (id text, library_id int, path text, missing int default 0);
            create table playlist (id text, name text, owner_id text, public int default 0);
            create table playlist_tracks (playlist_id text, media_file_id text);
            insert into media_file values ('s1', 5, 'songs/a.mp3', 0), ('c1', 9, 'Hank/1957/01 Song.flac', 0);
            insert into playlist values ('p2', 'Mine', 'nd-u2', 0), ('p3', 'Theirs', 'nd-u3', 0);
            insert into playlist_tracks values ('p2', 's1'), ('p2', 'c1');
        """)

    def rows(self):
        return {r.code: r for r in ll.check(api=self.api, con=self.con) if not r[1].startswith(("u3 ", "u4 "))}

    def test_switched_on_collection_passes(self):
        rows = self.rows()
        self.assertNotIn("LISTENER_EXTRA_GRANTS", rows)
        self.assertEqual(rows["LISTENER_OWN_LIBRARY"][0], "ok")
        self.assertIn("u2 sees only their own library (1 songs) and 1 shared collection", rows["LISTENER_OWN_LIBRARY"][1])
        self.assertEqual(rows["ORPHAN_LIBRARIES"][0], "ok", "a shared library is not an orphan listener library")
        self.assertEqual(rows["SHARED_COLLECTIONS"][0], "ok")
        self.assertEqual(rows["CROSS_LIBRARY_TRACKS"][0], "ok", "u2 may keep collection songs in their playlists")
        self.assertEqual(rows["OWNER_GRANTS"][0], "ok")

    def test_switched_off_collection_is_a_leak(self):
        self.api.grants["nd-u3"] = [6, 9]
        self.con.execute("insert into playlist_tracks values ('p3', 'c1')")
        bad = {r.code for r in ll.check(api=self.api, con=self.con) if r[0] == "bad"}
        self.assertIn("LISTENER_EXTRA_GRANTS", bad)
        self.assertIn("CROSS_LIBRARY_TRACKS", bad)

    def test_library_without_a_collection_and_collection_without_a_library(self):
        jazz = Path(self.t("Jazz")); jazz.mkdir()
        sc.add("Jazz", str(jazz), listeners=[])
        sc.forget("old-country")
        self.api.grants["nd-u2"] = [5]
        row = self.rows()["SHARED_COLLECTIONS"]
        self.assertEqual(row[0], "warn")
        self.assertIn("old-country", row[1])
        self.assertIn("not in Navidrome yet: Jazz", row[1])


# ------------------------------------------------------------------ Listeners > Collections (dashboard/panels/collections.py)
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))
_spec = importlib.util.spec_from_file_location("panel_collections_test", ROOT / "dashboard" / "panels" / "collections.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class _Confirm(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, m):
        self.logs.append(m)


class PanelTest(CollectionCase):
    def setUp(self):
        super().setUp()
        self.started, self.ran = [], []
        for p in (mock.patch.object(P, "_start", lambda args, what, ctx: self.started.append(args)),
                  mock.patch.object(P, "_run", lambda args, timeout=120: (self.ran.append(args), (0, ["ok"]))[1]),
                  mock.patch.object(P, "_log_file", lambda: Path(self.t("shared-collections.log")))):
            p.start()
            self.addCleanup(p.stop)
        self.ctx = Ctx()

    def test_get_lists_people_and_collections(self):
        sc.add("Old country", str(self.src), listeners=["u2"])
        d = P.get()["data"]
        self.assertEqual([p["uid"] for p in d["people"]][0], "u1", "you first")
        self.assertEqual(d["collections"][0]["listeners"], ["u2"])
        self.assertFalse(d["running"])

    def test_add_asks_first_then_saves_and_starts_the_mirror(self):
        body = {"name": "Old country", "source": str(self.src), "listeners": ["u2"]}
        with self.assertRaises(_Confirm) as cm:
            P.act("add", body, self.ctx)
        self.assertIn("2 songs", str(cm.exception))
        self.assertIn("with u2", str(cm.exception))
        self.assertEqual(sc.collections(), [], "nothing saved before the answer")
        code, out = P.act("add", dict(body, confirmed=True), self.ctx)
        self.assertEqual(code, 200)
        self.assertEqual(self.started, [["sync", "--apply"]])
        self.assertEqual(sc.member_of("u2")[0]["name"], "Old country")

    def test_add_refusals_come_back_as_plain_errors(self):
        for body in ({"name": "", "source": str(self.src)}, {"name": "X", "source": str(self.lib)},
                     {"name": "X", "source": self.t("nowhere")}):
            code, out = P.act("add", body, self.ctx)
            self.assertEqual(code, 400)
            self.assertTrue(out["error"])
        empty = Path(self.t("Empty")); empty.mkdir()
        self.assertEqual(P.act("add", {"name": "X", "source": str(empty)}, self.ctx)[0], 400)
        self.assertEqual(self.started, [])

    def test_member_switch_asks_then_regrants(self):
        sc.add("Old country", str(self.src), listeners=["u2"])
        self.assertEqual(P.act("member", {"id": "old-country", "uid": "u2", "on": True}, self.ctx)[1]["message"], "Nothing changed.")
        with self.assertRaises(_Confirm):
            P.act("member", {"id": "old-country", "uid": "u3", "on": True}, self.ctx)
        code, out = P.act("member", {"id": "old-country", "uid": "u3", "on": True, "confirmed": True}, self.ctx)
        self.assertTrue(out["ok"])
        self.assertEqual(self.ran, [["grant", "--apply"]])
        self.assertEqual(sorted(sc.load()["collections"][0]["listeners"]), ["u2", "u3"])

    def test_remove_and_update_ask_first(self):
        sc.add("Old country", str(self.src), listeners=["u2"])
        for action in ("update", "remove"):
            with self.assertRaises(_Confirm):
                P.act(action, {"id": "old-country"}, self.ctx)
            P.act(action, {"id": "old-country", "confirmed": True}, self.ctx)
        self.assertEqual(self.started, [["sync", "--apply"], ["remove", "old-country", "--apply"]])
        self.assertEqual(P.act("remove", {"id": "nope"}, self.ctx)[0], 400)


if __name__ == "__main__":
    unittest.main()
