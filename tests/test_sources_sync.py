r"""sources.py sync for listeners (23 Nov 2026): the free-space floor (readiness item 14 groundwork) and given-up ids.

Everything runs against a fake users module and temporary folders: no yt-dlp, no network, no library, no users.json.
Covered: the storage guard's 10 GB library floor applies when "min_free_gb" is absent, and nothing is checked while the
guard is off; a floor above the free space holds every download back and records it; a floor below it lets downloads
through; bad floor values keep the default; ids given
up after 3 failures no longer take slots inside the per-run cap; feedhealth.py's "users:space" row (warn, ok, stale, off).
"""
import json, os, shutil, sys, tempfile, time, types, unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402

IDS = ["vid%08d" % i for i in range(10)]          # 11-character ids, like YouTube's


def fake_users(tmp, settings, cap=3):
    owner = {"uid": "u1", "enabled": True, "budgets": {"downloads_per_run": None, "max_songs": None}, "sources": []}
    other = {"uid": "u9", "enabled": True, "budgets": {"downloads_per_run": cap, "max_songs": 3000},
             "sources": [{"id": "s1", "platform": "youtube"}]}
    recs = {"u1": owner, "u9": other}
    return types.SimpleNamespace(
        OWNER_UID="u1", multiuser=lambda: True, all=lambda feature=None: [owner, other], _records=lambda: [owner, other],
        get=lambda uid: json.loads(json.dumps(recs[uid])), setting=lambda name, default=None: settings.get(name, default),
        dir=lambda uid: tmp / "users" / uid, store_dir=lambda uid=None: tmp / "_store",
        trial_dir=lambda uid=None: tmp / "_trials" / (uid or "u1"))


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-sources-"))
        self.s = load_script("sonomill/fetch/sources.py", "sources_under_test")
        p = mock.patch.object(self.s.ytwait, "FILE", self.tmp / "youtube-wait.json")
        p.start()
        self.addCleanup(p.stop)
        self.s.SOURCES_DIR = self.tmp / "sources"
        self.s.SPACE_STATUS = self.s.SOURCES_DIR / "space-status.json"
        self.s.ID_LOCK_DIR = self.tmp / "locks"
        self.s.STORES = (self.tmp / "store-owner", self.tmp / "_store")
        self.s.ARCHIVE = self.tmp / "archive.txt"
        self.s.refresh = lambda uid, dry=False, log=print: {"s1": (True, list(IDS), "ok")}
        self.s.membership = lambda uid, sid: list(IDS)
        self.got = []

        def download(obj, vid, dest, timeout=300):
            self.got.append(vid)
            return True, ""
        self.s.YouTubePlaylist.download = download
        self.free = 100.0
        self.s.free_gb = lambda path=None: self.free
        self.lines = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_sync(self, settings, cap=3, dry=False):
        self.s.users = fake_users(self.tmp, settings, cap)
        return self.s.sync(dry=dry, log=self.lines.append)

    def test_default_floor_when_absent(self):
        # 13 Dec 2026 (roadmap item 20): the storage guard's library floor applies by default (10 GB)
        self.run_sync({})
        self.assertEqual(self.got, IDS[:3])
        self.assertFalse(any("held back" in l for l in self.lines))
        self.free = 4.0
        self.got = []
        self.run_sync({})
        self.assertEqual(self.got, [])
        self.assertEqual(json.loads(self.s.SPACE_STATUS.read_text(encoding="utf-8"))["floor_gb"], 10.0)

    def test_floor_off_when_the_guard_is_off(self):
        self.free = 0.5
        self.run_sync({"storage_guard": {"enabled": False}})
        self.assertEqual(self.got, IDS[:3])
        self.assertFalse(self.s.SPACE_STATUS.exists(), "no status file while the floor is off")

    def test_floor_above_free_space_holds_every_download(self):
        self.free = 12.5
        self.run_sync({"min_free_gb": 20})
        self.assertEqual(self.got, [])
        st = json.loads(self.s.SPACE_STATUS.read_text(encoding="utf-8"))
        self.assertEqual((st["uid"], st["held"], st["floor_gb"], st["free_gb"]), ("u9", 3, 20.0, 12.5))
        self.assertTrue(any("held back 3 download(s)" in l for l in self.lines), self.lines)

    def test_floor_below_free_space_lets_downloads_through(self):
        self.run_sync({"min_free_gb": 20})
        self.assertEqual(self.got, IDS[:3])
        self.assertEqual(json.loads(self.s.SPACE_STATUS.read_text(encoding="utf-8"))["held"], 0)

    def test_unreadable_drive_holds_downloads(self):
        def boom(path=None):
            raise OSError("drive gone")
        self.s.free_gb = boom
        self.run_sync({"min_free_gb": 20})
        self.assertEqual(self.got, [])
        self.assertIsNone(json.loads(self.s.SPACE_STATUS.read_text(encoding="utf-8"))["free_gb"])

    def test_dry_run_writes_nothing(self):
        self.free = 1.0
        self.run_sync({"min_free_gb": 20}, dry=True)
        self.assertEqual(self.got, [])
        self.assertFalse(self.s.SPACE_STATUS.exists())
        self.assertTrue(any("would hold back" in l for l in self.lines), self.lines)

    def test_bad_floor_values_keep_the_default(self):
        for v in (None, True, "20", 0, -5, [20]):
            self.s.users = fake_users(self.tmp, {"min_free_gb": v})
            self.assertEqual(self.s.space_floor_gb(), 10.0, v)
        self.s.users = fake_users(self.tmp, {"min_free_gb": 7.5})
        self.assertEqual(self.s.space_floor_gb(), 7.5)

    def test_given_up_ids_do_not_take_slots(self):
        fails = self.s.SOURCES_DIR / "u9" / "fails.json"
        fails.parent.mkdir(parents=True)
        fails.write_text(json.dumps({IDS[0]: 3, IDS[1]: 3, IDS[2]: 3, IDS[3]: 1}), encoding="utf-8")
        self.s.ytwait.second_chance("u9", {}, 3)       # they had their one more try already
        self.run_sync({})
        self.assertEqual(self.got, [IDS[3], IDS[4], IDS[5]], "the cap of 3 goes to ids still worth trying")
        self.assertTrue(any("3 given up after 3 failed tries" in l for l in self.lines), self.lines)


    def test_youtubes_sign_in_check_stops_the_run_and_costs_no_try(self):
        """22 Dec 2026: it is about the connection, so nothing goes on the listener's give-up list."""
        def download(obj, vid, dest, timeout=300):
            self.got.append(vid)
            return False, "ERROR: Sign in to confirm you're not a bot. Use --cookies"
        self.s.YouTubePlaylist.download = download
        for _ in range(4):
            self.run_sync({})
        self.assertEqual(self.got, [IDS[0]] * 4, "one song asked for per run, never the next one")
        self.assertEqual(json.loads((self.s.SOURCES_DIR / "u9" / "fails.json").read_text()), {})

    def test_songs_given_up_on_before_get_one_more_try_once(self):
        fails = self.s.SOURCES_DIR / "u9" / "fails.json"
        fails.parent.mkdir(parents=True)
        fails.write_text(json.dumps({IDS[0]: 3}), encoding="utf-8")
        self.s.YouTubePlaylist.download = lambda obj, vid, dest, timeout=300: (self.got.append(vid), (vid != IDS[0], "ERROR: x"))[1]
        self.run_sync({})
        self.run_sync({})
        self.assertEqual(self.got.count(IDS[0]), 1)


class MirrorNameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-mirror-name-"))
        self.s = load_script("sonomill/fetch/sources.py", "sources_mirror_names_under_test")
        self.library = self.tmp / "library"
        self.store = self.library / "_store"
        self.store.mkdir(parents=True)
        self.user_dir = self.tmp / "users" / "u9"
        self.sources = [
            {"id": "a", "name": "Rock/Pop"},
            {"id": "b", "name": "Rock:Pop"},
            {"id": "c", "name": "Mix"},
            {"id": "d", "name": "mix"},
            {"id": "e", "name": "Trailing."},
            {"id": "f", "name": "Trailing "},
        ]
        self.s.users = types.SimpleNamespace(
            OWNER_UID="u1", OWNER_FOLDERS=("FULL PLAYLIST V2/",),
            get=lambda uid: {"sources": self.sources}, dir=lambda uid: self.user_dir)
        self.s.sonopaths.LIB = self.library
        self.s.STORES = (self.store,)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_windows_equivalent_source_names_get_stable_unique_stems(self):
        names = [self.s.mirror_name("u9", row["name"], row["id"]) for row in self.sources]
        self.assertEqual(len({name.casefold() for name in names}), len(names))
        self.assertEqual(names, [self.s.mirror_name("u9", row["name"], row["id"]) for row in self.sources])

    def test_first_source_keeps_its_name_when_a_colliding_one_is_added(self):
        """BUG-09 (7 Dec 2026): only the later source gets the suffix; the existing list file is never renamed."""
        self.assertEqual(self.s.mirror_name("u9", "Rock/Pop", "a"), "Rock_Pop")
        self.assertEqual(self.s.mirror_name("u9", "Mix", "c"), "Mix")
        self.assertTrue(self.s.mirror_name("u9", "Rock:Pop", "b").startswith("Rock_Pop ~"))
        self.assertTrue(self.s.mirror_name("u9", "mix", "d").startswith("mix ~"))

    def test_write_mirror_keeps_both_sanitized_name_collisions(self):
        (self.store / "track-a.mp3").write_bytes(b"a")
        (self.store / "track-b.mp3").write_bytes(b"b")
        self.s.write_mirror("u9", {"id": "a", "name": "Rock/Pop"}, ["track-a"] , log=lambda _: None)
        self.s.write_mirror("u9", {"id": "b", "name": "Rock:Pop"}, ["track-b"], log=lambda _: None)
        files = sorted((self.library / "_playlists" / "u9").glob("*.m3u8"))
        self.assertEqual(len(files), 2)
        self.assertEqual({f.read_text(encoding="utf-8").splitlines()[-1] for f in files},
                         {"../../_store/track-a.mp3", "../../_store/track-b.mp3"})


class SpaceRowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-space-row-"))
        self.fh = load_script("sonomill/ops/feedhealth.py", "feedhealth_under_test")
        self.status = self.tmp / "space-status.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rows(self, floor, status):
        if status is not None:
            self.status.write_text(json.dumps(status), encoding="utf-8")
        src = types.SimpleNamespace(space_floor_gb=lambda: floor, SPACE_STATUS=self.status)
        return self.fh._space_rows(src)

    def test_held_is_a_warning_by_uid(self):
        r = self.rows(20.0, {"t": time.time(), "uid": "u9", "floor_gb": 20.0, "free_gb": 12.5, "held": 4})
        self.assertEqual((r[0]["key"], r[0]["level"]), ("users:space", "warn"))
        self.assertIn("12.5 GB free", r[0]["text"]); self.assertIn("u9 had 4", r[0]["text"])

    def test_not_held_is_ok(self):
        r = self.rows(20.0, {"t": time.time(), "uid": "u9", "floor_gb": 20.0, "free_gb": 300.0, "held": 0})
        self.assertEqual(r[0]["level"], "ok")

    def test_no_row_when_off_stale_or_missing(self):
        self.assertEqual(self.rows(None, {"t": time.time(), "held": 2}), [])
        self.assertEqual(self.rows(20.0, {"t": time.time() - 2 * 86400, "held": 2}), [])
        self.status.unlink()
        self.assertEqual(self.rows(20.0, None), [])
        self.assertEqual(self.fh._space_rows(None), [])


if __name__ == "__main__":
    unittest.main()
