r"""The year as a click-through (roadmap 83b, 25 Dec 2026): the numbers only it needs (sonomill/listening/lookback.py story), when its
banner stands on Home and what puts it away (sonoweb/lookbackweb.py), the admin's switch and dates (sonoweb/settings.py), and the cards
themselves (sonoweb/static/story.js): which ones a short or thin history gets, that every place they give is a real one inside the stage,
and that no card says something the plays don't.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from tests.test_lookback import S, Base, L, W, mydash, run, settings, ts

ROOT = Path(__file__).resolve().parent.parent
ST = ROOT / "sonoweb" / "static"


class Numbers(Base):
    def test_the_minutes_of_every_day_and_the_song_of_the_year(self):
        P = self.keep(run(date(2026, 1, 1), 10, "a", 2) + run(date(2026, 1, 5), 12, "b") + run(date(2026, 2, 1), 3, "c") + run(date(2026, 3, 1), 2, "m", 9),
                      date(2026, 12, 25))
        s, d = L.story(P, "2026"), L.look(P, "2026")
        self.assertEqual(len(s["minutes"]), 365)
        self.assertEqual((s["minutes"][0], s["minutes"][4], s["minutes"][40]), (6, 9, 0))
        self.assertEqual(sum(s["minutes"]), d["minutes"])                                   # the bars add up to the number on the card before
        self.assertEqual((s["song"]["title"], s["song"]["plays"], s["song"]["days"], s["song"]["first"]), ("Song a", 20, 10, "2026-01-01"))
        self.assertEqual(s["artist_covers"], ["nd-a"])
        self.assertEqual([x["title"] for x in s["guess"]], ["Song a", "Song b", "Song c"])   # a long mix is never one of them

    def test_a_month_has_a_cover_for_each_day(self):
        P = self.keep(run(date(2026, 11, 1), 10, "a") + run(date(2026, 11, 5), 3, "b", 2) + run(date(2026, 11, 20), 2, "m", 9), date(2026, 12, 25))
        c = L.story(P, "2026-11")["day_covers"]
        self.assertEqual((len(c), c[0], c[4], c[7], c[10], c[19]), (30, "nd-a", "nd-b", "nd-a", None, None))      # a long mix has no song to show
        self.assertNotIn("day_covers", L.story(P, "2026"))

    def test_no_guess_without_a_clear_answer(self):
        P = self.keep(run(date(2026, 1, 1), 20, "a") + run(date(2026, 2, 1), 20, "b") + run(date(2026, 3, 1), 3, "c"), date(2026, 12, 25))
        self.assertIsNone(L.story(P, "2026")["guess"])

    def test_too_little_to_tell(self):
        self.assertIsNone(L.story(self.keep(run(date(2026, 1, 1), 5, "a"), date(2026, 12, 25)), "2026"))
        self.assertIsNone(L.story(self.keep(run(date(2026, 1, 1), 30, "m"), date(2026, 12, 25)), "2026"))
        self.assertIsNone(L.story(self.keep(run(date(2026, 1, 1), 30, "a"), date(2026, 12, 25)), "nonsense"))

    def test_covers_of_songs_that_are_still_there(self):
        P = self.keep(run(date(2026, 3, 1), 30, "a") + run(date(2026, 3, 1), 20, "b"), date(2026, 4, 1))
        self.assertEqual(L.covers(P, "2026"), ["nd-a", "nd-b"])
        P = self.keep(run(date(2026, 5, 1), 3, "b"), date(2026, 6, 1), {k: v for k, v in S.items() if k != "a"})
        self.assertEqual(L.covers(P, "2026"), ["nd-b"])


class Season(unittest.TestCase):
    def test_which_year_is_on(self):
        for day, first, last, want in ((date(2026, 11, 30), "12-01", "12-31", None), (date(2026, 12, 1), "12-01", "12-31", "2026"), (date(2026, 12, 31), "12-01", "12-31", "2026"),
                                       (date(2027, 1, 1), "12-01", "12-31", None), (date(2026, 12, 20), "12-15", "01-10", "2026"), (date(2027, 1, 10), "12-15", "01-10", "2026"),
                                       (date(2027, 1, 11), "12-15", "01-10", None), (date(2027, 1, 5), "01-01", "01-31", "2026"), (date(2028, 2, 29), "02-01", "02-29", "2027")):
            self.assertEqual(W.season(day, first, last), want, (day, first, last))

    def test_the_admins_dates_are_days_of_the_year(self):
        for v, want in (("12-01", "12-01"), (" 1-5 ", "01-05"), ("02-31", "02-29"), ("11-31", "11-30"), ("13-01", "12-01"), ("00-10", "12-01"), ("5-0", "12-01"), ("soon", "12-01"), ("", "12-01"), (None, "12-01")):
            self.assertEqual(settings.month_day(v, "12-01"), want, v)
        with mock.patch.dict(os.environ, {"SONO_DASH_STORY_FROM": "11-31", "SONO_DASH_STORY_TO": "whenever", "SONO_DASH_STORY": "off"}):
            d = settings.dash()
            self.assertEqual((d["story"], d["story_from"], d["story_to"]), (False, "11-30", "12-31"))
        self.assertTrue({"story", "story_from", "story_to"} <= set(settings.EDITABLE["listener_dashboard"]))


class Banner(Base):
    def setUp(self):
        super().setUp()
        W._CACHE.clear()
        self.cfg, self.today = dict(settings.DASH_DEFAULTS), date(2026, 12, 20)
        states = {u: self.dir / u for u in ("u1", "u2", "u3")}
        for p in (mock.patch.object(W, "_state", lambda uid: states[uid]), mock.patch.object(mydash, "_state", lambda uid: states[uid]),
                  mock.patch.object(settings, "dash", lambda *a: self.cfg), mock.patch.object(mydash, "_today", lambda: self.today)):
            p.start()
            self.addCleanup(p.stop)
        for uid, plays in (("u1", run(date(2026, 3, 1), 200, "a")), ("u2", run(date(2026, 12, 1), 5, "b"))):
            L.keep(states[uid], plays, S, {"a": "nd-a", "b": "nd-b"}, now=ts(date(2026, 12, 20), 3, 30))

    def test_all_december_on_top(self):
        h = W.home("u1")
        self.assertEqual(h["story"], {"id": "2026", "plays": 200, "covers": ["nd-a"], "watched": False})
        self.assertIsNone(h["card"])                                      # not two cards about one year
        W.story_mark("u1", "2026", "watched")
        self.assertTrue(W.home("u1")["story"]["watched"])                 # it stays until the season is over
        W.story_mark("u1", "2026", "hidden")
        self.assertIsNone(W.home("u1")["story"])
        W.story_mark("u1", "2026", "watched")                             # played from the look back page: the banner stays away
        self.assertIsNone(W.home("u1")["story"])
        self.assertTrue(W.home("u1")["any"])

    def test_a_listener_with_few_plays_is_told_how_many_are_missing(self):
        self.assertEqual(W.home("u2")["story"], {"id": "2026", "plays": 5, "needed": L.MIN_PLAYS})
        self.assertIsNone(W.home("u3")["story"])                          # nothing counted yet: nothing to say

    def test_outside_the_season_and_switched_off(self):
        self.today = date(2027, 1, 3)
        self.assertIsNone(W.home("u1")["story"])
        self.today = date(2026, 12, 20)
        self.cfg["story"] = False
        h = W.home("u1")
        self.assertEqual((h["story"], h["card"]["id"]), (None, "2026"))    # the card of before is back
        self.assertNotIn("story", W.view("u1", "2026"))
        self.cfg["story"] = True
        mydash.save_prefs("u1", {"lookback": ["month"]})
        self.assertIsNone(W.home("u1")["story"])                          # they don't want their year

    def test_every_period_has_one_and_the_admin_can_keep_it_to_the_year(self):
        self.assertEqual([len(W.view("u1", p)["story"]["minutes"]) for p in ("2026", "2026-H1", "2026-04", "all")], [365, 181, 30, 294])
        self.cfg["story_more"] = False
        self.assertIn("story", W.view("u1", "2026"))
        for p in ("2026-H1", "2026-04", "all"):
            self.assertNotIn("story", W.view("u1", p))
        self.cfg.update(story=False, story_more=True)
        self.assertNotIn("story", W.view("u1", "2026-04"))                 # the first switch is for all of them
        self.assertTrue(settings.DASH_DEFAULTS["story_more"])
        self.assertIn("story_more", settings.EDITABLE["listener_dashboard"])

    def test_a_month_that_just_ended_can_be_played_from_its_card(self):
        self.today = date(2026, 9, 3)
        L.keep(self.dir / "u1", run(date(2026, 3, 1), 200, "a"), S, {"a": "nd-a"}, now=ts(self.today, 3, 30))
        self.assertEqual(W.home("u1")["card"], {"id": "2026-08", "kind": "month", "done": True, "plays": 31, "story": True, "covers": ["nd-a"]})
        self.cfg["story_more"] = False
        self.assertNotIn("story", W.home("u1")["card"])
        W.seen("u1", "all")                                                # all time has no card: nothing to note
        self.assertEqual(W._prefs("u1"), {})
        W.seen("u1", "2026-08")
        self.assertIsNone(W.home("u1")["card"])

    def test_only_the_year_has_a_banner_to_mark(self):
        for pid, state in (("2026-12", "watched"), ("all", "watched"), ("2026", "liked"), ("../x", "hidden"), ("", "")):
            with self.assertRaises(ValueError):
                W.story_mark("u1", pid, state)

    def test_the_other_preferences_stay(self):
        W.put_pref("u1", "video_mixes", "list")
        W.story_mark("u1", "2026", "watched")
        self.assertEqual(W._prefs("u1"), {"video_mixes": "list", "story_seen": {"2026": "watched"}})


class Wiring(unittest.TestCase):
    def test_the_page_and_the_server(self):
        html, home, look, src = ((ROOT / f).read_text(encoding="utf-8") for f in ("sonoweb/static/index.html", "sonoweb/static/home.js", "sonoweb/static/lookback.js", "sonoweb/server.py"))
        self.assertLess(html.index("static/lookback.js"), html.index("static/story.js"))
        self.assertIn("home.innerHTML = `${window.SonoStory && d.lookback ? window.SonoStory.banner(d.lookback.story)", home)      # the first thing on Home
        self.assertIn("data-story=", look)
        self.assertIn('lookbackweb.story_mark(uid, str(body.get("period") or "")[:10]', src)
        story, css = ((ST / f).read_text(encoding="utf-8") for f in ("story.js", "style.css"))
        self.assertIn(".story :is(.stprev, .stnext):focus-visible { outline: 0; }", css)      # the story puts the focus on "Next", most of the screen:
        self.assertIn(".story.keys :is(.stprev, .stnext):focus { outline:", css)              # a phone drew a ring around it, only the Tab key may
        self.assertIn('if (e.key === "Tab") el.classList.add("keys");', story)
        self.assertIn('800 if one("size") == "800" else 300', src)                                                                  # no other size can be asked for


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Cards(unittest.TestCase):
    JS = r"""
      const fs = require("fs"), esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
      global.window = { SonoHome: { q: () => null, qa: () => [], h: esc, nf: (n) => Number(n).toLocaleString("en-US"), pct: (x) => Math.round(x * 100) + "%", call() {}, say() {}, art: (id) => "<img " + id + ">" } };
      global.document = { addEventListener() {} };
      const home = fs.readFileSync(process.env.HOME_JS, "utf8"), at = home.indexOf("  function periodName(");
      const art = window.SonoHome.art, nf = window.SonoHome.nf, h = esc;
      Object.assign(window.SonoHome, eval("(() => {" + home.slice(at, home.indexOf("  function detailCards(")) + "return { periodName, periodTitle, lookCard }; })()"));
      eval(fs.readFileSync(process.env.PAGE, "utf8"));
      const { _build, _look, _mine, banner } = window.SonoStory, out = [];
      for (const v of JSON.parse(process.env.VIEWS)) {
        const cards = _build(v.look, v.story), bad = [];
        for (const c of cards) for (const [B, R] of [[{ x: 24, y: 80, w: 327, h: 250 }, { port: true, u: .9 }], [{ x: 700, y: 90, w: 640, h: 700 }, { port: false, u: 1.2 }]]) {
          const s = c.scene(B, R), num = (o, ks, what) => ks.forEach((k) => { if (!Number.isFinite(o[k])) bad.push(c.key + " " + what + "." + k); });
          num(s.wheel, ["x", "y", "R"], "wheel"); if (s.grains.length !== cards[0].scene(B, R).grains.length || s.grains.length < 200 || s.grains.length > 800) bad.push(c.key + " grains " + s.grains.length);
          for (const g of s.grains) { num(g, ["x", "y", "w", "h", "a"], "grain"); if (g.a > .05 && (g.x < B.x - 2 || g.x > B.x + B.w + 2 || g.y < B.y - 2 || g.y > B.y + B.h + 2)) bad.push(c.key + " grain outside"); }
          for (const t of s.tiles) { if (!t.c) bad.push(c.key + " tile without a cover"); num(t, t.orbit ? ["s"] : ["x", "y", "s"], "tile"); if (c.key !== "open" && !t.orbit && (t.x - t.s / 2 < B.x - 12 || t.x + t.s / 2 > B.x + B.w + 12)) bad.push(c.key + " tile outside"); }
          for (const l of s.labels || []) num(l, ["x", "y", "size"], "label");
          if (c.picks) c.spots(B, R).forEach((p) => num(p.box, ["x", "y", "w", "h"], "guess"));
        }
        const five = cards.find((c) => c.key === "five"); if (five && five.scene({ x: 0, y: 0, w: 300, h: 300 }, { port: true, u: 1 }).tiles.length !== Math.min(5, v.look.top_songs.length)) bad.push("five: a song without a cover has no place");
        out.push({ mine: _mine(v.look), keys: cards.map((c) => c.key), bad: [...new Set(bad)], lit: Object.fromEntries(cards.map((c) => [c.key, c.scene({ x: 0, y: 0, w: 300, h: 300 }, { port: true, u: 1 }).grains.filter((g) => g.a > .05 && g.k).length])),
          words: Object.fromEntries(cards.map((c) => [c.key, [false, true].map((me) => c.words(me, { guess: null }))])) });
      }
      const lum = (c) => c.map((v) => v / 255).map((v) => (v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)).reduce((a, v, i) => a + v * [.2126, .7152, .0722][i], 0), low = [];
      for (let hue = 0; hue < 360; hue += 15) for (const c of [0, .05, .13]) for (const m of ["deep", "vivid", "pale"]) { const l = _look({ h: hue, c, h2: (hue + 180) % 360, c2: Math.max(c, .07) }, m), a = lum(l.ink), b = lum(l.ground), r = (Math.max(a, b) + .05) / (Math.min(a, b) + .05); if (r < 5.5) low.push([hue, c, m, r]); }
      const cardOf = (c) => window.SonoHome.lookCard({ card: Object.assign({ id: "2026-11", kind: "month", done: true, plays: 50 }, c) });
      console.log(JSON.stringify({ out, low, home: [cardOf({}), cardOf({ story: true, covers: ["a", "b", "c"] })], banners: [banner(null), banner({ id: "2026", plays: 5, needed: 20 }), banner({ id: "2026", plays: 50, covers: ["a", "b", "c"], watched: false })] }));"""

    @classmethod
    def setUpClass(cls):
        d = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, d, True)
        songs = {v: {"title": "Song %s" % v, "artist": a, "duration": 200, "genres": [g]} for v, a, g in (("a", "Ann", "Pop"), ("b", "Ben", "Rock"), ("c", "Cat", "Pop"), ("d", "Ann", "Jazz"), ("e", "", "Pop"), ("f", "Fay", "Rock"))}
        year = run(date(2026, 1, 1), 180, "a", 2) + run(date(2026, 3, 1), 200, "b", 1) + run(date(2026, 8, 1), 140, "c", 2) + run(date(2026, 5, 1), 60, "d") + run(date(2026, 9, 1), 30, "e") + run(date(2026, 10, 1), 20, "f")
        cases = {"year": (year, songs, "2026"), "late": ([(t, v) for t, v in year if t > ts(date(2026, 11, 5))], songs, "2026"), "thin": (run(date(2026, 12, 1), 24, "a"), songs, "2026"),
                 "bare": (run(date(2026, 1, 5), 300, "a"), {"a": dict(songs["a"], artist="", genres=[], duration=0)}, "2026"), "leap": (run(date(2028, 1, 1), 366, "b", 2), songs, "2028"),
                 "month": (year, songs, "2026-08"), "feb": (year, songs, "2026-02"), "running": (year, songs, "2026-12"), "half": (year, songs, "2026-H1"), "half2": (year, songs, "2026-H2"),
                 "all": (year, songs, "all"), "years": (run(date(2025, 2, 10), 400, "d", 2) + year, songs, "all"), "decade": (run(date(2016, 2, 10), 3000, "d") + year, songs, "all"),
                 "newyear": (run(date(2026, 11, 20), 34, "a") + run(date(2026, 12, 1), 20, "b"), songs, "all")}
        views = []
        for k, (plays, s, pid) in cases.items():
            (d / k).mkdir()
            y = int(pid[:4]) if pid != "all" else 2026
            L.keep(d / k, sorted(plays), s, {} if k == "bare" else {v: "nd-" + v for v in s}, now=ts(date(y, 12, 31) + timedelta(days=1) if k == "leap" else date(y, 12, 25), 3, 30))
            P = L.Plays(L.read(d / k))
            views.append({"look": L.look(P, pid), "story": L.story(P, pid)})
        # a year whose most played songs came from Spotify (roadmap 83c): no covers, no genres, and a card for the places
        kept = L.read(d / "year")
        kept["songs"].update({"~x": {"title": "Not Here", "artist": "Far", "seconds": 190, "genres": [], "away": True}})
        more = [[int(t) + 9000, "~x"] for t, _ in year]
        P = L.Plays(dict(kept, plays=sorted(kept["plays"] + more), where={(t, v): "spotify" for t, v in more}))
        views.append({"look": L.look(P, "2026"), "story": L.story(P, "2026")})
        cases["away"] = None
        cls.views = dict(zip(cases, views))
        r = subprocess.run(["node", "-e", cls.JS], capture_output=True, text=True, encoding="utf-8", timeout=90,
                           env=dict(os.environ, PAGE=str(ST / "story.js"), HOME_JS=str(ST / "home.js"), VIEWS=json.dumps(views), LC_ALL="en_US.UTF-8"))
        if r.returncode:
            raise AssertionError(r.stderr)
        got = json.loads(r.stdout)
        cls.cards, cls.low, cls.banners, cls.home = dict(zip(cases, got["out"])), got["low"], got["banners"], got["home"]

    def test_which_cards_a_history_gets(self):
        self.assertEqual(self.cards["year"]["keys"], ["open", "time", "months", "days", "clock", "fresh", "changed", "artist", "guess", "song", "five"])
        self.assertNotIn("months", self.cards["thin"]["keys"])                              # one month has no fullest month
        for k in ("fresh", "guess", "five"):
            self.assertNotIn(k, self.cards["thin"]["keys"])
            self.assertNotIn(k, self.cards["bare"]["keys"])
        self.assertNotIn("artist", self.cards["bare"]["keys"])
        for c in self.cards.values():
            self.assertEqual(c["keys"][0], "open")

    def test_a_month_is_the_small_one(self):
        self.assertEqual(self.cards["month"]["keys"], ["open", "time", "calendar", "changed", "artist", "song"])      # two songs, both known: no "new" and no top list
        for k in ("month", "feb", "running"):
            self.assertFalse({"months", "days", "clock", "places", "guess"} & set(self.cards[k]["keys"]), k)
        w = self.cards["month"]["words"]
        self.assertEqual((w["open"][0]["title"], self.cards["month"]["mine"]), ("Your August", "My August 2026"))
        self.assertIn("10% less than January.", self.cards["feb"]["words"]["time"][0]["sub"])
        self.assertIn("than at the same point of November.", self.cards["running"]["words"]["time"][0]["sub"])
        self.assertEqual((w["calendar"][0]["big"], w["calendar"][0]["unit"]), ([31, "days"], "of 31"))
        self.assertEqual(self.cards["month"]["lit"]["calendar"], 1)                         # one fullest day
        self.assertRegex(w["calendar"][0]["sub"], r"^The fullest was \w+, August \d+, with \d+ plays in ")

    def test_a_half_year_has_what_the_year_has(self):
        self.assertEqual(self.cards["half"]["keys"], [k for k in self.cards["year"]["keys"] if k != "fresh"])      # two new songs by June are too few
        w = self.cards["half2"]["words"]
        self.assertEqual((w["open"][0]["title"], self.cards["half2"]["mine"]), ("July to December", "July to December 2026 so far"))
        self.assertIn("than at the same point of January to June 2026.", w["time"][0]["sub"])
        self.assertEqual(w["months"][0]["title"], "September")
        self.assertEqual(self.cards["half"]["lit"]["days"], self.views["half"]["look"]["moments"]["streak"]["days"])      # a day counts once, though it has two marks

    def test_all_time(self):
        self.assertEqual(self.cards["years"]["keys"], ["open", "first", "time", "months", "days", "clock", "changed", "artist", "guess", "song", "five"])
        w = self.cards["years"]["words"]
        self.assertEqual((w["open"][0]["title"], self.cards["years"]["mine"]), ("All your music", "All my music"))
        self.assertIn("from February 10, 2025 to December 24, 2026", w["open"][0]["sub"])
        self.assertEqual((w["months"][0]["lead"], w["months"][0]["title"]), ("Your fullest year", "2026"))
        self.assertEqual((w["first"][0]["title"], "February 10, 2025" in w["first"][0]["sub"]), ("Song d", True))
        self.assertEqual(self.cards["all"]["words"]["months"][0]["lead"], "Your fullest month")      # inside one year it goes by month
        self.assertNotIn("months", self.cards["newyear"]["keys"])
        for k in ("all", "years", "decade", "newyear"):
            self.assertNotIn("fresh", self.cards[k]["keys"])

    def test_the_card_on_home(self):
        old, new = self.home
        self.assertNotIn("data-story", old)
        self.assertIn('class="primary" data-lookback="2026-11"', old)
        self.assertIn('class="primary" data-story="2026-11"', new)
        self.assertIn('data-lookback="2026-11"', new)

    def test_everything_has_a_place(self):
        for k, c in self.cards.items():
            self.assertEqual(c["bad"], [], k)

    def test_the_marks_count_what_the_words_say(self):
        d, lit = self.views["year"]["look"], self.cards["year"]["lit"]
        self.assertEqual(lit["days"], d["moments"]["streak"]["days"])
        self.assertEqual(self.cards["thin"]["lit"]["song"], 24)                             # one for every play
        up = d["shifts"]["more"][0] if not [s for s in d["shifts"]["more"] if s["what"] == "genre"] else next(s for s in d["shifts"]["more"] if s["what"] == "genre")
        self.assertEqual(lit["changed"], round(up["before"] * 100) + round(up["after"] * 100))
        self.assertIn(up["name"], self.cards["year"]["words"]["changed"][0]["title"])

    def test_the_words(self):
        for k, c in self.cards.items():
            for key, (you, me) in c["words"].items():
                for w in (you, me):
                    text = json.dumps(w, ensure_ascii=False)
                    for bad in ("undefined", "NaN", "null", "Invalid Date", "\u2014"):
                        self.assertNotIn(bad, text, (k, key))
                if key not in ("open", "guess"):
                    self.assertNotRegex(json.dumps(me).lower(), r"\byour?\b", (k, key))      # a saved picture speaks for the listener
        w = self.cards["year"]["words"]
        self.assertEqual(w["open"][0]["title"], "Your 2026")
        self.assertEqual(w["song"][0]["title"], "Song a")
        self.assertIn("360 plays on 180 days", w["song"][0]["sub"])

    def test_where_it_was_played(self):
        self.assertNotIn("places", self.cards["year"]["keys"])                              # all in the music apps: nothing to tell
        c = self.cards["away"]
        self.assertIn("places", c["keys"])
        self.assertIn("50% of the plays.", c["words"]["places"][0]["sub"])
        self.assertEqual(c["lit"]["places"], 50)
        self.assertNotIn("guess", c["keys"])                                                 # a song without a cover can't be guessed from one

    def test_words_can_be_read_on_every_ground(self):
        self.assertEqual(self.low, [])

    def test_the_banner(self):
        none, wait, play = self.banners
        self.assertEqual(none, "")
        self.assertIn("after 20 plays", wait)
        self.assertNotIn("data-story", wait)
        self.assertIn('data-story="2026"', play)
        self.assertNotIn("style=", play)


if __name__ == "__main__":
    unittest.main()
