r"""The playing itself on the listener page (roadmap 79d, sonoweb/static/player.js), run in node with a stand-in for the browser's <audio>:
the three lists, what is reported and when, what an error does, and what a reload brings back.
    python -m unittest tests.test_player_js -v
"""
import json
import pathlib
import re
import shutil
import subprocess
import unittest

STATIC = pathlib.Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")

BROWSER = r"""
const store = globalThis.STORE || {};
globalThis.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
let NOW = 0; globalThis.performance = { now: () => NOW };
class Audio {
  constructor() { this.on = {}; this.attrs = {}; this.currentTime = 0; this.duration = 200; this.paused = true; this.ended = false; this.error = null; this.readyState = 4; }
  addEventListener(n, f, o) { (this.on[n] = this.on[n] || []).push([f, o && o.once]); }
  fire(n) { const l = this.on[n] || []; this.on[n] = l.filter((x) => !x[1]); return Promise.all(l.map((x) => x[0]())); }
  set src(v) { this.attrs.src = v; this.currentTime = 0; this.ended = false; this.paused = true; } get src() { return this.attrs.src; }
  getAttribute(n) { return this.attrs[n] || null; } removeAttribute(n) { delete this.attrs[n]; } load() {}
  play() { this.paused = false; if (this.on.loadedmetadata) this.fire("loadedmetadata"); return this.fire("playing").then(() => {}); }
  pause() { if (!this.paused) { this.paused = true; this.fire("pause"); } }
}
globalThis.Audio = Audio; globalThis.window = globalThis; globalThis.document = { addEventListener() {} };
Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true }); globalThis.BroadcastChannel = undefined;
const page = {}; globalThis.addEventListener = (n, f) => { page[n] = f; };
globalThis.U = (p) => p; const TOASTS = []; globalThis.toast = (m) => TOASTS.push(m); const SHOWN = []; globalThis.show = (v) => SHOWN.push(v);
let UNDO = null; globalThis.undoable = (m, go, back) => { TOASTS.push(m); UNDO = { go, back }; };
const CALLS = []; let NEXT = 1, SONG = 206, MORE = null, REPORT = 200;
const song = (id) => ({ id, title: "T " + id, artist: "A", duration: 200, cover: "c", why: "" });
globalThis.fetch = async (url, o = {}) => {
  if (String(url).startsWith("/api/play/song/")) return { ok: SONG < 400, status: SONG, json: async () => ({}) };
  const body = JSON.parse(o.body); CALLS.push([url.split("/").pop(), body]);
  if (url.endsWith("/report")) return { ok: REPORT < 400, status: REPORT, json: async () => ({ ok: true }) };
  if (url.endsWith("/more")) { const d = MORE ? MORE(body) : { state: "ready", songs: Array.from({ length: body.n }, () => song("s" + NEXT++)), ask: [], begun: 5 }; return { ok: true, status: 200, json: async () => d }; }
  return { ok: true, status: 200, json: async () => ({ ok: true }) };
};
const settle = async (n = 30) => { for (let i = 0; i < n; i++) await new Promise((r) => setImmediate(r)); };
"""
AFTER = r"""
const P = SonoPlayer, a = P._audio, g = () => P.get(), ids = (l) => g()[l].map((s) => s.id);
const reports = () => CALLS.filter((c) => c[0] === "report").map((c) => c[1]);
const hear = (s) => { for (let i = 0; i < s; i++) { NOW += 1000; a.currentTime += 1; a.fire("timeupdate"); } };       // s seconds, really listened to
const finish = async () => { a.ended = true; a.paused = true; a.fire("pause"); a.fire("ended"); await settle(); };
const begin = async (c = {}) => { P.start(Object.assign({ on: true, orbit: true, share: "balanced" }, c), "lis"); await settle(); };
(async () => { const out = {}; %s; process.stdout.write(JSON.stringify(out)); process.exit(0); })().catch((e) => { console.error(e); process.exit(1); });
"""


def run(steps, store=None, player=False):
    """player: the steps get the file as PLAYER, to load it again once more is there for it."""
    code = (STATIC / "player.js").read_text(encoding="utf-8")
    js = "globalThis.STORE = %s;\n" % json.dumps(store or {}) + BROWSER + ("const PLAYER = %s;\n" % json.dumps(code) if player else "") + code + AFTER % steps
    r = subprocess.run([NODE, "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class Lists(unittest.TestCase):
    def test_a_station_plays_on_and_stays_full(self):
        out = run("""await begin(); out.before = [g().now, ids("station").length, g().playing];
            P.playStation(); await settle(); out.first = g().now.id; out.left = ids("station").length;
            hear(3); await finish(); out.second = g().now.id; out.playing = g().playing; out.full = ids("station").length;
            out.queue = CALLS.filter((c) => c[0] === "more").pop()[1].queue""")
        self.assertEqual(out["before"], [None, 6, False])                       # songs wait, nothing sounds by itself
        self.assertEqual((out["first"], out["left"], out["second"], out["playing"], out["full"]), ("s1", 20, "s2", True, 20))
        self.assertEqual(out["queue"][0], "s2")                                 # the song that plays now counts as heard

    def test_a_song_pressed_by_itself_is_followed_by_songs_like_it(self):
        out = run("""await begin(); P.play(song("x")); out.now = [g().now.id, !a.paused]; await settle(); const m = CALLS.filter((c) => c[0] === "more").pop()[1];
            out.start = m.start; out.waiting = ids("station").length; out.label = g().start.label; await finish(); out.next = [g().from, g().playing]""")
        self.assertEqual(out, {"now": ["x", True], "start": {"song": "x"}, "waiting": 20, "label": "T x", "next": ["station", True]})

    def test_the_tab_has_the_name_of_the_song_that_plays(self):
        out = run("""document.title = "Sonomill"; await begin(); out.before = document.title; P.play(song("x")); await settle(); out.on = document.title;
            P.toggle(); out.paused = document.title; P.toggle(); await settle(); P.stop(); out.off = document.title""")
        self.assertEqual(out, {"before": "Sonomill", "on": "T x by A", "paused": "Sonomill", "off": "Sonomill"})

    def test_with_keep_playing_off_it_plays_alone(self):
        out = run("""await begin(); P.setKeep(false); P.play(song("x")); await settle(); out.a = [g().now.id, ids("station")]; await finish(); out.b = [g().now.id, g().playing]""")
        self.assertEqual(out, {"a": ["x", []], "b": ["x", False]})

    def test_a_song_the_station_cannot_start_from_still_gets_songs_after_it(self):
        out = run("""const f0 = fetch; globalThis.fetch = async (u, o) => { const b = o && o.body ? JSON.parse(o.body) : {}; if (String(u).endsWith("/more") && b.start) return { ok: false, status: 404, json: async () => ({ error: "Not there." }) }; return f0(u, o); };
            await begin(); P.play(song("x")); await settle(); out.pressed = [g().state, ids("station").length, g().start]; P.playStation({ artist: "A", label: "A" }); await settle(); out.asked = [g().state, g().message]""")
        self.assertEqual(out, {"pressed": ["ready", 20, None], "asked": ["error", "Not there."]})       # a station by an artist who isn't there says so

    def test_a_skip_has_the_far_end_of_the_station_picked_again(self):
        out = run("""await begin(); P.playStation(); await settle(); const was = ids("station"); P.skip(); await settle(); const now = ids("station");
            out.stay = now.slice(0, 4).join() === was.slice(1, 5).join(); out.other = now.slice(4).every((x) => !was.includes(x)); out.n = now.length; await finish(); out.finished = ids("station").slice(0, 19).join() === now.slice(1).join()""")
        self.assertEqual(out, {"stay": True, "other": True, "n": 20, "finished": True})

    def test_it_knows_whether_the_song_is_loved(self):
        """love.js tells it; the song is asked about when it begins, and a heart given elsewhere reaches every list it waits in."""
        out = run("""const on = [], said = []; globalThis.SonoLove = { on: (f) => on.push(f), turn: () => 7, heard: (...x) => said.push(x) }; const f0 = fetch;
            globalThis.fetch = async (u, o) => (String(u).endsWith("/loved") ? { ok: true, status: 200, json: async () => ({ loved: true }) } : f0(u, o)); (0, eval)(PLAYER); const P = SonoPlayer, g = () => P.get();
            P.start({ on: true, share: "balanced" }, "lis"); await settle(); const l = ["a", "b", "c"].map((x) => Object.assign(song(x), { loved: x === "b" })); P.playList(l, 0, { id: "p", name: "P" }); await settle();
            out.said = said; out.list = g().list.map((s) => s.loved); let told = 0; P.on((w) => { if (w === "loved") told++; }); on[0]("c", true); on[0]("zz", true); out.after = g().list.map((s) => s.loved); out.told = told""", player=True)
        self.assertEqual(out, {"said": [["a", True, 7]], "list": [True, False], "after": [True, True], "told": 1})

    def test_ten_seconds_on_and_back_stay_inside_the_song(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(5); P.nudge(-10); out.a = g().at; P.nudge(10); P.nudge(10); out.b = g().at; P.seek(195); P.nudge(10); out.c = g().at; P.nudge(10); out.d = [g().at, g().now.id]""")
        self.assertEqual(out, {"a": 0, "b": 20, "c": 199, "d": [199, "s1"]})

    def test_up_next_comes_before_the_station_and_is_never_refilled(self):
        out = run("""await begin(); P.playStation(); await settle(); P.playNext(song("x")); P.playNext(song("s4")); out.next = ids("next"); out.station = ids("station");
            P.skip(); await settle(); out.a = g().now.id; P.skip(); P.skip(); await settle(); out.b = g().now.id; out.left = ids("next")""")
        self.assertEqual(out["next"], ["s4", "x"])
        self.assertNotIn("s4", out["station"])                                  # not once from the listener and once from the station
        self.assertEqual((out["a"], out["b"], out["left"]), ("s4", "s2", []))

    def test_pressing_a_song_in_a_list_drops_what_stood_before_it_there(self):
        out = run("""await begin(); P.playStation(); await settle(); P.playNext(song("x")); const third = ids("station")[2]; P.jump("station", 2); await settle();
            out.same = g().now.id === third; out.next = ids("next"); out.reason = reports().filter((r) => r.reason).pop().reason""")
        self.assertEqual(out, {"same": True, "next": ["x"], "reason": "chosen"})

    def test_back_goes_to_the_start_first_and_then_to_the_song_before(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(2); P.skip(); await settle(); hear(5); P.prev(); out.a = [g().now.id, g().at];
            a.currentTime = 1; P.prev(); await settle(); out.b = g().now.id; out.next = ids("station")[0]""")
        self.assertEqual(out, {"a": ["s2", 0], "b": "s1", "next": "s2"})

    def test_up_next_can_be_added_to_at_its_end(self):
        out = run("""await begin(); P.playLast(song("a")); await settle(); out.first = [g().now.id, g().playing]; P.playNext(song("b")); P.playLast(song("c")); P.playNext(song("d")); P.playLast(song(ids("station")[3]));
            out.next = ids("next").slice(0, 3); out.twice = ids("station").includes(ids("next")[3])""")
        self.assertEqual(out, {"first": ["a", True], "next": ["d", "b", "c"], "twice": False})

    def test_songs_move_inside_their_list_and_into_up_next(self):
        out = run("""await begin(); P.playStation(); await settle(); const st = () => g().station, top = ids("station").slice(0, 4);
            out.down = P.move("station", st()[0], "station", st()[2]); out.a = ids("station").slice(0, 3).map((x) => top.indexOf(x)); P.playNext(song("x"));
            P.move("station", st()[3], "next", g().next[0]); P.move("station", st()[0], "next"); out.b = ids("next").map((x) => x === "x" ? "x" : top.indexOf(x)); await settle(); out.full = ids("station").length;
            out.gone = P.move("station", song("nope"), "station"); out.back = P.move("next", g().next[0], "station"); const before = ids("station").join(); P.skip(); await settle(); out.plays = top.indexOf(g().now.id)""")
        self.assertEqual(out, {"down": True, "a": [1, 0, 2], "b": [3, "x", 1], "full": 20, "gone": False, "back": False, "plays": 3})

    def test_a_song_that_played_before_plays_again_and_the_music_goes_on_from_there(self):
        out = run("""await begin(); P.playStation(); await settle(); const all = [g().now.id, ...ids("station")]; await finish(); await finish(); await finish(); out.played = g().past.map((s) => all.indexOf(s.id));
            hear(9); P.replay(0); await settle(); out.now = [all.indexOf(g().now.id), g().playing]; out.left = g().past.map((s) => all.indexOf(s.id)); out.next = all.indexOf(g().station[0].id);
            out.reason = reports().filter((r) => r.reason).pop(); await finish(); out.then = all.indexOf(g().now.id); out.end = g().past.map((s) => all.indexOf(s.id))""")
        self.assertEqual(out.pop("reason")["reason"], "chosen")
        self.assertEqual(out, {"played": [0, 1, 2], "now": [0, True], "left": [1, 2], "next": 3, "then": 3, "end": [1, 2, 0]})

    def test_keep_playing_off_stops_after_the_song(self):
        out = run("""await begin(); P.playStation(); await settle(); P.setKeep(false); await finish(); out.playing = g().playing; out.src = a.getAttribute("src")""")
        self.assertEqual(out, {"playing": False, "src": None})

    def test_a_station_started_from_a_song_begins_with_it_at_once(self):
        out = run("""await begin(); P.playStation({ song: "x", label: "T x" }, song("x")); out.now = g().now.id; out.playing = !a.paused; await settle();
            const m = CALLS.filter((c) => c[0] === "more").pop()[1]; out.start = m.start; out.begun = m.begun > 0; out.queue = m.queue""")
        self.assertEqual(out, {"now": "x", "playing": True, "start": {"song": "x"}, "begun": True, "queue": ["x"]})

    def test_it_waits_for_a_library_that_is_still_being_read(self):
        out = run("""const now = setTimeout; globalThis.setTimeout = (f, ms) => now(f, 0); let n = 0;
            MORE = (b) => (++n < 3 ? { state: "loading", songs: [], ask: [], begun: 0 } : { state: "ready", songs: [song("late")], ask: [], begun: 0 });
            P.start({ on: true, orbit: true, share: "balanced" }, "lis"); P.playStation(); await new Promise((r) => now(r, 100)); out.now = g().now && g().now.id; out.playing = g().playing""")
        self.assertEqual(out, {"now": "late", "playing": True})


ASKS = """const told = []; P.on((w) => told.push(w)); let asks = true;
    MORE = (b) => asks ? { state: "ready", songs: [], ask: [song("q1"), song("q2")], begun: 0 } : { state: "ready", songs: Array.from({ length: b.n }, () => song("s" + NEXT++)), ask: [], begun: 0 };"""


@unittest.skipUnless(NODE, "node is not installed")
class AStationThatAsks(unittest.TestCase):
    """After six skips in a row the server picks nothing and asks where to start again."""

    def test_pressing_play_says_so_and_opening_the_page_does_not(self):
        out = run(ASKS + """await begin(); out.opened = told.includes("stuck"); P.playStation(); await settle(); out.pressed = told.filter((w) => w === "stuck").length;
            out.ask = ids("ask"); out.playing = g().playing; asks = false; P.playStation({ song: "q2", label: "T q2" }, song("q2")); await settle(); out.now = g().now.id; out.after = ids("station").length > 5""")
        self.assertEqual(out, {"opened": False, "pressed": 1, "ask": ["q1", "q2"], "playing": False, "now": "q2", "after": True})

    def test_it_says_so_too_when_there_is_nothing_to_play(self):
        out = run("""const told = []; P.on((w) => told.push(w)); MORE = () => ({ state: "empty", songs: [], ask: [], begun: 0 });
            await begin(); P.playStation(); await settle(); out.told = told.filter((w) => w === "stuck").length""")
        self.assertEqual(out, {"told": 1})

    def test_it_says_so_when_the_last_song_is_skipped(self):
        out = run(ASKS + """asks = false; await begin(); P.playStation(); await settle(); asks = true; for (let i = 0; i < 5; i++) { P.skip(); await settle(); }
            out.before = told.includes("stuck"); P.skip(); await settle(); out.after = told.includes("stuck"); out.playing = g().playing""")
        self.assertEqual(out, {"before": False, "after": True, "playing": False})

    def test_a_song_heard_to_its_end_answers_the_question(self):
        out = run(ASKS + """asks = false; await begin(); P.playStation(); await settle(); asks = true; P.skip(); await settle(); out.asked = ids("ask").length;
            asks = false; await finish(); out.ask = ids("ask").length; out.n = ids("station").length; out.playing = g().playing""")
        self.assertEqual(out, {"asked": 2, "ask": 0, "n": 20, "playing": True})


GYM = 'const L = Array.from({ length: 6 }, (_x, i) => song("g" + i)), of = { id: "p1", name: "Gym" };'


@unittest.skipUnless(NODE, "node is not installed")
class AListThatPlays(unittest.TestCase):
    """A song pressed in a playlist or mix, and what comes after it (mixes.js hands over the list)."""

    def test_it_goes_on_with_the_rest_and_then_stops(self):
        out = run(GYM + """await begin(); P.setKeep(false); P.playList(L, 3, of); await settle(); out.first = [g().now.id, g().from, g().playing, ids("list"), g().of];
            await finish(); await finish(); out.last = [g().now.id, ids("list")]; await finish(); out.end = [g().playing, g().now.id, g().keep, g().of];
            out.source = reports().map((r) => r.source)""")
        self.assertEqual(out["first"], ["g3", "list", True, ["g4", "g5"], {"id": "p1", "name": "Gym"}])
        self.assertEqual((out["last"], out["end"]), (["g5", []], [False, "g5", False, None]))
        self.assertEqual(set(out["source"]), {"list"})

    def test_the_rest_of_a_long_list_comes_after_it_unless_something_else_plays_by_then(self):
        out = run(GYM + """await begin(); const a = P.playList(L, 3, of); await settle(); out.yes = P.listMore(a, [song("r1"), song("r2")]); out.a = ids("list");
            const b = P.playList(L, 4, of); await settle(); out.late = P.listMore(a, [song("r3")]); out.b = ids("list"); P.clearList(); out.cleared = P.listMore(b, [song("r4")]); out.c = ids("list")""")
        self.assertEqual((out["yes"], out["a"]), (True, ["g4", "g5", "r1", "r2"]))
        self.assertEqual((out["late"], out["b"], out["cleared"], out["c"]), (False, ["g5"], False, []))

    def test_up_next_goes_first_and_the_list_goes_on_after_it(self):
        out = run(GYM + """await begin(); P.playNext(song("x")); await settle(); P.playNext(song("y")); P.playList(L, 0, of); await settle(); out.a = [g().now.id];
            await finish(); out.a.push(g().now.id); await finish(); out.a.push(g().now.id); P.prev(); P.prev(); await settle(); out.b = [g().now.id, ids("next"), ids("list")[0]]""")
        self.assertEqual(out["a"], ["g0", "y", "g1"])
        self.assertEqual(out["b"], ["g0", ["y"], "g1"])                         # back over both, and each waits where it stood

    def test_with_keep_playing_on_the_station_waits_for_the_end_of_the_list(self):
        out = run(GYM + """await begin(); P.playStation(); await settle(); const asked = () => CALLS.filter((c) => c[0] === "more").length; const n = asked();
            P.playList(L, 0, of); await settle(); out.waits = [ids("station").length, asked() - n]; await finish(); await finish(); await finish(); out.near = [g().now.id, ids("station").length];
            await finish(); await finish(); await finish(); out.end = [g().from, g().playing, g().of]""")
        self.assertEqual(out["waits"], [0, 0])
        self.assertEqual(out["near"], ["g3", 20])
        self.assertEqual(out["end"], ["station", True, None])

    def test_a_station_or_the_clear_button_ends_the_list(self):
        out = run(GYM + """await begin(); P.playList(L, 0, of); await settle(); P.clearList(); out.a = [g().now.id, ids("list"), g().of]; P.playList(L, 0, of);
            P.playStation({ song: "g2", label: "T g2" }, L[2]); await settle(); out.b = [g().now.id, g().from, ids("list"), g().of]""")
        self.assertEqual((out["a"], out["b"]), (["g0", [], None], ["g2", "station", [], None]))

    def test_not_for_me_takes_every_copy_out_and_undo_brings_the_song_back(self):
        out = run(GYM + """await begin(); P.playList([L[0], L[1], L[0], L[2]], 0, of); await settle(); P.notForMe(); out.a = [g().now.id, ids("list")]; UNDO.back(); out.b = [g().now.id, ids("list")]""")
        self.assertEqual((out["a"], out["b"]), (["g1", ["g2"]], ["g0", ["g1", "g2"]]))

    def test_not_for_me_takes_the_song_out_of_up_next_too(self):
        out = run(GYM + """await begin(); P.playList(L, 0, of); await settle(); P.playNext(L[3]); P.playLast(L[0]); P.notForMe(); out.next = [g().now.id, ids("next")]""")
        self.assertEqual(out["next"], ["g3", []])

    def test_shuffle_plays_every_song_once_and_can_be_taken_back(self):
        out = run(GYM + """await begin(); P.setKeep(false); P.playList(L, 2, of); await settle(); P.setShuffle(true); out.left = ids("list").sort(); P.setShuffle(false); out.back = ids("list");
            P.setShuffle(true); P.playList(L, 2, of); await settle(); const seen = [g().now.id]; out.all = ids("list").length; for (let i = 0; i < 5; i++) { await finish(); seen.push(g().now.id); } out.first = seen[0]; out.seen = seen.sort();
            P.playList(L, null, of); await settle(); P.setShuffle(false); const i = +g().now.id[1]; out.order = ids("list").join() === L.slice(i + 1).map((s) => s.id).join()""")
        self.assertEqual((out["left"], out["back"]), (["g3", "g4", "g5"], ["g3", "g4", "g5"]))
        self.assertEqual((out["first"], out["all"], out["seen"]), ("g2", 5, ["g0", "g1", "g2", "g3", "g4", "g5"]))      # the songs before it too
        self.assertTrue(out["order"])

    def test_repeat_starts_the_whole_list_over(self):
        out = run(GYM + """await begin(); P.setRepeat("list"); out.none = g().repeat; P.playList(L, 4, of); await settle(); out.on = [g().repeat, ids("station").length]; await finish(); await finish(); out.top = [g().now.id, ids("list")];
            P.jump("list", 2); await settle(); P.prev(); await settle(); await finish(); await finish(); await finish(); await finish(); out.again = [g().now.id, ids("list").length]; P.clearList(); out.off = g().repeat""")
        self.assertEqual((out["none"], out["on"], out["off"]), ("", ["list", 0], ""))         # without a list there is nothing to start over
        self.assertEqual(out["top"], ["g0", ["g1", "g2", "g3", "g4", "g5"]])
        self.assertEqual(out["again"][1], 5)                                    # nothing got lost on the way, back and forth

    def test_a_song_taken_from_the_list_into_up_next_is_there_again_when_the_list_starts_over(self):
        out = run(GYM + """await begin(); P.playList(L.slice(0, 4), 0, of); await settle(); P.setRepeat("list"); P.move("list", g().list[2], "next"); out.next = ids("next"); out.list = ids("list"); const heard = [];
            for (let i = 0; i < 8; i++) { heard.push(g().now.id); await finish(); } out.heard = heard.map((x) => L.findIndex((s) => s.id === x))""")
        self.assertEqual([len(out["next"]), len(out["list"]), out["heard"]], [1, 2, [0, 3, 1, 2, 0, 1, 2, 3]])

    def test_repeat_one_plays_the_song_again_as_a_play_of_its_own_until_next(self):
        out = run(GYM + """await begin(); P.playList(L, 0, of); await settle(); P.setRepeat("one"); hear(5); await finish(); out.same = [g().now.id, g().playing, Math.round(g().at), g().past.length]; const r = reports().filter((x) => x.song === "g0");
            out.plays = new Set(r.map((x) => x.play)).size; out.end = r.filter((x) => x.reason).map((x) => x.reason); P.skip(); await settle(); out.next = g().now.id""")
        self.assertEqual(out, {"same": ["g0", True, 0, 0], "plays": 2, "end": ["finished"], "next": "g1"})

    def test_a_long_list_comes_back_after_a_reload(self):
        first = run("""await begin(); P.playList(Array.from({ length: 300 }, (_x, i) => Object.assign(song("g" + i), { people: [{}], played: "x" })), 1, { id: "p1", name: "Gym" }); hear(5); page.pagehide(); out.store = store;
            out.keys = Object.keys(g().list[0])""")
        self.assertEqual(first["keys"], ["id", "title", "artist", "duration", "cover", "loved", "n"])                       # only what the player shows
        out = run("""await begin(); out.a = [g().now.id, g().playing, g().list.length, g().of.name]; P.toggle(); await finish(); out.b = [g().now.id, g().from]""", first["store"])
        self.assertEqual((out["a"], out["b"]), (["g1", False, 298, "Gym"], ["g2", "list"]))


@unittest.skipUnless(NODE, "node is not installed")
class Reports(unittest.TestCase):
    def test_one_play_is_told_as_it_starts_every_half_minute_and_at_its_end(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(65); await finish(); out.r = reports()""")
        mine = [r for r in out["r"] if r["song"] == "s1"]
        self.assertEqual([r["reason"] for r in mine], ["", "", "", "finished"])
        self.assertEqual(len({r["play"] for r in mine}), 1)
        self.assertTrue(re.fullmatch(r"[a-f0-9]{24}", mine[0]["play"]))
        self.assertAlmostEqual(mine[-1]["listened"], 65, delta=1.5)
        self.assertEqual(mine[-1]["source"], "station")

    def test_a_speed_is_for_one_song_and_all_of_it_counts_as_heard(self):
        out = run("""await begin(); P.playStation(); await settle(); P.setRate(2); out.rate = [a.playbackRate, g().rate]; for (let i = 0; i < 20; i++) { NOW += 1000; a.currentTime += 2; a.fire("timeupdate"); }
            await finish(); out.heard = reports().filter((r) => r.reason)[0].listened; out.next = [a.playbackRate, a.defaultPlaybackRate, g().rate]""")
        self.assertEqual(out, {"rate": [2, 2], "heard": 40.1, "next": [1, 1, 1]})

    def test_a_speed_goes_along_with_its_song(self):
        """Undo after Not for me, a reload and another device go on as fast as before; an odd number from elsewhere is the normal speed."""
        out = run("""await begin(); P.playStation(); await settle(); P.setRate(1.5); hear(5); P.notForMe(); out.after = g().rate; UNDO.back(); await settle(); out.undone = [g().now.id, g().rate, a.playbackRate];
            const d = JSON.parse(JSON.stringify(P.mine())); P.stop(); await begin(); out.reload = g().rate; P.start_(); await settle(); out.plays = a.playbackRate;
            P.skip(); out.skipped = g().rate; P.adopt(d, 30); await settle(); out.moved = [g().now.id, Math.round(g().at), a.playbackRate]; P.adopt(Object.assign(d, { rate: "fast" }), 30); out.odd = g().rate""")
        self.assertEqual(out, {"after": 1, "undone": ["s1", 1.5, 1.5], "reload": 1.5, "plays": 1.5, "skipped": 1, "moved": ["s1", 30, 1.5], "odd": 1})

    def test_jumping_ahead_is_not_listening(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(5); P.seek(190); a.fire("seeking"); hear(4); P.skip(); await settle();
            out.r = reports().filter((r) => r.reason).pop(); out.step = [P._step(10, 9, 1), P._step(190, 9, 1), P._step(8, 9, 1), P._step(12, 9, 4)]""")
        self.assertAlmostEqual(out["r"]["listened"], 9, delta=1.5)
        self.assertAlmostEqual(out["r"]["position"], 194, delta=1)
        self.assertEqual((out["r"]["reason"], out["step"]), ("next", [1, 0, 0, 3]))

    def test_the_station_hears_about_an_ending_before_it_picks_again(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(3); CALLS.length = 0; P.skip(); await settle(); out.order = CALLS.map((c) => c[0] + (c[1].reason || ""))""")
        self.assertLess(out["order"].index("reportnext"), out["order"].index("more"))

    def test_not_for_me_goes_on_at_once_and_can_be_undone(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(20); const play = reports()[0].play; P.notForMe(); await settle(); out.now = g().now.id; out.told = CALLS.some((c) => c[0] === "mark");
            UNDO.back(); await settle(); out.back = [g().now.id, Math.round(g().at)]; hear(12); await settle(); out.same = reports().filter((r) => r.song === "s1").every((r) => r.play === play && !r.reason);
            out.next = ids("station")[0]; P.notForMe(); UNDO.go(); await settle(); out.mark = CALLS.find((c) => c[0] === "mark")[1]; out.end = reports().filter((r) => r.song === "s1").pop().reason""")
        self.assertEqual(out, {"now": "s2", "told": False, "back": ["s1", 20], "same": True, "next": "s2", "mark": {"song": "s1", "kind": "no", "on": True}, "end": "notforme"})

    def test_closing_the_page_is_told_as_closed(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(4); page.pagehide(); await settle(); out.r = reports().pop().reason""")
        self.assertEqual(out["r"], "closed")


@unittest.skipUnless(NODE, "node is not installed")
class Trouble(unittest.TestCase):
    FAST = "const now = setTimeout; globalThis.setTimeout = (f, ms) => now(f, 0); const fail = async () => { await a.fire('error'); await settle(); await new Promise((r) => now(r, 20)); };"

    def test_the_same_song_at_the_same_second_then_the_next_then_a_stop(self):
        out = run(self.FAST + """await begin(); P.playStation(); await settle(); hear(20); SONG = 502; await fail(); out.again = [g().now.id, Math.round(a.currentTime), a.src]; await fail(); await fail();
            out.next = g().now.id; out.reason = reports().filter((r) => r.reason).pop().reason; for (let i = 0; i < 6; i++) await fail(); out.playing = g().playing; out.said = TOASTS.pop()""")
        self.assertEqual(out["again"], ["s1", 20, "/api/play/song/s1?again=1"])
        self.assertEqual((out["next"], out["reason"], out["playing"]), ("s2", "error", False))
        self.assertIn("Check the connection", out["said"])

    def test_a_server_that_does_not_answer_keeps_the_song_and_the_second(self):
        for status in (503, 0):
            out = run("const NO = %d;" % status + self.FAST + """const f0 = fetch; globalThis.fetch = async (u, o) => { if (!SONG) throw new TypeError("no connection"); return f0(u, o); };
                await begin(); P.playStation(); await settle(); hear(20); SONG = NO; for (let i = 0; i < 6; i++) await fail(); out.waits = [g().now.id, g().playing, Math.round(a.currentTime)];
                SONG = 206; hear(6); SONG = NO; for (let i = 0; i < 7; i++) await fail(); out.still = g().playing; await fail();
                out.stop = [g().now.id, g().playing, Math.round(g().at)]; out.said = TOASTS.pop(); out.ends = reports().filter((r) => r.reason).length; out.past = g().past.length;
                SONG = 206; P.toggle(); await settle(); out.back = [g().playing, Math.round(a.currentTime)]""")
            self.assertEqual(out["waits"], ["s1", True, 20])
            self.assertTrue(out["still"])                                       # it had played again, so it gets the whole patience again
            self.assertEqual((out["stop"], out["ends"], out["past"], out["back"]), (["s1", False, 26], 0, 0, [True, 26]))
            self.assertIn("Check the connection", out["said"])

    def test_a_song_that_breaks_while_it_is_paused_waits_for_play(self):
        out = run(self.FAST + """await begin(); P.playStation(); await settle(); hear(20); P.pause(); SONG = 502; for (let i = 0; i < 4; i++) await fail(); out.paused = [g().now.id, g().playing, g().past.length];
            SONG = 206; P.toggle(); await settle(); out.on = [g().now.id, g().playing, Math.round(a.currentTime)]""")
        self.assertEqual(out, {"paused": ["s1", False, 0], "on": ["s1", True, 20]})

    def test_a_long_song_may_stumble_more_than_twice(self):
        out = run(self.FAST + """await begin(); P.playStation(); await settle(); for (let i = 0; i < 5; i++) { hear(10); SONG = 502; await fail(); SONG = 206; } out.now = g().now.id; out.at = Math.round(g().at)""")
        self.assertEqual(out, {"now": "s1", "at": 50})

    def test_the_second_is_not_lost_when_the_browser_puts_the_clock_at_nought_first(self):
        # the HTML standard: loading another song sets the time to 0 and says "timeupdate", before anything of the song is known
        out = run("""Object.defineProperty(a, "src", { set(v) { this.attrs.src = v; this.currentTime = 0; this.readyState = 0; this.fire("timeupdate"); }, get() { return this.attrs.src; }, configurable: true });
            a.play = function () { this.paused = false; this.fire("timeupdate"); setImmediate(() => { this.readyState = 4; this.fire("loadedmetadata"); this.fire("playing"); }); return Promise.resolve(); };
            await begin(); P.playStation(); await settle(); hear(20); P.notForMe(); await settle(); hear(4); UNDO.back(); await settle(); out.undo = Math.round(a.currentTime);
            P.skip(); P.seek(90); await settle(); out.early = Math.round(a.currentTime)""")
        self.assertEqual(out, {"undo": 20, "early": 90})                        # and a jump before the song is there counts too

    def test_a_song_that_is_gone_makes_way_at_once_and_a_lost_sign_in_asks(self):
        out = run(self.FAST + """await begin(); P.playStation(); await settle(); SONG = 404; await fail(); out.now = g().now.id; out.said = TOASTS.pop(); SONG = 401; await fail(); out.shown = SHOWN; out.playing = g().playing; out.still = g().now.id""")
        self.assertEqual(out, {"now": "s2", "said": "T s1 isn't in your library any more.", "shown": ["login"], "playing": False, "still": "s2"})

    def test_a_phone_call_pauses_and_play_goes_on(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(5); a.pause(); out.paused = !g().playing; P.toggle(); await settle(); out.on = g().playing; out.at = Math.round(g().at); out.song = g().now.id""")
        self.assertEqual(out, {"paused": True, "on": True, "at": 5, "song": "s1"})

    def test_the_sleep_timer_can_wait_for_the_end_of_the_song(self):
        out = run("""await begin(); P.playStation(); await settle(); P.setSleep(1); await finish(); out.playing = g().playing; out.next = g().now.id; out.sleep = g().sleep""")
        self.assertEqual(out, {"playing": False, "next": "s2", "sleep": 0})

    def test_a_sleep_timer_that_ran_out_in_a_pause_does_not_stop_the_morning(self):
        out = run("""let T = 1e12; Date.now = () => T; await begin(); P.playStation(); await settle(); P.setSleep(30); hear(3); P.pause(); T += 8 * 3600e3; P.toggle(); await settle(); hear(3); out.morning = [g().playing, g().sleep];
            P.setSleep(15); T += 16 * 60e3; await finish(); hear(1); out.night = [g().playing, g().sleep]""")
        self.assertEqual(out, {"morning": [True, 0], "night": [False, 0]})      # while music plays it does stop it, also between two songs


@unittest.skipUnless(NODE, "node is not installed")
class Kept(unittest.TestCase):
    def test_a_reload_brings_back_the_song_the_second_and_both_lists_paused(self):
        first = run("""await begin(); P.playStation(); await settle(); P.playNext(song("x")); hear(40); page.pagehide(); out.store = store; out.play = reports()[0].play; out.station = ids("station")""")
        out = run("""await begin(); out.a = [g().now.id, Math.round(g().at), g().playing, a.getAttribute("src"), ids("next")]; out.station = ids("station"); P.toggle(); await settle(); out.at = Math.round(a.currentTime);
            hear(31); await settle(); out.play = reports()[0].play; out.listened = reports()[0].listened""", first["store"])
        self.assertEqual(out["a"], ["s1", 40, False, None, ["x"]])
        self.assertEqual((out["station"], out["at"], out["play"]), (first["station"], 40, first["play"]))
        self.assertGreater(out["listened"], 65)                                 # the same play goes on, so it still counts once

    def test_keep_playing_starts_on_also_where_it_was_off_before_it_meant_this(self):
        out = run("""await begin(); out.old = g().keep; P.setKeep(false); page.pagehide(); out.store = store""", {"sono.player@lis": json.dumps({"keep": False, "t": 1})})
        self.assertTrue(out["old"])
        self.assertFalse(run("await begin(); out.keep = g().keep", out["store"])["keep"])      # and an off from now on stays

    def test_every_listener_has_their_own(self):
        first = run("""await begin(); P.playStation(); await settle(); out.store = store""")
        out = run("""P.start({ on: true, orbit: true, share: "balanced" }, "someone"); out.now = g().now""", first["store"])
        self.assertIsNone(out["now"])

    def test_switching_it_off_stops_the_song_and_keeps_the_lists(self):
        out = run("""await begin(); P.playStation(); await settle(); hear(3); P.stop(); await settle(); out.src = a.getAttribute("src"); out.live = g().live; out.end = reports().pop().reason;
            await begin(); out.now = g().now.id; out.playing = g().playing""")
        self.assertEqual(out, {"src": None, "live": False, "end": "closed", "now": "s1", "playing": False})


@unittest.skipUnless(NODE, "node is not installed")
class Loudness(unittest.TestCase):
    """Songs are turned down to one loudness (-14 LUFS; a gain is measured against -18), never up."""
    GAINS = """const f0 = fetch, ASKED = []; globalThis.fetch = async (u, o) => { if (!String(u).endsWith("/loud")) return f0(u, o); const l = JSON.parse(o.body).songs; ASKED.push(l);
        return { ok: true, status: 200, json: async () => ({ gains: Object.fromEntries(Object.entries({ g0: -10, g1: -3, g3: -5 }).filter(([k]) => l.includes(k))) }) }; };
        const v = () => Math.round(a.volume * 1000) / 1000, calm = () => new Promise((r) => setTimeout(r, 400)); """ + GYM

    def test_loud_songs_come_down_and_quiet_ones_stay(self):
        out = run(self.GAINS + """await begin({ even: true }); P.playList(L, 0, of); out.before = v(); await settle(); await calm(); out.v = [v()]; out.asked = ASKED[0];
            for (let i = 0; i < 3; i++) { P.skip(); out.v.push(v()); } P.volume(.5); out.half = v(); P.skip(); await settle(); P.skip(); await settle(); out.asks = ASKED.length""")
        self.assertEqual(out["v"], [0.501, 1, 0.794, 0.891])     # -6 dB; +1 can't go up; not measured: the mean of the others, -2 dB; -1 dB
        self.assertEqual((out["before"], out["half"]), (0.562, 0.446))        # until the answer is there: as most songs are
        self.assertEqual(out["asked"], ["g0", "g1", "g2", "g3", "g4", "g5"])
        self.assertEqual(out["asks"], 2)                                    # the ones after them, when the station comes; nothing twice

    def test_switched_off_or_never_measured_nothing_changes(self):
        out = run(self.GAINS + """await begin({ even: false }); P.playList(L, 0, of); await settle(); out.off = [v(), ASKED.length]; P.choose({ on: true, share: "balanced", even: true }); await settle(); await calm(); out.on = v();
            P.choose({ on: true, share: "balanced", even: false }); await calm(); out.off2 = v()""")
        self.assertEqual(out, {"off": [1, 0], "on": 0.501, "off2": 1})
        out = run("""await begin({ even: true }); P.play(song("x")); await settle(); await new Promise((r) => setTimeout(r, 400)); out.v = a.volume""")
        self.assertEqual(out, {"v": 1})


@unittest.skipUnless(NODE, "node is not installed")
class Elsewhere(unittest.TestCase):
    def test_the_music_of_another_device_goes_on_here(self):
        out = run(GYM + """await begin(); P.playStation(); await settle(); const was = g().now.id; hear(4);
            P.adopt({ now: song("x"), from: "list", next: [song("u")], list: L.slice(1), done: L.slice(0, 1), of, station: [], keep: false, shuffle: false, repeat: "" }, 61); await settle();
            out.now = [g().now.id, Math.round(P.clock()), g().playing, g().from, g().of.name, g().keep]; out.lists = [ids("next"), ids("list").length]; out.past = g().past.map((s) => s.id).join() === was;
            await finish(); out.then = g().now.id; P.adopt({ now: song("y"), next: "no", list: null }, 0); await settle(); out.odd = [g().now.id, ids("next"), ids("list")]""")
        self.assertEqual(out, {"now": ["x", 61, True, "list", "Gym", False], "lists": [["u"], 5], "past": True, "then": "u", "odd": ["y", [], []]})

    def test_it_stops_when_the_music_moved_on_and_only_while_it_plays(self):
        out = run("""const f0 = fetch; let to = ""; globalThis.fetch = async (u, o) => { const r = await f0(u, o); return String(u).endsWith("/report") ? { ok: true, status: 200, json: async () => ({ ok: true, moved: to }) } : r; };
            await begin(); P.playStation(); await settle(); hear(5); out.device = reports()[0].device === P.device && /^[a-f0-9]{16}$/.test(P.device); to = "Safari on iPhone"; hear(31); await settle();
            out.stopped = [g().playing, TOASTS.pop()]; to = ""; P.toggle(); await settle(); hear(3); out.again = g().playing; P.pause(); P.moved("x"); out.said = TOASTS.length""")
        self.assertEqual(out, {"device": True, "stopped": [False, "Your music goes on with Safari on iPhone."], "again": True, "said": 0})


class Page(unittest.TestCase):
    """The page's rules: nothing of the player is loaded for a listener without it, and no inline styles (style-src 'self')."""

    def test_only_the_small_file_is_on_the_page(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn("static/playing.js", html)
        small = (STATIC / "playing.js").read_text(encoding="utf-8")
        for f in ("player.js", "playerlook.js", "playerqueue.js", "playerwords.js", "playerview.js", "playerelsewhere.js", "player.css"):
            self.assertNotIn("static/" + f, html)
            self.assertIn('"%s"' % f, small)
            self.assertTrue((STATIC / f).is_file())

    def test_the_queue_shows_what_played_and_every_song_can_be_moved_without_dragging(self):
        view, q = ((STATIC / f).read_text(encoding="utf-8") for f in ("playerview.js", "playerqueue.js"))
        rows = view[view.index("function row(s, list, i)"):view.index("function looks(st)")]
        for use in re.findall(r"\$\{([^{}]*s\.(?:title|artist)[^{}]*)\}", rows):
            self.assertIn("esc(", use)
        for part in ("past", "now", "next", "list", "station"):
            self.assertIn('data-list="%s"' % part, view)
        self.assertIn("aria-describedby=\"plGripT\"", rows)
        self.assertRegex(q, r"ArrowUp: -1, ArrowDown: 1")
        for words in ("Move up", "Move down", "Play next", "Add to Up next", "Take out of the queue"):
            self.assertIn('label: "%s"' % words, q)

    def test_the_view_shows_why_the_station_is_silent_also_without_a_bar(self):
        view, css = ((STATIC / f).read_text(encoding="utf-8") for f in ("playerview.js", "player.css"))
        self.assertRegex(view, r'what === "stuck"\) \{ if \(g\(\)\.ask\.length\) showQueue\(true\); else if \(note\(g\(\)\)\) toast')
        self.assertNotIn("html[data-player] .plqueue", css, "the queue has its colours only while a song is on the bar")

    def test_no_lock_screen_seconds(self):
        # an iPhone would show them in place of the previous and next song
        self.assertNotRegex((STATIC / "player.js").read_text(encoding="utf-8"), r"seek(backward|forward):")

    def test_no_inline_styles_and_no_raw_colours(self):
        for f in ("playing.js", "playerlook.js", "playerqueue.js", "playerwords.js", "playerview.js", "playerelsewhere.js"):
            self.assertNotRegex((STATIC / f).read_text(encoding="utf-8"), r"style=\"|<style")
        css = (STATIC / "player.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b(?=[;, )])", css), [])


if __name__ == "__main__":
    unittest.main()
