r"""22 Dec 2026, from the fresh-install test: YouTube's "Sign in to confirm you're not a bot" (sonomill/fetch/ytwait.py).
It is about the connection, so no song may lose a try, runs wait longer each time, and the owner is told in plain words.
Temporary folders and made-up answers only: no yt-dlp, no network."""
import json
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

from sonomill.fetch import sources, sync, ytwait as W  # noqa: E402
from sonomill.ops import feedhealth  # noqa: E402
from sonomill.settings import admin_setup  # noqa: E402

BOT = ("ERROR: [youtube] aaaaaaaaaaa: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for the "
       "authentication. See  https://github.com/yt-dlp/yt-dlp/wiki/FAQ")


class _Tmp(unittest.TestCase):
    setting = ""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-ytwait-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for p in (mock.patch.object(W, "FILE", self.tmp / "youtube-wait.json"),
                  mock.patch.object(W.sonopaths, "YTDLP_COOKIES", self.setting)):
            p.start()
            self.addCleanup(p.stop)


class Waits(_Tmp):
    def test_what_counts_as_the_check(self):
        for text in (BOT, BOT.replace("\u2019", "'"), BOT.replace("\u2019", "\u00e2\u20ac\u2122")):
            self.assertTrue(W.is_bot_check(text))
            self.assertEqual(sources.cookie_trouble(text), "", "its text names --cookies-from-browser, but the cookies were read")
        for text in ("ERROR: Video unavailable", "ERROR: Sign in to confirm your age", "", None):
            self.assertFalse(W.is_bot_check(text))
        self.assertTrue(W.is_waiting(W.WAITING))

    def test_each_check_waits_longer_and_a_download_ends_it(self):
        t = 1_000_000
        self.assertEqual(W.left(now=t), 0)
        waits = []
        for _ in range(7):
            waits.append(W.note(BOT, now=t))
            self.assertEqual(W.left(now=t), waits[-1] * 60)
            t += waits[-1] * 60
            self.assertEqual(W.left(now=t), 0)
        self.assertEqual(waits, [30, 60, 120, 240, 360, 360, 360])
        W.clear()
        self.assertEqual(W.note(BOT, now=t), 30)
        self.assertEqual(W.left(now=t + 3 * 86400), 0)
        self.assertIsNone(W.info(now=t + 3 * 86400), "an old one says nothing about today")

    def test_the_owners_cookies_are_counted_apart_and_a_new_setting_ends_the_wait(self):
        W.sonopaths.YTDLP_COOKIES = "firefox"
        W.note(BOT, cookies=False)
        self.assertEqual(W.left(cookies=True), 0)
        W.note(BOT, cookies=True)
        self.assertGreater(W.left(cookies=True), 0)
        self.assertIn("check the YouTube cookies", W.words())
        W.sonopaths.YTDLP_COOKIES = "C:/cookies.txt"
        self.assertEqual(W.left(cookies=True), 0)
        self.assertGreater(W.left(cookies=False), 0)

    def test_the_words(self):
        self.assertEqual(W.words(), "")
        W.note(BOT)
        text = W.words()
        self.assertIn("YouTube wants this connection to sign in", text)
        self.assertIn("in about 30 minutes", text)
        self.assertIn("full login", text)
        self.assertIn("may restrict", text)
        self.assertNotIn("aaaaaaaaaaa", W._path().read_text(), "no song id is kept")

    def test_health_tells_the_owner_from_the_second_time_on(self):
        self.assertIsNone(feedhealth._youtube_row())
        W.note(BOT)
        self.assertEqual(feedhealth._youtube_row()["level"], "info")
        W.note(BOT)
        self.assertEqual(feedhealth._youtube_row()["level"], "warn")


class Download(_Tmp):
    setting = "firefox"

    def test_one_question_then_none_until_the_wait_is_over(self):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return types.SimpleNamespace(returncode=1, stdout="", stderr=BOT)
        yt = sources.YouTubePlaylist("", cookies=True)
        with mock.patch.object(sources.subprocess, "run", run), mock.patch.object(sources, "COOKIE_NOTE", self.tmp / "note.json"):
            self.assertTrue(W.is_bot_check(yt.download("aaaaaaaaaaa", self.tmp / "lib")[1]))
            self.assertEqual(yt.download("bbbbbbbbbbb", self.tmp / "lib"), (False, W.WAITING))
        self.assertEqual(len(calls), 1, "not asked again without cookies, and the next song not at all")
        self.assertFalse((self.tmp / "note.json").exists(), "the browser's cookies were fine")


class OtherDownloads(_Tmp):
    """The repair of broken songs and the weekly Discovery ask YouTube too."""
    def test_a_repair_loses_no_try(self):
        from sonomill.audio import repair_bad_audio as R
        lib, bad = self.tmp / "lib", {"aaaaaaaaaaa": {"tries": 1}, "bbbbbbbbbbb": {"tries": 0}}
        lib.mkdir()
        for v in bad:
            (lib / (v + ".mp3")).write_bytes(b"x")
        asked = []
        rg = types.SimpleNamespace(LIB=lib, load_bad=lambda: bad, save_bad=lambda b: None, busy=lambda: False)
        with mock.patch.object(R, "rg", rg), mock.patch.object(R, "TMP", self.tmp / "t"), mock.patch.object(R, "log", lambda m: None), \
                mock.patch.object(R, "download", lambda sid, folder: (asked.append(sid), (None, BOT))[1]):
            R.main([])
            R.main(["--force", "--dry-run"])
            self.assertEqual(asked, ["aaaaaaaaaaa"])
            for e in bad.values():
                e.pop("last", None)
            R.main([])                                                 # still waiting: nothing is asked for
        self.assertEqual(asked, ["aaaaaaaaaaa"])
        self.assertEqual([e["tries"] for e in bad.values()], [1, 0])

    def discovery(self, answers, setting=""):
        from sonomill.discovery import engine as E
        tracks = {v: {"status": "planned", "artist": "A", "title": v} for v in ("aaaaaaaaaaa", "bbbbbbbbbbb")}
        fake = types.SimpleNamespace(state={"tracks": tracks, "weeks": {}}, save=lambda: None)
        calls = []

        def run(cmd):
            calls.append(cmd)
            return answers.pop(0)
        with mock.patch.object(E, "DiscoveryEngine", lambda now: fake), mock.patch.object(E, "run_ytdlp", run), \
                mock.patch.object(E, "KEEP_DIR", self.tmp / "keep"), mock.patch.object(E, "TRIAL_DIR", self.tmp / "trial"), \
                mock.patch.object(E, "DIGEST_DIR", self.tmp / "digest"), mock.patch.object(E, "STOP_FILE", self.tmp / "STOP"), \
                mock.patch.object(E, "_held_elsewhere", lambda v: False), mock.patch.object(E, "acquire_id_lock", lambda v: self.tmp / "lock"), \
                mock.patch.object(E._sp, "ytdlp_cookie_args", lambda: ["--cookies-from-browser", setting] if setting else []), \
                mock.patch.object(sys, "argv", ["engine", "fetch", "--apply"]):
            code = E.main()
        return code, calls, [t["status"] for t in tracks.values()]

    def test_discovery_stops_at_the_first_check(self):
        code, calls, states = self.discovery([(1, BOT)])
        self.assertEqual((code, len(calls), states), (1, 1, ["planned", "planned"]))
        self.assertEqual(len(self.discovery([])[1]), 0, "and asks for nothing during the wait")

    def test_discovery_works_without_firefox(self):
        gone = (1, "ERROR: could not find firefox cookies database in C:/x")
        _code, calls, _s = self.discovery([gone, (1, "ERROR: x"), gone, (1, "ERROR: x")], setting="firefox")
        self.assertEqual([c[0] for c in calls], ["--cookies-from-browser", "-x"] * 2)


class GetStarted(_Tmp):
    def step(self, **now):
        facts = {"playlist_link": True, "songs": False, "sync": dict({"busy": False, "state": "done", "total": 2}, **now)}
        return admin_setup._check("sync", facts, {})

    def facts(self, **st):
        with mock.patch.object(sync, "STATUS_FILE", self.tmp / "sync-status.json"):
            sync.write_status(st.pop("state"), **st)
            return admin_setup._sync_now()

    def test_failed_downloads_are_named_with_the_reason(self):
        now = self.facts(state="done", total=2, ok=0, failed=2, error="ERROR: ffprobe and ffmpeg not found. Please install")
        status, text = self.step(**now)
        self.assertEqual(status, "todo")
        self.assertIn("2 songs couldn't be downloaded. ffmpeg isn't installed", text)
        self.assertIn("1 song couldn't be downloaded.", self.step(**self.facts(state="done", total=0, given_up=1, error=""))[1])

    def test_downloads_in_progress_are_shown(self):
        self.assertEqual(self.step(**self.facts(state="downloading", total=5, ok=2, failed=0, error=""))[1], "Downloading now: 2 of 5 done.")
        self.assertEqual(self.step(**self.facts(state="reading"))[1], "Reading your playlist now.")
        with mock.patch.object(admin_setup, "SYNC_ALIVE_S", -1):          # a run that was cut off
            self.assertFalse(self.facts(state="downloading", total=5)["busy"])

    def test_youtubes_check_in_plain_words(self):
        W.note(BOT)
        now = self.facts(state="done", total=2, ok=0, failed=0, error=BOT)
        self.assertEqual(now["error"], "")
        status, text = self.step(**now)
        self.assertEqual((status, text), ("todo", W.words()))
        out = admin_setup.status(f={"playlist_link": True, "songs": False, "sync": now}, st={"done_at": 1})
        self.assertTrue(next(s for s in out["steps"] if s["id"] == "sync")["youtube"])

    def test_a_song_copied_in_by_hand_does_not_finish_the_first_sync(self):
        """23 Dec 2026: one MP3 in the folder said "First sync: Done" while every download failed."""
        f = {"playlist_link": True, "songs": True, "synced": False, "sync": {}}
        self.assertEqual(admin_setup._check("sync", f, {}), ("todo", "Your library has songs, but none from your playlist yet."))
        self.assertEqual(admin_setup._check("sync", dict(f, sync={"youtube": "YouTube wants"}), {}), ("todo", "YouTube wants"))
        self.assertEqual(admin_setup._check("sync", dict(f, synced=True), {})[0], "done")
        self.assertEqual(admin_setup._check("sync", dict(f, playlist_link=False), {})[0], "done", "a library without a playlist is fine")
        self.assertEqual(admin_setup._check("sync", dict(f, synced=None), {})[0], "done", "what can't be read never undoes a step")

    def test_nothing_wrong_reads_as_before(self):
        self.assertEqual(self.step(), ("todo", "No songs downloaded yet."))


class CookiesDefault(unittest.TestCase):
    """23 Dec 2026: a PC that never had Firefox was told "Firefox's cookies couldn't be read"."""
    def test_firefox_only_where_it_has_a_profile(self):
        import sonopaths
        with tempfile.TemporaryDirectory() as t:
            env = {"APPDATA": t}
            self.assertEqual(sonopaths._default_cookies(True, env), "")
            (Path(t) / "Mozilla" / "Firefox" / "Profiles").mkdir(parents=True)
            self.assertEqual(sonopaths._default_cookies(True, env), "")
            (Path(t) / "Mozilla" / "Firefox" / "Profiles" / "x.default").mkdir()
            self.assertEqual(sonopaths._default_cookies(True, env), "firefox")
            self.assertEqual(sonopaths._default_cookies(False, env), "")
            self.assertEqual(sonopaths._default_cookies(True, {}), "")
        cfg = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        self.assertEqual(sonopaths.ytdlp_cookie_args(cfg["ytdlp_cookies"]), [], "a new install starts without")


class PhoneAlerts(unittest.TestCase):
    def test_the_step_asks_for_the_next_thing_only(self):
        say = lambda st=None, **f: admin_setup._check("alerts", f, st or {})[1]
        self.assertEqual(say(alerts=False), "No phone alert topic yet.")
        self.assertIn("Send a test", say(alerts=True, alerts_tested=False))
        self.assertIn("I got the test", say(alerts=True, alerts_tested=True))
        for f, want in (({"alerts": False, "alerts_tested": True}, (False, False)), ({"alerts": True, "alerts_tested": False}, (True, False)),
                        ({"alerts": True, "alerts_tested": True}, (True, True))):
            s = next(x for x in admin_setup.status(f=f, st={"done_at": 1})["steps"] if x["id"] == "alerts")
            self.assertEqual((s["can_test"], s["tested"]), want)

    def test_a_test_to_an_older_topic_does_not_count(self):
        from sonomill.ops import health_alerts as H
        now = int(time.time())
        with mock.patch.object(H, "targets", return_value={"ntfy": "https://ntfy.sh/x", "webhook": None}), \
                mock.patch.object(H, "delivery", return_value={"ntfy": {"ok_at": now - 60}}) as sent, \
                mock.patch.object(admin_setup.sonokeys, "updated", return_value={"ntfy_url": now - 30}):
            self.assertFalse(admin_setup._alerts_tested())
            sent.return_value = {"ntfy": {"ok_at": now}}
            self.assertTrue(admin_setup._alerts_tested())


if __name__ == "__main__":
    unittest.main()
