"""mixplan.py (roadmap item 12, TODO-04/05, 9 Dec 2026): no personal mixes ship; activity tags are config.
    python -m unittest tests.test_mixplan -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.mixes import plan as mp  # noqa: E402

COUNTS = {"phonk": 300, "gym": 900, "pop": 200, "hip hop": 150, "rock": 60, "jazz": 45, "lo-fi": 12, "brazilian funk": 100}
SPELL = {k: k.title() for k in COUNTS}
SPELL["lo-fi"] = "Lo-fi"


class FreshInstall(unittest.TestCase):
    def setUp(self):
        self.p = mp.plan({}, COUNTS, SPELL)

    def test_nothing_personal_ships(self):
        themes = " ".join(t["name"] for t in self.p["themes"])
        for word in ("Gym", "Phonk", "Funk"):
            self.assertNotIn(word, themes)
        self.assertFalse([m for m in self.p["genre_mixes"] if not m.get("auto")])   # every genre mix comes from the library
        self.assertEqual(self.p["tags"], [])
        self.assertEqual(self.p["flow_arc"], {"Daily - Hype": "build"})
        for t in self.p["themes"]:
            for g in (t.get("any") or []) + (t.get("all") or []):
                self.assertNotIn("phonk", g.lower(), t["name"])

    def test_auto_mixes_follow_library_size(self):
        got = [m["genres"][0] for m in self.p["genre_mixes"]]
        self.assertEqual(got[:2], ["Gym", "Phonk"])  # no tag configured: Gym is just a genre here
        self.assertEqual(len(got), mp.AUTO_GENRE_MIXES)
        self.assertNotIn("Lo-fi", got)  # under AUTO_MIN_SONGS

    def test_edit_styles_are_not_genres(self):
        counts = dict(COUNTS, **{"slowed + reverb": 700, "sped up": 500})
        got = [m["genres"][0] for m in mp.plan({}, counts, dict(SPELL, **{"slowed + reverb": "Slowed + Reverb",
                                                                           "sped up": "Sped Up"}))["genre_mixes"]]
        self.assertNotIn("Slowed + Reverb", got)
        self.assertNotIn("Sped Up", got)

    def test_taste_reorders(self):
        taste = {"jazz": 5000.0}
        p = mp.plan({"mixes": {"auto_genre_mixes": 2}}, COUNTS, SPELL, taste)
        self.assertEqual(p["genre_mixes"][0]["genres"], ["Jazz"])


class ActivityTags(unittest.TestCase):
    CFG = {"activity_tags": [{"name": "Gym", "energy": "high", "mix": True}, "Study", {"name": "bad/name"}, 7,
                             {"name": "gym"}]}

    def test_parse(self):
        tags = mp.activity_tags(self.CFG)
        self.assertEqual([t["name"] for t in tags], ["Gym", "Study"])
        self.assertEqual(tags[0]["energy"], "high")
        self.assertFalse(tags[1]["mix"])

    def test_tag_is_context_not_genre(self):
        p = mp.plan(self.CFG, COUNTS, SPELL)
        auto = [m["genres"][0] for m in p["genre_mixes"] if m.get("auto")]
        self.assertNotIn("Gym", auto)
        self.assertIn({"name": "Daily - Gym", "genres": ["Gym"], "count": 40, "cooldown": 4, "tag": True}, p["genre_mixes"])
        self.assertEqual(p["context_tags"], {"gym", "study"})
        self.assertEqual(p["flow_arc"]["Daily - Gym"], "build")
        calm = {m["name"]: m["exclude"] for m in p["mood_mixes"]}
        self.assertEqual(calm, {"Daily - Hype": [], "Daily - Steady": ["Gym"], "Daily - Calm": ["Gym"]})
        nsp = {t["name"]: t for t in p["theme_nsp"]}
        self.assertIn("Gym", nsp["Hype Mode"]["genres"])
        self.assertEqual(nsp["Focus"]["exclude"], ["Gym"])
        sunny = [t for t in p["themes"] if t["name"] == "Sunny Day"][0]
        self.assertEqual(sunny["exclude"], ["Gym"])
        self.assertEqual(p["nsp_skip"], ["Gym", "Study"])


class OwnerConfig(unittest.TestCase):
    """The original server's lists move into its own config.json and come back unchanged."""
    def test_explicit_lists(self):
        cfg = {"activity_tags": [{"name": "Gym", "energy": "high", "mix": True}],
               "mixes": {"genre_mixes": [{"name": "Daily - Phonk", "genres": ["Phonk"]},
                                         {"name": "Daily - Brazilian Funk", "genres": ["Brazilian Funk"], "count": 30},
                                         {"name": "broken"}],
                         "themes": [{"name": "Anime Gym", "all": ["Anime", "Gym"]},
                                    {"name": "Night Drive", "any": ["Drift Phonk", "Synthwave"]},
                                    {"name": "Bass", "feature": ["bass", [0.8, 1.0]]}],
                         "flow": {"Daily - Phonk": "build", "x": "nope"}}}
        p = mp.plan(cfg, COUNTS, SPELL)
        self.assertEqual([m["name"] for m in p["genre_mixes"]], ["Daily - Phonk", "Daily - Brazilian Funk", "Daily - Gym"])
        self.assertEqual(p["genre_mixes"][1]["count"], 30)
        themes = {t["name"]: t for t in p["themes"]}
        self.assertEqual(themes["Night Drive"]["any"], ["Drift Phonk", "Synthwave"])
        self.assertIn("Anime Gym", themes)
        self.assertEqual(themes["Bass"]["feature"], ("bass", (0.8, 1.0)))
        self.assertEqual(p["flow_arc"]["Daily - Phonk"], "build")
        self.assertNotIn("x", p["flow_arc"])
        self.assertEqual(p["auto_genres"], [])


class Stability(unittest.TestCase):
    def test_yesterdays_auto_genre_is_kept_inside_slack(self):
        counts = {"a": 100, "b": 99, "c": 98, "d": 97}
        spell = {k: k.upper() for k in counts}
        got = mp.auto_genre_mixes(counts, spell, {}, [], 2, previous=["D"])
        self.assertEqual([m["genres"][0] for m in got], ["D", "A"])
        far = dict(counts, e=10_000, f=9_000, g=8_000)
        got = mp.auto_genre_mixes(far, {k: k.upper() for k in far}, {}, [], 2, previous=["D"])
        self.assertEqual([m["genres"][0] for m in got], ["E", "F"])

    def test_bad_config_never_raises(self):
        for cfg in (None, [], {"mixes": "x", "activity_tags": "Gym"}, {"mixes": {"auto_genre_mixes": "lots"}}):
            p = mp.plan(cfg, COUNTS, SPELL)
            self.assertTrue(p["themes"])
        self.assertEqual(mp.read_config("/no/such/config.json"), {})


if __name__ == "__main__":
    unittest.main()


class TempoTags(unittest.TestCase):
    """Roadmap item 15 (9 Dec 2026): how many Slowed / Sped Up / Nightcore songs a listener's mixes get."""
    POOL = ["s%02d" % i for i in range(40)]
    TAGGED = set(POOL[:20])

    def test_mode(self):
        on, off = {"enabled": True, "mixes": "fewer"}, {"enabled": False, "mixes": "none"}
        self.assertEqual(mp.tempo_mode(on, None), "fewer")
        self.assertEqual(mp.tempo_mode(on, "default"), "fewer")
        self.assertEqual(mp.tempo_mode(on, "none"), "none")
        self.assertEqual(mp.tempo_mode(on, "bogus"), "fewer")
        self.assertEqual(mp.tempo_mode(off, "none"), "mixed")     # switch off: mixes as before

    def test_thin_pool(self):
        self.assertEqual(mp.thin_pool(self.POOL, self.TAGGED, "mixed", 0.25, "x"), self.POOL)
        self.assertEqual(mp.thin_pool(self.POOL, self.TAGGED, "none", 0.25, "x"), self.POOL[20:])
        few = mp.thin_pool(self.POOL, self.TAGGED, "fewer", 0.25, "day|mix")
        kept = [s for s in few if s in self.TAGGED]
        self.assertEqual(len(kept), 7)                           # 20 untagged * 0.25 / 0.75 = 6.7
        self.assertEqual(few, [s for s in self.POOL if s in few])  # pool order kept
        self.assertEqual(few, mp.thin_pool(self.POOL, self.TAGGED, "fewer", 0.25, "day|mix"))
        self.assertNotEqual(kept, [s for s in mp.thin_pool(self.POOL, self.TAGGED, "fewer", 0.25, "other") if s in self.TAGGED])
        only = mp.thin_pool(self.POOL[:20], self.TAGGED, "none", 0.25, "x")
        self.assertEqual(only, [])                               # an all-slowed pool empties; the mix is then skipped

    def test_plan_names_and_own_mix(self):
        p = mp.plan({}, COUNTS, SPELL)
        self.assertEqual(p["tempo_mode"], "mixed")
        self.assertIn("slowed", p["tempo_values"])
        self.assertIn("slowed + reverb", p["tempo_values"])
        warp = [t for t in p["themes"] if t["name"] == "Tempo Warp"][0]
        self.assertTrue(warp["tempo"])
        self.assertTrue({"Slowed", "Sped Up", "Nightcore"} <= set(warp["any"]))
        self.assertIn("Slowed", [t for t in p["theme_nsp"] if t["name"] == "Wind Down"][0]["genres"])
        self.assertFalse([m for m in p["genre_mixes"] if m.get("tempo")])
        cfg = {"tempo_tags": {"own_mix": True, "mixes": "fewer"}}
        p = mp.plan(cfg, COUNTS, SPELL)
        own = [m for m in p["genre_mixes"] if m.get("tempo")]
        self.assertEqual(own, [{"name": "Daily - Slowed", "genres": ["Slowed"], "count": 40, "cooldown": 3, "tempo": True}])
        self.assertEqual(p["tempo_mode"], "fewer")
        self.assertFalse([m for m in mp.plan(cfg, COUNTS, SPELL, tempo_pref="none")["genre_mixes"] if m.get("tempo")])
        self.assertFalse([m for m in mp.plan({"tempo_tags": {"own_mix": True, "enabled": False}}, COUNTS, SPELL)["genre_mixes"]
                          if m.get("tempo")])

    def test_new_names_are_not_genres(self):
        counts = dict(COUNTS, slowed=900)
        got = [m["genres"][0] for m in mp.plan({}, counts, dict(SPELL, slowed="Slowed"))["genre_mixes"]]
        self.assertNotIn("Slowed", got)
