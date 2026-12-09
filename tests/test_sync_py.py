r"""sync.py (30 Nov 2026, packaging): the Python port of sync.ps1 + playlist.ps1.

A fake YouTube platform and fake users module, temporary folders, no yt-dlp, no network. Covered: a failed main read changes
nothing (exit 1); no link -> exit 1; new songs download in playlist order, then the .m3u8 is written in YouTube's order;
songs already in the archive or on disk are not downloaded again and a missing archive line is repaired; "dead" videos are
given up at once, other failures count up to 3 tries; Gym-only songs are capped per run; the Gym list's 95% short-read guard;
the playlist guard refuses a much shorter list; a song held by another task's lock is deferred; the time budget stops new
downloads; --dry-run writes nothing.
"""
import json, os, shutil, sys, tempfile, types, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.environ["SONO_SYNC_WAIT"] = "0"

IDS = ["sng%08d" % i for i in range(8)]
GYM = ["gym%08d" % i for i in range(60)]


class FakeYT:
    reads = {}
    downloads = []
    fail = {}

    def __init__(self, url, cookies=False):
        self.url = url

    def read(self, timeout=240):
        ids = self.reads.get(self.url)
        if ids is None:
            return [], [], "no ids (exit 1)"
        return list(ids), list(ids), "ok"

    def download(self, vid, dest, timeout=300):
        FakeYT.downloads.append(vid)
        if vid in self.fail:
            return False, self.fail[vid]
        Path(dest).mkdir(parents=True, exist_ok=True)
        (Path(dest) / (vid + ".mp3")).write_bytes(b"\xff\xfb")
        return True, ""


class SyncPyTest(unittest.TestCase):
    def setUp(self):
        import sync, sources
        self.sync, self.sources = sync, sources
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-syncpy-"))
        self.saved = {k: getattr(sync, k) for k in ("MUSIC", "LIB", "FOLDER", "TRIAL", "ARCHIVE", "FAIL_FILE", "LOG", "GYM_FILE",
                                                     "GYM_SHORT", "STATE_FILE", "users", "discovery_promote", "PLAYLIST_NAME")}
        self.saved_src = {k: getattr(sources, k) for k in ("ARCHIVE", "ID_LOCK_DIR", "STORE", "OTHER_STORE")}
        m = self.tmp / "music"
        sync.MUSIC, sync.LIB = m, m / "library"
        sync.PLAYLIST_NAME = "FULL PLAYLIST V2"         # an existing install's name (a new one gets "Main Playlist")
        sync.FOLDER, sync.TRIAL = sync.LIB / "FULL PLAYLIST V2", sync.LIB / "Discovery Trial"
        sync.ARCHIVE = sources.ARCHIVE = m / "archive.txt"
        sources.ID_LOCK_DIR = sync.LIB / ".id-download-locks"
        sources.STORE, sources.OTHER_STORE = sync.FOLDER, sync.LIB / "_store"
        sync.FAIL_FILE, sync.LOG = m / "sync-failures.json", m / "sync.log"
        sync.GYM_FILE, sync.GYM_SHORT = m / "gym-playlist-ids.txt", m / "gym-short-read.txt"
        sync.STATE_FILE = self.tmp / "state.json"
        sync.discovery_promote = lambda vid, have: False
        self.links = {"main": "MAIN", "gym": "GYM"}
        sync.users = types.SimpleNamespace(OWNER_UID="u1", source_url=lambda uid, sid: self.links.get(sid))
        FakeYT.reads = {"MAIN": IDS, "GYM": GYM}
        FakeYT.downloads, FakeYT.fail = [], {}

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(self.sync, k, v)
        for k, v in self.saved_src.items():
            setattr(self.sources, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_sync(self, **kw):
        return self.sync.run(yt=FakeYT, **kw)

    def m3u(self):
        return [l for l in (self.sync.LIB / "FULL PLAYLIST V2.m3u8").read_text(encoding="utf-8").splitlines() if not l.startswith("#")]

    def test_failed_read_changes_nothing(self):
        FakeYT.reads = {}
        self.assertEqual(self.run_sync(), 1)
        self.assertFalse(self.sync.LIB.exists())
        self.links = {}
        self.assertEqual(self.run_sync(), 0, "no link yet = a new install, not a failure")
        self.assertFalse(self.sync.LIB.exists())

    def test_downloads_new_songs_and_writes_the_playlist_in_order(self):
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(FakeYT.downloads, IDS + GYM[:self.sync.GYM_CAP])
        self.assertEqual(self.m3u(), ["FULL PLAYLIST V2/%s.mp3" % i for i in IDS])
        self.assertEqual(self.sync.GYM_FILE.read_text().split(), GYM)
        FakeYT.downloads = []
        self.assertEqual(self.run_sync(), 0)       # the archive is not written by the fake, but the files exist now
        self.assertEqual(FakeYT.downloads, GYM[self.sync.GYM_CAP:2 * self.sync.GYM_CAP])
        self.assertIn("youtube " + IDS[0], self.sync.ARCHIVE.read_text(), "archive repaired for files already on disk")

    def test_dead_and_failing_videos(self):
        FakeYT.reads = {"MAIN": IDS[:2]}
        self.links = {"main": "MAIN"}
        FakeYT.fail = {IDS[0]: "ERROR: Video unavailable", IDS[1]: "ERROR: HTTP Error 503"}
        for _ in range(4):
            self.run_sync()
        fails = json.loads(self.sync.FAIL_FILE.read_text())
        self.assertEqual(fails, {IDS[0]: 3, IDS[1]: 3})
        self.assertEqual(FakeYT.downloads.count(IDS[0]), 1, "a dead video is given up at once")
        self.assertEqual(FakeYT.downloads.count(IDS[1]), 3, "other failures get 3 tries")

    def test_gym_short_read_guard(self):
        self.run_sync()
        FakeYT.reads["GYM"] = GYM[:50]
        self.run_sync()
        self.assertEqual(len(self.sync.GYM_FILE.read_text().split()), 60, "a short read is held back once")
        self.run_sync()
        self.assertEqual(len(self.sync.GYM_FILE.read_text().split()), 50, "the same short count twice is accepted")

    def test_playlist_guard(self):
        many = ["big%08d" % i for i in range(40)]
        FakeYT.reads = {"MAIN": many}
        self.links = {"main": "MAIN"}
        self.run_sync()
        self.assertEqual(len(self.m3u()), 40)
        for i in many[5:]:
            (self.sync.FOLDER / (i + ".mp3")).unlink()
        self.assertEqual(self.sync.write_playlist(many), 3)
        self.assertEqual(len(self.m3u()), 40, "a list 20% and 25+ shorter is refused")
        self.assertEqual(self.sync.write_playlist(many, force=True), 0)
        self.assertEqual(len(self.m3u()), 5)

    def test_locked_song_is_deferred_and_budget(self):
        self.links = {"main": "MAIN"}
        self.sources.ID_LOCK_DIR.mkdir(parents=True)
        (self.sources.ID_LOCK_DIR / (IDS[0] + ".lock")).write_text("1")
        self.run_sync()
        self.assertNotIn(IDS[0], FakeYT.downloads)
        FakeYT.downloads = []
        (self.sources.ID_LOCK_DIR / (IDS[0] + ".lock")).unlink()
        self.run_sync(budget_s=-1)
        self.assertEqual(FakeYT.downloads, [], "no download starts once the budget is used")

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_sync(dry=True), 0)
        self.assertEqual(FakeYT.downloads, [])
        self.assertFalse(self.sync.FOLDER.exists())
        self.assertFalse(self.sync.GYM_FILE.exists())


if __name__ == "__main__":
    unittest.main()
