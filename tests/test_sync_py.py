r"""sync.py (30 Nov 2026, packaging): the Python port of sync.ps1 + playlist.ps1.

A fake YouTube platform and fake users module, temporary folders, no yt-dlp, no network. Covered (rewritten 22 Dec 2026,
roadmap 73): every playlist of the owner's is read, downloads take turns and each gets its own list; nothing readable = exit 1
and nothing changed; one unreadable playlist keeps its songs while the others go on; a missing archive line is repaired; "dead"
videos are given up at once, other failures count up to 3 tries; a short read waits for a second one; a much shorter list is
refused; a song held by another task's lock is deferred; the time budget stops new downloads; --dry-run writes nothing.
"""
import json, os, shutil, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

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
    """22 Dec 2026 (roadmap 73): every playlist of the owner's is read, downloaded and listed the same way."""
    def setUp(self):
        from sonomill.fetch import sync
        from sonomill.fetch import sources
        self.sync, self.sources = sync, sources
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-syncpy-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        m, lib = self.tmp / "music", self.tmp / "music" / "library"
        main = lib / "FULL PLAYLIST V2"
        self.srcs = [{"id": "main", "role": "main"}, {"id": "gym", "role": "gym"}, {"id": "p2", "role": "extra", "name": "Road trip"}]
        self.links = {"main": "MAIN", "gym": "GYM"}
        owner = {"uid": "u1", "sources": self.srcs}
        users = types.SimpleNamespace(
            OWNER_UID="u1", OWNER_FOLDERS=("FULL PLAYLIST V2/", "Discovery Trial/"), owner=lambda: owner, get=lambda uid: owner,
            _records=lambda: [owner], all=lambda feature=None: [owner], source_url=lambda uid, sid: self.links.get(sid),
            dir=lambda uid: self.tmp / "users" / uid, state_dir=lambda uid=None: self.tmp / "users" / (uid or "u1"), trial_dir=lambda uid=None: lib / "Discovery Trial")
        patch = lambda mod, **kw: [mock.patch.object(mod, k, v) for k, v in kw.items()]
        for p in (patch(sync, MUSIC=m, LIB=lib, FOLDER=main, TRIAL=lib / "Discovery Trial", ARCHIVE=m / "archive.txt",
                        STATUS_FILE=m / "sync-status.json", FAIL_FILE=m / "sync-failures.json", LOG=m / "sync.log", GYM_FILE=m / "gym-playlist-ids.txt",
                        GYM_SHORT=m / "gym-short-read.txt", STATE_FILE=self.tmp / "state.json", users=users,
                        discovery_promote=lambda vid, have: False)
                  + patch(sources, ARCHIVE=m / "archive.txt", ID_LOCK_DIR=lib / ".id-download-locks", STORE=main,
                          OTHER_STORE=lib / "_store", STORES=(main, lib / "_store"), SOURCES_DIR=m / "sources", users=users)
                  + patch(sync.ytwait, FILE=m / "youtube-wait.json")
                  + patch(sources.sonopaths, YTDLP_COOKIES="", LIB=lib, MAIN_NAME="FULL PLAYLIST V2", SCHEDULER="builtin")):
            p.start()
            self.addCleanup(p.stop)
        FakeYT.reads = {"MAIN": IDS, "GYM": GYM}
        FakeYT.downloads, FakeYT.fail = [], {}

    BOT = "ERROR: [youtube] x: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for the authentication."

    def test_youtubes_sign_in_check_costs_no_song_a_try(self):
        """22 Dec 2026, from the fresh-install test: three runs during such a check put every new song on the give-up list."""
        W, seen = self.sync.ytwait, []

        class Asked(FakeYT):
            def download(self, vid, dest, timeout=300):
                if W.left():
                    return False, W.WAITING
                seen.append(vid)
                W.note(SyncPyTest.BOT)
                return False, SyncPyTest.BOT
        for _ in range(5):
            self.assertEqual(self.sync.run(yt=Asked), 0)
        self.assertEqual(seen, [IDS[0]], "one question, then the wait: no other song is asked for")
        self.assertEqual(json.loads(self.sync.FAIL_FILE.read_text()) if self.sync.FAIL_FILE.exists() else {}, {})
        log = self.sync.LOG.read_text(encoding="utf-8")
        self.assertEqual(log.count("YouTube wants this connection to sign in"), 1)
        self.assertNotIn("Failed (", log)
        self.sync.try_again()                      # Start it now: one more question, and the wait after it is longer
        self.sync.run(yt=Asked)
        self.assertEqual(len(seen), 2)
        self.assertGreater(W.left(), 45 * 60)
        W.press()
        self.assertEqual(self.run_sync(), 0)       # YouTube lets songs through again
        self.assertEqual(sorted(FakeYT.downloads), sorted(IDS + GYM))

    def test_songs_given_up_before_get_one_more_try_once(self):
        self.sync.MUSIC.mkdir(parents=True)
        self.sync.FAIL_FILE.write_text(json.dumps({IDS[0]: 3, IDS[1]: 1}))
        FakeYT.fail = {IDS[0]: "ERROR: HTTP Error 503"}
        self.run_sync()
        self.assertEqual(FakeYT.downloads.count(IDS[0]), 1)
        self.assertEqual(json.loads(self.sync.FAIL_FILE.read_text()), {IDS[0]: 3})
        self.run_sync()
        self.assertEqual(FakeYT.downloads.count(IDS[0]), 1, "only once")
        self.sync.try_again()
        self.run_sync()
        self.assertEqual(FakeYT.downloads.count(IDS[0]), 2, "and when the owner presses Start it now")

    def test_the_status_says_what_the_run_did(self):
        FakeYT.reads = {"MAIN": IDS[:2]}
        self.links = {"main": "MAIN"}
        FakeYT.fail = {i: "ERROR: HTTP Error 503" for i in IDS[:2]}
        for given in (0, 0, 2, 2):
            self.run_sync()
            st = self.sync.last_status()
            self.assertEqual((st["state"], st["given_up"]), ("done", given))
            self.assertIn("503", st["error"])
        FakeYT.fail = {}
        self.sync.try_again()
        self.run_sync()
        st = self.sync.last_status()
        self.assertEqual((st["ok"], st["failed"], st["given_up"], st["error"]), (2, 0, 0, ""))

    def test_a_kept_discovery_song_is_handled_once(self):
        """22 Dec 2026: its file stays in the trial folder, so every run started Discovery for it again."""
        self.sync.TRIAL.mkdir(parents=True)
        asked = []
        for i in IDS[:3]:
            (self.sync.TRIAL / (i + ".mp3")).write_bytes(b"ID3")
        self.sync.ARCHIVE.write_text("".join("youtube %s\n" % i for i in IDS[:2]))
        self.sync.STATE_FILE.write_text(json.dumps({"tracks": {
            IDS[0]: {"status": "kept", "owner_playlist": True}, IDS[1]: {"status": "trial"},
            IDS[2]: {"status": "kept", "owner_playlist": True}}}))              # not in the archive yet: still to do
        with mock.patch.object(self.sync, "discovery_promote", lambda vid, have: asked.append(vid) or have.add(vid) or True):
            self.run_sync()
        self.assertEqual(sorted(set(asked) & set(IDS[:3])), IDS[1:3])

    def run_sync(self, **kw):
        return self.sync.run(yt=FakeYT, **kw)

    def m3u(self, name="FULL PLAYLIST V2"):
        return [l for l in (self.sync.LIB / (name + ".m3u8")).read_text(encoding="utf-8").splitlines() if not l.startswith("#")]

    def test_failed_read_changes_nothing(self):
        FakeYT.reads = {}
        self.assertEqual(self.run_sync(), 1)
        self.assertFalse(self.sync.LIB.exists())
        self.assertIn("Could not read playlist", self.sync.LOG.read_text(encoding="utf-8"))   # Get started looks for this
        self.links = {}
        self.assertEqual(self.run_sync(), 0, "no link yet = a new install, not a failure")
        self.assertFalse(self.sync.LIB.exists())

    def test_every_playlist_downloads_in_turn_and_has_its_own_list(self):
        self.links["p2"] = "TRIP"
        FakeYT.reads["TRIP"] = [IDS[1], "tripsong001"]
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(FakeYT.downloads[:4], [IDS[0], GYM[0], IDS[1], GYM[1]])
        self.assertIn("tripsong001", FakeYT.downloads[:6])
        self.assertEqual(sorted(FakeYT.downloads), sorted(set(IDS + GYM + ["tripsong001"])), "a shared song downloads once")
        self.assertEqual(self.m3u(), ["FULL PLAYLIST V2/%s.mp3" % i for i in IDS])
        self.assertEqual(self.m3u("YouTube - Road trip"), ["FULL PLAYLIST V2/%s.mp3" % i for i in (IDS[1], "tripsong001")])
        self.assertEqual(len(self.m3u("YouTube - Gym")), len(GYM))
        self.assertEqual(self.sync.GYM_FILE.read_text().split(), GYM)
        self.assertEqual(self.sources.meta("u1", "main")["count"], len(IDS))
        FakeYT.downloads = []
        self.assertEqual(self.run_sync(), 0)       # the archive is not written by the fake, but the files exist now
        self.assertEqual(FakeYT.downloads, [])
        self.assertIn("youtube " + IDS[0], self.sync.ARCHIVE.read_text(), "archive repaired for files already on disk")

    def test_one_unreadable_playlist_keeps_its_songs_and_the_others_go_on(self):
        self.run_sync()
        del FakeYT.reads["MAIN"]
        self.links["p2"], FakeYT.reads["TRIP"], FakeYT.downloads = "TRIP", ["tripsong001"], []
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(FakeYT.downloads, ["tripsong001"])
        self.assertEqual(len(self.m3u()), len(IDS))
        self.assertEqual(self.sources.membership("u1", "main"), IDS)

    def test_a_first_playlist_with_a_name_is_listed_under_it(self):
        self.srcs[:] = [{"id": "main", "role": "main", "name": "Late nights"}]
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(len(self.m3u("YouTube - Late nights")), len(IDS))
        self.assertFalse((self.sync.LIB / "FULL PLAYLIST V2.m3u8").exists())
        self.assertEqual([p.stem for p in self.sources.owner_lists()], ["YouTube - Late nights"])
        (self.sync.LIB / "FULL PLAYLIST V2.m3u8").write_text("#EXTM3U\n", encoding="utf-8")       # an install that has that list
        self.assertEqual(self.sources.list_name("u1", self.srcs[0]), "FULL PLAYLIST V2")

    def test_a_song_taken_off_the_playlist_leaves_the_list(self):
        self.run_sync()
        many = ["big%08d" % i for i in range(40)]
        FakeYT.reads["MAIN"] = many
        self.run_sync()
        FakeYT.reads["MAIN"] = many[1:]
        self.run_sync()
        self.assertEqual(len(self.m3u()), 39)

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

    def test_a_short_read_waits_for_a_second_one(self):
        self.run_sync()
        FakeYT.reads["GYM"] = GYM[:50]
        self.run_sync()
        self.assertEqual(len(self.sources.membership("u1", "gym")), 60, "a short read is held back once")
        self.run_sync()
        self.assertEqual(len(self.sources.membership("u1", "gym")), 50, "the same short count twice is accepted")
        self.run_sync()
        self.assertEqual(len(self.sync.GYM_FILE.read_text().split()), 50)
        self.links = {"gym": "GYM"}
        FakeYT.reads["GYM"] = GYM[:10]
        self.assertEqual(self.run_sync(), 0, "a held read is not a failed run")

    def test_playlist_guard(self):
        many = ["big%08d" % i for i in range(40)]
        FakeYT.reads = {"MAIN": many}
        self.links = {"main": "MAIN"}
        self.run_sync()
        self.assertEqual(len(self.m3u()), 40)
        for i in many[5:]:
            (self.sync.FOLDER / (i + ".mp3")).unlink()
        self.sync.write_lists(self.srcs)
        self.assertEqual(len(self.m3u()), 40, "a list 20% and 25+ shorter is refused")
        self.sync.write_lists(self.srcs, force=True)
        self.assertEqual(len(self.m3u()), 5)

    def test_reading_leaves_time_to_download(self):
        self.links["p2"], FakeYT.reads["TRIP"] = "TRIP", ["tripsong001"]
        got, bad = self.sync.read_all(self.srcs, yt=FakeYT, budget_s=30)
        self.assertEqual((list(got), bad), (["main"], 0))
        got, _ = self.sync.read_all(self.srcs, yt=FakeYT, budget_s=30)
        self.assertEqual(list(got), ["gym"], "the one read longest ago goes first")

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
        self.assertFalse(self.sources.SOURCES_DIR.exists())

    def test_prune_waits_for_a_fresh_read_of_every_playlist(self):
        self.links["p2"] = "TRIP"
        self.run_sync()                                                  # Road trip has a link but was never read
        self.assertEqual([s for _u, s, _a in self.sources.stale_sources()], ["p2"])
        self.srcs.append({"id": "p3", "role": "extra"})                  # no link, never read: holds nothing
        self.assertEqual([s for _u, s, _a in self.sources.stale_sources()], ["p2"])
        held = self.sources.refs(include_owner_sources=False)
        self.assertTrue(set(IDS + GYM) <= set(held))

    def test_prune_stops_when_no_playlist_was_ever_read(self):
        import contextlib, io
        from _fixtures import load_script
        prune = load_script("sonomill/fetch/prune_removed.py", "prune_removed_73")
        self.sync.FOLDER.mkdir(parents=True)
        (self.sync.FOLDER / (IDS[0] + ".mp3")).write_bytes(b"x")
        self.links = {}                                                  # links lost, and no accepted read either

        def go():
            out = io.StringIO()
            with mock.patch.multiple(prune, LIB=str(self.sync.FOLDER), STORE=str(self.sync.LIB / "_store"), SNAP=str(self.tmp / "snap"),
                                     PLAN=str(self.tmp / "plan.tsv")), mock.patch.object(sys, "argv", ["prune-removed.py"]), \
                    contextlib.redirect_stdout(out):
                return prune.main(), out.getvalue()
        code, out = go()
        self.assertEqual(code, 2)
        self.assertIn("none of your playlists has been read", out)
        self.links = {"main": "MAIN"}
        self.run_sync()
        (self.sync.FOLDER / "leftover001.mp3").write_bytes(b"x")
        code, out = go()
        self.assertEqual(code, 0, out)
        self.assertIn("candidates 1 ", out)


if __name__ == "__main__":
    unittest.main()
