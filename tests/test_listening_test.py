r"""The blind listening test (roadmap 79b, 25 Dec 2026): both sides chosen the same way, nothing said before the end, and the limits
of docs/designs/browser-player-79.md. Temporary folders and a mocked yt-dlp only: no YouTube, database or library is touched.
    python -m unittest tests.test_listening_test -v
"""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", Path(__file__).resolve().parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import sonopaths  # noqa: E402
from test_discovery_plan import NOW, FakeEngine, FakeYtdlp, PlanCase, vid  # noqa: E402
from test_mix_settings import Asked, Ctx  # noqa: E402
from panels import listening_test as P  # noqa: E402
from sonomill.discovery import engine as d, listening_test as T, listening_test_run as R, newsongs  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js"
A, B = "bcdfghjklmnprstvwz", "aeiou"


def word(n):
    """A made-up word for a number, so no two songs share one."""
    s = ""
    for _ in range(4):
        n, c = divmod(n, len(A))
        n, v = divmod(n, len(B)) if n else (n, _ % 5)
        s += A[c] + B[v]
    return s + "x" + A[n % len(A)]


def song(n, artist=None):
    return (vid(n), 200, artist or "Band" + word(n), word(n + 5000) + " " + word(n + 9000))


class Case(PlanCase):
    """18 seeds and 12 spare ones. Seed i's public Mix is songs 1000+20i.., its own Mix songs 5000+20i.."""
    def setUp(self):
        super().setUp()
        self.engine = FakeEngine()
        self.seeds = [(vid(i), 40.0 - i, "plays") for i in range(1, 31)]
        self.public = {vid(i): [song(1000 + 20 * i + k) for k in range(12)] for i in range(1, 31)}
        self.own = {vid(i): [song(5000 + 20 * i + k) for k in range(12)] for i in range(1, 31)}
        self.yt = FakeYtdlp(mixes=self.public)
        self.fails, self.config = {}, self.tmp / "config.json"
        self.config.write_text(json.dumps({"discovery": {"listening_test": True}}), encoding="utf-8")
        for target, name, value in ((sonopaths, "DIGEST", self.tmp / "digest"), (sonopaths, "AI", self.tmp / "ai"), (sonopaths, "CONFIG_FILE", self.config),
                                    (d, "DiscoveryEngine", lambda now, uid=None: self.engine), (d, "seed_ladder", lambda *a, **k: self.seeds), (d, "run_ytdlp", self.yt),
                                    (d, "listen_scores", lambda *a, **k: ({}, "sound check off", {})), (R, "names_of", lambda ids, uid: {i: "Seed " + i for i in ids}),
                                    (R, "fetch", self.fetch), (P, "_run", lambda ctx, uid, *a: self.runs.append(a))):
            p = mock.patch.object(target, name, value); p.start(); self.addCleanup(p.stop)
        self.runs = []

    def fetch(self, key, v):
        if v in self.fails:
            return None, self.fails[v]
        (T.songs_folder() / (key + ".mp3")).write_bytes(b"x")
        return {"date": "2025-03-01", "views": 1000}, ""

    def work(self, sitting=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return R.run(sitting, now=NOW)

    def save(self, seed, rows=None):
        return T.save_mix(T.read("test.json"), seed, [{"id": v, "seconds": s, "channel": c, "title": t} for v, s, c, t in (rows or self.own[seed])])

    def made(self):
        """A test whose first sitting is ready."""
        T.create("u1", "Ann")
        self.assertEqual(self.work(), 0)
        for s in T.asked(T.read("test.json")):
            self.save(s["id"])
        self.assertEqual(self.work(), 0, T.job())
        return T.read("test.json")

    def listen(self, keep=lambda side: True, known=(), n=1):
        """Answer a whole sitting; keep(the sides a song is on)."""
        test = T.read("test.json")
        while T.view()["phase"] == "sitting":
            k = T.view()["song"]
            if not k:
                self.work()
                continue
            on = {side for side in T.SIDES for q in test["plan"]["queues"][side].values() if k in q}
            T.answer(T.read("test.json"), k, keep(on), k in known, 12)


class Making(Case):
    def test_from_seeds_to_the_first_song(self):
        T.create("u1", "Ann")
        self.assertEqual(T.view()["phase"], "seeds")
        self.work()
        v = T.view()
        self.assertEqual((v["phase"], len(v["seeds"]), v["seeds"][0]["name"]), ("save", 18, "Seed " + vid(1)))
        self.save(vid(1))
        self.assertEqual(self.work(), 0)                                    # one saved page can be checked by itself
        self.assertEqual((T.view()["phase"], [s["state"] for s in T.view()["seeds"]][:2]), ("save", ["ok", ""]))
        for s in T.view()["seeds"][1:]:
            self.save(s["id"])
        self.assertEqual(self.work(), 0)
        v, plan = T.view(), T.read("test.json")["plan"]
        self.assertEqual((v["phase"], v["sitting"], v["total"], v["answered"], v["waiting"]), ("sitting", 1, 36, 0, 0))
        for side in T.SIDES:
            self.assertEqual({len(q) for q in plan["queues"][side].values()}, {T.PER_SEED + T.SPARES})
        self.assertEqual(sorted(plan["sitting"].values()), [1] * 6 + [2] * 6 + [3] * 6)
        first = [plan["songs"][k]["vid"] for k in plan["queues"]["youtube"][vid(1)]]
        self.assertEqual(first, [r[0] for r in self.own[vid(1)][:7]])       # YouTube's own order, untouched

    def test_nothing_says_which_side_before_the_end(self):
        test = self.made()
        seen = json.dumps(P.get()["data"])
        for s in test["plan"]["songs"].values():
            self.assertNotIn(s["vid"], seen)
            self.assertNotIn(s["title"], seen)
        self.assertNotIn("sonomill", seen.lower())
        self.assertNotIn("kept", seen)
        names = {f.stem for f in T.songs_folder().iterdir()}
        self.assertEqual(names, set(T.in_sitting(test, {}, 1)))
        order = T.in_sitting(test, {}, 1)
        mine = {k for q in test["plan"]["queues"]["youtube"].values() for k in q}
        self.assertNotIn([k in mine for k in order], ([True] * 18 + [False] * 18, [False] * 18 + [True] * 18))

    def test_a_mix_with_little_new_gets_another_seed(self):
        T.create("u1", "Ann")
        self.work()
        newsongs.heard_before.return_value = ({r[0] for r in self.own[vid(3)][:9]}, [])
        self.addCleanup(setattr, newsongs.heard_before, "return_value", (set(), []))
        for i in range(1, 19):
            self.save(vid(i))
        self.work()
        v = T.view()
        self.assertEqual(v["phase"], "save")
        self.assertNotIn(vid(3), [s["id"] for s in v["seeds"]])
        self.assertEqual([s["id"] for s in v["seeds"] if not s["state"]], [vid(19)])
        self.assertIn("3 songs that are new to you", v["aside"][0]["why"])
        self.save(vid(19))
        self.work()
        self.assertEqual(T.view()["phase"], "sitting")

    def test_public_mixes_that_cannot_be_used_are_never_asked_for(self):
        self.yt.fail = {vid(1)}
        self.public[vid(2)] = self.public[vid(2)][:2]
        T.create("u1", "Ann")
        self.work()
        ids = [s["id"] for s in T.view()["seeds"]]
        self.assertFalse({vid(1), vid(2)} & set(ids))
        self.assertEqual((len(ids), T.view()["aside"]), (18, []))

    def test_one_version_of_a_song_among_the_seeds(self):
        """25 Dec 2026: a real test had two versions of one song among its 18."""
        from sonomill.tags import songid
        name = {vid(1): ("Glass Harbor", "Vela Moon"), vid(4): ("Glass Harbor (Super Slowed)", "Vela Moon"),        # both in the library
                vid(2): ("Night Ferry", "Oro Fen"), vid(9): ("Night Ferry (Sped Up)", "Oro Fen"),                    # both only on YouTube
                vid(3): ("Glass Garden", "Vela Moon"), vid(5): ("Night Ferry", "Kestrel Row")}                       # other songs
        songid.load_library.return_value = [("n%d" % i, t, a, v, 9, i, 200) for i, (v, (t, a)) in enumerate(name.items()) if v not in (vid(2), vid(9))]
        more, asked = self.seeds + [(vid(i), 5.0, "stars") for i in range(31, 60)], []
        ladder = lambda now, n, kept: asked.append(n) or more[:n]  # noqa: E731
        for i in range(31, 60):
            self.public[vid(i)] = [song(1000 + 20 * i + k) for k in range(12)]
        with mock.patch.dict(songid._family_cache, clear=True), mock.patch.object(d, "seed_ladder", ladder), \
             mock.patch.object(R, "names_of", lambda ids, uid: {v: "%s - %s" % name[v][::-1] for v in ids if v in name}):
            T.create("u1", "Ann")
            self.assertEqual(self.work(), 0, T.job())
        ids = [s["id"] for s in T.read("test.json")["seeds"]]
        self.assertEqual(ids, [vid(i) for i in range(1, 33) if i not in (4, 9)])       # the one played most stays, and none is missed
        self.assertEqual((asked, T.view()["aside"], len(T.view()["seeds"])), ([30, 32], [], 18))

    def test_a_length_the_page_did_not_say_is_looked_up(self):
        T.create("u1", "Ann")
        self.work()
        rows = [(v, None if k == 0 else s, c, t) for k, (v, s, c, t) in enumerate(self.own[vid(1)])]
        self.save(vid(1), rows)
        with mock.patch.object(R, "look_up", return_value=(4000.0, "C", "T")) as asked:
            self.work()
        asked.assert_called_once_with(rows[0][0])

    def test_too_few_seeds_says_so(self):
        self.seeds = self.seeds[:9]
        T.create("u1", "Ann")
        self.assertEqual(self.work(), 1)
        self.assertIn("found 9", T.job()["error"])

    def test_saved_pages_are_checked(self):
        T.create("u1", "Ann")
        self.work()
        test = T.read("test.json")
        for seed, rows, saved, says in ((vid(77), [], None, "another song"), (vid(1), [{"id": "short"}] * 9, None, "no Mix"),
                                        (vid(1), [{"id": vid(k)} for k in range(9)], time.time() - 90000, "before this test")):
            with self.subTest(says), self.assertRaisesRegex(ValueError, says):
                T.save_mix(test, seed, rows, saved)


class Sides(Case):
    def test_a_song_on_both_sides_plays_once_and_counts_twice(self):
        shared = self.public[vid(1)][0]
        self.own[vid(1)][0] = ("BBBBBBBBBBB", 205, shared[2], shared[3] + " (Official Video)")      # another upload of it
        test = self.made()
        q = test["plan"]["queues"]
        self.assertEqual(q["youtube"][vid(1)][0], q["sonomill"][vid(1)][0])
        self.assertEqual(T.view()["total"], 35)
        self.listen()
        t = T.tally(test, T.answers(), 1)
        self.assertEqual((t["youtube"][vid(1)], t["sonomill"][vid(1)]), ((3, 3), (3, 3)))

    def test_one_song_per_artist_in_a_sitting_on_both_sides(self):
        for mixes in (self.public, self.own):
            for i in (1, 4):                                                 # the first and the fourth seed share a sitting
                mixes[vid(i)][:3] = [song(20000 + i * 10 + k + (0 if mixes is self.public else 500), "Same Band") for k in range(3)]
        test = self.made()
        for side in T.SIDES:
            who = [test["plan"]["songs"][k]["artist"] for i in (1, 4) for k in test["plan"]["queues"][side][vid(i)]]
            self.assertEqual(who.count("Same Band"), 1)

    def test_an_artist_they_said_not_for_me_to_is_on_neither_side(self):
        for mixes in (self.public, self.own):
            mixes[vid(1)][0] = song(30000 + (mixes is self.own), "No Thanks")
        self.engine.state["tracks"][vid(90)] = {"artist": "No Thanks", "title": "x", "choice": "drop", "decided": NOW.isoformat()}
        self.assertNotIn("No Thanks", [s["artist"] for s in self.made()["plan"]["songs"].values()])

    def test_sonomills_side_follows_the_weekly_plan(self):
        """A song high in several Mixes comes before one that is first in a single one."""
        both = song(40000)
        for i in (1, 2, 3):
            self.public[vid(i)].insert(1, both)
        test = self.made()
        self.assertEqual(test["plan"]["songs"][test["plan"]["queues"]["sonomill"][vid(1)][0]]["vid"], both[0])


class Listening(Case):
    def test_a_song_they_knew_is_swapped_for_its_sides_next_one(self):
        test = self.made()
        q = test["plan"]["queues"]["sonomill"][vid(1)]
        T.answer(test, q[0], True, True, 5)
        v = T.view()
        self.assertEqual((v["total"], v["answered"], v["waiting"]), (36, 0, 1))
        self.assertNotEqual(v["song"], q[3])                                 # not fetched yet: the others go on meanwhile
        self.work()
        self.assertEqual(T.view()["waiting"], 0)
        self.listen()
        self.assertEqual(T.tally(T.read("test.json"), T.answers(), 1)["sonomill"][vid(1)], (3, 3))

    def test_a_song_that_cannot_be_fetched_makes_way(self):
        self.fails = {r[0]: "ERROR: Video unavailable" for r in self.own[vid(1)][:2]}
        test = self.made()
        got = [test["plan"]["songs"][k]["vid"] for k in T.usable(test, {}, "youtube", vid(1))]
        self.assertEqual(got, [r[0] for r in self.own[vid(1)][2:5]])
        self.assertEqual(T.view()["total"], 36)

    def test_youtube_refusing_the_server_uses_up_no_song(self):
        self.fails = {r[0]: "ERROR: Sign in to confirm you're not a bot" for m in (self.public, self.own) for rows in m.values() for r in rows}
        T.create("u1", "Ann")
        self.work()
        for i in range(1, 19):
            self.save(vid(i))
        self.assertEqual(self.work(), 1)
        self.assertIn("didn't let the server", T.job()["error"])
        self.assertFalse(any(s.get("failed") for s in T.read("test.json")["plan"]["songs"].values()))
        self.assertEqual(T.view()["phase"], "fetch")
        self.fails = {}
        self.work()
        self.assertEqual(T.view()["phase"], "sitting")

    def test_the_last_answer_can_be_taken_back(self):
        test = self.made()
        k = T.view()["song"]
        T.answer(test, k, True, False, 3)
        self.assertNotEqual(T.view()["song"], k)
        T.take_back(test)
        self.assertEqual((T.view()["song"], T.view()["back"], T.answers()), (k, False, {}))
        with self.assertRaises(ValueError):
            T.take_back(test)

    def test_three_sittings_then_the_result(self):
        self.made()
        for n in (1, 2, 3):
            self.listen(lambda on: True)
            if n < 3:
                self.assertEqual((T.view()["phase"], T.view()["sitting"]), ("break", n))
                self.assertNotIn("result", T.view())
                self.work(n + 1)
        T.settle()
        r = T.view()["result"]
        self.assertEqual((r["verdict"], r["sittings"], r["sides"]["sonomill"]["kept"], r["sides"]["youtube"]["of"], r["ahead"]), ("go", 3, 54, 54, 0))
        self.assertEqual((r["sides"]["youtube"]["year"], r["sides"]["youtube"]["views"]), (2025, 1000))
        self.assertFalse(T.songs_folder().exists())
        self.assertIn("Go: build the station.", (T.folder() / "result.md").read_text(encoding="utf-8"))

    def test_a_clear_failure_ends_after_the_first_sitting(self):
        self.made()
        self.listen(lambda on: "youtube" in on)
        self.assertEqual((T.view()["phase"], T.view()["result"]["verdict"], T.view()["result"]["sittings"]), ("done", "stop", 1))

    def test_putting_it_away_and_repeating_it_once(self):
        test = self.made()
        used = [test["plan"]["songs"][k]["vid"] for k in T.in_sitting(test, {}, 1)]
        with mock.patch.object(T, "decide", return_value="between"):
            self.listen()
            T.end()
            v = T.view()
            self.assertEqual((v["phase"], v["before"]["verdict"], v["before"]["again"]), ("none", "between", True))
            self.assertFalse(T.songs_folder().exists())
            T.create("u1", "Ann", again=True)
            self.work()
            for i in range(1, 19):
                self.save(vid(i))
            self.work()
            self.assertFalse(set(used) & {s["vid"] for s in T.read("test.json")["plan"]["songs"].values()})
            self.listen()
            self.assertEqual((T.view()["result"]["verdict"], T.view()["result"]["again"]), ("stop", False))      # a second in between is a stop


class Limits(unittest.TestCase):
    def tally(self, you, sono, seeds=18):
        return {"youtube": {i: (you[i % len(you)], 3) for i in range(seeds)}, "sonomill": {i: (sono[i % len(sono)], 3) for i in range(seeds)}}

    def test_the_first_sitting_only_stops_a_clear_failure(self):
        for you, sono, says in (((2,), (1, 1, 1, 1, 1, 0), "stop"), ((2,), (1,), ""), ((1, 1, 1, 0, 0, 0), (1, 1, 1, 0, 0, 0), "stop"), ((1,), (1, 1, 1, 1, 0, 0), "")):
            with self.subTest(you=you, sono=sono):
                self.assertEqual(T.decide(self.tally(you, sono, 6), 1), says)
        self.assertEqual(T.decide(self.tally((3,), (0,), 12), 2), "")

    def test_the_third_sitting(self):
        for you, sono, says in (((2,), (2,), "go"), ((3, 2, 1), (1, 2, 2), "between"), ((3,), (2,), "stop"), ((1,), (1,), "between"), ((1,), (0, 1, 1), "stop"), ((0,), (3,), "go")):
            with self.subTest(you=you, sono=sono):
                self.assertEqual(T.decide(self.tally(you, sono), 3), says)

    def test_the_limits_are_the_ones_written_down(self):
        plan = (ROOT / "docs" / "designs" / "browser-player-79.md").read_text(encoding="utf-8")
        for line in ("if Sonomill has %d or more fewer songs kept than YouTube, or %d or fewer of its 18" % (T.FIRST_BEHIND, T.FIRST_LOW),
                     "share is at least %d%%, and the result is 90%% sure that it's less than %d points" % (100 * T.GO_SHARE, 100 * T.MARGIN),
                     "Sonomill is %d points or more behind, or its share is under %d%%" % (100 * T.MARGIN, 100 * T.STOP_SHARE)):
            self.assertIn(line, plan)


class Panel(Case):
    def test_off_until_it_is_switched_on(self):
        self.config.write_text("{}", encoding="utf-8")
        self.assertFalse(P.get()["data"]["on"])
        self.assertEqual(P.act("start", {}, Ctx())[0], 409)
        self.assertIsNone(T.song_file("a" * 16))

    def test_the_whole_way(self):
        with mock.patch("sonomill.core.users.owner", return_value={"name": "Ann"}):
            self.assertEqual(P.act("start", {}, Ctx())[0], 200)
        self.assertEqual(self.runs, [()])
        self.work()
        seed = T.view()["seeds"][0]["id"]
        rows = [{"id": v, "seconds": s, "channel": c, "title": t} for v, s, c, t in self.own[seed]]
        self.assertEqual(P.act("mix", {"seed": seed, "rows": rows, "saved": time.time()}, Ctx())[1]["songs"], 12)
        self.assertEqual(P.act("mix", {"seed": "x", "rows": rows}, Ctx())[0], 400)
        for s in T.view()["seeds"][1:]:
            self.save(s["id"])
        P.act("go", {}, Ctx())
        self.work()
        k = T.view()["song"]
        self.assertEqual(P.act("answer", {"song": k, "keep": True}, Ctx())[0], 400)
        self.assertEqual(P.act("answer", {"song": "0" * 16, "keep": True, "known": False}, Ctx())[0], 400)
        n = len(self.runs)
        self.assertEqual(P.act("answer", {"song": k, "keep": True, "known": True, "heard": 9}, Ctx())[0], 200)
        self.assertEqual(len(self.runs), n + 1)                              # the next one of that side is fetched
        P.act("back", {}, Ctx())
        self.assertEqual(T.view()["song"], k)
        with self.assertRaises(Asked):
            P.act("end", {}, Ctx())
        self.assertEqual(P.act("end", {"confirmed": True}, Ctx())[1]["data"]["phase"], "none")

    def test_work_that_has_only_just_started_shows(self):
        T.create("u1", "Ann")
        T.write("job.json", {"what": "draw", "state": "failed", "error": "Old trouble", "at": time.time()})
        with mock.patch.dict(P._job, {"p": mock.Mock(poll=lambda: None)}):
            self.assertEqual({k: P.get()["data"]["job"][k] for k in ("running", "error", "text")}, {"running": True, "error": "", "text": "Starting"})
        self.assertEqual(P.get()["data"]["job"]["error"], "Old trouble")

    def test_an_admin_who_is_no_listener(self):
        ctx = Ctx()
        ctx.proxied, ctx.user = True, "root"
        with mock.patch("sonomill.core.users.by_nd_name", return_value=None):
            code, got = P.act("start", {}, ctx)
        self.assertEqual((code, T.read("test.json")), (400, None))
        self.assertIn("isn't one of Sonomill's listeners", got["error"])

    def test_the_song_route_gives_only_songs(self):
        import server as dash
        dash.LOG = dash.Path(dash.os.devnull)   # not the real dashboard.log of the folder the tests run in
        srv = ThreadingHTTPServer(("127.0.0.1", 0), dash.Handler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        k = T.in_sitting(self.made(), {}, 1)[0]
        url = "http://127.0.0.1:%d/api/listening-test/song?song=" % srv.server_port
        with urllib.request.urlopen(url + k, timeout=10) as r:
            self.assertEqual((r.headers["Content-Type"], r.read()), ("audio/mpeg", b"x"))
        for bad in ("", "../../config", "f" * 16):
            with self.subTest(bad), self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url + bad, timeout=10)
            self.assertEqual(e.exception.code, 404)
        # files that are there, asked for in every way that could lead out of the folder or to something that isn't a song of the test
        folder, name = T.songs_folder(), "a" * 16
        for f in (folder.parent / "private.mp3", folder.parent / (name + ".mp3"), folder / "in" / (name + ".mp3"), folder / "cover.mp3", folder / (name + ".src.mp3")):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"private")
        (folder / ("b" * 16 + ".mp3")).mkdir()
        outside = str(folder.parent / "private")
        for bad in ("../private", "..\\private", "%2e%2e%2fprivate", "%252e%252e%252fprivate", "..%5cprivate", "../" + name, "../listening-test/" + k, "./" + k,
                    "in/" + name, "in%5c" + name, outside, outside + ".mp3", "file://" + outside, "../private.mp3%00", k + "%00", k + "%0a", k + ".mp3", k.upper() + "x",
                    k[:-1], k + "0", "cover", name + ".src", "b" * 16, "*", "?" * 16):
            with self.subTest(bad), self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url + bad, timeout=10)
            self.assertEqual(e.exception.code, 404)
        self.config.write_text("{}", encoding="utf-8")                      # and with the test switched off, not even its own songs
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url + k, timeout=10)
        self.assertEqual(e.exception.code, 404)

    def test_the_song_route_is_not_for_other_devices(self):
        import server as dash
        dash.LOG = dash.Path(dash.os.devnull)
        for who, code in ((("192.168.1.9", 5), 403), (("100.70.1.2", 5), 403)):
            h = dash.Handler.__new__(dash.Handler)
            h.path, h.headers, h.client_address, h.command = "/api/listening-test/song?song=" + "a" * 16, {"Host": "10.0.0.2:4640"}, who, "GET"
            got = []
            with mock.patch.object(h, "_send", lambda *a, **k: got.append(a)), mock.patch.object(dash, "_owner_device_ips", return_value=["100.70.1.1"]), \
                    mock.patch.object(T, "song_file", side_effect=AssertionError("asked")):
                h.do_GET()
            self.assertEqual(got[0][0], code)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class Sound(unittest.TestCase):
    def test_a_loud_and_a_quiet_song_end_up_alike_and_nameless(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            for name, vol in (("loud", 0.9), ("quiet", 0.08)):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-af", "volume=%s" % vol, "-metadata", "title=Secret", "-metadata",
                                "artist=Nobody", str(t / (name + ".flac"))], check=True, timeout=60)
                R.make(t / (name + ".flac"), t / (name + ".mp3"))
            a, b = R.loudness(t / "loud.mp3")[0], R.loudness(t / "quiet.mp3")[0]
            self.assertLess(abs(a - b), 0.6)
            self.assertLess(abs(a - R.LOUD), 1.0)
            self.assertNotIn(b"Secret", (t / "loud.mp3").read_bytes())

    def test_a_file_without_sound_is_refused(self):
        with self.assertRaises(ValueError):
            R.loudness(ROOT / "README.md")


def renderer(i, seed, n, by, title, time_):
    return {"playlistPanelVideoRenderer": {"title": {"simpleText": title}, "shortBylineText": {"runs": [{"text": by}]}, "lengthText": {"simpleText": time_}, "videoId": i,
                                           "navigationEndpoint": {"watchEndpoint": {"videoId": i, "playlistId": "RD" + seed, "index": n}}}}


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Page(unittest.TestCase):
    SEED = "dQw4w9WgXcQ"

    def node(self, code, *data):
        pre = ("globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '' };"
               "globalThis.document = { addEventListener() {}, documentElement: { dataset: {} } }; globalThis.window = globalThis; const D = JSON.parse(process.argv[1]);")
        r = subprocess.run(["node", "--input-type=module", "-e", pre + code + "; process.exit(0)", json.dumps(data)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def read(self, html):
        return self.node("const m = await import(%s); console.log(JSON.stringify(m.readMix(D[0])))" % json.dumps((JS / "mixpage.js").as_uri()), html)

    def test_the_list_in_the_pages_own_data(self):
        rows = [renderer(vid(k), self.SEED, k, "Band | %d" % k, 'A "quoted" {song} \\ %d' % k, "3:%02d" % k) for k in range(1, 8)]
        other = [{"lockupViewModel": {"contentId": vid(99), "metadata": {"lockupMetadataViewModel": {"title": {"content": "Beside"}}}}}]
        got = self.read('<script>ytcfg.set({"LOGGED_IN":true});var ytInitialData = %s;</script>' % json.dumps({"a": rows, "b": other}))
        self.assertEqual((got["seed"], got["signedIn"], [r["id"] for r in got["rows"]]), (self.SEED, True, [vid(k) for k in range(1, 8)]))
        self.assertEqual(got["rows"][0], {"id": vid(1), "title": 'A "quoted" {song} \\ 1', "channel": "Band | 1", "seconds": 181})

    def test_the_newer_kind_of_row(self):
        row = {"lockupViewModel": {"contentId": vid(5), "metadata": {"lockupMetadataViewModel": {"title": {"content": "Name"}, "metadata": {"contentMetadataViewModel": {
            "metadataRows": [{"metadataParts": [{"text": {"content": "Band"}}]}]}}}}, "badge": {"text": "1:02:03"},
            "go": {"watchEndpoint": {"videoId": vid(5), "playlistId": "RD" + self.SEED, "index": 4}}}}
        self.assertEqual(self.read(json.dumps(row))["rows"], [{"id": vid(5), "title": "Name", "channel": "Band", "seconds": 3723}])

    def test_the_list_on_screen_when_the_pages_data_is_an_older_one(self):
        row = ('<ytd-playlist-panel-video-renderer id="playlist-items" class="x"><a id="wc-endpoint" href="/watch?v=%s&amp;list=RD%s&amp;index=%d"><span id="video-title" title="Tom &amp; Jerry&#39;s">\n'
               ' Tom &amp; Jerry&#39;s </span><span id="byline" class="y">Band</span><div class="badge">\n 4:05 </div></a></ytd-playlist-panel-video-renderer>')
        old = json.dumps([renderer(vid(70 + k), "AAAAAAAAAAA", k, "Old", "Old", "1:30") for k in range(9)])
        got = self.read("<html>" + old + "".join(row % (vid(k), self.SEED, k) for k in range(1, 7)))
        self.assertEqual((got["seed"], got["signedIn"], len(got["rows"])), (self.SEED, None, 6))
        self.assertEqual(got["rows"][0], {"id": vid(1), "title": "Tom & Jerry's", "channel": "Band", "seconds": 245})

    def test_other_pages_have_no_mix(self):
        self.assertEqual(self.read("<html>hello</html>"), {"seed": "", "signedIn": None, "rows": []})
        self.assertFalse(self.read('{"LOGGED_IN":false}')["signedIn"])

    def html(self, d):
        return self.node("const m = await import(%s); console.log(JSON.stringify(m.bodyHtml(D[0]) + m.subHtml(D[0])))" % json.dumps((JS / "pages" / "listeningtest.js").as_uri()), d)

    def test_every_state_of_the_page(self):
        base = {"on": True, "who": "Ann", "round": 1, "job": None}
        side = {"kept": 30, "of": 54, "percent": 56, "year": 2024, "views": 5000}
        result = {"verdict": "go", "again": False, "sittings": 3, "sides": {"youtube": side, "sonomill": dict(side, kept=29, percent=54)}, "ahead": -2, "at_least": -12, "both": 1, "known": 2,
                  "songs": [{"side": "youtube", "vid": vid(1), "name": "<b>x", "keep": True}]}
        seeds = [{"id": vid(1), "name": "One <i>", "state": "saved"}, {"id": vid(2), "name": "Two", "state": ""}]
        for d_, want in ((dict(base, on=False), "The test is off"), (dict(base, phase="none"), "Start the test"), (dict(base, phase="none", before={"again": True}), "Start the repeat"),
                         (dict(base, phase="seeds", job={"running": True, "text": "Reading", "done": 3, "total": 30}), "3 of 30"),
                         (dict(base, phase="fetch", job={"running": False, "error": "No <room>"}), "No &lt;room&gt;"), (dict(base, phase="save", seeds=seeds, aside=[]), "1 Mix to save"),
                         (dict(base, phase="sitting", sitting=1, total=36, answered=4, song="a" * 16, back=True, listen_s=60, job={"running": True, "text": "Getting"}), "song 5 of 36"),
                         (dict(base, phase="sitting", sitting=1, total=36, answered=35, song=None), "one more song"), (dict(base, phase="break", sitting=1), "Get sitting 2 ready"),
                         (dict(base, phase="done", result=result), "Go: build the player")):
            with self.subTest(want):
                h = self.html(d_)
                self.assertIn(want, h)
                for bad in ("undefined", "NaN", "[object", "<i>", "<b>x"):
                    self.assertNotIn(bad, h)


if __name__ == "__main__":
    unittest.main()
