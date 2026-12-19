"""Roadmap 43 (owner, 14 Dec): a browser song shows under Now playing as soon as it starts.

Web Scrobbler sends "playing now" when a song starts and the listen itself only about halfway through. The receiver used
to ignore the first, so the dashboard showed browser songs late. Now listen_receiver.py keeps the newest "playing now"
per account in digest/browser-nowplaying.json, ytlistens.now_playing() reads it, and the Listening now panel shows it.
Temp files and made-up rows only."""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.listening import listen_receiver as lr  # noqa: E402
import listening_now as L  # noqa: E402
from sonomill.listening import ytlistens  # noqa: E402

NOON = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()


def item(title="Glass Garden", artist="Oto", ms=200000, svc="YouTube Music"):
    return {"track_metadata": {"artist_name": artist, "track_name": title,
                               "additional_info": {"duration_ms": ms, "music_service": svc}}}


def ping(at, title="Glass Garden", ms=200000):
    return {"title": title, "artist": "Oto", "duration_ms": ms, "music_service": "YouTube Music", "at": at}


def listen(t, title, ms=200000):
    return {"listened_at": int(t), "title": title, "artist": "Oto", "duration_ms": ms, "music_service": "YouTube Music"}


class SavePlaying(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "digest" / "browser-nowplaying.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_keeps_the_newest_per_account(self):
        lr.save_playing(self.path, "u1", item("One"), now=1000)
        lr.save_playing(self.path, "u2", item("Theirs"), now=1001)
        lr.save_playing(self.path, "u1", item("Two"), now=1010)
        d = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual((d["u1"]["title"], d["u1"]["at"], d["u2"]["title"]), ("Two", 1010, "Theirs"))
        self.assertEqual(d["u1"]["duration_ms"], 200000)
        self.assertEqual(d["u1"]["music_service"], "YouTube Music")

    def test_old_entries_are_dropped_and_junk_ignored(self):
        lr.save_playing(self.path, "u2", item("Old"), now=1000)
        lr.save_playing(self.path, "u1", item("New"), now=1000 + lr.PLAYING_KEEP_S)
        self.assertEqual(list(json.loads(self.path.read_text(encoding="utf-8"))), ["u1"])
        self.assertIsNone(lr.save_playing(self.path, "u1", {"track_metadata": {}}, now=5))
        self.path.write_text("not json", encoding="utf-8")
        self.assertIsNotNone(lr.save_playing(self.path, "u1", item(), now=6), "a broken file is replaced")

    def test_reader(self):
        lr.save_playing(self.path, "u1", item("Mine"), now=1000)
        lr.save_playing(self.path, "u2", item("Theirs"), now=1000)
        self.assertEqual(ytlistens.now_playing(path=self.path)["title"], "Mine", "no uid = the owner")
        self.assertEqual(ytlistens.now_playing("u2", path=self.path)["title"], "Theirs")
        self.assertIsNone(ytlistens.now_playing("u3", path=self.path))
        self.assertIsNone(ytlistens.now_playing(path=self.path.with_name("missing.json")))


class Http(unittest.TestCase):
    """The real handler: a "playing now" ping is kept, never written as a listen."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.saved = {k: (dict(v) if isinstance(v, dict) else v) for k, v in lr.STATE.items()}
        lr.STATE.update(token="webtok", tokens={"webtok": "u1"}, tokens_t=time.time() + 1e6, data=d / "yt.jsonl",
                        playing=d / "browser-nowplaying.json", by_user={})
        self._st = mock.patch.object(lr, "STATUS", d / "status.json")
        self._st.start()
        self.srv = lr.Server(("127.0.0.1", 0), lr.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.d = d

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self._st.stop()
        lr.STATE.clear()
        lr.STATE.update(self.saved)
        self.tmp.cleanup()

    def post(self, body, token="webtok"):
        req = urllib.request.Request(self.base + "/", data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Token " + token})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_playing_now_is_kept_not_counted_as_a_listen(self):
        self.assertEqual(self.post({"listen_type": "playing_now", "payload": [item("Fresh")]}), 200)
        d = json.loads((self.d / "browser-nowplaying.json").read_text(encoding="utf-8"))
        self.assertEqual(d["u1"]["title"], "Fresh")
        self.assertFalse((self.d / "yt.jsonl").exists(), "a ping is not a play")

    def test_wrong_token_keeps_nothing(self):
        self.assertEqual(self.post({"listen_type": "playing_now", "payload": [item()]}, token="nope"), 401)
        self.assertFalse((self.d / "browser-nowplaying.json").exists())


class Panel(unittest.TestCase):
    def build(self, playing, listens=(), starts=()):
        fake_users = mock.MagicMock()
        fake_users.feed_filter.return_value = lambda r: True
        with mock.patch.object(L, "S") as S, mock.patch.dict(sys.modules, {"users": fake_users}):
            S.read_starts.return_value = list(starts)
            S._read_db.return_value = ([], [])
            S.lookups.return_value = ({}, {}, {})
            S.classify.return_value = ([], {})
            L._cache.update(t=0.0, songs=None)
            return L.build(now=NOON, listens=list(listens), playing=playing)

    def test_a_song_just_started_shows_at_once(self):
        d = self.build(ping(NOON - 20))
        self.assertEqual((d["now"]["title"], d["now"]["state"], d["now"]["src"]), ("Glass Garden", "playing", "browser"))
        self.assertEqual(d["now"]["player"], "YouTube Music in the browser")
        self.assertEqual(d["now"]["elapsed"], 20)
        self.assertEqual((d["recent"][0]["title"], d["recent"][0]["outcome"]), ("Glass Garden", "open"))
        self.assertEqual(d["today"]["plays"], 0, "a ping is not a play")

    def test_its_listen_later_does_not_show_twice(self):
        d = self.build(ping(NOON - 120), listens=[listen(NOON - 121, "Glass Garden")])
        self.assertEqual(d["now"]["state"], "playing")
        self.assertEqual([r["title"] for r in d["recent"]], ["Glass Garden"])
        self.assertEqual(d["today"]["plays"], 1)

    def test_an_old_ping_is_not_playing(self):
        self.assertIsNone(self.build(ping(NOON - 261)), "past its length + 60 s and nothing else to show")
        self.assertIsNone(L.browser_ping(NOON, ping(NOON - L.PING_IDLE_S, ms=None)))
        self.assertIsNotNone(L.browser_ping(NOON, ping(NOON - L.PING_IDLE_S + 1, ms=None)))
        self.assertIsNone(L.browser_ping(NOON, False))

    def test_a_newer_browser_listen_wins_over_an_older_ping(self):
        d = self.build(ping(NOON - 100, title="Earlier"), listens=[listen(NOON - 30, "Later")])
        self.assertEqual(d["now"]["title"], "Later")

    def test_a_newer_player_start_wins(self):
        d = self.build(ping(NOON - 100), starts=[{"t": NOON - 10, "title": "On AmpSonic", "artist": "B", "player": "AmpSonic"}])
        self.assertEqual(d["now"]["title"], "On AmpSonic")


if __name__ == "__main__":
    unittest.main()
