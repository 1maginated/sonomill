r"""Listener write paths (MU-06, 23 Nov 2026; docs/NEXT10_20261122.md item 4, docs/BACKLOG.md MU-06).

The four write paths that act for one listener and must never touch another's things:
  - listener_library.py sync (hard links + rewritten lists) and setup (Navidrome library and grants);
  - nd_admin.py claim (hands file playlists to the user their path names);
  - D:\Music\daily-mixes.py user_scope (which songs a listener's mixes may use, and where the lists go);
  - users-admin.py add and remove (users.json / users.secrets.json records).

Everything runs in a temporary folder: users.CONFIG / SECRETS / USERS_DIR point at temp files, sonopaths.LIB and MUSIC
at a temp library, Navidrome is a fake that records every call, and the playlist table is a throw-away SQLite file.
Nothing reads or writes the real users.json, navidrome.db, D:\Music or Navidrome. Listeners are named by uid only.
"""
import contextlib, errno, importlib.util, io, json, os, sqlite3, sys, unittest
from pathlib import Path
from unittest import mock

from _fixtures import REPO, TempCase, load_script   # noqa: E402  (also puts the repo on sys.path)

import sonopaths  # noqa: E402
from sonomill.core import users  # noqa: E402
from sonomill.accounts import library as ll  # noqa: E402
from sonomill.accounts import navidrome as nd_admin  # noqa: E402
from sonomill.core import ndread  # noqa: E402
from sonomill.fetch import sources  # noqa: E402

DAILY_MIXES = Path(sonopaths.MUSIC) / "daily-mixes.py"

CONFIG = {
    "version": 1, "multiuser": True,
    "users": [
        {"uid": "u1", "role": "owner", "nd_user_id": "nd-owner"},
        {"uid": "u2", "role": "user", "nd_user_id": "nd-u2", "delivery": "files",
         "sources": [{"platform": "youtube", "id": "main", "role": "main"}]},
        {"uid": "u3", "role": "user", "nd_user_id": "nd-u3", "delivery": "files",
         "sources": [{"platform": "youtube", "id": "main", "role": "main"}]},
        {"uid": "u4", "role": "user", "nd_user_id": "nd-u4", "enabled": False},
    ],
}


class ListenerCase(TempCase):
    """A temp users.json (u1 owner, u2 and u3 enabled, u4 disabled), a temp library and temp listener roots."""
    config = CONFIG

    def setUp(self):
        super().setUp()
        self.lib = Path(self.t("library"))
        self.lib.mkdir()
        self.music = Path(self.tmp)
        self.cfg = Path(self.t("users.json"))
        self.cfg.write_text(json.dumps(self.config), encoding="utf-8")
        self.sec = Path(self.t("users.secrets.json"))
        env = {k: v for k, v in os.environ.items() if k not in ("SONO_UID", "SONO_MULTIUSER")}
        for p in (mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(users, "CONFIG", self.cfg),
                  mock.patch.object(users, "SECRETS", self.sec),
                  mock.patch.object(users, "USERS_DIR", Path(self.t("digest-users"))),
                  mock.patch.object(sonopaths, "LIB", self.lib),
                  mock.patch.object(sonopaths, "MUSIC", self.music),
                  mock.patch.object(ll, "LISTENERS", self.music / "listeners"),
                  mock.patch.object(ll, "NDIGNORE", self.lib / ".ndignore")):
            p.start()
            self.addCleanup(p.stop)
        self.assertIsNone(users.load_error(), "the temp users.json must load")

    def song(self, rel, sidecar=False):
        p = self.lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"audio " + rel.encode("utf-8"))
        if sidecar:
            p.with_suffix(".lrc").write_text("[00:01.00] words", encoding="utf-8")
        return p

    def playlist(self, uid, name, lines):
        d = self.lib / "_playlists" / uid
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text("#EXTM3U\n" + "\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ listener_library.py sync
class SyncTest(ListenerCase):
    def setUp(self):
        super().setUp()
        self.a = self.song("FULL PLAYLIST V2/vidA.mp3", sidecar=True)   # held by the owner and u2
        self.b = self.song("_store/vidB.mp3")                           # u2 only
        self.c = self.song("_store/vidC.mp3")                           # u3 only
        self.song("_store/vidX.mp3")                                    # nobody's list names it
        (self.music / "outside.mp3").write_bytes(b"not in the library")
        self.playlist("u2", "Mix.m3u8", ["../../FULL PLAYLIST V2/vidA.mp3", "../../_store/vidB.mp3",
                                         "../../../outside.mp3", "../../_store/gone.mp3"])
        self.playlist("u3", "Mine.m3u8", ["../../_store/vidC.mp3"])
        self.playlist("u4", "Paused.m3u8", ["../../_store/vidB.mp3"])
        self.logs = []

    def run_sync(self, apply, only=None):
        return ll.sync(apply=apply, only=only, log=self.logs.append)

    def test_dry_run_writes_nothing(self):
        total = self.run_sync(apply=False)
        self.assertFalse((self.music / "listeners").exists(), "a dry run must not create the listener roots")
        self.assertFalse((self.lib / ".ndignore").exists())
        self.assertEqual(total["linked"], 4)          # u2: vidA, its .lrc, vidB; u3: vidC
        self.assertEqual(total["lists"], 2)
        self.assertEqual(total["missing"], 2)         # the file outside the library and the missing one
        self.assertIn("(dry run)", self.logs[-1])

    def test_apply_links_only_each_listeners_own_songs(self):
        self.run_sync(apply=True)
        u2, u3 = self.music / "listeners" / "u2", self.music / "listeners" / "u3"
        self.assertEqual(sorted(p.relative_to(u2 / "songs").as_posix() for p in (u2 / "songs").rglob("*") if p.is_file()),
                         ["FULL PLAYLIST V2/vidA.lrc", "FULL PLAYLIST V2/vidA.mp3", "_store/vidB.mp3"])
        self.assertEqual(sorted(p.relative_to(u3 / "songs").as_posix() for p in (u3 / "songs").rglob("*") if p.is_file()),
                         ["_store/vidC.mp3"])
        self.assertTrue(os.path.samefile(u2 / "songs" / "FULL PLAYLIST V2" / "vidA.mp3", self.a), "a hard link, not a copy")
        self.assertTrue(os.path.samefile(u2 / "songs" / "_store" / "vidB.mp3", self.b))
        self.assertFalse((self.music / "listeners" / "u4").exists(), "a disabled listener is not synced")
        self.assertFalse(any(p.name == "outside.mp3" for p in (self.music / "listeners").rglob("*")),
                         "nothing from outside the library may be linked")
        text = (u2 / "_playlists" / "u2" / "Mix.m3u8").read_text(encoding="utf-8")
        self.assertEqual(text.splitlines(), ["#EXTM3U", "../../songs/FULL PLAYLIST V2/vidA.mp3", "../../songs/_store/vidB.mp3"])
        self.assertEqual((self.lib / ".ndignore").read_text(encoding="utf-8").split(), list(ll.IGNORED))

    def test_duplicate_basenames_keep_their_library_paths(self):
        self.song("_store/album-a/shared.mp3", sidecar=True)
        self.song("_store/album-b/shared.mp3")
        self.playlist("u2", "Albums.m3u8", ["../../_store/album-a/shared.mp3", "../../_store/album-b/shared.mp3"])
        songs, lists, missing = ll.plan_user("u2")
        root = self.music / "listeners" / "u2" / "songs"
        self.assertEqual(missing, 2)  # the two unsafe/missing entries from the baseline playlist
        self.assertIn(root / "_store" / "album-a" / "shared.mp3", songs)
        self.assertIn(root / "_store" / "album-b" / "shared.mp3", songs)
        self.assertIn(root / "_store" / "album-a" / "shared.lrc", songs)
        text = lists[root.parent / "_playlists" / "u2" / "Albums.m3u8"]
        self.assertEqual(text.splitlines(), ["#EXTM3U", "../../songs/_store/album-a/shared.mp3",
                                              "../../songs/_store/album-b/shared.mp3"])

    def test_cross_device_link_uses_staged_copy_for_new_and_relinked_files(self):
        def cross_device(*args, **kwargs):
            raise OSError(errno.EXDEV, "cross-device link")

        with mock.patch.object(ll.os, "link", side_effect=cross_device):
            self.run_sync(apply=True, only="u2")
        dst = self.music / "listeners" / "u2" / "songs" / "_store" / "vidB.mp3"
        self.assertEqual(dst.read_bytes(), self.b.read_bytes())
        self.assertFalse(os.path.samefile(dst, self.b), "cross-device fallback must copy the bytes")
        with mock.patch.object(ll.os, "link", side_effect=cross_device):
            again = self.run_sync(apply=True, only="u2")
        self.assertEqual(again["relinked"], 0, "an unchanged fallback copy must not be recopied on every sync")

        self.b.unlink()
        self.b.write_bytes(b"replacement audio")
        with mock.patch.object(ll.os, "link", side_effect=cross_device):
            total = self.run_sync(apply=True, only="u2")
        self.assertEqual(total["relinked"], 1)
        self.assertEqual(dst.read_bytes(), b"replacement audio")
        self.assertFalse(os.path.samefile(dst, self.b))

    def test_second_run_changes_nothing(self):
        self.run_sync(apply=True)
        again = self.run_sync(apply=True)
        self.assertEqual((again["linked"], again["relinked"], again["lists"]), (0, 0, 0))

    def test_only_one_uid(self):
        self.run_sync(apply=True, only="u3")
        self.assertFalse((self.music / "listeners" / "u2").exists())
        self.assertTrue((self.music / "listeners" / "u3" / "songs" / "_store" / "vidC.mp3").exists())

    def test_replaced_file_is_relinked_and_unreferenced_link_kept(self):
        self.run_sync(apply=True)
        sd = self.music / "listeners" / "u2" / "songs"
        (sd / "old-song.mp3").write_bytes(b"left over")             # no list names it any more
        self.b.unlink()                                             # a tag writer replaced the library file
        self.b.write_bytes(b"new audio")
        total = self.run_sync(apply=True)
        self.assertEqual(total["relinked"], 1)
        self.assertTrue(os.path.samefile(sd / "_store" / "vidB.mp3", self.b))
        self.assertTrue((sd / "old-song.mp3").exists(), "an unreferenced song is only counted, never deleted")
        self.assertEqual(total["stale"], 1)

    def test_old_flat_links_are_moved_not_duplicated(self):
        """BUG-01 (7 Dec 2026): the 4 Dec layout change must not leave the old songs/<name> links next to the new ones."""
        sd = self.music / "listeners" / "u2" / "songs"
        sd.mkdir(parents=True)
        os.link(self.a, sd / "vidA.mp3")                            # the pre-4-Dec flat layout
        os.link(self.a.with_suffix(".lrc"), sd / "vidA.lrc")
        os.link(self.b, sd / "vidB.mp3")
        (sd / "unrelated.mp3").write_bytes(b"not in any list")      # unmatched: kept
        (sd / "vidC.mp3").write_bytes(b"same name, other file")     # vidC is u3's; never touched for u2
        dry = self.run_sync(apply=False, only="u2")
        self.assertEqual(dry["migrated"], 3)
        self.assertTrue((sd / "vidA.mp3").exists(), "a dry run removes nothing")
        total = self.run_sync(apply=True, only="u2")
        self.assertEqual(total["migrated"], 3)
        self.assertFalse((sd / "vidA.mp3").exists())
        self.assertFalse((sd / "vidA.lrc").exists())
        self.assertFalse((sd / "vidB.mp3").exists())
        self.assertTrue(os.path.samefile(sd / "FULL PLAYLIST V2" / "vidA.mp3", self.a))
        self.assertTrue((sd / "unrelated.mp3").exists())
        self.assertTrue((sd / "vidC.mp3").exists())
        self.assertEqual(self.run_sync(apply=True, only="u2")["migrated"], 0)

    def test_existing_ndignore_lines_are_kept(self):
        (self.lib / ".ndignore").write_text("Thumbs\n_store\n", encoding="utf-8")
        self.run_sync(apply=True)
        self.assertEqual((self.lib / ".ndignore").read_text(encoding="utf-8").split(), ["Thumbs", "_store", "_trials", "_playlists"])


# ------------------------------------------------------------------ listener_library.py setup
class FakeNative:
    """Navidrome's native API as setup() uses it: libraries, per-user grants and the account list. Records every call."""
    def __init__(self, libs, grants, admins=()):
        self.libs = [dict(l) for l in libs]
        self.grants = {k: list(v) for k, v in grants.items()}
        self.admins = set(admins)
        self.calls = []

    def _raw(self, method, path, body=None):
        self.calls.append((method, path, body))
        parts = path.strip("/").split("/")
        if (method, path) == ("GET", "/api/library"):
            return [dict(l) for l in self.libs]
        if (method, path) == ("POST", "/api/library"):
            new = {"id": max(l["id"] for l in self.libs) + 1, "path": body["path"], "name": body["name"]}
            self.libs.append(new)
            return {"id": str(new["id"])}
        if method == "GET" and parts[:2] == ["api", "user"] and len(parts) == 3:
            return {"id": parts[2], "isAdmin": parts[2] in self.admins,
                    "libraries": [{"id": i} for i in self.grants.get(parts[2], [])]}
        if method == "PUT" and parts[:2] == ["api", "user"] and parts[3:] == ["library"]:
            self.grants[parts[2]] = list(body["libraryIds"])
            return {}
        raise AssertionError("unexpected call %s %s" % (method, path))

    def users(self):
        return [{"id": n, "isAdmin": n in self.admins} for n in ("nd-owner", "nd-u2", "nd-u3", "nd-svc")]

    def writes(self):
        return [c for c in self.calls if c[0] in ("POST", "PUT", "DELETE")]


class SetupTest(ListenerCase):
    def setUp(self):
        super().setUp()
        # Navidrome granted the owner's library to the new account, and the owner picked up a stray grant
        self.api = FakeNative(libs=[{"id": 1, "path": "/music"}, {"id": 5, "path": "/listeners/u3"}],
                              grants={"nd-owner": [1, 5], "nd-u2": [1], "nd-u3": [5]}, admins={"nd-svc"})
        p = mock.patch.object(nd_admin, "connect", lambda *a, **k: self.api)
        p.start()
        self.addCleanup(p.stop)
        self.logs = []

    def test_dry_run_writes_nothing(self):
        ll.setup("u2", apply=False, log=self.logs.append)
        self.assertEqual(self.api.writes(), [])
        self.assertFalse((self.music / "listeners" / "u2").exists())
        self.assertTrue(any("would create" in l for l in self.logs))

    def test_apply_grants_only_their_own_library(self):
        ll.setup("u2", apply=True, log=self.logs.append)
        lib = next(l for l in self.api.libs if l["path"] == "/listeners/u2")
        self.assertEqual(self.api.grants["nd-u2"], [lib["id"]], "the listener sees only their own library")
        self.assertEqual(self.api.grants["nd-owner"], [1], "the owner keeps only the owner's library")
        self.assertEqual(self.api.grants["nd-u3"], [5], "another listener's grants are untouched")
        self.assertTrue((self.music / "listeners" / "u2" / "songs").is_dir())

    def test_second_apply_writes_nothing(self):
        ll.setup("u2", apply=True, log=self.logs.append)
        n = len(self.api.writes())
        ll.setup("u2", apply=True, log=self.logs.append)
        self.assertEqual(len(self.api.writes()), n)

    def test_refuses_owner_and_unknown_uid(self):
        for uid in ("u1", "u9"):
            with self.assertRaises(SystemExit):
                ll.setup(uid, apply=True, log=self.logs.append)
        self.assertEqual(self.api.writes(), [])


# ------------------------------------------------------------------ nd_admin.py claim
PLAYLIST_ROWS = [
    ("a", "/music/_playlists/u2/Mix.m3u8", "nd-svc"),            # u2's list, still the service admin's -> u2
    ("b", "/listeners/u2/_playlists/u2/Mix.m3u8", "nd-svc"),     # the copy in u2's own library -> u2
    ("c", "/listeners/u3/_playlists/u3/Mine.m3u8", "nd-u3"),     # already u3's
    ("d", "/music/_playlists/u9/Other.m3u8", "nd-svc"),          # nobody registered as u9: left alone
    ("e", "/music/_playlists/u2", "nd-svc"),                     # not _playlists/<uid>/<file>: left alone
    ("f", "/music/Daily - Hype.m3u8", "nd-svc"),                 # the owner's own list file -> u1
    ("g", "", "nd-svc"),                                         # not from a file
    ("h", "/music/Daily - Calm.m3u8", "nd-owner"),               # already the owner's
    ("i", "/elsewhere/list.m3u8", "nd-svc"),                     # outside every library: left alone
]


class FakeClaimAPI:
    def __init__(self, live_owner, fail=()):
        self.live_owner, self.fail = dict(live_owner), set(fail)
        self.handed = []

    def playlist(self, pid):
        return {"id": pid, "ownerId": self.live_owner.get(pid)}

    def set_owner(self, pid, owner_id, public=False):
        if pid in self.fail:
            raise RuntimeError("PUT /api/playlist/%s -> HTTP 500" % pid)
        self.handed.append((pid, owner_id, public))


class ClaimTest(ListenerCase):
    def setUp(self):
        super().setUp()
        self.con = sqlite3.connect(self.t("snapshot.db"))
        self.addCleanup(self.con.close)
        self.con.execute("create table playlist (id text primary key, path text, owner_id text)")
        self.con.executemany("insert into playlist values (?, ?, ?)", PLAYLIST_ROWS)
        self.con.commit()
        self.logs = []

    def test_each_list_goes_to_the_user_its_path_names(self):
        self.assertEqual(nd_admin.wanted_owners(self.con),
                         {"a": ("u2", "nd-u2"), "b": ("u2", "nd-u2"), "f": ("u1", "nd-owner")})

    def test_dry_run_calls_nothing(self):
        def no_connect(*a, **k):
            raise AssertionError("a dry run must not sign in to Navidrome")
        with mock.patch.object(nd_admin, "connect", no_connect):
            n = nd_admin.claim(apply=False, con=self.con, log=self.logs.append)
        self.assertEqual(n, 3)
        self.assertIn("(dry run)", self.logs[0])

    def test_apply_hands_over_private_and_skips_live_owner_and_failures(self):
        # "b" is already u2's in the live database (the snapshot lags); handing "f" fails: the others still go through
        api = FakeClaimAPI(live_owner={"a": "nd-svc", "b": "nd-u2", "f": "nd-svc"}, fail={"f"})
        done = nd_admin.claim(apply=True, api=api, con=self.con, log=self.logs.append)
        self.assertEqual(api.handed, [("a", "nd-u2", False)], "handed to the right user, never public")
        self.assertEqual(done, 1)
        self.assertTrue(any(l.strip().startswith("u1:") for l in self.logs), "the failure is logged by uid")
        self.assertIn("handed over 1 of 3", self.logs[-1])


# ------------------------------------------------------------------ D:\Music\daily-mixes.py user_scope
def _load_daily_mixes():
    spec = importlib.util.spec_from_file_location("daily_mixes_under_test", str(DAILY_MIXES))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SONGS = {
    "FULL PLAYLIST V2/vidA.mp3": ["Pop"],    # the owner's; u2 holds it too
    "FULL PLAYLIST V2/vidD.mp3": ["Rock"],   # the owner's only
    "Discovery Trial/vidT.mp3": ["Pop"],     # the owner's trial
    "Other Folder/vidA.mp3": ["Pop"],        # same stem as a u2 song, but not in a store folder
    "_store/vidB.mp3": ["Rock"],             # u3's
    "_store/vidC.mp3": ["Jazz"],             # u2's Discovery keep
    "_trials/u2/vidE.mp3": ["Pop"],          # u2's trial
    "_trials/u3/vidF.mp3": ["Pop"],          # u3's trial
    "_playlists/u2/vidG.mp3": ["Pop"],       # never a song source
}
REFS = {"vidA": {("u2", "main"), ("u1", "main")}, "vidB": {("u3", "main")}, "vidC": {("u2", "discovery")},
        "vidD": {("u1", "main")}}


@unittest.skipUnless(DAILY_MIXES.exists(), "D:\\Music\\daily-mixes.py is not on this machine")
class DailyMixScopeTest(ListenerCase):
    def setUp(self):
        super().setUp()
        self.dm = _load_daily_mixes()

    def scope(self, uid, rec=None, refs=REFS):
        get = (lambda u: dict(rec, uid=u)) if rec is not None else users.get
        with mock.patch.object(users, "current", lambda: uid), mock.patch.object(users, "get", get), \
             mock.patch.object(users, "state_dir", lambda u=None: Path(self.tmp) / "state" / (u or uid)), \
             mock.patch.object(sources, "refs", refs if callable(refs) else (lambda *a, **k: refs)):
            return self.dm.user_scope(dict(SONGS), self.lib)

    def test_owner_gets_only_the_owner_folders(self):
        keep, trial, out, prefix = self.scope("u1")
        self.assertEqual(sorted(keep), ["Discovery Trial/vidT.mp3", "FULL PLAYLIST V2/vidA.mp3",
                                        "FULL PLAYLIST V2/vidD.mp3", "Other Folder/vidA.mp3"])
        self.assertEqual((trial, out, prefix), ("Discovery Trial/", self.lib, ""))

    def test_listener_gets_only_their_own_songs(self):
        keep, trial, out, prefix = self.scope("u2")
        self.assertEqual(sorted(keep), ["FULL PLAYLIST V2/vidA.mp3", "_store/vidC.mp3", "_trials/u2/vidE.mp3"])
        self.assertEqual((trial, out, prefix), ("_trials/u2/", self.lib / "_playlists" / "u2", "../../"))

    def test_other_listener_does_not_see_u2s_songs(self):
        keep, _t, out, _p = self.scope("u3")
        self.assertEqual(sorted(keep), ["_store/vidB.mp3", "_trials/u3/vidF.mp3"])
        self.assertEqual(out, self.lib / "_playlists" / "u3")

    def test_preview_delivery_writes_to_their_state(self):
        _k, _t, out, _p = self.scope("u2", rec={"delivery": "preview"})
        self.assertEqual(out, Path(self.tmp) / "state" / "u2" / "mixes")

    def test_unreadable_sources_fail_closed(self):
        def broken(*a, **k):
            raise OSError("sources unreadable")
        with self.assertRaises(OSError):
            self.scope("u2", refs=broken)


# ------------------------------------------------------------------ users-admin.py add and remove
ADMIN_CONFIG = {"version": 1, "multiuser": True,
                "users": [{"uid": "u1", "role": "owner"},
                          {"uid": "u2", "role": "user", "nd_user_id": "nd-u2", "enabled": True,
                           "sources": [{"platform": "youtube", "id": "main", "role": "main"}]}]}
LINK = "https://example.invalid/playlist-for-new-listener"
U2_SECRET = {"u2": {"sources": {"main": "https://example.invalid/u2-list"}, "receiver_token": "f" * 32}}


class UsersAdminTest(ListenerCase):
    config = ADMIN_CONFIG

    def setUp(self):
        super().setUp()
        self.sec.write_text(json.dumps(U2_SECRET), encoding="utf-8")
        from sonomill.ops import funnelstat
        def no_db(*a, **k):
            raise RuntimeError("no database in a test")
        for p in (mock.patch.object(funnelstat, "status", return_value={}),
                  mock.patch.object(ndread, "connect", no_db),
                  mock.patch.object(sources, "SOURCES_DIR", self.music / "sources")):
            p.start()
            self.addCleanup(p.stop)
        self.ua = load_script("sonomill/accounts/admin.py", "users_admin_under_test")
        self.before = (self.cfg.read_bytes(), self.sec.read_bytes())

    def run_cmd(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.ua.main(list(argv))
        return code, out.getvalue()

    def add(self, *extra, uid="u3", nd="nd-u3"):
        return self.run_cmd("add", "--uid", uid, "--display", "Third", "--nd-id", nd, "--youtube", LINK, *extra)

    def unchanged(self):
        self.assertEqual((self.cfg.read_bytes(), self.sec.read_bytes()), self.before)
        self.assertEqual(sorted(p.name for p in Path(self.tmp).glob("users*.bak-mu-*")), [])

    def test_add_dry_run_writes_nothing(self):
        _c, out = self.add()
        self.unchanged()
        self.assertFalse((users.USERS_DIR / "u3").exists())
        self.assertNotIn(LINK, out)

    def test_add_apply_writes_a_new_listener_record(self):
        _c, out = self.add("--apply")
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        rec = next(u for u in cfg["users"] if u["uid"] == "u3")
        self.assertEqual((rec["role"], rec["enabled"], rec["delivery"], rec["nd_user_id"]), ("user", True, "files", "nd-u3"))
        self.assertEqual(rec["features"], users.NEW_USER_FEATURES)
        self.assertEqual(rec["budgets"], users.NEW_USER_BUDGETS)
        self.assertEqual(cfg["users"][:2], ADMIN_CONFIG["users"], "existing records are untouched")
        sec = json.loads(self.sec.read_text(encoding="utf-8"))
        self.assertEqual(sec["u2"], U2_SECRET["u2"])
        self.assertEqual(sec["u3"]["sources"], {"main": LINK})
        tok = sec["u3"]["receiver_token"]
        self.assertRegex(tok, r"^[0-9a-f]{32}$")
        self.assertIn(tok, (users.USERS_DIR / "u3" / "receiver-token.txt").read_text(encoding="utf-8"))
        self.assertNotIn(tok, out, "the token goes to a file, never to the screen")
        self.assertNotIn(LINK, out)
        self.assertEqual(len(list(Path(self.tmp).glob("users.json.bak-mu-*"))), 1, "users.json is backed up first")
        self.assertIsNone(users.load_error(), "the written users.json still passes users.py validation")
        self.assertEqual(users.get("u3")["nd_user_id"], "nd-u3")

    def test_add_refuses_owner_bad_duplicate_uid_and_reused_account(self):
        for uid, nd in (("u1", "nd-new"), ("U3", "nd-new"), ("u2", "nd-new"), ("u3", "nd-u2")):
            with self.subTest(uid=uid, nd=nd), self.assertRaises(SystemExit):
                self.add("--apply", uid=uid, nd=nd)
        self.unchanged()

    def test_remove_dry_run_writes_nothing(self):
        self.run_cmd("remove", "u2")
        self.unchanged()

    def test_remove_apply_drops_only_that_listener_and_deletes_no_files(self):
        left = self.music / "listeners" / "u2" / "songs"
        left.mkdir(parents=True)
        (left / "vidB.mp3").write_bytes(b"audio")
        _c, out = self.run_cmd("remove", "u2", "--apply")
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual([u["uid"] for u in cfg["users"]], ["u1"])
        self.assertNotIn("u2", json.loads(self.sec.read_text(encoding="utf-8")))
        self.assertTrue((left / "vidB.mp3").exists(), "remove deletes nothing on disk")
        self.assertIn("left behind after remove", out)
        self.assertIn(str(self.music / "listeners" / "u2"), out)
        self.assertNotIn("u2-list", out, "the listener's link is never printed")

    def test_remove_refuses_owner_and_unknown_uid(self):
        for uid in ("u1", "u9"):
            with self.subTest(uid=uid), self.assertRaises(SystemExit):
                self.run_cmd("remove", uid, "--apply")
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
