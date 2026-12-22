r"""Player switches and the Navidrome plugin feed (30 Nov 2026, section C). Everything runs on made-up events in a temporary
folder: nothing here reads or writes the live digest, the database, Navidrome or the real dashboard config.
    python -m unittest tests.test_player_plugin -v
"""
import json, os, shutil, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import sonopaths          # noqa: E402
from sonomill.listening import listen_receiver as lr   # noqa: E402
from sonomill.listening import skipdata           # noqa: E402
try:
    from sonomill.listening import gapplays       # owner-only (AmpSonic stats screenshots); not shipped in the public export
except ImportError:
    gapplays = None
from _fixtures import load_script   # noqa: E402

ENV_KEYS = ["SONO_PLAYERS_" + k.upper() for k in sonopaths.PLAYER_DEFAULTS]


class _TempConfig(unittest.TestCase):
    """Points sonopaths at a temp config.json and clears any SONO_PLAYERS_* env var for the test."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="players-"))
        self.cfg = self.tmp / "config.json"
        self._p = mock.patch.object(sonopaths, "PLAYERS_CONFIG", self.cfg)
        self._p.start()
        self._env = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k not in ENV_KEYS}, clear=True)
        self._env.start()
        sonopaths._players_cache.update(t=-1e9, v=None)

    def tearDown(self):
        self._env.stop()
        self._p.stop()
        sonopaths._players_cache.update(t=-1e9, v=None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, players):
        self.cfg.write_text(json.dumps({"nav": "x", "players": players}), encoding="utf-8")
        sonopaths._players_cache.update(t=-1e9, v=None)


# ----------------------------------------------------------------------------------------------------- switches
class Switches(_TempConfig):
    def test_defaults_keep_current_behaviour(self):
        d = sonopaths.players(refresh=True)        # no config file at all
        self.assertEqual(d, sonopaths.PLAYER_DEFAULTS)
        for k in ("queue_refill", "nowplaying_poll", "gap_recovery", "plugin_events", "ampsonic_features"):
            self.assertIs(d[k], True, k)
        self.assertEqual(d["onboarding_player"], "ampsonic")
        self.assertEqual(d["stream_start_users"], [])

    def test_config_block_is_read(self):
        self.write({"queue_refill": False, "onboarding_player": "feishin", "stream_start_users": ["bob", " ann "]})
        d = sonopaths.players(refresh=True)
        self.assertFalse(d["queue_refill"])
        self.assertTrue(d["gap_recovery"])
        self.assertEqual(d["onboarding_player"], "feishin")
        self.assertEqual(d["stream_start_users"], ["bob", "ann"])

    def test_env_wins_over_config(self):
        self.write({"queue_refill": True})
        with mock.patch.dict(os.environ, {"SONO_PLAYERS_QUEUE_REFILL": "off", "SONO_PLAYERS_STREAM_START_USERS": "a,b"}):
            d = sonopaths.players(refresh=True)
        self.assertFalse(d["queue_refill"])
        self.assertEqual(d["stream_start_users"], ["a", "b"])

    def test_master_switch_turns_ampsonic_rows_off(self):
        self.write({"ampsonic_features": False, "queue_refill": True})
        d = sonopaths.players(refresh=True)
        self.assertFalse(d["queue_refill"])
        self.assertFalse(d["gap_recovery"])
        self.assertTrue(d["nowplaying_poll"])        # the poll works for every player
        self.assertTrue(d["plugin_events"])
        self.assertEqual(d["onboarding_player"], "other")
        self.assertEqual(d["player_label"], "phone app")

    def test_bad_values_and_unknown_keys_fall_back(self):
        self.write({"queue_refill": "maybe", "not_a_switch": 1, "player_label": ""})
        d = sonopaths.players(refresh=True)
        self.assertTrue(d["queue_refill"])
        self.assertNotIn("not_a_switch", d)
        self.assertEqual(d["player_label"], "AmpSonic")

    def test_broken_config_file_gives_defaults(self):
        self.cfg.write_text("{not json", encoding="utf-8")
        self.assertEqual(sonopaths.players(refresh=True), sonopaths.PLAYER_DEFAULTS)

    def test_unknown_switch_name_raises(self):
        with self.assertRaises(KeyError):
            sonopaths.player_switch("queue_refil")

    def test_example_config_has_every_switch(self):
        p = ROOT / "config.example.json"                           # the published copy sits at the repo root
        if not p.exists():
            p = ROOT / "docs" / "public" / "config.example.json"
        ex = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(set(sonopaths.PLAYER_DEFAULTS), {k for k in ex["players"] if not k.startswith("_")})

    @unittest.skipIf(gapplays is None, "gapplays.py is not part of this install")
    def test_gap_recovery_switch_empties_gap_plays(self):
        self.write({"gap_recovery": False})
        with mock.patch.object(gapplays, "_cache", {"plays": [(1.0, "s1")]}):
            self.assertEqual(gapplays.plays(now=10.0, uid="u1"), [])

    def test_welcome_text_follows_onboarding_player(self):
        adm = load_script("sonomill/accounts/admin.py", "users_admin_t")
        amp = adm.welcome_text("Ann", "ann", "pw", url="https://x")
        self.assertIn("In AmpSonic:", amp)
        self.assertIn("Report completed plays to server", amp)
        fei = adm.welcome_text("Ann", "ann", "pw", url="https://x", player="feishin")
        self.assertIn("In Feishin:", fei)
        self.assertNotIn("AmpSonic:", fei)
        self.write({"onboarding_player": "weird-app"})
        self.assertIn("your Subsonic app", adm.welcome_text("Ann", "ann", "pw", url="https://x"))


# ---------------------------------------------------------------------------------------------- plugin events
def ev(kind="playback_report", state="starting", sid="s1", title="Song A", user="ann", player="AmpSonic", ts=1000,
       pos=0, ended=None, source=lr.PLUGIN_SOURCE):
    d = {"listen_type": kind, "source": source, "user": user, "sent_at": ts,
         "payload": [{"track_metadata": {"artist_name": "Art", "track_name": title, "release_name": "Alb",
                                         "additional_info": {"navidrome_id": sid, "duration_ms": 200000, "media_player": player}}}]}
    if kind == "playback_report":
        d["playback"] = {"state": state, "position_ms": pos, "player_id": "P1", "player_name": player, "timestamp": ts}
    if kind == "single":
        d["payload"][0]["listened_at"] = ts
    if ended:
        d["ended"] = ended
    return d


class PluginRows(unittest.TestCase):
    def test_starting_report_is_one_start_row(self):
        last = {}
        starts, e = lr.plugin_rows(ev(), last, now=1000)
        self.assertEqual(len(starts), 1)
        r = starts[0]
        self.assertEqual((r["t"], r["user"], r["player"], r["title"], r["id"], r["src"]), (1000, "ann", "AmpSonic", "Song A", "s1", "plugin"))
        self.assertEqual(e["state"], "starting")

    def test_start_row_has_the_skipdata_shape(self):
        starts, _ = lr.plugin_rows(ev(), {}, now=1000)
        for k in ("t", "user", "player", "artist", "title", "id", "src"):
            self.assertIn(k, starts[0])

    def test_repeated_starting_report_is_a_retry(self):
        last = {}
        lr.plugin_rows(ev(ts=1000), last)
        self.assertEqual(lr.plugin_rows(ev(ts=1002), last)[0], [])

    def test_playing_report_for_a_new_song_is_a_start_dated_back(self):
        last = {}
        lr.plugin_rows(ev(), last)
        starts, _ = lr.plugin_rows(ev(state="playing", sid="s2", title="Song B", ts=1100, pos=20000), last)
        self.assertEqual([(r["id"], r["t"]) for r in starts], [("s2", 1080.0)])

    def test_pause_and_resume_are_not_starts(self):
        last = {}
        lr.plugin_rows(ev(), last)
        self.assertEqual(lr.plugin_rows(ev(state="paused", ts=1030, pos=30000), last)[0], [])
        self.assertEqual(lr.plugin_rows(ev(state="playing", ts=1060, pos=30000), last)[0], [])

    def test_same_song_again_after_stop_is_a_new_start(self):
        last = {}
        lr.plugin_rows(ev(), last)
        lr.plugin_rows(ev(state="stopped", ts=1200, pos=200000), last)
        starts, _ = lr.plugin_rows(ev(state="starting", ts=1300), last)
        self.assertEqual(len(starts), 1)

    def test_players_are_kept_apart(self):
        last = {}
        lr.plugin_rows(ev(player="AmpSonic"), last)
        self.assertEqual(len(lr.plugin_rows(ev(state="playing", player="Feishin"), last)[0]), 1)

    def test_now_playing_and_scrobble_are_logged_not_starts(self):
        for kind in ("playing_now", "single"):
            starts, e = lr.plugin_rows(ev(kind=kind), {})
            self.assertEqual(starts, [])
            self.assertEqual(e["kind"], kind)
        self.assertEqual(lr.plugin_rows(ev(kind="single", ts=4242), {})[1]["listened_at"], 4242)

    def test_ended_block_keeps_exact_stop_and_skip(self):
        end = {"navidrome_id": "s0", "position_ms": 12000, "duration_ms": 60000, "progress": 0.2, "skipped": True,
               "reason": "track_change", "secret": "dropped"}
        _, e = lr.plugin_rows(ev(ended=end), {})
        self.assertEqual(e["ended"]["position_ms"], 12000)
        self.assertTrue(e["ended"]["skipped"])
        self.assertNotIn("secret", e["ended"])

    def test_non_plugin_bodies_are_refused(self):
        for bad in (ev(source="web-scrobbler"), {"source": lr.PLUGIN_SOURCE, "listen_type": "import", "payload": [{}]},
                    {"source": lr.PLUGIN_SOURCE, "listen_type": "single", "payload": []}, ["x"]):
            with self.assertRaises(ValueError):
                lr.plugin_rows(bad, {})

    def test_restart_memory_comes_from_the_starts_file(self):
        d = Path(tempfile.mkdtemp(prefix="plg-"))
        try:
            f = d / "starts.jsonl"
            f.write_text(json.dumps({"t": 1000, "user": "ann", "player": "AmpSonic", "id": "s1", "title": "Song A"}) + "\n", encoding="utf-8")
            last = lr.load_plugin_last(f)
            self.assertEqual(lr.plugin_rows(ev(state="playing", ts=1050, pos=50000), last)[0], [])
            self.assertEqual(lr.load_plugin_last(d / "missing.jsonl"), {})
        finally:
            shutil.rmtree(d, ignore_errors=True)


class PluginHttp(_TempConfig):
    """The real request handler on 127.0.0.1 with every output file in a temp folder."""
    def setUp(self):
        super().setUp()
        self.saved = {k: (dict(v) if isinstance(v, dict) else v) for k, v in lr.STATE.items()}
        lr.STATE.update(token="webtok", tokens={"webtok": "u1"}, tokens_t=time.time() + 1e6, data=self.tmp / "yt.jsonl",
                        plugin_token="plugtok", plugin_starts=self.tmp / "starts.jsonl", plugin_events=self.tmp / "events.jsonl",
                        plugin_last={}, by_user={})
        self._st = mock.patch.object(lr, "STATUS", self.tmp / "status.json")
        self._st.start()
        self.srv = lr.Server(("127.0.0.1", 0), lr.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self._st.stop()
        lr.STATE.clear()
        lr.STATE.update(self.saved)
        super().tearDown()

    def post(self, path, body, token):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Token " + token})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def lines(self, name):
        p = self.tmp / name
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def test_plugin_event_goes_to_plugin_files_only(self):
        code, _ = self.post("/plugin", ev(), "plugtok")
        self.assertEqual(code, 200)
        self.assertEqual([r["id"] for r in self.lines("starts.jsonl")], ["s1"])
        self.assertEqual(len(self.lines("events.jsonl")), 1)
        self.assertEqual(self.lines("yt.jsonl"), [])
        st = json.loads((self.tmp / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(st["plugin"]["starts"], 1)
        self.assertNotIn("plugtok", json.dumps(st))

    def test_web_scrobbler_token_cannot_post_plugin_events(self):
        self.assertEqual(self.post("/plugin", ev(), "webtok")[0], 401)
        self.assertEqual(self.post("/plugin", ev(), "wrong")[0], 401)
        self.assertEqual(self.lines("starts.jsonl"), [])

    def test_plugin_token_cannot_post_browser_listens(self):
        body = {"listen_type": "single", "payload": [{"listened_at": 5, "track_metadata": {"artist_name": "a", "track_name": "b"}}]}
        self.assertEqual(self.post("/1/submit-listens", body, "plugtok")[0], 401)
        self.assertEqual(self.post("/1/submit-listens", body, "webtok")[0], 200)
        self.assertEqual(len(self.lines("yt.jsonl")), 1)

    def test_switch_off_acknowledges_and_ignores(self):
        self.write({"plugin_events": False})
        code, body = self.post("/plugin", ev(), "plugtok")
        self.assertEqual((code, body["status"]), (200, "ignored"))
        self.assertEqual(self.lines("starts.jsonl"), [])
        self.assertEqual(self.lines("events.jsonl"), [])

    def test_bad_plugin_body_is_400(self):
        self.assertEqual(self.post("/plugin", {"listen_type": "single"}, "plugtok")[0], 400)

    def test_skip_sequence_lands_as_two_starts(self):
        self.post("/plugin", ev(ts=1000), "plugtok")
        self.post("/plugin", ev(state="starting", sid="s2", title="Song B", ts=1012,
                                ended={"navidrome_id": "s1", "position_ms": 12000, "skipped": True}), "plugtok")
        self.assertEqual([r["id"] for r in self.lines("starts.jsonl")], ["s1", "s2"])
        self.assertTrue(self.lines("events.jsonl")[1]["ended"]["skipped"])


# --------------------------------------------------------------------------------------------- skipdata merge
def srow(t, title, user="ann", player="AmpSonic", src="api"):
    return {"t": t, "user": user, "player": player, "artist": "Art", "title": title, "src": src}


class SkipdataMerge(unittest.TestCase):
    def test_plugin_start_beats_the_poll(self):
        out = skipdata.merge_tiers([[srow(1000, "A", src="plugin")], [], [srow(1008, "A"), srow(1500, "B")]])
        self.assertEqual([(r["title"], r["src"]) for r in out], [("A", "plugin"), ("B", "api")])

    def test_quick_replay_in_one_source_stays_two_starts(self):
        out = skipdata.merge_tiers([[srow(1000, "A", src="plugin"), srow(1010, "A", src="plugin")]])
        self.assertEqual(len(out), 2)

    def test_merge_starts_is_unchanged(self):
        out = skipdata.merge_starts([srow(1000, "A", src="log")], [srow(1030, "A"), srow(2000, "A")])
        self.assertEqual([r["t"] for r in out], [1000, 2000])

    def test_stream_starts_only_for_named_users(self):
        rows = [{"t": 1, "user": "ann", "artist": "a", "title": "x"}, {"t": 2, "user": "bob", "artist": "a", "title": "y"}]
        self.assertEqual(skipdata.stream_starts(rows, []), [])
        got = skipdata.stream_starts(rows, ["bob"])
        self.assertEqual([(r["user"], r["player"], r["src"]) for r in got], [("bob", "stream", "stream")])

    def test_read_starts_with_named_files_reads_nothing_else(self):
        d = Path(tempfile.mkdtemp(prefix="skp-"))
        try:
            log, api, plug, streams = d / "log.jsonl", d / "api.jsonl", d / "plug.jsonl", d / "streams.jsonl"
            log.write_text("", encoding="utf-8")
            api.write_text(json.dumps(srow(1005, "A")) + "\n", encoding="utf-8")
            plug.write_text(json.dumps(srow(1000, "A", src="plugin")) + "\n", encoding="utf-8")
            streams.write_text(json.dumps({"t": 3000, "user": "bob", "artist": "a", "title": "Z"}) + "\n", encoding="utf-8")
            live = mock.patch.object(skipdata, "PLUGIN_STARTS", d / "must-not-be-read.jsonl")
            with live, mock.patch.object(skipdata, "_stream_users", side_effect=AssertionError("live switch read")):
                self.assertEqual([r["src"] for r in skipdata.read_starts(log, api)], ["api"])
                out = skipdata.read_starts(log, api, plugin_path=plug, streams_path=streams, stream_users=["bob"])
            self.assertEqual([(r["title"], r["src"]) for r in out], [("A", "plugin"), ("Z", "stream")])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
