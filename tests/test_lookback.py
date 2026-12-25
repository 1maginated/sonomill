r"""The look back (roadmap 83, 25 Dec 2026): sonomill/listening/lookback.py, sonoweb/lookbackweb.py and the page.

Covered: plays are kept when their song leaves the library, once each; a file that can't be read is never written over; a period only
counts whole days and is done once its last day was counted; comparisons, new songs and shifts are left out when the history is too
young or the plays too few; talk and long mixes; the periods offered and Home's card; one listener never sees another's; the
switches of the admin and the listener; the playlist; what the page says.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent

import sonomill.listening  # noqa: E402,F401
import sonopaths  # noqa: E402
from sonomill.listening import lookback as L  # noqa: E402
from sonoweb import lookbackweb as W, mydash, settings  # noqa: E402

S = {v: {"title": "Song " + v, "artist": a, "duration": 180, "genres": g} for v, a, g in (
    ("a", "Ann", ["Pop"]), ("b", "Ben", ["Rock"]), ("c", "Cat", ["Pop"]), ("n", "Ann", ["Jazz"]), ("m", "Channel", ["Pop"]), ("t", "Host", []))}


def ts(d, hour=12, minute=0):
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=sonopaths.TZ).timestamp()


def run(first, days, v, per=1, hour=12):
    """`per` plays of v on each of `days` days from `first`."""
    return [(ts(first + timedelta(days=i), hour, k), v) for i in range(days) for k in range(per)]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def keep(self, plays, day, songs=S, **k):
        """As the nightly run does at 3:30 AM on `day`."""
        L.keep(self.dir, sorted(plays), songs, {v: "nd-" + v for v in songs}, {"t"}, {"m"}, now=ts(day, 3, 30), **k)
        return L.Plays(L.read(self.dir))


class Keeping(Base):
    def test_a_song_that_left_the_library_stays_in_the_year(self):
        self.keep(run(date(2026, 3, 1), 30, "a"), date(2026, 4, 1))
        P = self.keep(run(date(2026, 5, 1), 30, "b"), date(2026, 6, 1), {k: v for k, v in S.items() if k != "a"})
        d = L.look(P, "2026")
        self.assertEqual((d["plays"], d["minutes"]), (60, 180))
        gone = next(s for s in d["top_songs"] if s["title"] == "Song a")
        self.assertEqual((gone["artist"], gone["plays"], "cover" in gone), ("Ann", 30, False))
        self.assertEqual(L.song_ids(P, "2026"), ["nd-b"])                # a playlist can only hold what is still there

    def test_the_same_plays_the_next_night_count_once(self):
        plays = run(date(2026, 3, 1), 30, "a", per=2)
        self.keep(plays, date(2026, 4, 1))
        self.assertEqual(L.look(self.keep(plays, date(2026, 4, 2)), "2026-03")["plays"], 60)

    def test_one_listen_is_one_play_however_it_was_seen(self):
        self.assertEqual(L.merge([[100, "old copy"]], [(100.7, "a")]), [(100, "a")])                  # another copy of the song now
        self.assertEqual(L.merge([[1000, "a"]], [(1300, "a")]), [(1300, "a")])                        # the scrobble came in later
        self.assertEqual(L.merge([[1000, "a"], [1000, "b"]], [(9000, "a")]), [(1000, "a"), (1000, "b"), (9000, "a")])

    def test_a_file_that_cannot_be_read_is_left_alone(self):
        f = L.path(self.dir)
        f.parent.mkdir(parents=True)
        for text in ("{broken", '{"plays": 3}'):
            f.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.keep(run(date(2026, 3, 1), 30, "a"), date(2026, 4, 1))
            self.assertEqual(f.read_text(encoding="utf-8"), text)

    def test_the_switches_stop_it(self):
        plays = run(date(2026, 3, 1), 30, "a")
        with mock.patch.object(settings, "dash", return_value={"lookback": False}):
            self.assertIn("off", L.nightly(self.dir, plays, S, {}, ts(date(2026, 4, 1))))
        with mock.patch.object(settings, "dash", return_value={"lookback": True}):
            (self.dir / "listener-prefs.json").write_text('{"lookback": []}', encoding="utf-8")
            self.assertIn("off", L.nightly(self.dir, plays, S, {}, ts(date(2026, 4, 1))))
            self.assertFalse(L.path(self.dir).exists())
            (self.dir / "listener-prefs.json").write_text('{"lookback": ["year"]}', encoding="utf-8")
            self.assertEqual(L.nightly(self.dir, plays, S, {"x": "a"}, ts(date(2026, 4, 1))), "30 plays kept")

    def test_the_digest_keeps_them_and_a_failure_does_not_stop_it(self):
        src = (ROOT / "sonomill/listening/digest.py").read_text(encoding="utf-8")
        at = src.index("lookback.nightly(a.out, plays, S, nd2vid, now)")
        self.assertIn("except Exception as e:", src[at:at + 200])


class Periods(Base):
    def test_names(self):
        self.assertEqual(L.span("2026"), ("year", date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(L.span("2026-H1")[1:], (date(2026, 1, 1), date(2026, 6, 30)))
        self.assertEqual(L.span("2028-02")[2], date(2028, 2, 29))
        for bad in ("", None, "26", "2026-13", "2026-H3", "2026-00", "../x", "0000", "9999"):
            self.assertIsNone(L.span(bad), bad)
        for d in (date(2026, 6, 30), date(2026, 7, 1)):
            for k in L.KINDS:
                self.assertTrue(L.span(L.name(k, d))[1] <= d <= L.span(L.name(k, d))[2])

    def test_only_whole_days_and_done_once_the_last_day_was_counted(self):
        plays = run(date(2026, 11, 1), 61, "a", per=2, hour=1)                    # every night at 1 AM, until 31 December
        P = self.keep([p for p in plays if p[0] < ts(date(2026, 12, 31), 3, 30)], date(2026, 12, 31))
        self.assertEqual(L.look(P, "2026-12")["counted_to"], "2026-12-30")
        self.assertFalse(L.look(P, "2026")["done"])
        self.assertEqual(L.look(P, "2026-12")["plays"], 60)                       # not the two plays of the 31st so far
        P = self.keep(plays, date(2027, 1, 1))
        self.assertTrue(L.look(P, "2026")["done"] and L.look(P, "2026-12")["done"])
        self.assertEqual(L.look(P, "2026-12")["plays"], 62)

    def test_what_is_offered(self):
        P = self.keep(run(date(2026, 6, 20), 40, "a"), date(2026, 8, 1))
        self.assertEqual([p["id"] for p in L.periods(P)], ["2026", "2026-H2", "2026-07", "all"])      # 11 plays in June are too few
        self.assertEqual([p["id"] for p in L.periods(P, ["month"])], ["2026-07", "all"])
        self.assertIsNone(L.look(P, "2026-06"))
        self.assertIsNone(L.look(P, "nonsense"))
        self.assertEqual(L.periods(L.Plays(L.empty())), [])
        self.assertIsNone(L.look(L.Plays(L.empty()), "2026"))

    def test_the_card_on_home(self):
        plays = run(date(2026, 10, 1), 92, "a")
        P = self.keep(plays, date(2026, 12, 5))
        self.assertEqual(L.news(P, date(2026, 12, 5))["id"], "2026-11")
        self.assertEqual(L.news(P, date(2026, 12, 5), seen=["2026-11"])["id"], "2026")          # December: the year so far
        self.assertIsNone(L.news(P, date(2026, 12, 5), seen=["2026-11", "2026~"]))
        P = self.keep(plays, date(2027, 1, 2))
        self.assertEqual(L.news(P, date(2027, 1, 2), seen=["2026~"])["id"], "2026")             # the finished year is another card
        self.assertEqual(L.news(P, date(2027, 1, 2), ["half", "month"])["id"], "2026-H2")
        self.assertIsNone(L.news(P, date(2027, 2, 1)))


class Numbers(Base):
    def test_a_running_month_is_compared_with_the_same_days(self):
        P = self.keep(run(date(2026, 10, 1), 31, "a", 2) + run(date(2026, 11, 1), 20, "a", 3), date(2026, 11, 21))
        d = L.look(P, "2026-11")
        self.assertEqual((d["before"]["id"], d["before"]["to"], d["before"]["plays"]), ("2026-10", "2026-10-20", 40))
        self.assertEqual(L.look(P, "2026")["before"], None)

    def test_nothing_is_compared_with_time_nobody_counted(self):
        P = self.keep(run(date(2026, 10, 19), 60, "a", 2), date(2026, 12, 18))
        self.assertIsNone(L.look(P, "2026-11")["before"])                        # October is only half there
        self.assertEqual(L.look(P, "2026")["since"], "2026-10-19")
        self.assertIsNone(L.look(P, "2026-12")["since"])

    def test_new_songs_wait_until_the_history_knows_the_old_ones(self):
        plays = run(date(2026, 10, 1), 60, "a") + run(date(2026, 10, 10), 5, "b") + run(date(2026, 11, 10), 4, "n") + run(date(2026, 11, 12), 1, "c")
        P = self.keep(plays, date(2026, 12, 1))
        n = L.look(P, "2026")["new"]
        self.assertEqual((n["since"], n["songs"], n["stuck"]), ("2026-10-31", 2, 1))            # n and c, not b
        self.assertEqual([s["title"] for s in n["top"]], ["Song n"])
        self.assertIsNone(L.look(self.keep(plays, date(2026, 10, 25)), "2026-10")["new"])

    def test_shifts_need_enough_plays_and_more_than_chance(self):
        P = self.keep(run(date(2026, 1, 1), 60, "a", 2) + run(date(2026, 3, 2), 61, "b", 2), date(2026, 5, 2))
        s = L.look(P, "2026")["shifts"]
        self.assertEqual({x["name"] for x in s["more"]}, {"Rock", "Ben"})
        self.assertEqual({x["name"] for x in s["less"]}, {"Pop", "Ann"})
        self.assertEqual((s["more"][0]["before"], s["more"][0]["after"]), (0, 1))
        P = self.keep(run(date(2027, 1, 1), 30, "a") + run(date(2027, 2, 1), 30, "b"), date(2027, 3, 4))
        self.assertIsNone(L.look(P, "2027")["shifts"])                             # about 20 plays on each side
        self.assertEqual(L._moved(30, 100, 36, 100), 0)                            # six points, but it could be chance
        self.assertGreater(L._moved(300, 1000, 400, 1000), 0)

    def test_talk_and_long_mixes(self):
        P = self.keep(run(date(2026, 3, 1), 30, "a") + run(date(2026, 3, 1), 31, "m", 3) + run(date(2026, 3, 1), 10, "t", 5), date(2026, 4, 1))
        d = L.look(P, "2026-03")
        self.assertEqual((d["plays"], d["talk_minutes"], d["songs"], d["artists"]), (123, 150, 1, 1))
        self.assertEqual([s["title"] for s in d["top_songs"]], ["Song a"])
        self.assertEqual((d["mix"]["title"], d["mix"]["plays"]), ("Song m", 93))
        self.assertNotIn("loop", d["moments"])                                    # three plays of a mix a day aren't a song on repeat

    def test_moments(self):
        plays = run(date(2026, 1, 5), 10, "a") + run(date(2026, 1, 20), 3, "b", 6) + run(date(2026, 6, 1), 2, "a")
        m = L.look(self.keep(plays, date(2026, 7, 1)), "2026")["moments"]
        self.assertEqual((m["first"]["title"], m["first"]["day"]), ("Song a", "2026-01-05"))
        self.assertEqual(m["streak"], {"days": 10, "from": "2026-01-05", "to": "2026-01-14"})
        self.assertEqual((m["busiest"]["day"], m["busiest"]["plays"]), ("2026-01-20", 6))
        self.assertEqual((m["loop"]["title"], m["loop"]["plays"]), ("Song b", 6))
        self.assertEqual((m["back"]["title"], m["back"]["day"], m["back"]["away"]), ("Song a", "2026-06-01", 138))

    def test_months_and_the_artist_who_stayed(self):
        plays = run(date(2026, 1, 1), 90, "a") + run(date(2026, 2, 1), 10, "b", 9)
        d = L.look(self.keep(plays, date(2026, 4, 1)), "2026")
        self.assertEqual([m["id"] for m in d["months"]][:3], ["2026-01", "2026-02", "2026-03"])
        self.assertEqual((d["months"][1]["artist"], d["months"][1]["song"]["plays"], d["months"][4]["plays"]), ("Ben", 90, 0))
        self.assertEqual(d["loyal"], {"artist": "Ann", "months": 3, "of": 3, "plays": 90})
        self.assertEqual(sum(map(sum, d["grid"])), d["plays"])
        self.assertEqual(len(L.look(self.keep(plays, date(2026, 4, 1)), "2026-02")["by_day"]), 28)


class AllTime(Base):
    def test_everything_together(self):
        plays = run(date(2025, 11, 3), 80, "a") + run(date(2026, 3, 1), 60, "b", 2) + run(date(2025, 11, 1), 1, "m")
        P = self.keep(plays, date(2026, 12, 25))
        d = L.look(P, "all")
        self.assertEqual((d["kind"], d["from"], d["counted_to"], d["done"], d["since"], d["before"], d["new"], d["plays"]),
                         ("all", "2025-11-01", "2026-12-24", False, None, None, None, 201))
        self.assertEqual([(y["id"], y["plays"]) for y in d["years"]], [("2025", 60), ("2026", 141)])
        self.assertNotIn("months", d)
        s = L.story(P, "all")
        self.assertEqual((s["first"]["title"], s["first"]["day"], s["first"]["plays"]), ("Song a", "2025-11-03", 80))      # a song, not the long mix before it
        self.assertEqual((len(s["minutes"]), sum(s["minutes"])), (419, d["minutes"]))
        self.assertEqual(L.song_ids(P, "all"), ["nd-b", "nd-a"])
        self.assertEqual(L.covers(P, "all"), ["nd-b", "nd-a"])

    def test_a_history_inside_one_year_goes_by_month(self):
        d = L.look(self.keep(run(date(2026, 10, 19), 60, "a"), date(2026, 12, 25)), "all")
        self.assertNotIn("years", d)
        self.assertEqual([m["id"] for m in d["months"]], ["2026-10", "2026-11", "2026-12"])

    def test_when_it_is_offered(self):
        P = self.keep(run(date(2026, 10, 19), 19, "a"), date(2026, 12, 25))
        self.assertEqual(L.periods(P), [])
        P = self.keep(run(date(2026, 10, 25), 21, "a"), date(2026, 12, 25))
        self.assertEqual([p["id"] for p in L.periods(P, ["month"])], ["all"])               # enough in all, in no month alone
        self.assertEqual(L.periods(P, []), [])
        self.assertIsNone(L.news(P, date(2026, 11, 20), ["month"]))                          # never a card on Home
        self.assertIsNone(L.look(L.Plays(L.empty()), "all"))
        self.assertIsNone(L.story(L.Plays(L.empty()), "all"))


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


class Web(Base):
    def setUp(self):
        super().setUp()
        W._CACHE.clear()
        self.cfg = {"lookback": True, "story": False}
        states = {u: self.dir / u for u in ("u1", "u2")}
        for p in (mock.patch.object(W, "_state", lambda uid: states[uid]), mock.patch.object(mydash, "_state", lambda uid: states[uid]),
                  mock.patch.object(settings, "dash", lambda *a: self.cfg), mock.patch.object(mydash, "_today", lambda: date(2027, 1, 2))):
            p.start()
            self.addCleanup(p.stop)
        L.keep(states["u1"], run(date(2026, 10, 1), 92, "a"), S, {"a": "nd-a"}, now=ts(date(2027, 1, 2), 3, 30))
        L.keep(states["u2"], run(date(2026, 12, 1), 5, "b"), S, {"b": "nd-b"}, now=ts(date(2027, 1, 2), 3, 30))

    def test_each_listener_gets_their_own(self):
        self.assertEqual(W.view("u1")["look"]["top_songs"][0]["title"], "Song a")
        self.assertEqual(W.view("u2"), {"periods": [], "look": None, "plays": 5, "needed": L.MIN_PLAYS})
        src = (ROOT / "sonoweb/server.py").read_text(encoding="utf-8")
        self.assertIn('lookbackweb.view(s["user"]["uid"], one("period")[:10])', src)
        self.assertIn('lookbackweb.cover(s["user"]["uid"], cid)', src)
        self.assertIn('lookbackweb.seen(uid, str(body.get("period") or "")[:10])', src)

    def test_a_new_night_is_read(self):
        self.assertEqual(W.view("u1", "2026")["look"]["plays"], 92)
        L.keep(self.dir / "u1", run(date(2026, 9, 1), 122, "a"), S, now=ts(date(2027, 1, 3), 3, 30))
        self.assertEqual(W.view("u1", "2026")["look"]["plays"], 122)

    def test_a_broken_file_says_so_without_naming_it(self):
        for text in ("{broken", '{"plays": [[1]], "songs": {}}'):
            L.path(self.dir / "u1").write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "^Your plays can't be read right now"):
                W.view("u1")

    def test_put_away(self):
        self.assertEqual(W.home("u1")["card"]["id"], "2026")
        W.seen("u1", "2026")
        W.seen("u1", "2026")
        self.assertEqual(W.home("u1")["card"]["id"], "2026-H2")
        self.assertEqual(json.loads((self.dir / "u1/listener-prefs.json").read_text(encoding="utf-8")), {"lookback_seen": ["2026"]})
        W.seen("u1", "2027")
        self.assertEqual(W._prefs("u1")["lookback_seen"], ["2026", "2027~"])
        with self.assertRaises(ValueError):
            W.seen("u1", "../../x")

    def test_switched_off(self):
        mydash.save_prefs("u1", {"video_mixes": "list", "lookback": ["month"]})
        self.assertEqual({p["kind"] for p in W.view("u1")["periods"]}, {"month", "all"})
        self.assertEqual(W.view("u1")["look"]["kind"], "month")                         # all time waits in the picker
        self.assertEqual(W._prefs("u1")["video_mixes"], "list")
        with self.assertRaises(ValueError):
            W.view("u1", "2026")
        for bad in ("year", ["week"], None):
            with self.assertRaises(ValueError):
                mydash.save_prefs("u1", {"lookback": bad})
        mydash.save_prefs("u1", {"lookback": []})
        self.assertIsNone(W.home("u1"))
        self.cfg = {"lookback": False}
        self.assertIsNone(W.home("u2"))
        with self.assertRaisesRegex(ValueError, "on this server"):
            W.view("u2")

    def test_the_playlist(self):
        calls = []
        sub = mock.Mock(call=lambda *a, **k: calls.append((a, k)) or {}, playlists=lambda: [])
        s = {"user": {"uid": "u1", "username": "sam"}}
        with mock.patch.object(W.ndclient, "Subsonic", return_value=sub):
            self.assertIn("My top songs 2026", W.playlist(s, "2026", ApiError)["message"])
            self.assertEqual(calls, [(("createPlaylist.view",), {"name": "My top songs 2026", "songId": ["nd-a"]})])
            sub.playlists = lambda: [{"id": "1", "name": "My top songs 2026", "owner": "sam"}]
            with self.assertRaises(ApiError) as e:
                W.playlist(s, "2026", ApiError)
            self.assertEqual((e.exception.code, len(calls)), (409, 1))                  # the one they have is never replaced
            with self.assertRaises(ApiError):
                W.playlist(s, "2019", ApiError)
        self.assertEqual(W.list_name("2026-12", date(2026, 12, 24)), "My top songs December 2026, up to 24 Dec")
        self.assertEqual(W.list_name("2026-H1", date(2026, 12, 24)), "My top songs January to June 2026")
        self.assertEqual(W.list_name("all", date(2026, 12, 24)), "My top songs of all time, up to 24 Dec 2026")
        self.assertEqual({mydash._kind(n) for n in ("My top songs 2026", "My top songs of all time, up to 24 Dec 2026")}, {"other"})                    # so Sonomill's nightly lists never touch it


    def test_a_picture_for_a_song_that_isnt_in_the_library(self):
        gone, asked = "aaaaaaaaaaa", []
        songs = {gone: S["a"], "f-1": S["b"]}
        L.keep(self.dir / "u1", run(date(2026, 10, 1), 30, gone) + run(date(2026, 10, 1), 20, "f-1", hour=9), songs, {gone: "nd-1", "f-1": "nd-2"}, now=ts(date(2026, 12, 1), 3, 30))
        self.assertEqual([s.get("cover") for s in W.view("u1", "2026")["look"]["top_songs"]], [None, "nd-1", "nd-2"])
        self.assertIsNone(W.cover("u1", "yt-" + gone))                                  # in the library: Navidrome has its cover
        L.keep(self.dir / "u1", [], {}, now=ts(date(2027, 1, 3), 3, 30))
        self.assertEqual([s.get("cover") for s in W.view("u1", "2026")["look"]["top_songs"]], [None, "yt-" + gone, None])      # only a YouTube song has a video
        W._MISSING.clear()
        self.addCleanup(W._MISSING.clear)
        with mock.patch.object(W, "_fetch", lambda v: asked.append(v)):
            self.assertEqual([W.cover("u1", "yt-" + gone) for _ in range(2)], [None, None])
            self.assertEqual(asked, [gone])                                             # YouTube has none: not asked again on every page
        W._MISSING.clear()
        with mock.patch.object(W, "_fetch", lambda v: asked.append(v) or b"jpg"):
            self.assertEqual([W.cover("u1", "yt-" + gone) for _ in range(2)], [b"jpg", b"jpg"])
            for other in ("yt-bbbbbbbbbbb", "yt-../../x", "yt-"):
                self.assertIsNone(W.cover("u1", other))                                 # nobody can have the server fetch something they didn't play
            self.assertIsNone(W.cover("u2", "yt-" + gone))
        self.assertEqual(asked, [gone, gone])
        self.assertEqual([f.name for f in (self.dir / "u1/lookback/covers").iterdir()], [gone + ".jpg"])

    def test_the_picture_is_made_square(self):
        import io
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")

        def answer(size):
            b = io.BytesIO()
            Image.new("RGB", size, "red").save(b, "JPEG")
            b.seek(0)
            return b
        for sizes, want in (([(1280, 720)], (600, 600)), ([None, (320, 180)], (180, 180)), ([None, (120, 90)], None)):
            left = list(sizes)

            def get(ask, timeout=0):
                self.assertTrue(ask.full_url.startswith("https://i.ytimg.com/vi/aaaaaaaaaaa/"))
                s = left.pop(0)
                if s is None:
                    raise OSError("404")
                return answer(s)
            with mock.patch("urllib.request.urlopen", get):
                got = W._fetch("aaaaaaaaaaa")
            self.assertEqual(got and Image.open(io.BytesIO(got)).size, want)


class Page(unittest.TestCase):
    ST = ROOT / "sonoweb" / "static"

    def test_wiring(self):
        html, app = ((self.ST / f).read_text(encoding="utf-8") for f in ("index.html", "app.js"))
        self.assertLess(html.index("static/home.js"), html.index("static/lookback.js"))
        self.assertIn('id="lookback" class="view" hidden', html)
        self.assertIn('"lookback"', app[app.index("const VIEWS"):][:120])
        self.assertTrue(settings.DASH_DEFAULTS["lookback"])
        self.assertIn("lookback", settings.EDITABLE["listener_dashboard"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_it_says(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        songs = dict(S, a=dict(S["a"], title="<b>Bold</b>"))
        L.keep(d, sorted(run(date(2026, 1, 1), 180, "a", 2) + run(date(2026, 6, 1), 200, "b", 3)), songs, {"a": "nd-a"}, now=ts(date(2026, 12, 25), 3, 30))
        P = L.Plays(L.read(d))
        views = [{"periods": L.periods(P), "look": L.look(P, pid)} for pid in ("2026", "2026-H1", "2026-02")]
        js = r"""
          const fs = require("fs"), esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
          global.window = { SonoHome: { q: () => null, qa: () => [], h: esc, nf: (n) => Number(n).toLocaleString("en-US"), pct: (x) => Math.round(x * 100) + "%",
            call() {}, say() {}, art: (id) => "<img " + (id || "blank") + ">", columns: () => "COLS", hbars: (l, n) => l.map(n).map(esc).join(), heatmap: () => "MAP" } };
          global.document = { addEventListener() {} };
          const home = fs.readFileSync(process.env.HOME_JS, "utf8"), at = home.indexOf("  function periodName(");
          Object.assign(window.SonoHome, eval("(() => {" + home.slice(at, home.indexOf("  function lookCard(")) + "return { periodName, periodTitle }; })()"));
          eval(fs.readFileSync(process.env.PAGE, "utf8"));
          for (const v of JSON.parse(process.env.VIEWS)) console.log(JSON.stringify([window.SonoHome.periodTitle(v.look), window.SonoLookback._page(v), window.SonoLookback._picker(v)]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", timeout=60,
                           env=dict(os.environ, PAGE=str(self.ST / "lookback.js"), HOME_JS=str(self.ST / "home.js"), VIEWS=json.dumps(views), LC_ALL="en_US.UTF-8"))
        self.assertEqual(r.returncode, 0, r.stderr)
        year, half, month = (json.loads(x) for x in r.stdout.splitlines())
        self.assertEqual((year[0], half[0]), ("Your 2026 so far", "January to June 2026"))
        self.assertRegex(month[0], r"^Your .+ 2026$")                                   # the month's name is in the reader's language
        self.assertNotIn("<b>Bold</b>", year[1])
        for word in ("Month by month", "What changed", "Top songs", "Moments", "Only you can see this page.", "MAP"):
            self.assertIn(word, year[1])
        self.assertIn("COLS", month[1])
        self.assertIn('data-lookback="2026-02"', year[1])
        for page in (year[1], half[1], month[1]):
            for bad in ("undefined", "NaN", "null", "Invalid Date", "style="):
                self.assertNotIn(bad, page)


if __name__ == "__main__":
    unittest.main()
