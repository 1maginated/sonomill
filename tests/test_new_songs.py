r"""Roadmap 79a (24 Dec 2026): Discovery's new songs. Places of their own beside replayed songs, seeds from each taste, the
Mixes' agreement before sound, one filter for what isn't new, and the replay check that says whether the recipe earns its place.
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_discovery_plan import COHORT, NOW, FakeYtdlp, PlanCase, vid  # noqa: E402

from sonomill.discovery import engine as d, newsongs as N, replay_check as R  # noqa: E402
from sonomill.listening import taste_sources, ytlistens  # noqa: E402
from sonomill.tags import songid  # noqa: E402

WORDS = ("amber", "birch", "cedar", "delta", "ember", "fjord", "grove", "haven", "indigo", "jasper", "koala", "lunar", "maple",
         "nylon", "ocean", "pearl", "quartz", "raven", "sable", "tulip", "umber", "velvet", "willow", "xenon", "yarrow", "zephyr")


def rows(n0, count):
    """Mix rows whose songs share no word, so none counts as a version of another."""
    return [(vid(n0 + i), 180, "Chan%s" % WORDS[(n0 + i) % 26].title(), "%s %s" % (WORDS[(n0 + i) % 26], WORDS[(n0 * 7 + i * 3) % 26] * 2))
            for i in range(count)]


class Seeds(unittest.TestCase):
    def test_every_main_taste_gets_a_seed(self):
        plays = [("a%d" % i, 10.0 - i / 10) for i in range(12)] + [("b1", 3.0), ("b2", 2.0), ("c1", 7.0), ("tiny", 0.1)]
        group = {s: s[0] for s, _w in plays}
        got = [s for s, _w in N.spread_seeds(plays, group, 6)]
        self.assertEqual(got[0], "a0")
        self.assertIn("c1", got)
        self.assertNotIn("tiny", got)                       # under a twentieth of the plays: not a main taste
        self.assertEqual(len(got), 6)
        self.assertGreaterEqual(sum(1 for s in got if s[0] == "a"), 4)

    def test_without_tastes_it_is_the_most_played(self):
        plays = [("x", 1.0), ("y", 3.0), ("z", 2.0), ("no", 0.0)]
        self.assertEqual([s for s, _w in N.spread_seeds(plays, {}, 5)], ["y", "z", "x"])

    def test_a_song_replayed_on_youtube_can_be_a_seed(self):
        from sonomill.listening import taste
        now = NOW.timestamp()
        plays = [(now - 3600 * i, vid(i)) for i in range(1, 9)]
        browser = [(now - 100, vid(50)), (now - 90000, vid(50)), (now - 50, vid(51)), (now - 40 * 86400, vid(52)), (now - 41 * 86400, vid(52))]
        taste.set_override(False)
        self.addCleanup(taste.set_override, None)
        with mock.patch.object(songid, "family_map", return_value={}):
            got = d.play_seeds(plays, browser, now, 5, {})
        self.assertIn((vid(50), "youtube"), [(s, r) for s, _w, r in got])
        self.assertFalse({vid(51), vid(52)} & {s for s, _w, _r in got})    # one listen, or too long ago


class Ranking(unittest.TestCase):
    def test_agreement_and_place_come_first(self):
        w = {"s1": 9.0, "s2": 4.0, "s3": 4.0}
        both = N.mix_points({"s2": 2, "s3": 2}, w)[1]
        one = N.mix_points({"s1": 2}, w)[1]
        self.assertGreater(both, one)
        self.assertGreater(one, N.mix_points({"s1": 20}, w)[1])

    def test_the_mix_order_can_be_used_instead(self):
        with mock.patch.object(N, "RANK", "mix"):
            self.assertGreater(N.mix_points({"s1": 1}, {"s1": 1.0})[1], N.mix_points({"s1": 2, "s2": 2}, {"s1": 9.0, "s2": 9.0})[1])

    def test_sound_nudges_or_vetoes(self):
        e = [{"vid": v, "score": s} for v, s in (("a", 2.0), ("b", 1.0), ("c", 0.95), ("d", 0.9))]
        kept, out = N.by_sound(e, {"a": 0.05, "b": 0.1, "c": 0.9, "d": -0.2})
        self.assertEqual([x["vid"] for x in kept], ["a", "c", "b"])          # a far better place in the Mixes still wins
        self.assertEqual([x["vid"] for x in out], ["d"])


class Plan(PlanCase):
    def live(self, n):
        lines, look = ["artist\ttitle\tplays\tdays\tfirst\tlast\turl\tfrom"], {}
        for v, dur, ch, title in rows(300, n):
            url = "https://youtu.be/" + v
            lines.append("%s\t%s\t5\t3\t2026-11-20\t2026-11-22\t%s\tbrowser" % (ch, title, url))
            look[url] = [(v, dur, ch, title)]
        (self.tmp / "live.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return look

    def kinds(self, eng):
        t = [x for x in eng.state["tracks"].values() if x.get("cohort") == COHORT]
        return sum(1 for x in t if x["slot"] == "listen"), sum(1 for x in t if x["source"] == "mix")

    def test_replayed_songs_leave_places_for_new_ones(self):
        seeds = [(vid(i), 1.0, "plays") for i in range(1, 6)]
        look = self.live(25)
        mixes = {vid(i): [r for r in rows(400, 26)[5 * (i - 1):5 * i]] for i in range(1, 6)}
        with mock.patch.object(d, "WEEKLY_CAP", 10):
            _rc, eng = self.run_plan(FakeYtdlp(mixes=mixes, lookups=look), seeds, apply=True)
        self.assertEqual(self.kinds(eng), (5, 5))

    def test_a_short_week_takes_more_replayed_songs(self):
        look = self.live(20)
        with mock.patch.object(d, "WEEKLY_CAP", 10):
            _rc, eng = self.run_plan(FakeYtdlp(mixes={vid(1): rows(400, 2)}, lookups=look), [(vid(1), 1.0, "plays")], apply=True)
        self.assertEqual(self.kinds(eng), (8, 2))

    def test_songs_played_before_and_second_versions_are_not_new(self):
        mix = [(vid(500), 200, "Tide", "Blue Hour"), (vid(501), 200, "Moth", "Lamp Light"), (vid(502), 200, "Kelp", "Green Door"),
               (vid(503), 200, "Nightdrive", "Green Door Kelp (Slowed)")]
        N.heard_before.return_value = ({vid(501)}, [("Tide", "Blue Hour")])
        self.addCleanup(setattr, N.heard_before, "return_value", (set(), []))
        _rc, eng = self.run_plan(FakeYtdlp(mixes={vid(1): mix}), [(vid(1), 1.0, "plays")], apply=True)
        self.assertEqual(list(eng.state["tracks"]), [vid(502)])
        said = (self.tmp / "digest" / f"plan-{COHORT}-skipped.tsv").read_text(encoding="utf-8")
        self.assertEqual(said.count("you have played it before"), 2)
        self.assertIn("a version of this song is already picked", said)


    def test_a_song_named_between_bars_is_the_same_song(self):
        """Dec 2026 on the owner's server: MONTAGEM POLYCHROME was in one week's plan twice, as two uploads."""
        plain = (vid(510), 200, "Polar", "MONTAGEM POLYCHROME - Ultra Slowed")
        bars = (vid(511), 200, "Kiyo", "Kiyotaka - Class of the Elite|MONTAGEM POLYCHROME (Super Slowed) | JUPITER 2011 INCIDENT")
        others = [(vid(512), 200, "Series A", "MONTAGEM CORAL | JUPITER 2011 INCIDENT"), (vid(513), 200, "Series B", "FUNK DO SOL | JUPITER 2011 INCIDENT")]
        for mix in ([plain, bars], [bars, plain]):
            with self.subTest(mix[0][0]):
                _rc, eng = self.run_plan(FakeYtdlp(mixes={vid(1): mix + others}), [(vid(1), 1.0, "plays"), (vid(2), 1.0, "plays")], apply=True)
                got = set(eng.state["tracks"])
                self.assertEqual(len(got & {vid(510), vid(511)}), 1)
                self.assertEqual(got & {vid(512), vid(513)}, {vid(512), vid(513)})       # a series name between bars is not the song
                said = (self.tmp / "digest" / f"plan-{COHORT}-skipped.tsv").read_text(encoding="utf-8")
                self.assertIn("a version of this song is already picked", said)
                self.setUp()


class Bars(unittest.TestCase):
    def filter(self, tracks=None):
        from sonomill.tags import songid
        with mock.patch.object(songid, "load_library", return_value=[("n1", "Neon Harbor", "Vela", "lib00000001", 3, 0), ("n2", "Night Vibes", "Oro", "lib00000002", 3, 1)]):
            return N.Filter({"tracks": tracks or {}, "cooldown": []}, [], [], None)

    def test_parts_against_what_is_there(self):
        F = self.filter({vid(1): {"title": "Glass Garden", "artist": "Fenn"}})
        for title, says in (("Anime Edit Four | Neon Harbor", "library"), ("Anime Edit Four \uff5c Glass Garden \uff5c 2026", "held"), ("Edit // Neon Harbor", "library"),
                            ("Anime Edit Four | Neon Harbor (Slowed)", ""),              # another version of a song you have is welcome
                            ("Neon Harbor", ""), ("Anime Edit Four | Neon", ""), ("Anime | Harbor", ""), ("AC/DC Neon | Slowed", ""), ("|", ""), ("", "")):
            with self.subTest(title):
                self.assertEqual(F.in_parts("Uploader", title), says)

    def test_one_word_or_only_version_words_say_nothing(self):
        F = self.filter()
        F.pick(vid(3), "Rook", "Polychrome (Slowed)")
        for title in ("Edit Name | Polychrome", "Edit Name | Slowed + Reverb", "Edit Name | Official Music Video"):
            self.assertEqual(F.in_parts("Someone", title), "", title)

    def test_either_way_round(self):
        F = self.filter()
        F.pick(vid(3), "Kiyotaka", "Elite|MONTAGEM POLYCHROME (Super Slowed) | JUPITER 2011 INCIDENT")
        self.assertEqual(F.in_parts("Polar", "MONTAGEM POLYCHROME (Ultra Slowed)"), "picked")
        self.assertEqual(F.in_parts("Polar", "MONTAGEM CORAL (Ultra Slowed)"), "")
        self.assertEqual(F.in_parts("Series B", "FUNK DO SOL | JUPITER 2011 INCIDENT"), "")


class Heard(unittest.TestCase):
    def test_browser_and_connected_services(self):
        now = 1_800_000_000
        listens = [{"listened_at": now - 50, "title": "Blue Hour", "artist": "Tide", "origin_url": "https://youtu.be/" + vid(1), "duration_ms": 200000},
                   {"listened_at": now - 10, "title": "Later", "artist": "Tide", "origin_url": "https://youtu.be/" + vid(2), "duration_ms": 200000}]
        store = {"sources": {"lastfm": {}, "spotify": {}, "mal": {}}}
        data = {"lastfm": {"recent": [{"artist": "Moth", "title": "Lamp", "uts": now - 60}, {"artist": "Moth", "title": "New", "uts": now}],
                           "loved": [{"artist": "Moth", "title": "Loved"}]},
                "spotify": {"songs": [{"artist": "Kelp", "title": "Door", "last": now - 99, "count": 2}]},
                "mal": {"themes": [{"artist": "X", "title": "Opening"}]}}
        with mock.patch.object(ytlistens, "read_listens", return_value=listens), mock.patch.object(ytlistens, "ENABLED", True), \
             mock.patch.object(taste_sources, "load", return_value=store), mock.patch.object(taste_sources, "allowed", return_value=True), \
             mock.patch.object(taste_sources, "data_path", side_effect=lambda uid, s: s), \
             mock.patch.object(taste_sources, "_read", side_effect=lambda p, dflt: data[p]):
            ids, names = N.heard_before("u1")
            self.assertEqual(ids, {vid(1), vid(2)})
            self.assertEqual(set(names), {("Tide", "Blue Hour"), ("Tide", "Later"), ("Moth", "Lamp"), ("Moth", "New"), ("Moth", "Loved"), ("Kelp", "Door")})
            ids, names = N.heard_before("u1", before=now - 20)
            self.assertEqual((ids, set(names)), ({vid(1)}, {("Tide", "Blue Hour"), ("Moth", "Lamp"), ("Kelp", "Door")}))


class ClosestTaste(unittest.TestCase):
    def test_sound_goes_by_the_closest_taste_not_the_average(self):
        import numpy as np
        tmp = Path(tempfile.mkdtemp(prefix="closest-"))
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        lib = {vid(1): np.array([1, 0, 0], np.float32), vid(2): np.array([-1, 0, 0], np.float32), vid(3): np.array([0, 1, 0], np.float32),
               vid(4): np.array([0, -1, 0], np.float32)}
        cands = {vid(9): np.array([1, 0, 0], np.float32), vid(10): np.array([0, 0, 1], np.float32), vid(11): np.array([0.7, 0.7, 0], np.float32)}
        from sonomill.discovery import similar

        def run(cmd, **k):
            np.savez(tmp / "u" / "vectors.npz", ids=np.array(list(cands)), clap_general=np.array(list(cands.values())))
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(similar, "pick_models", return_value=({"clap_general": 1.0}, "")), mock.patch.object(similar, "load_vecs", return_value=lib), \
             mock.patch.object(d, "AI_PY", Path(sys.executable)), mock.patch.object(d, "PREVIEW_DIR", tmp), \
             mock.patch.object(d._users, "current", return_value="u"), mock.patch("subprocess.run", run), \
             mock.patch.object(d, "download_previews", side_effect=lambda c, w, t: {e["vid"]: w / "x.mp3" for e in c}), \
             mock.patch.dict(sys.modules, {"sonomill.models.lmroom": mock.Mock(make_room=lambda *a, **k: "", restore=lambda: None)}), \
             mock.patch.dict("os.environ", {"DISCOVERY_LISTEN": "1"}):
            got, note, _new = d.listen_scores([{"vid": v, "dur": 200} for v in cands], [(vid(1), 1.0, "plays"), (vid(3), 5.0, "plays")],
                                              {vid(1): "x", vid(3): "y"})
        self.assertIn("sound check on", note)
        self.assertGreater(got[vid(9)], 0.95)                      # it is exactly taste x, though taste y is played five times as much
        self.assertGreater(got[vid(9)], got[vid(11)])
        self.assertLess(got[vid(10)], 0.1)


class ReplayCheck(unittest.TestCase):
    def setUp(self):
        for name, value in (("load_tiers", {}), ("load_measured", {}), ("family_map", {})):
            p = mock.patch.object(songid, name, return_value=value); p.start(); self.addCleanup(p.stop)

    def world(self, agree):
        """Ten seeds; the 12 songs taken up later are low in many Mixes (agree) or first in one Mix each."""
        now, cutoff = 2_000_000_000, 2_000_000_000 - 28 * 86400
        plays = [(cutoff - 3600 * k, vid(i)) for i in range(1, 11) for k in range(1, 3)]
        new = [vid(100 + i) for i in range(12)]
        browser = [(cutoff + 86400 * k, v) for v in new for k in (1, 3)] + [(cutoff + 5, vid(300))]
        filler = lambda i: [(vid(1000 + 40 * i + k), 180.0, "F%d" % (40 * i + k), "f%dq%d" % (i, k), 1e6) for k in range(20)]

        def read(seed):
            i = [vid(n) for n in range(1, 11)].index(seed)
            if i == 9:
                return None
            row = lambda v: (v, 200.0, "New", "n" + v, 10.0)
            if agree:
                return filler(i)[:6] + [row(v) for v in new] + filler(i)[6:]
            return [row(v) for v in new[i:i + 1] + new[9 + i:10 + i]] + filler(0)
        return plays, browser, cutoff, read

    def run_it(self, agree):
        plays, browser, cutoff, read = self.world(agree)
        lib = [(vid(i), "Old song %s" % WORDS[i], "Band", vid(i), 1, i) for i in range(1, 11)]
        return R.run(plays, browser, cutoff, {}, (set(), []), lib, read)

    def test_the_recipe_wins_when_mixes_agree(self):
        r = self.run_it(True)
        self.assertEqual((r["taken_up"], r["failed"], r["orders"]["recipe"]["found"]), (12, 1, 12))
        self.assertEqual(r["orders"]["recipe"]["top20"], 12)
        self.assertLess(r["orders"]["random"]["top20"], 3)
        self.assertIn("Keep the recipe", r["verdict"])
        text = R.report(r, 4)
        self.assertIn("| random |", text)
        self.assertNotIn(vid(100), text)

    def test_the_mix_order_wins_when_agreement_misleads(self):
        r = self.run_it(False)
        self.assertGreaterEqual(r["orders"]["recipe"]["found"], R.MIN_FOUND)
        self.assertIn("DISCOVERY_RANK=mix", r["verdict"])

    def test_few_songs_say_so(self):
        plays, browser, cutoff, read = self.world(True)
        r = R.run(plays, browser[:4], cutoff, {}, (set(), []), [], read)
        self.assertIn("Too few to tell", r["verdict"])

    def test_nothing_from_the_hidden_weeks_chooses_the_seeds(self):
        plays, browser, cutoff, _read = self.world(True)
        asked = []
        R.run(plays + [(cutoff + k, vid(77)) for k in range(50)], browser, cutoff, {}, (set(), []), [], lambda s: asked.append(s) or [])
        self.assertEqual(set(asked), {vid(i) for i in range(1, 11)})

    def test_known_songs_and_other_uploads(self):
        lib = [("n1", "Blue Hour", "Tide", vid(1), 1, 0), ("n2", "Lamp Light", "Moth", vid(2), 1, 1)]
        who = R.namer({vid(1)}, {vid(2)}, ({vid(5)}, [("Kelp", "Green Door")]), lib)
        self.assertIsNone(who(vid(9), "Tide", "Tide - Blue Hour"))                 # played before, from another upload
        self.assertEqual(who(vid(9), "Moth", "Moth - Lamp Light"), vid(2))         # taken up, from another upload
        self.assertIsNone(who(vid(9), "Kelp", "Kelp - Green Door"))
        self.assertIsNone(who(vid(5), "x", "y"))
        self.assertEqual(who(vid(9), "Someone", "Quite Different"), vid(9))

    def test_sound_against_chance(self):
        import numpy as np
        rng = np.random.default_rng(3)
        m = rng.normal(size=(300, 16)).astype(np.float32)
        m[1:11] = m[0] + 0.3 * m[1:11]
        m /= np.linalg.norm(m, axis=1, keepdims=True)
        index = {"s%d" % i: i for i in range(300)}
        got = R.sound_check([("s0", 1.0, "plays"), ("s299", 9.0, "plays")], ["s%d" % i for i in range(1, 11)], ["s%d" % i for i in range(11, 299)], {}, (index, m))
        self.assertLess(got["closest"], 0.1)
        self.assertLess(got["closest"], got["average"])
        self.assertIsNone(R.sound_check([("zz", 1.0, "plays")], ["s1"], ["s2"], {}, (index, m)))

    def test_command_reads_only(self):
        with mock.patch.object(R, "run", return_value=self.run_it(True)), mock.patch("sonomill.mixes.radio.read_plays", return_value=[]), \
             mock.patch.object(ytlistens, "unmatched_plays", return_value=[]), mock.patch.object(songid, "load_library", return_value=[]), \
             mock.patch.object(N, "heard_before", return_value=(set(), [])), tempfile.TemporaryDirectory() as t, \
             contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(R.main(["--weeks", "2", "--out", str(Path(t) / "r.md")]), 0)
            self.assertIn("Keep the recipe", (Path(t) / "r.md").read_text(encoding="utf-8"))
        self.assertIn("The last 2 weeks hidden", out.getvalue())


class LyricsReplay(unittest.TestCase):
    def test_a_random_order_to_read_the_others_against(self):
        import numpy as np
        from sonomill.lyrics import evaluate as E
        m = np.eye(10, dtype=np.float32)
        idx = {"s%d" % i: i for i in range(10)}
        r = E.evaluate([([("s0", 1.0)], {"s1"})], (idx, m), (idx, m), weights=(0.0,), k=3)
        self.assertEqual(r["random"], {"hit_rate": round(3 / 9, 4), "mean_rank": 0.5, "days": 1})


if __name__ == "__main__":
    unittest.main()
