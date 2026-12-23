r"""Listener Home tab (sonoweb/mydash.py, 30 Nov 2026, roadmap #17): stats, taste, mixes, Discovery, sources, preferences.

The main point: one listener never sees or changes another listener's data. Everything runs in a temporary folder with a
temporary users.json / users.secrets.json, made-up state folders and a fake Navidrome. Nothing touches the live server.
    python -m unittest tests.test_mydash -v
"""
import json, shutil, sys, tempfile, time, types, unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.core import users  # noqa: E402
from sonoweb import mydash, ndclient, settings as S  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))   # one copy of test_sonoweb under unittest and pytest
from test_sonoweb import ServerTest, Temp, USER, USER2  # noqa: E402

TODAY = date.today()
YT = "https://www.youtube.com/playlist?list=PLAYLIST_ID"


def write_state(root, uid, marker):
    """A made-up state folder whose every name carries `marker`, so a leak shows up as that text in a response."""
    d = root / "state" / uid
    (d / "discovery").mkdir(parents=True, exist_ok=True)
    days = {(TODAY - timedelta(days=i)).isoformat(): 3 + i for i in range(5)}
    (d / "digest.json").write_text(json.dumps({
        "history": {"plays": 40, "plays_browser": 5, "plays_navidrome": 35, "first": "2026-11-01", "distinct_songs": 20,
                    "active_days": 5, "plays_per_active_day": 8, "plays_by_day": days, "by_hour": list(range(24))},
        "library": {"songs": 100, "never_played": 80},
        "skips": {"skip_rate": 0.1, "skipped": 2, "starts": 20},
        "genres": {"genres": [{"genre": "Genre " + marker, "plays": 30, "lift": 2.0}, {"genre": "Other", "plays": 10, "lift": 0.5}]},
        "artists": {"top": [{"artist": "Artist " + marker, "plays": 12, "songs_played": 3}]}}), encoding="utf-8")
    (d / "taste-profile.json").write_text(json.dumps({
        "tag_weights": {"Genre " + marker: 0.6, "Other": 0.4},
        "clusters": [{"cluster_id": "c1", "label": "Sound " + marker, "n_tracks": 9, "short_share": 0.7, "long_share": 0.4,
                      "blended": 0.5, "is_burst": True, "rotation_slot": True},
                     {"cluster_id": "c2", "label": "Calm", "n_tracks": 3, "short_share": 0.1, "long_share": 0.3, "blended": 0.2}],
        "sources": {"scrobbles": 40, "likes": 2, "judged_skips": 2},
        "mixes": [{"name": "Daily Mix 1: Sound " + marker, "tracks": [["a", True], ["b", False]]}]}), encoding="utf-8")
    (d / "discovery" / "trial-mix.tsv").write_text("video_id\tartist\ttitle\tscore\nv1\tTrial " + marker + "\tTry " + marker + "\t0\n",
                                                  encoding="utf-8")
    added = (date.today() - timedelta(days=3)).isoformat() + "T03:05:00"
    (d / "discovery" / "state.json").write_text(json.dumps({"tracks": {
        "trialsong01": {"status": "trial", "artist": "Trial " + marker, "title": "Try " + marker, "added": added},
        "keptsong001": {"status": "kept", "artist": "Kept", "title": "Kept"}}}), encoding="utf-8")


def fake_sources():
    from sonomill.fetch import sources as real
    m = types.SimpleNamespace(PLATFORMS={"youtube": object, "deezer": object}, problem_text=real.problem_text)
    m.meta = lambda uid, sid: {"accepted": 1e12, "count": 2}
    m.membership = lambda uid, sid: ["id" + uid + sid, "x"]
    m._on_disk = lambda vid: vid == "x"
    return m


class HomeTemp(Temp):
    def setUp(self):
        super().setUp()
        self.ucfg = self.tmp / "users.json"
        self.usec = self.tmp / "users.secrets.json"
        rec = lambda uid, nd, srcs: {"uid": uid, "display": uid, "role": "listener", "nd_user_id": nd, "enabled": True,
                                     "features": {"discovery": True}, "budgets": {"trial_per_week": 10}, "sources": srcs}
        self.ucfg.write_text(json.dumps({"multiuser": True, "users": [
            {"uid": "u1", "display": "Owner", "role": "owner", "sources": [{"platform": "youtube", "id": "main", "role": "main"}]},
            rec("u7", "nd-user", [{"platform": "youtube", "id": "main", "role": "main", "name": "Lis main"}]),
            rec("u8", "nd-user2", [{"platform": "youtube", "id": "main", "role": "main", "name": "SECRETU8 list"},
                                   {"platform": "youtube", "id": "p2", "role": "extra", "name": "SECRETU8 gym"}])]}), encoding="utf-8")
        self.usec.write_text(json.dumps({"u7": {"sources": {"main": "https://www.youtube.com/playlist?list=PLlis0000000"}},
                                         "u8": {"sources": {"main": "https://www.youtube.com/playlist?list=PLsecretu8000",
                                                            "p2": "https://www.youtube.com/playlist?list=PLsecretu8111"}}}),
                             encoding="utf-8")
        write_state(self.tmp, "u7", "LIS7")
        write_state(self.tmp, "u8", "SECRETU8")
        self._hp = [mock.patch.object(users, "CONFIG", self.ucfg), mock.patch.object(users, "SECRETS", self.usec),
                    mock.patch.object(users, "state_dir", side_effect=lambda uid=None: self.tmp / "state" / uid),
                    mock.patch.object(mydash, "_srcmod", side_effect=fake_sources)]
        for p in self._hp:
            p.start()
        mydash._fresh()

    def tearDown(self):
        for p in self._hp:
            p.stop()
        mydash._fresh()
        super().tearDown()

    def users_json(self):
        return json.loads(self.ucfg.read_text(encoding="utf-8"))

    def rec(self, uid):
        return next(r for r in self.users_json()["users"] if r["uid"] == uid)


class MyDashTest(HomeTemp):
    def test_stats_from_own_digest(self):
        s = mydash.stats("u7")
        self.assertTrue(s["ready"])
        self.assertEqual((s["plays"], s["plays_browser"], s["plays_navidrome"]), (40, 5, 35))   # browser plays counted
        self.assertEqual(len(s["days"]), 30)
        self.assertEqual(s["days"][-1], [TODAY.isoformat(), 3])
        self.assertEqual(s["last7"], 3 + 4 + 5 + 6 + 7)
        self.assertEqual(len(s["by_hour"]), 24)
        self.assertEqual(s["genres"][0]["genre"], "Genre LIS7")

    def test_new_listener_gets_calm_states_not_errors(self):
        self.assertFalse(mydash.stats("u9")["ready"])
        self.assertFalse(mydash.taste("u9")["ready"])
        self.assertEqual(mydash.discovery("u9")["picks"], [])

    def test_taste_marks_rotation_and_trend(self):
        t = mydash.taste("u7")
        self.assertEqual(t["rotation"], ["Sound LIS7"])
        self.assertEqual([g["trend"] for g in t["groups"]], ["rising", "cooling"])

    def test_discovery_reads_own_trial_mix(self):
        d = mydash.discovery("u7")
        self.assertEqual(d["picks"], [{"id": "trialsong01", "artist": "Trial LIS7", "title": "Try LIS7", "days_left": 11, "kept": False}])
        self.assertEqual((d["on"], d["per_week"], d["outcomes"]), (True, 10, {"trial": 1, "kept": 1}))

    def test_overview_never_contains_another_listeners_data(self):
        sub = mock.Mock()
        sub.call.return_value = {"playlists": {"playlist": [
            {"name": "Daily Mix 1", "owner": "lis", "songCount": 30},
            {"name": "SECRETU8 public list", "owner": "lis2", "songCount": 5, "public": True}]}}
        out = json.dumps(mydash.overview(dict(USER, name="Lis"), sub))
        self.assertIn("LIS7", out)
        self.assertNotIn("SECRETU8", out.upper())
        self.assertNotIn("PLlis", out)                                    # links are never sent, not even your own

    def test_one_broken_file_only_blanks_its_card(self):
        (self.tmp / "state" / "u7" / "taste-profile.json").write_text("{not json", encoding="utf-8")
        with mock.patch.object(mydash, "stats", side_effect=RuntimeError("boom")):
            o = mydash.overview(dict(USER))
        self.assertIn("error", o["stats"])
        self.assertFalse(o["taste"]["ready"])
        self.assertTrue(o["discovery"]["picks"])

    def test_sources_status_without_links(self):
        s = mydash.sources("u7")
        self.assertEqual(len(s), 1)
        self.assertEqual((s[0]["name"], s[0]["state"], s[0]["songs"], s[0]["downloaded"]), ("Lis main", "ok", 2, 1))
        self.assertNotIn("link", s[0])

    def test_add_and_remove_source_touch_only_own_record(self):
        msg = mydash.add_source("u7", "youtube", YT, "Gym")
        self.assertIn("Gym", msg)
        self.assertEqual([x["id"] for x in self.rec("u7")["sources"]], ["main", "p2"])
        self.assertEqual(len(self.rec("u8")["sources"]), 2)
        sec = json.loads(self.usec.read_text(encoding="utf-8"))
        self.assertEqual(sec["u7"]["sources"]["p2"], YT)
        self.assertEqual(sec["u8"]["sources"]["p2"], "https://www.youtube.com/playlist?list=PLsecretu8111")
        mydash.remove_source("u7", "p2")                                  # u8 also has a p2: theirs must stay
        self.assertEqual([x["id"] for x in self.rec("u7")["sources"]], ["main"])
        self.assertEqual([x["id"] for x in self.rec("u8")["sources"]], ["main", "p2"])
        self.assertIn("p2", json.loads(self.usec.read_text(encoding="utf-8"))["u8"]["sources"])

    def test_source_link_rules(self):
        for plat, link in [("youtube", "https://evil.example/playlist?list=PLabcdefghijk"), ("soundcloud", "http://soundcloud.com/a/sets/b"),
                           ("bandcamp", "https://x.bandcamp.com/merch/y"), ("tidal", YT)]:
            with self.assertRaises(ValueError):
                mydash.add_source("u7", plat, link, "x")
        with self.assertRaises(ValueError):                               # same playlist twice
            mydash.add_source("u7", "youtube", "https://www.youtube.com/playlist?list=PLlis0000000&si=1", "again")
        self.assertIn("Saved", mydash.add_source("u7", "soundcloud", "https://soundcloud.com/artist/sets/night-drive", "Night"))
        self.assertIn("Saved", mydash.add_source("u7", "bandcamp", "https://artist.bandcamp.com/album/first", "First"))
        self.assertEqual([x["platform"] for x in mydash.sources("u7")], ["youtube", "soundcloud", "bandcamp"])
        self.assertEqual(mydash.sources("u7")[1]["state"], "waiting")      # read once the server's SoundCloud sync is on
        with self.assertRaisesRegex(ValueError, "Pick Spotify under Where from"):   # 23 Dec 2026: the way that works
            mydash.add_source("u7", "deezer", "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M", "x")
        self.assertIn("finds each song on YouTube Music",
                      mydash.add_source("u7", "deezer", "https://www.deezer.com/playlist/908622995", "Deezer list", dry=True))
        self.assertIn("read within a few minutes",
                      mydash.add_source("u7", "deezer", "https://www.deezer.com/playlist/908622995", "Deezer list"))
        with self.assertRaises(ValueError):
            mydash.remove_source("u7", "nope")

    def test_source_limits_and_switch(self):
        self.set_cfg(listener_dashboard={"max_sources": 1})
        with self.assertRaises(ValueError):
            mydash.add_source("u7", "youtube", YT, "x")
        self.set_cfg(listener_dashboard={"max_sources": 6, "self_sources": False})
        with self.assertRaises(ValueError):
            mydash.add_source("u7", "youtube", YT, "x")

    def test_owner_main_source_is_marked_as_the_main_sync(self):
        # 30 Nov 2026: removable now (after a question), see tests.test_adminsplit.OwnerSourcesTest
        s = mydash.sources("u1")[0]
        self.assertTrue(s["main_sync"] and s["removable"])
        self.assertIn("main playlist sync", s["text"])

    def test_prefs_change_only_own_record_and_respect_cap(self):
        mydash.save_prefs("u7", {"discovery": False, "discovery_per_week": 5, "onboarding_pool": "own"})
        self.assertFalse(self.rec("u7")["features"]["discovery"])
        self.assertEqual(self.rec("u7")["budgets"]["trial_per_week"], 5)
        self.assertTrue(self.rec("u8")["features"]["discovery"])
        self.assertEqual(self.rec("u8")["budgets"]["trial_per_week"], 10)
        self.assertEqual((mydash.user_pool("u7"), mydash.user_pool("u8")), ("own", None))
        with self.assertRaises(ValueError):
            mydash.save_prefs("u7", {"discovery_per_week": 999})
        with self.assertRaises(ValueError):
            mydash.save_prefs("u7", {"onboarding_pool": "everyone"})
        with self.assertRaises(ValueError):
            mydash.save_prefs("u1", {"discovery": False})                  # the owner's record stays in users.py
        mydash.save_prefs("u7", {"onboarding_pool": "default"})
        self.assertIsNone(mydash.user_pool("u7"))

    def test_tempo_pref_saved_for_own_mixes(self):
        # 9 Dec 2026 (roadmap item 15): each listener picks how many Slowed / Sped Up / Nightcore songs their mixes get.
        self.assertEqual(mydash.prefs("u7")["tempo_in_mixes"], "default")
        mydash.save_prefs("u7", {"tempo_in_mixes": "none"})
        self.assertEqual(mydash.prefs("u7")["tempo_in_mixes"], "none")
        self.assertEqual(mydash.prefs("u8")["tempo_in_mixes"], "default")
        self.assertEqual(json.loads((mydash._prefs_file("u7")).read_text(encoding="utf-8"))["tempo_in_mixes"], "none")
        with self.assertRaises(ValueError):
            mydash.save_prefs("u7", {"tempo_in_mixes": "lots"})

    def test_video_mixes_pref_asked_once_then_saved(self):
        # 18 Dec 2026 (roadmap 48i step 2): each listener picks where long YouTube mixes go; Home asks until they pick.
        p = mydash.prefs("u7")
        self.assertIsNone(p["video_mixes"])
        self.assertFalse(p["video_asked"])
        self.assertEqual(p["video_default"], "list")
        mydash.save_prefs("u7", {"video_mixes": "mixed"})
        p = mydash.prefs("u7")
        self.assertEqual((p["video_mixes"], p["video_asked"]), ("mixed", True))
        self.assertFalse(mydash.prefs("u8")["video_asked"])
        self.assertEqual(json.loads(mydash._prefs_file("u7").read_text(encoding="utf-8"))["video_mixes"], "mixed")
        with self.assertRaises(ValueError):
            mydash.save_prefs("u7", {"video_mixes": "sometimes"})
        mydash.save_prefs("u1", {"tempo_in_mixes": "fewer"})              # the owner may pick this too
        self.assertEqual(mydash.prefs("u1")["tempo_in_mixes"], "fewer")
        self.assertIn(mydash.prefs("u7")["tempo_default"], ("mixed", "fewer", "none"))

    def test_onboarding_uses_the_listeners_pool(self):
        from sonoweb import catalog, onboarding
        mydash.save_prefs("u7", {"onboarding_pool": "own"})
        with mock.patch.object(catalog, "load", return_value=[]) as load:
            onboarding.pool(dict(USER))
            onboarding.pool(dict(USER2))
        self.assertEqual([c.args[1] for c in load.call_args_list], ["own", "shared"])

    def test_mixes_keep_only_own_playlists(self):
        sub = mock.Mock()
        sub.call.return_value = {"playlists": {"playlist": [
            {"name": "Zed", "owner": "lis", "songCount": 1}, {"name": "New in your rotation (Drill)", "owner": "lis", "songCount": 20},
            {"name": "Daily Mix 1", "owner": "lis", "songCount": 30}, {"name": "Theirs", "owner": "lis2", "songCount": 9}]}}
        m = mydash.mixes(dict(USER), sub)
        self.assertEqual([(p["name"], p["kind"]) for p in m],
                         [("New in your rotation (Drill)", "rotation"), ("Daily Mix 1", "daily"), ("Zed", "other")])


class NowPlayingTest(unittest.TestCase):
    """8 Dec 2026 (Front room redesign): the Home hero shows what this listener is playing, never someone else's song."""

    def test_now_keeps_only_own_entry(self):
        sub = mock.Mock()
        sub.call.return_value = {"nowPlaying": {"entry": [
            {"id": "s9", "title": "Theirs", "artist": "X", "username": "lis2", "minutesAgo": 0},
            {"id": "s1", "title": "Low Tide", "artist": "Mara Vell", "album": "Harbour Lights", "coverArt": "al-1",
             "duration": 271, "username": "lis", "playerName": "AmpSonic", "minutesAgo": 1}]}}
        n = mydash.now(dict(USER), sub, browser=({"title": "Browser song", "at": time.time()}, None))
        self.assertTrue(n["playing"])
        self.assertEqual((n["id"], n["title"], n["cover"], n["player"]), ("s1", "Low Tide", "al-1", "AmpSonic"))

    def test_a_song_paused_long_ago_is_not_playing(self):
        """23 Dec 2026: Navidrome keeps a paused song in its list, so Home said "Playing now" while the admin page didn't."""
        sub = mock.Mock()
        entry = {"id": "s1", "title": "Low Tide", "artist": "Mara Vell", "username": "lis", "duration": 271}
        for ago, playing in ((0, True), (5, True), (6, False), (40, False)):
            sub.call.side_effect = lambda view, **kw: {"nowPlaying": {"entry": [dict(entry, minutesAgo=ago)]}} if view.startswith("getNow") else {}
            self.assertEqual(mydash.now(dict(USER), sub, browser=(None, None))["playing"], playing, ago)
        entry.pop("duration")
        self.assertTrue(mydash.now(dict(USER), sub, browser=(None, None))["playing"], "no length known: left as Navidrome says")

    def test_now_falls_back_to_last_album(self):
        sub = mock.Mock()
        def call(view, **kw):
            if view == "getNowPlaying.view":
                return {"nowPlaying": {"entry": [{"id": "s9", "title": "Theirs", "username": "lis2"}]}}
            self.assertEqual(kw.get("type"), "recent")
            return {"albumList2": {"album": [{"id": "al-2", "name": "Slow Orbit", "artist": "Sora Minami", "coverArt": "al-2"}]}}
        sub.call.side_effect = call
        n = mydash.now(dict(USER), sub, browser=(None, None))
        self.assertFalse(n["playing"])
        self.assertEqual((n["album"], n["artist"], n["cover"]), ("Slow Orbit", "Sora Minami", "al-2"))

    def test_now_is_empty_without_history(self):
        sub = mock.Mock()
        sub.call.return_value = {}
        self.assertEqual(mydash.now(dict(USER), sub, browser=(None, None)), {"playing": False})

    # 19 Dec 2026: songs played in the browser (Web Scrobbler) show on Home too, as they do on the admin dashboard
    def _sub(self, album=None):
        sub = mock.Mock()
        sub.call.side_effect = lambda view, **kw: ({"albumList2": {"album": [album]}} if album and view == "getAlbumList2.view" else {})
        return sub

    def test_browser_song_playing_now(self):
        ping = {"title": "Night Drive", "artist": "Kai", "duration_ms": 200000, "music_service": "YouTube Music", "at": 1000}
        n = mydash.now(dict(USER), self._sub(), browser=(ping, None), at=1100)
        self.assertTrue(n["playing"])
        self.assertEqual((n["id"], n["title"], n["artist"], n["player"]), (None, "Night Drive", "Kai", "YouTube Music in the browser"))
        n = mydash.now(dict(USER), self._sub(), browser=(ping, None), at=1000 + 200 + 61)   # past its length: not playing
        self.assertFalse(n["playing"])

    def test_browser_ping_without_length_counts_for_ten_minutes(self):
        ping = {"title": "Night Drive", "at": 1000}
        self.assertTrue(mydash.now(dict(USER), self._sub(), browser=(ping, None), at=1000 + 599)["playing"])
        self.assertFalse(mydash.now(dict(USER), self._sub(), browser=(ping, None), at=1000 + 601)["playing"])

    def test_newer_browser_listen_beats_the_last_album(self):
        album = {"id": "al-2", "name": "Slow Orbit", "artist": "Sora Minami", "played": "1970-01-01T00:16:40Z"}   # 1000
        last = {"title": "Night Drive", "artist": "Kai", "listened_at": 2000}
        n = mydash.now(dict(USER), self._sub(album), browser=(None, last), at=3000)
        self.assertEqual((n["playing"], n["song"], n["artist"], n["where"]), (False, "Night Drive", "Kai", "in the browser"))
        last["listened_at"] = 500
        n = mydash.now(dict(USER), self._sub(album), browser=(None, last), at=3000)
        self.assertEqual(n["album"], "Slow Orbit")

    def test_album_without_played_date_loses_only_to_a_recent_browser_listen(self):
        album = {"id": "al-2", "name": "Slow Orbit", "artist": "Sora Minami"}
        last = {"title": "Night Drive", "artist": "Kai", "listened_at": 10_000}
        self.assertEqual(mydash.now(dict(USER), self._sub(album), browser=(None, last), at=10_000 + 3600)["song"], "Night Drive")
        self.assertEqual(mydash.now(dict(USER), self._sub(album), browser=(None, last), at=10_000 + 13 * 3600)["album"], "Slow Orbit")

    def test_browser_listen_alone(self):
        last = {"title": "Night Drive", "artist": "Kai", "listened_at": 10}
        self.assertEqual(mydash.now(dict(USER), self._sub(), browser=(None, last), at=10 ** 9)["song"], "Night Drive")

    def test_browser_reads_only_this_listeners_rows(self):
        with mock.patch("sonomill.listening.ytlistens.newest_listen", return_value={"title": "a", "listened_at": 1}) as rl, \
                mock.patch("sonomill.listening.ytlistens.now_playing", return_value=None) as np_:
            ping, last = mydash._browser("u7")
        rl.assert_called_once_with("u7")
        np_.assert_called_once_with("u7")
        self.assertEqual(last["title"], "a")


class OnboardingHistoryTest(HomeTemp):
    """30 Nov 2026 fix: established listeners never get the new-listener setup by themselves, and Skip writes nothing."""

    def setUp(self):
        super().setUp()
        from sonoweb import onboarding
        self.onb = onboarding
        onboarding._HIST.clear()

    def test_history_rules(self):
        self.assertTrue(self.onb.has_history({"uid": "u1"}))                      # the owner
        self.assertTrue(self.onb.has_history({"uid": "u7"}))                      # plays in their digest
        shutil.rmtree(self.tmp / "state" / "u8")
        self.assertTrue(self.onb.has_history({"uid": "u8"}))                      # no digest, but source links
        self.assertFalse(self.onb.has_history({"uid": "u9"}))                     # brand new
        self.assertFalse(self.onb.has_history({"uid": None}))

    def test_skip_writes_no_mix_and_no_picks(self):
        user = dict(USER2, uid="u9")
        con = self.onb.connect()
        try:
            res = self.onb.skip(user, con=con)
            self.assertEqual((res["mix"], res["requests"]), (0, 0))
            self.assertTrue(self.onb.state(user, con=con)["done"])
            self.assertEqual(con.execute("select count(*) from onb_events where nd_user = ?", (user["id"],)).fetchone()[0], 0)
            self.assertEqual(self.onb.taste_events("u9", con=con), [])
        finally:
            con.close()


class HomeServerTest(HomeTemp):
    """The routes: signed-in listeners only, always their own uid, whatever the request says."""
    call = ServerTest.call
    login = ServerTest.login

    @classmethod
    def setUpClass(cls):
        from sonoweb import server
        cls.server = server

    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer
        import threading
        self.server.SESSIONS.clear(); self.server.FAILS.clear()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_address[1]
        accounts = {"lis": dict(USER, name="Lis", salt="s", token="t"), "lis2": dict(USER2, name="Lis2", salt="s", token="t"),
                    "boss": {"id": "nd-admin", "username": "boss", "is_admin": True, "name": "Boss", "salt": "s", "token": "t"}}

        def fake_login(u, p, base=None, timeout=15):
            if p != "pw" or u not in accounts:
                raise ndclient.NDError("wrong", 401)
            return {k: v for k, v in accounts[u].items() if k != "uid"}
        lists = {"playlists": {"playlist": [{"name": "Mine LIS7", "owner": "lis", "songCount": 3},
                                            {"name": "SECRETU8 mix", "owner": "lis2", "songCount": 3}]}}
        self._m = [mock.patch.object(ndclient, "login", side_effect=fake_login),
                   mock.patch.object(self.server, "uid_for", side_effect=lambda nd: {"nd-user": "u7", "nd-user2": "u8"}.get(nd)),
                   mock.patch.object(ndclient.Subsonic, "call", return_value=lists)]
        for m in self._m:
            m.start()

    def tearDown(self):
        for m in self._m:
            m.stop()
        self.httpd.shutdown(); self.httpd.server_close()
        super().tearDown()

    def test_home_needs_sign_in_and_a_listener_record(self):
        self.assertEqual(self.call("GET", "/api/home")[0], 401)
        ck, _ = self.login("boss")
        self.assertEqual(self.call("GET", "/api/home", cookie=ck)[0], 403)
        self.assertEqual(self.call("POST", "/api/home/prefs", {"discovery": False}, cookie=ck)[0], 403)

    def test_home_is_only_ever_your_own(self):
        ck, _ = self.login("lis")
        for path in ("/api/home", "/api/home?uid=u8", "/api/home?user=lis2"):
            st, d, _ = self.call("GET", path, cookie=ck)
            self.assertEqual(st, 200)
            body = json.dumps(d)
            self.assertIn("LIS7", body)
            self.assertNotIn("SECRETU8", body.upper())
            self.assertEqual([m["name"] for m in d["mixes"]], ["Mine LIS7"])
        ck2, _ = self.login("lis2")
        st, d, _ = self.call("GET", "/api/home", cookie=ck2)
        self.assertNotIn("LIS7", json.dumps(d))

    def test_the_second_question_answers_only_the_late_parts(self):
        ck, _ = self.login("lis")
        st, d, _ = self.call("GET", "/api/home?late=mixes&uid=u8", cookie=ck)
        self.assertEqual((st, sorted(d)), (200, ["enabled", "mixes"]))
        self.assertEqual([m["name"] for m in d["mixes"]], ["Mine LIS7"])
        self.assertIn("prefs", self.call("GET", "/api/home?late=prefs", cookie=ck)[1])      # not a late part: the whole answer
        self.assertEqual(self.call("GET", "/api/home?late=mixes")[0], 401)

    def test_posts_ignore_a_uid_in_the_body(self):
        ck, _ = self.login("lis")
        st, d, _ = self.call("POST", "/api/home/prefs", {"uid": "u8", "discovery": False}, cookie=ck)
        self.assertEqual(st, 200)
        self.assertFalse(self.rec("u7")["features"]["discovery"])
        self.assertTrue(self.rec("u8")["features"]["discovery"])
        st, d, _ = self.call("POST", "/api/home/source/remove", {"uid": "u8", "id": "p2"}, cookie=ck)
        self.assertEqual(st, 400)                                  # lis has no p2; lis2's p2 stays
        self.assertEqual([x["id"] for x in self.rec("u8")["sources"]], ["main", "p2"])
        st, d, _ = self.call("POST", "/api/home/source/add", {"uid": "u8", "platform": "youtube", "link": YT, "name": "Mine", "confirmed": True}, cookie=ck)
        self.assertEqual(st, 200)
        self.assertEqual(len(self.rec("u7")["sources"]), 2)
        self.assertEqual(len(self.rec("u8")["sources"]), 2)
        self.assertNotIn("PLAYLIST_ID", json.dumps(d))       # the saved link is not echoed back

    def test_love_stars_through_the_listeners_own_login(self):
        # 8 Dec 2026 (Front room): Love on the Home hero hearts the song with the listener's own Navidrome login
        ck, _ = self.login("lis")
        st, d, _ = self.call("POST", "/api/home/love", {"id": "s-1"}, cookie=ck)
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        views = [c.args[0] for c in ndclient.Subsonic.call.call_args_list]
        self.assertIn("star.view", views)
        st, d, _ = self.call("POST", "/api/home/love", {"id": "../x?y"}, cookie=ck)
        self.assertEqual(st, 400)

    def test_posts_need_the_header_and_bad_input_is_a_400(self):
        ck, _ = self.login("lis")
        self.assertEqual(self.call("POST", "/api/home/prefs", {"discovery": False}, cookie=ck, header=False)[0], 403)
        st, d, _ = self.call("POST", "/api/home/prefs", {"discovery_per_week": "lots"}, cookie=ck)
        self.assertEqual(st, 400)
        self.assertIn("number", d["error"])

    def test_established_listener_lands_on_home_and_skip_is_empty(self):
        from sonoweb import onboarding
        onboarding._HIST.clear()
        ck, d = self.login("lis")                                   # u7 has plays: no setup
        self.assertTrue(d["onboarding"]["done"])
        with mock.patch.object(onboarding, "write_starter") as w, mock.patch.object(onboarding, "finish") as fin:
            st, r, _ = self.call("POST", "/api/onboarding/finish", {"skip": True}, cookie=ck)
            self.assertEqual((st, r["mix"]), (200, 0))
            st, r, _ = self.call("POST", "/api/onboarding/finish", {"genres": [], "artists": []}, cookie=ck)
            self.assertEqual((st, r["mix"]), (200, 0))                # nothing picked counts as a skip
        w.assert_not_called(); fin.assert_not_called()

    def test_switched_off(self):
        self.set_cfg(listener_dashboard={"enabled": False})
        ck, _ = self.login("lis")
        st, d, _ = self.call("GET", "/api/home", cookie=ck)
        self.assertEqual((st, d), (200, {"enabled": False}))
        self.assertEqual(self.call("POST", "/api/home/prefs", {"discovery": False}, cookie=ck)[0], 403)


del ServerTest, Temp          # imported for their helpers; tests.test_sonoweb runs their own tests


if __name__ == "__main__":
    unittest.main()
