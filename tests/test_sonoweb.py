r"""Listener page v1: onboarding, search and requests (30 Nov 2026). Everything runs in a temporary folder with made-up
songs, a temporary request database, a temporary config and fake Navidrome / YouTube Music / yt-dlp answers. Nothing here
reads or writes the live library, the live digest, Navidrome or the real dashboard config, and nothing goes online.
    python -m unittest tests.test_sonoweb -v
"""
import http.client, json, os, shutil, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import sonopaths  # noqa: E402
from sonoweb import catalog, grow, ndclient, onboarding, reqqueue, settings as S, songsearch  # noqa: E402
from taste_layer import Event, TasteConfig, Track  # noqa: E402
from taste_layer.profile import compute_track_stats  # noqa: E402

DAY = 86400.0


def song(sid, artist, genres, plays=0, dur=200.0, lib="/music", title=None):
    return {"nd_id": "nd-" + sid, "sid": sid, "rel": "FULL PLAYLIST V2/%s.mp3" % sid, "file": "", "lib": lib,
            "title": title or "Song " + sid, "artist": artist, "genres": list(genres), "duration": dur, "plays": plays}


def library():
    out = []
    for i in range(30):
        out.append(song("ph%02d" % i, "Phonker %d" % (i % 6), ["Phonk"], plays=i))
    for i in range(25):
        out.append(song("hh%02d" % i, "Rapper %d" % (i % 5), ["Hip Hop"], plays=i % 7))
    for i in range(5):
        out.append(song("jz%02d" % i, "Jazzer", ["Jazz"]))
    return out


class Temp(unittest.TestCase):
    """Temp config + temp request DB + temp library folder for every test."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sonoweb-"))
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"requests": {}, "onboarding": {"min_server_songs": 20}}), encoding="utf-8")
        self.lib = self.tmp / "library"
        (self.lib / "_store").mkdir(parents=True)
        (self.lib / "FULL PLAYLIST V2").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SONO_REQ_", "SONO_ONB_", "SONO_WEB_"))}
        env["SONO_REQ_DB"] = str(self.tmp / "requests.db")
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()
        self._p = [mock.patch.object(S, "CONFIG", self.cfg), mock.patch.object(sonopaths, "LIB", self.lib)]
        for p in self._p:
            p.start()
        S.reset()
        songsearch._RATE.clear()
        reqqueue._last.update(claim=0.0, storage_note=0.0, want_claim=False)

    def tearDown(self):
        for p in self._p:
            p.stop()
        self._env.stop()
        S.reset()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def set_cfg(self, **blocks):
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        for k, v in blocks.items():
            raw.setdefault(k, {}).update(v)
        self.cfg.write_text(json.dumps(raw), encoding="utf-8")
        S.reset()


USER = {"id": "nd-user", "username": "lis", "is_admin": False, "uid": "u7"}
USER2 = {"id": "nd-user2", "username": "lis2", "is_admin": False, "uid": "u8"}
ADMIN = {"id": "nd-admin", "username": "boss", "is_admin": True, "uid": None}
OWNER = {"id": "nd-owner", "username": "own", "is_admin": False, "uid": "u1"}


def item(ext="abcdefghijk", artist="Artist", title="Title", dur=200, source="ytm", **kw):
    return dict({"source": source, "ext_id": ext, "url": "https://music.youtube.com/watch?v=" + ext, "artist": artist,
                 "title": title, "duration": dur}, **kw)


# -------------------------------------------------------------------------------------------------- settings
class SettingsTest(Temp):
    def test_defaults_match_design(self):
        r, o = S.requests(), S.onboarding()
        self.assertEqual((r["who"], r["per_day"], r["per_week"], r["per_hour_server"], r["storage_cap_gb"]),
                         ("approval", 25, 150, 60, 50.0))
        self.assertTrue(r["one_at_a_time"])
        self.assertEqual((o["half_life_days"], o["pool"], o["starter_size"]), (14.0, "shared", 50))
        self.assertEqual(S.web()["host"], "127.0.0.1")       # private by default

    def test_file_then_env_wins_and_bad_values_fall_back(self):
        self.set_cfg(requests={"per_day": 5, "who": "nonsense"})
        self.assertEqual(S.requests()["per_day"], 5)
        self.assertEqual(S.requests()["who"], "approval")
        with mock.patch.dict(os.environ, {"SONO_REQ_PER_DAY": "9"}):
            S.reset()
            self.assertEqual(S.requests()["per_day"], 9)

    def test_malformed_config_is_not_silently_replaced_by_defaults(self):
        self.cfg.write_text("{ broken", encoding="utf-8")
        S.reset()
        with self.assertRaisesRegex(ValueError, "Invalid Sonomill config"):
            S.requests(refresh=True)

    def test_non_object_config_is_rejected(self):
        self.cfg.write_text("[]", encoding="utf-8")
        S.reset()
        with self.assertRaisesRegex(ValueError, "expected a JSON object"):
            S.requests(refresh=True)

    def test_save_block_keeps_backup_and_only_editable_keys(self):
        S.save_block("requests", {"per_day": "7", "worker_poll_s": 1, "trusted": "a, b"})
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(raw["requests"]["per_day"], 7)
        self.assertEqual(raw["requests"]["trusted"], ["a", "b"])
        self.assertNotIn("worker_poll_s", raw["requests"])
        self.assertTrue(list(self.tmp.glob("config.json.bak-sonoweb-*")))
        with self.assertRaises(ValueError):
            S.save_block("listener_web", {"host": "0.0.0.0"})


# -------------------------------------------------------------------------------------------------- catalog
class CatalogTest(unittest.TestCase):
    def test_genre_tiles_hide_small_genres(self):
        tiles = catalog.genre_tiles(library(), min_songs=20)
        self.assertEqual([t["genre"] for t in tiles], ["Phonk", "Hip Hop"])
        self.assertLessEqual(len(tiles[0]["covers"]), 4)

    def test_artists_for_chosen_genres(self):
        arts = catalog.artists_for(library(), ["Hip Hop"])
        self.assertTrue(arts and all(a["artist"].startswith("Rapper") for a in arts))

    def test_spread_pick_spreads_genres_and_artists(self):
        pick = catalog.spread_pick(library(), ["Phonk", "Hip Hop"], [], 10, per_artist=1, seed=1)
        self.assertEqual(len(pick), 10)
        self.assertEqual(len({s["artist"] for s in pick}), 10)
        g = [s["genres"][0] for s in pick]
        self.assertEqual(g.count("Phonk"), 5)

    def test_starter_mix_order_cap_and_skips(self):
        lib = library()
        mix = catalog.starter_mix(lib, ["Phonk"], ["Jazzer"], kept=["hh03"], skipped=["jz00", "ph05"], size=20, per_artist=3)
        sids = [s["sid"] for s in mix]
        self.assertEqual(sids[0], "hh03")                          # kept first
        self.assertNotIn("jz00", sids); self.assertNotIn("ph05", sids)
        self.assertEqual(len(sids), 20)
        per = {}
        for s in mix:
            per[s["artist"]] = per.get(s["artist"], 0) + 1
        self.assertLessEqual(max(per.values()), 3)
        self.assertEqual(per.get("Jazzer"), 3)                     # artist picks come before the genre spread

    def test_find_local_matches_messy_titles(self):
        lib = [song("x1", "KENTENSHI", ["Phonk"], title="kentenshi - paranoia (prod. someone) [Official Visualizer] 4K", dur=80)]
        self.assertIsNotNone(catalog.find_local(lib, "Kentenshi", "Paranoia", 81))
        self.assertIsNone(catalog.find_local(lib, "Kentenshi", "Paranoia", 200))
        self.assertIsNone(catalog.find_local(lib, "Someone Else", "Paranoia", 80))
        # 1 Jan 2027: another version is another song (docs/SONG_IDENTITY.md); until then this one stood for the plain song
        lib = [song("x1", "KENTENSHI", ["Phonk"], title="(SPED UP) kentenshi - paranoia (remix)", dur=80)]
        self.assertIsNone(catalog.find_local(lib, "Kentenshi", "Paranoia", 81))
        self.assertIsNotNone(catalog.find_local(lib, "Kentenshi", "Paranoia (sped up remix)", 81))

    def test_shared_pool_reads_every_library(self):
        with mock.patch("sonomill.core.ndread.library_path", return_value="/listeners/u7"):
            self.assertEqual(catalog.library_paths("u7", "own"), ["/listeners/u7"])
            self.assertIn("*", catalog.library_paths("u7", "shared"))


# -------------------------------------------------------------------------------------------------- queue
class QueueTest(Temp):
    def test_roles_and_approval(self):
        self.set_cfg(requests={"trusted": ["lis2"]})
        self.assertEqual(reqqueue.role(ADMIN), "admin")
        self.assertEqual(reqqueue.role(OWNER), "admin")
        self.assertEqual(reqqueue.role(USER2), "trusted")
        self.assertTrue(reqqueue.needs_approval(USER, "song"))
        self.assertTrue(reqqueue.needs_approval(USER2, "song"))        # "approval" mode holds trusted too
        self.set_cfg(requests={"who": "trusted"})
        self.assertFalse(reqqueue.needs_approval(USER2, "song"))
        self.assertTrue(reqqueue.needs_approval(USER, "song"))
        self.assertFalse(reqqueue.needs_approval(USER, "grow"))

    def test_user_waits_admin_owner_queues(self):
        ok, r = reqqueue.submit(USER, item())
        self.assertTrue(ok); self.assertEqual(r["state"], "waiting")
        ok, r = reqqueue.submit(OWNER, item("bbbbbbbbbbb"))
        self.assertEqual(r["state"], "queued")

    def test_dedupe_server_wide_and_admin_request_releases_waiting(self):
        reqqueue.submit(USER, item())
        reqqueue.submit(USER2, item())
        con = reqqueue.connect()
        self.assertEqual(con.execute("select count(*) from requests").fetchone()[0], 1)
        self.assertEqual(con.execute("select count(*) from wants").fetchone()[0], 2)
        ok, r = reqqueue.submit(OWNER, item())
        self.assertEqual(r["state"], "queued")
        con.close()

    def test_daily_quota(self):
        self.set_cfg(requests={"per_day": 2})
        self.assertTrue(reqqueue.submit(USER, item("a0000000000"))[0])
        self.assertTrue(reqqueue.submit(USER, item("a0000000001"))[0])
        ok, r = reqqueue.submit(USER, item("a0000000002"))
        self.assertFalse(ok); self.assertIn("limit", r["message"])
        self.assertTrue(reqqueue.submit(OWNER, item("a0000000003"))[0])       # admins have no quota

    def test_starter_allowance_is_separate(self):
        self.set_cfg(requests={"per_day": 1}, onboarding={"starter_request_allowance": 2})
        self.assertTrue(reqqueue.submit(USER, item("s0000000000"), kind="starter")[0])
        self.assertTrue(reqqueue.submit(USER, item("s0000000001"), kind="starter")[0])
        self.assertFalse(reqqueue.submit(USER, item("s0000000002"), kind="starter")[0])
        self.assertTrue(reqqueue.submit(USER, item("s0000000003"))[0])         # daily quota untouched

    def test_refusals(self):
        self.assertFalse(reqqueue.submit(USER, item(dur=3600))[0])                   # a mix
        self.assertTrue(reqqueue.submit(USER, item("l0000000000", dur=3600, long=True))[0])
        self.assertFalse(reqqueue.submit(USER, item("l0000000001", live=True))[0])
        self.assertFalse(reqqueue.submit(dict(USER, uid=None), item("l0000000002"))[0])   # not a listener
        self.set_cfg(requests={"blocked_terms": ["nightcore"], "banned": ["lis2"]})
        self.assertFalse(reqqueue.submit(USER, item("l0000000003", title="Song (Nightcore)"))[0])
        self.assertFalse(reqqueue.submit(USER2, item("l0000000004"))[0])
        self.set_cfg(requests={"who": "off"})
        self.assertFalse(reqqueue.submit(USER, item("l0000000005"))[0])
        self.assertTrue(reqqueue.submit(OWNER, item("l0000000006"))[0])
        self.set_cfg(requests={"soundcloud": False})
        self.assertFalse(reqqueue.submit(OWNER, item("l0000000007", source="sc"))[0])

    def test_decide(self):
        _ok, r = reqqueue.submit(USER, item())
        ok, msg = reqqueue.decide(ADMIN, r["id"], True)
        self.assertTrue(ok)
        self.assertFalse(reqqueue.decide(ADMIN, r["id"], False)[0])          # no longer waiting
        _ok, r2 = reqqueue.submit(USER, item("zzzzzzzzzzz"))
        reqqueue.decide(ADMIN, r2["id"], False, "no")
        mine = {m["id"]: m for m in reqqueue.mine(USER)}
        self.assertEqual((mine[r["id"]]["state"], mine[r2["id"]]["state"]), ("queued", "denied"))
        self.assertTrue(any(l["action"] == "deny" for l in reqqueue.log_rows()))

    def _fake_dl(self, folder="_store"):
        calls = []

        def dl(req, owner, log):
            calls.append((req["ext_id"], owner))
            p = self.lib / ("FULL PLAYLIST V2" if owner else folder) / (req["ext_id"] + ".mp3")
            p.write_bytes(b"x" * 1000)
            return True, str(p), ""
        return dl, calls

    def test_worker_downloads_lists_and_publishes(self):
        reqqueue.submit(OWNER, item("o0000000000"))
        reqqueue.submit(dict(USER, is_admin=True), item("u0000000000"))
        reqqueue.submit(USER2, item("u0000000000"))
        dl, calls = self._fake_dl()
        pub = []
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}, publisher=lambda u, log=None: pub.append(u)), "ready")
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}, publisher=lambda u, log=None: pub.append(u)), "ready")
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}), "idle")
        self.assertEqual(calls, [("o0000000000", True), ("u0000000000", False)])
        owner_list = (self.lib / "Sonomill - Requested.m3u8").read_text(encoding="utf-8")
        self.assertIn("FULL PLAYLIST V2/o0000000000.mp3", owner_list)
        for uid in ("u7", "u8"):
            lst = (self.lib / "_playlists" / uid / "Requested.m3u8").read_text(encoding="utf-8")
            self.assertIn("../../_store/u0000000000.mp3", lst)
        self.assertEqual(sorted(pub[1]), ["u7", "u8"])
        self.assertEqual(reqqueue.status()["storage_bytes"], 2000)

    def test_worker_limits(self):
        dl, _ = self._fake_dl()
        self.set_cfg(requests={"per_hour_server": 1})
        reqqueue.submit(OWNER, item("h0000000000"))
        reqqueue.submit(OWNER, item("h0000000001"))
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}, publisher=lambda u, log=None: None), "ready")
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}), "hour-cap")
        self.set_cfg(requests={"per_hour_server": 60, "storage_cap_gb": 0.000001})
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}), "storage-cap")
        self.set_cfg(requests={"storage_cap_gb": 50})
        con = reqqueue.connect()
        con.execute("update requests set state = 'downloading', started = ? where ext_id = 'h0000000001'", (time.time(),))
        con.commit(); con.close()
        self.assertEqual(reqqueue.work_one(downloaders={"yt": dl}), "busy")

    def test_stuck_download_is_retried_and_failures_are_plain(self):
        reqqueue.submit(OWNER, item("f0000000000"))
        con = reqqueue.connect()
        con.execute("update requests set state = 'downloading', started = ?", (time.time() - 2 * 3600,))
        con.commit(); con.close()
        bad = lambda req, owner, log: (False, "", "ERROR: [youtube] f0000000000: Video unavailable")
        self.assertEqual(reqqueue.work_one(downloaders={"yt": bad}), "failed")
        self.assertEqual(reqqueue.mine(OWNER)[0]["reason"], "The video isn't available any more.")
        # a failed request can be asked for again
        self.assertEqual(reqqueue.submit(OWNER, item("f0000000000"))[1]["state"], "queued")

    def test_late_wanter_gets_the_ready_song(self):
        dl, _ = self._fake_dl()
        reqqueue.submit(OWNER, item("r0000000000"))
        reqqueue.work_one(downloaders={"yt": dl}, publisher=lambda u, log=None: None)
        ok, r = reqqueue.submit(USER, item("r0000000000"))
        self.assertEqual(r["state"], "ready")
        self.assertEqual(reqqueue.deliver_late(publisher=lambda u, log=None: None), 1)
        self.assertTrue((self.lib / "_playlists" / "u7" / "Requested.m3u8").exists())
        self.assertEqual(reqqueue.to_star(USER)[0][0], r["id"])
        reqqueue.mark_starred(USER, [r["id"]])
        self.assertEqual(reqqueue.to_star(USER), [])

    def test_list_follows_a_moved_song(self):
        f = self.lib / "_store" / "m0000000000.mp3"
        f.write_bytes(b"x")
        reqqueue.add_to_list("u7", "song", f)
        f.replace(self.lib / "FULL PLAYLIST V2" / f.name)          # sync.ps1 moved it once the owner added it
        g = self.lib / "_store" / "m0000000001.mp3"; g.write_bytes(b"x")
        with mock.patch("sonomill.fetch.sources.STORES", (self.lib / "FULL PLAYLIST V2", self.lib / "_store")):
            reqqueue.add_to_list("u7", "grow", g)
            reqqueue.add_to_list("u7", "song", g)
        txt = (self.lib / "_playlists" / "u7" / "Requested.m3u8").read_text(encoding="utf-8")
        self.assertIn("../../FULL PLAYLIST V2/m0000000000.mp3", txt)
        self.assertTrue((self.lib / "_playlists" / "u7" / "New for you.m3u8").exists())


# -------------------------------------------------------------------------------------------------- onboarding
class OnboardingTest(Temp):
    def test_events_weights_and_skip_wins(self):
        cfg = S.onboarding()
        ev = {sid: (w, why) for sid, _t, w, why in onboarding.make_events(
            library(), {"genres": ["Jazz"], "artists": ["Rapper 1"], "kept": ["ph01"], "skipped": ["jz00"]}, cfg, 1000.0)}
        self.assertEqual(ev["ph01"][0], cfg["w_keep"])
        self.assertEqual(ev["jz00"][0], cfg["w_skip"])                 # genre boost replaced by the skip
        self.assertEqual(ev["jz01"][0], cfg["w_genre"])
        self.assertEqual(sum(1 for w, why in ev.values() if "artist" in why), 5)

    def test_finish_writes_events_mix_and_taste_reads_them(self):
        written = {}
        with mock.patch.object(catalog, "load", return_value=library()):
            res = onboarding.finish(USER, {"genres": ["Phonk"], "artists": [], "kept": ["hh01"], "skipped": []},
                                    writer=lambda uid, mix: written.setdefault(uid, mix) and len(mix),
                                    publisher=lambda u: None, now=1_000_000.0)
        self.assertEqual(res["mix"], 19)                  # 6 Phonk artists x 3 (diversity cap) + the kept song
        self.assertEqual(written["u7"][0]["sid"], "hh01")
        self.assertTrue(onboarding.state(USER)["done"])
        ev = onboarding.taste_events("u7", now=1_000_000.0 + DAY)
        self.assertTrue(ev and all(hl == 14.0 for *_x, hl in ev))
        self.assertEqual(onboarding.taste_events("u7", now=1_000_000.0 + 200 * DAY), [])     # long gone
        self.assertTrue(onboarding.is_new(USER, now=1_000_000.0 + 3 * DAY))
        onboarding.reset(USER)
        self.assertEqual(onboarding.taste_events("u7", now=1_000_000.0 + DAY), [])
        self.assertFalse(onboarding.state(USER)["done"])

    def test_small_server_goes_online(self):
        with mock.patch.object(catalog, "load", return_value=library()[:10]):
            self.assertEqual(onboarding.genres(USER)["mode"], "online")
            self.assertEqual(onboarding.previews(USER, ["Phonk"], []), [])

    def test_write_starter_points_into_the_library(self):
        f = self.lib / "FULL PLAYLIST V2" / "ph01.mp3"; f.write_bytes(b"x")
        s = song("ph01", "A", ["Phonk"])
        self.assertEqual(onboarding.write_starter("u7", [s]), 1)
        self.assertIn("../../FULL PLAYLIST V2/ph01.mp3",
                      (self.lib / "_playlists" / "u7" / "Starter Mix.m3u8").read_text(encoding="utf-8"))
        onboarding.write_starter("u1", [s])
        self.assertTrue((self.lib / "Sonomill - Starter Mix.m3u8").exists())

    def test_taste_reader_never_creates_the_db(self):
        self.assertEqual(onboarding.taste_events("u7"), [])
        self.assertFalse(Path(os.environ["SONO_REQ_DB"]).exists())


class TastePickTest(unittest.TestCase):
    def test_pick_events_fade_on_their_own_half_life(self):
        cfg = TasteConfig()
        tr = {"a": Track("a", "x"), "b": Track("b", "y")}
        now = 100 * DAY
        ev = [Event("a", now - 14 * DAY, "pick", None, 3.0, 14.0), Event("b", now - 14 * DAY, "like")]
        st = compute_track_stats(ev, tr, now, cfg)
        self.assertAlmostEqual(st["a"].long, 1.5, places=6)              # one half-life: half the weight
        self.assertGreater(st["b"].long, 2.5)                             # a real like keeps the 90-day memory
        self.assertFalse(st["a"].liked)
        self.assertEqual(st["a"].win_plays, 0)

    def test_taste_glue_adds_only_library_songs(self):
        from sonomill.listening import taste
        with mock.patch("sonoweb.onboarding.taste_events", return_value=[("a", 5.0, 3.0, 14.0), ("zz", 5.0, 1.0, 14.0)]):
            ev = taste.onboarding_events("u7", 10.0, {"a": Track("a", "x")})
        self.assertEqual([(e.track_id, e.kind, e.weight) for e in ev], [("a", "pick", 3.0)])


# -------------------------------------------------------------------------------------------------- search
class SearchTest(Temp):
    def test_rate_limit(self):
        self.assertTrue(all(songsearch.allowed("u", now=100.0, per_min=3) for _ in range(3)))
        self.assertFalse(songsearch.allowed("u", now=101.0, per_min=3))
        self.assertTrue(songsearch.allowed("u", now=170.0, per_min=3))

    def test_fold_by_id_and_by_name(self):
        lib = [song("abcdefghijk", "A", ["Pop"]), song("q1", "Kentenshi", ["Phonk"], title="kentenshi - paranoia", dur=80)]
        get, here = songsearch.fold([item("abcdefghijk"), item("zzzzzzzzzzz", "Kentenshi", "Paranoia", 81),
                                     item("yyyyyyyyyyy", "New", "Song")], lib)
        self.assertEqual([r["ext_id"] for r in get], ["yyyyyyyyyyy"])
        self.assertEqual(len(here), 2)

    def test_online_is_cached_and_respects_switches(self):
        calls = []
        with mock.patch.dict(songsearch.ENGINES, {"ytm": lambda q, n: calls.append(q) or [item()]}):
            self.assertEqual(len(songsearch.online("Hello", "ytm")), 1)
            self.assertEqual(len(songsearch.online("hello ", "ytm")), 1)
            self.assertEqual(calls, ["Hello"])
            self.set_cfg(requests={"youtube_music": False})
            self.assertEqual(songsearch.online("other", "ytm"), [])

    def test_ytmusic_result_mapping_and_fallback(self):
        class FakeYT:
            def search(self, q, filter=None, limit=10):
                return [{"videoId": "abcdefghijk", "title": "T", "artists": [{"name": "A"}, {"name": "B"}],
                         "album": {"name": "Al"}, "duration_seconds": 123}]
        with mock.patch.object(songsearch, "_ytmusic", return_value=FakeYT()):
            r = songsearch.search_ytm("x")[0]
        self.assertEqual((r["ext_id"], r["artist"], r["album"], r["duration"]), ("abcdefghijk", "A, B", "Al", 123))

        def boom():
            raise ImportError("no ytmusicapi")
        fake = {"entries": [{"id": "zzzzzzzzzzz", "title": "T2", "channel": "C", "duration": 99},
                            {"id": "liveliveliv", "live_status": "is_live"}]}
        with mock.patch.object(songsearch, "_ytmusic", side_effect=boom), \
             mock.patch.object(songsearch, "_ytdlp_json", return_value=fake):
            r = songsearch.search_ytm("x")
        self.assertEqual([(x["source"], x["ext_id"]) for x in r], [("yt", "zzzzzzzzzzz")])

    def test_soundcloud_mapping(self):
        fake = {"entries": [{"id": 42, "url": "https://soundcloud.com/a/b", "title": "T", "uploader": "U", "duration": 180}]}
        with mock.patch.object(songsearch, "_ytdlp_json", return_value=fake):
            r = songsearch.search_sc("x")[0]
        self.assertEqual((r["source"], r["ext_id"], r["artist"]), ("sc", "42", "U"))
        self.assertEqual(reqqueue.item_key(r), "sc:42")


# -------------------------------------------------------------------------------------------------- grow
class GrowTest(Temp):
    def test_grow_files_budgeted_requests_once(self):
        self.set_cfg(requests={"grow_per_night_new": 3})
        con = onboarding.connect()
        con.execute("insert into onboarding values ('nd-user', 'u7', 'lis', 0, ?, ?)",
                    (time.time(), json.dumps({"artists": ["Rapper 1"]})))
        con.commit(); con.close()
        songs = [item("g%010d" % i, "Rapper 1", "Song %d" % i) for i in range(12)]
        with mock.patch.object(catalog, "load", return_value=[]), \
             mock.patch.object(songsearch, "artist_top", return_value=("Rapper 1", songs)), \
             mock.patch.object(grow, "top_artists", return_value=["Rapper 1"]):
            grow.run(log=lambda *a: None)
            grow.run(log=lambda *a: None)                    # same night: budget already used
        mine = reqqueue.mine(USER)
        self.assertEqual(len(mine), 3)                       # the new-listener budget, not twice
        self.assertTrue(all(m["kind"] == "grow" and m["state"] == "queued" for m in mine))

    def test_grow_off(self):
        self.set_cfg(requests={"grow_enabled": False})
        out = []
        grow.run(log=out.append)
        self.assertIn("switched off", out[0])


# -------------------------------------------------------------------------------------------------- server
class ServerTest(Temp):
    @classmethod
    def setUpClass(cls):
        from sonoweb import server
        cls.server = server

    def setUp(self):
        super().setUp()
        onboarding._HIST.clear()          # "has listened before" is kept for a while per uid; another test file may have set it
        from http.server import ThreadingHTTPServer
        self.server.SESSIONS.clear(); self.server.FAILS.clear()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_address[1]
        users = {"lis": dict(USER, name="Lis", salt="s", token="t"), "boss": dict(ADMIN, name="Boss", salt="s", token="t")}

        def fake_login(u, p, base=None, timeout=15):
            if p != "pw" or u not in users:
                raise ndclient.NDError("wrong", 401)
            return {k: v for k, v in users[u].items() if k != "uid"}
        self._m = [mock.patch.object(ndclient, "login", side_effect=fake_login),
                   mock.patch.object(self.server, "uid_for", side_effect=lambda nd: "u7" if nd == "nd-user" else None)]
        for m in self._m:
            m.start()

    def tearDown(self):
        for m in self._m:
            m.stop()
        self.httpd.shutdown(); self.httpd.server_close()
        super().tearDown()

    def call(self, method, path, body=None, cookie=None, header=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json"}
        if header:
            h["X-Sonomill"] = "1"
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        try:
            d = json.loads(data)
        except ValueError:
            d = data
        return r.status, d, r.getheader("Set-Cookie")

    def login(self, name="lis"):
        st, d, ck = self.call("POST", "/api/login", {"username": name, "password": "pw"})
        self.assertEqual(st, 200)
        self.assertIn("HttpOnly", ck); self.assertIn("SameSite=Strict", ck)
        return ck.split(";")[0], d

    def test_login_flow_and_header_rule(self):
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.assertEqual(self.call("POST", "/api/login", {"username": "lis", "password": "pw"}, header=False)[0], 403)
        self.assertEqual(self.call("POST", "/api/login", {"username": "lis", "password": "nope"})[0], 401)
        ck, d = self.login()
        self.assertEqual(d["user"]["role"], "user")
        self.assertTrue(d["user"]["listener"])
        self.assertNotIn("token", json.dumps(d))                      # Subsonic token never reaches the browser
        st, me, _ = self.call("GET", "/api/me", cookie=ck)
        self.assertEqual((st, me["onboarding"]["done"]), (200, False))
        self.call("POST", "/api/logout", {}, cookie=ck)
        self.assertEqual(self.call("GET", "/api/me", cookie=ck)[0], 401)

    def test_login_limiter(self):
        self.set_cfg(listener_web={"login_fails_per_10min": 2})
        for _ in range(2):
            self.call("POST", "/api/login", {"username": "lis", "password": "nope"})
        self.assertEqual(self.call("POST", "/api/login", {"username": "lis", "password": "pw"})[0], 429)

    def test_a_refusal_says_why(self):
        """22 Dec 2026: a right password was called wrong for the jobs' account, and Navidrome's own limit read as down."""
        def sign_in(pw="pw"):
            st, d, ck = self.call("POST", "/api/login", {"username": "lis", "password": pw})
            self.assertIsNone(ck)
            return st, d["error"]
        with mock.patch.object(self.server, "service_login", return_value="LIS"):
            st, why = sign_in()
            self.assertEqual(st, 403)
            self.assertIn("password is right", why)
            self.assertEqual(sign_in("nope"), (401, "That username or password didn't work. It's the same login as your music app."))
        for code, want, words in ((429, 429, "wait half a minute"), (None, 503, "isn't answering")):
            with mock.patch.object(ndclient, "login", side_effect=ndclient.NDError("x", code)):
                st, why = sign_in()
            self.assertEqual(st, want)
            self.assertIn(words, why)
        self.assertEqual(sum(len(v) for v in self.server.FAILS.values()), 2)      # only the two refusals count as wrong tries

    def test_admin_routes_need_admin(self):
        ck, _ = self.login()
        self.assertEqual(self.call("GET", "/api/admin/requests", cookie=ck)[0], 403)
        ck2, d = self.login("boss")
        self.assertTrue(d["user"]["is_admin"])
        self.assertEqual(self.call("GET", "/api/admin/requests?state=waiting", cookie=ck2)[0], 200)
        st, d, _ = self.call("POST", "/api/admin/settings", {"block": "requests", "changes": {"per_day": 3}}, cookie=ck2)
        self.assertEqual((st, d["requests"]["per_day"]), (200, 3))
        self.assertEqual(self.call("GET", "/api/onboarding/genres", cookie=ck2)[0], 403)   # admin without a listener record

    def test_request_needs_a_token_from_this_session(self):
        ck, _ = self.login()
        st, d, _ = self.call("POST", "/api/request", {"token": "made-up"}, cookie=ck)
        self.assertEqual(st, 400)
        with mock.patch.object(songsearch, "online", return_value=[item()]), \
             mock.patch.object(catalog, "load", return_value=[]):
            st, d, _ = self.call("GET", "/api/search/online?q=x&src=ytm", cookie=ck)
        self.assertEqual(st, 200)
        r = d["get"][0]
        self.assertIsNone(r["url"])
        st, d, _ = self.call("POST", "/api/request", {"token": r["token"]}, cookie=ck)
        self.assertEqual((st, d["ok"], d["state"]), (200, True, "waiting"))
        st, d, _ = self.call("GET", "/api/requests", cookie=ck)
        self.assertEqual(d["mine"][0]["state"], "waiting")
        self.assertEqual(d["quota"]["day"], 24)

    def test_a_pasted_link_is_requested_like_a_search_result(self):
        """24 Dec 2026 (roadmap 84b)."""
        from sonoweb import songlink
        ck, _ = self.login()
        song = {"artist": "Artist", "title": "Title", "duration": 200}
        found = {"song": song, "results": [item(best=True), item("bbbbbbbbbbb", title="Title (Live)", best=False)]}
        link = lambda: self.call("POST", "/api/search/link", {"text": "https://youtu.be/abcdefghijk"}, cookie=ck)[:2]
        with mock.patch.object(songlink, "find", return_value=found), mock.patch.object(catalog, "load", return_value=[]):
            st, d = link()
        self.assertEqual((st, d["song"], [r["best"] for r in d["get"]], d["here"]), (200, song, [True, False], []))
        self.assertIsNone(d["get"][0]["url"])
        self.assertEqual(self.call("GET", "/api/requests", cookie=ck)[1]["mine"], [])        # pasting asks for nothing
        st, r, _ = self.call("POST", "/api/request", {"token": d["get"][0]["token"]}, cookie=ck)
        self.assertEqual((st, r["ok"], r["state"]), (200, True, "waiting"))
        have = [{"sid": "zzzzzzzzzzz", "nd_id": "n1", "artist": "Artist", "title": "Title", "duration": 201}]
        with mock.patch.object(songlink, "find", return_value=dict(found, results=[item("bbbbbbbbbbb", title="Title (Live)", dur=300, best=True)])), \
             mock.patch.object(catalog, "load", return_value=have):
            _, d = link()
        self.assertEqual(([r["title"] for r in d["here"]], [r["best"] for r in d["get"]]), (["Title"], [False]))
        with mock.patch.object(songlink, "find", side_effect=songlink.Ask("Type it.")):
            self.assertEqual(link(), (200, {"ask": "Type it.", "get": [], "here": []}))
        self.assertEqual(self.call("POST", "/api/search/link", {"text": "x"})[0], 401)

    def test_a_discovery_pick_heard_on_the_page_counts_once(self):
        """23 Dec 2026: Navidrome was never told about these plays, so the weekly check could drop a song somebody did play."""
        from sonoweb import mydash, ndclient
        ck, _ = self.login()
        f = self.lib / "pick.mp3"; f.write_bytes(b"ID3")
        told, song, fail, clock = [], [("nd-1", 100)], [False], [time.time()]

        def call(me, view, **extra):
            if fail[0]:
                raise ndclient.NDError("down")
            told.append((view, me.user["username"], extra))
            return {}
        played = lambda key: self.call("POST", "/api/home/discovery/played", {"preview": key}, cookie=ck)[:2]
        with mock.patch.object(mydash, "discovery_file", lambda uid, vid: str(f)), mock.patch.object(mydash, "discovery_song", lambda uid, vid: song[0]), \
                mock.patch.object(ndclient.Subsonic, "call", call), mock.patch.object(self.server.time, "time", lambda: clock[0]):
            key = self.call("POST", "/api/home/discovery/play", {"id": "abcdefghijk"}, cookie=ck)[1]["preview"]
            start = clock[0]
            self.assertEqual(played(key), (200, {"ok": True, "counted": False}), "nobody heard half of it in no time")
            clock[0] += 95
            fail[0] = True
            self.assertEqual(played(key)[0], 503)
            fail[0] = False
            self.assertEqual(played(key), (200, {"ok": True, "counted": True}))
            self.assertEqual(played(key), (200, {"ok": True, "counted": False}))
            self.assertEqual(told, [("scrobble.view", "lis", {"id": "nd-1", "time": int(start * 1000), "submission": "true"})])
            self.assertEqual(played("made-up")[1]["counted"], False)
            song[0] = None                                       # Navidrome hasn't found the file yet
            key = self.call("POST", "/api/home/discovery/play", {"id": "abcdefghijk"}, cookie=ck)[1]["preview"]
            clock[0] += 500
            self.assertEqual(played(key)[1]["counted"], False)
        self.assertEqual(len(told), 1)

    def test_preview_only_for_offered_songs(self):
        ck, _ = self.login()
        f = self.lib / "FULL PLAYLIST V2" / "ph00.mp3"; f.write_bytes(b"ID3" + b"\x00" * 5000)
        lib = library()
        for s in lib:
            s["file"] = str(f)
        with mock.patch.object(catalog, "load", return_value=lib):
            st, d, _ = self.call("POST", "/api/onboarding/previews", {"genres": ["Phonk"], "artists": []}, cookie=ck)
        self.assertEqual(st, 200)
        self.assertNotIn("file", d["previews"][0])
        key = d["previews"][0]["preview"]
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/preview/" + key, headers={"Cookie": ck, "Range": "bytes=0-99"})
        r = c.getresponse(); body = r.read(); c.close()
        self.assertEqual((r.status, len(body)), (206, 100))
        self.assertEqual(self.call("GET", "/api/preview/not-offered", cookie=ck)[0], 404)

    def test_static_page_and_no_traversal(self):
        st, body, _ = self.call("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b"Sonomill", body)
        self.assertEqual(self.call("GET", "/static/../server.py")[0], 404)
        self.assertEqual(self.call("GET", "/?share-text=https%3A%2F%2Fyoutu.be%2Fabc123DEF45")[0], 200)       # what the Share menu opens (84c)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/static/app.webmanifest")
        r = c.getresponse(); r.read(); c.close()
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "application/manifest+json"))


if __name__ == "__main__":
    unittest.main()
