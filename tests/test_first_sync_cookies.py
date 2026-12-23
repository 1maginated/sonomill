r"""21 Dec 2026 (onboarding testing, 2): a new Windows install reads playlists with Firefox's cookies by default. Without a
Firefox profile yt-dlp stops ("could not find firefox cookies database") and every first sync failed, while Get started only
said "No songs downloaded yet". Now the read and the download try once more without cookies, leave a note, and Get started
says why a sync stopped."""
import json
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sonomill.settings import admin_setup  # noqa: E402
from _fixtures import load_script  # noqa: E402

NO_FIREFOX = "ERROR: could not find firefox cookies database in C:\\Users\\x\\AppData\\Roaming\\Mozilla\\Firefox\\Profiles"
IDS = "aaaaaaaaaaa|One\nbbbbbbbbbbb|Two\n"


class Run:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        code, out, err = self.answers.pop(0)
        return types.SimpleNamespace(returncode=code, stdout=out, stderr=err)


class ReadWithoutCookies(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-ck-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.s = load_script("sonomill/fetch/sources.py", "sources_cookies_under_test")
        self.s.COOKIE_NOTE = self.tmp / "cookies-status.json"
        self.s.sonopaths = types.SimpleNamespace(ytdlp_cookie_args=lambda: ["--cookies-from-browser", "firefox"],
                                                 YTDLP_COOKIES="firefox", MUSIC=self.tmp)

    def test_public_playlist_reads_without_firefox(self):
        run = Run([(1, "", NO_FIREFOX), (0, IDS, "")])
        with mock.patch.object(self.s.subprocess, "run", run):
            all_ids, playable, note = self.s.YouTubePlaylist("https://x", cookies=True).read()
        self.assertEqual(playable, ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertIn("without cookies", note)
        self.assertIn("--cookies-from-browser", run.calls[0])
        self.assertNotIn("--cookies-from-browser", run.calls[1])
        self.assertEqual(json.loads(self.s.COOKIE_NOTE.read_text())["setting"], "firefox")

    def test_other_failures_are_not_retried_and_say_why(self):
        run = Run([(1, "", "ERROR: [youtube:tab] The playlist does not exist.")])
        with mock.patch.object(self.s.subprocess, "run", run):
            all_ids, playable, note = self.s.YouTubePlaylist("https://x", cookies=True).read()
        self.assertEqual((all_ids, len(run.calls)), ([], 1))
        self.assertIn("The playlist does not exist", note)
        self.assertFalse(self.s.COOKIE_NOTE.exists())

    def test_without_cookies_asked_nothing_changes(self):
        run = Run([(0, IDS, "")])
        with mock.patch.object(self.s.subprocess, "run", run):
            self.assertEqual(self.s.YouTubePlaylist("https://x").read()[2], "ok")
        self.assertNotIn("--cookies-from-browser", run.calls[0])

    def test_download_tries_again_without_cookies(self):
        run = Run([(1, "", NO_FIREFOX), (1, "", "ERROR: Video unavailable")])
        with mock.patch.object(self.s.subprocess, "run", run):
            ok, why = self.s.YouTubePlaylist("https://x", cookies=True).download("aaaaaaaaaaa", self.tmp / "lib")
        self.assertFalse(ok)
        self.assertEqual(len(run.calls), 2)
        self.assertNotIn("--cookies-from-browser", run.calls[1])
        self.assertIn("Video unavailable", why)

    def test_cookie_trouble_words(self):
        self.assertTrue(self.s.cookie_trouble(NO_FIREFOX))
        self.assertTrue(self.s.cookie_trouble("ERROR: Failed to decrypt with DPAPI. See https://github.com/yt-dlp/yt-dlp/issues/10927"))
        self.assertFalse(self.s.cookie_trouble("ERROR: Video unavailable"))


class GetStartedSaysWhy(unittest.TestCase):
    def test_sync_step_text(self):
        st, text = admin_setup._check("sync", {"main_link": True, "playlist_link": True, "songs": False,
                                               "sync_problem": "Could not read playlist (no ids (exit 1): ERROR: x)."}, {})
        self.assertEqual(st, "todo")
        self.assertIn("The last sync stopped: Could not read playlist", text)
        st, text = admin_setup._check("sync", {"songs": True, "cookie_note": "firefox"}, {})
        self.assertEqual(st, "done")
        self.assertIn("Firefox's cookies couldn't be read", text)
        self.assertEqual(admin_setup._check("sync", {"songs": True}, {}), ("done", "Songs are in your library."))

    def test_reads_the_last_failure_only_while_failing(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "scheduler-status.json").write_text(json.dumps({"jobs": {"library-sync": {"last_exit": 1}}}))
            (t / "sync.log").write_text("2026-12-21 10:00:00  Could not read playlist (no ids (exit 1): ERROR: nope; network "
                                        "or cookies?). Skipping.\n2026-12-21 10:00:01  other\n", encoding="utf-8")
            with mock.patch.object(admin_setup.sonopaths, "DIGEST", t), mock.patch.object(admin_setup.sonopaths, "MUSIC", t):
                self.assertTrue(admin_setup._sync_problem().startswith("Could not read playlist"))
                (t / "scheduler-status.json").write_text(json.dumps({"jobs": {"library-sync": {"last_exit": 0}}}))
                self.assertEqual(admin_setup._sync_problem(), "")
                (t / "cookies-status.json").write_text(json.dumps({"t": time.time(), "setting": "firefox"}))
                self.assertEqual(admin_setup._cookie_note(), "firefox")
                (t / "cookies-status.json").write_text(json.dumps({"t": time.time() - 3 * 86400, "setting": "firefox"}))
                self.assertEqual(admin_setup._cookie_note(), "")


if __name__ == "__main__":
    unittest.main()
