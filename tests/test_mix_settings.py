"""Settings > Mixes and Discovery (roadmap 78f, 24 Dec 2026): what only config.json had about mixes, taste, Discovery and plays.
    python -m unittest tests.test_mix_settings -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import sonopaths  # noqa: E402
from panels import mix_settings as P  # noqa: E402
from sonomill.discovery import neighbours  # noqa: E402
from sonomill.fetch import extsources  # noqa: E402
from sonomill.listening import taste  # noqa: E402
from sonomill.mixes import plan, video_mixes  # noqa: E402
from sonomill.settings import catalogue as C  # noqa: E402
from sonomill.settings import mixes as S  # noqa: E402
from sonomill.settings.fields import Field, Fields  # noqa: E402

PAGES = ROOT / "dashboard" / "static" / "app" / "js" / "pages"
KEYS = set(S.SETTINGS.all) | {S.CLOSENESS}


class Asked(Exception):
    pass


class Ctx:
    is_local, proxied, user = True, False, "owner"

    def __init__(self):
        self.lines = []

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "config.json"
        self.write({"timezone": "UTC"})
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SONO_SOURCES_", "SONO_TASTE", "SONO_PLAYERS_", "SONO_DISCOVERY"))}
        for m in (mock.patch.object(sonopaths, "CONFIG_FILE", self.file), mock.patch.object(sonopaths, "PLAYERS_CONFIG", self.file),
                  mock.patch.object(extsources, "CONFIG", self.file), mock.patch.object(taste, "CONFIG_FILE", self.file),
                  mock.patch.dict(sonopaths._players_cache, {"t": -1e9, "v": None}), mock.patch.dict(taste._cache, {"t": -1e9, "v": None}),
                  mock.patch.dict(os.environ, env, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def write(self, d):
        self.file.write_text(json.dumps(d), encoding="utf-8")

    def read(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def save(self, changes, ctx=None):
        return P.act("save", {"changes": changes, "confirmed": True}, ctx or Ctx())

    def jobs(self):
        """What the jobs themselves read from the same file."""
        cfg, src, t, pl = self.read(), extsources.settings(), taste.settings(refresh=True)[0], sonopaths.players(refresh=True)
        with mock.patch.object(sonopaths, "CFG", cfg):
            similar = neighbours.wanted()
        return {"video_mixes.default": video_mixes.video_default(cfg), "taste.enabled": t["enabled"], "taste.rotation_playlist": t["rotation_playlist"],
                "sources.soundcloud_discovery": src["soundcloud_discovery"], "sources.bandcamp_discovery": src["bandcamp_discovery"],
                "sources.discovery_youtube_mix": src["discovery_youtube_mix"], "discovery.similar_artists": similar,
                "players.plugin_events": pl["plugin_events"], "players.nowplaying_poll": pl["nowplaying_poll"], "players.player_label": pl["player_label"]}

    def genre_mixes(self):
        counts = {g: 100 - i for i, g in enumerate("abcdefghijklmnop")}
        return len([m for m in plan.plan(self.read(), counts, {g: g for g in counts}, {})["genre_mixes"] if m.get("auto")])


class TheJobsAgree(Case):
    def test_with_nothing_set_the_page_shows_what_the_jobs_do(self):
        v = S.values()
        self.assertEqual({k: v[k] for k in self.jobs()}, self.jobs())
        self.assertEqual((v["mixes.auto_genre_mixes"], v[S.CLOSENESS]), (plan.AUTO_GENRE_MIXES, "balanced"))
        self.assertEqual(S.WEIGHTS["balanced"], (taste.DEFAULTS["recommend_weight"], taste.DEFAULTS["radio_weight"]))

    def test_after_a_save_the_jobs_see_every_change(self):
        old, new = S.values(), {}
        for k, v in old.items():
            new[k] = (not v if isinstance(v, bool) else {"mixes.auto_genre_mixes": "3", "video_mixes.default": "never", S.CLOSENESS: "familiar",
                                                         "players.player_label": "Symfonium"}.get(k, 7))       # 7: Release Radar's numbers
        code, got = self.save(new)
        self.assertEqual(code, 200)
        self.assertEqual(self.jobs(), {k: new[k] for k in self.jobs()})
        self.assertEqual(got["data"]["values"], dict(new, **{"mixes.auto_genre_mixes": 3}))
        self.assertEqual(self.genre_mixes(), 3)
        t = taste.settings(refresh=True)[0]
        self.assertEqual((t["recommend_weight"], t["radio_weight"]), S.WEIGHTS["familiar"])

    def test_odd_values_in_the_file_read_the_same(self):
        self.write({"mixes": {"auto_genre_mixes": 99}, "video_mixes": {"default": 7}, "taste": {"enabled": "maybe", "rotation_playlist": "no"}, "discovery": {},
                    "sources": {"bandcamp_discovery": "off"}, "players": {"player_label": "", "plugin_events": 0}})
        v = S.values()
        self.assertEqual({k: v[k] for k in self.jobs()}, self.jobs())
        self.assertEqual((v["mixes.auto_genre_mixes"], v["video_mixes.default"], v["taste.enabled"], v["taste.rotation_playlist"], v["sources.bandcamp_discovery"],
                          v["players.plugin_events"], v["players.player_label"], v["discovery.similar_artists"]),
                         (12, "list", False, False, False, False, "AmpSonic", True))


class Saving(Case):
    def test_it_asks_first_and_keeps_the_rest_of_the_file(self):
        self.write({"timezone": "UTC", "taste": {"_note": "keep me", "short_half_life_days": 3}})
        with self.assertRaises(Asked) as asked:
            P.act("save", {"changes": {"taste.enabled": True, S.CLOSENESS: "adventurous", "mixes.auto_genre_mixes": 5}}, Ctx())
        self.assertIn("learn from what people play: on; how close the picks stay: adventurous.", str(asked.exception))
        self.assertNotIn("genre mixes", str(asked.exception))                        # 5 is in force already
        ctx = Ctx()
        self.save({"taste.enabled": True, S.CLOSENESS: "adventurous"}, ctx)
        self.assertEqual(self.read(), {"timezone": "UTC", "taste": {"_note": "keep me", "short_half_life_days": 3, "enabled": True, "recommend_weight": 0.2, "radio_weight": 0.1}})
        self.assertEqual(len(ctx.lines), 1)

    def test_saving_what_the_page_shows_changes_nothing(self):
        for cfg in ({"timezone": "UTC"}, {"taste": {"recommend_weight": 0.9}, "players": {"ampsonic_features": False}}):
            self.write(cfg)
            before = self.file.read_bytes()
            self.assertEqual(P.act("save", {"changes": S.values()}, Ctx())[1]["message"], "Nothing changed.")       # and doesn't ask
            self.assertEqual(self.file.read_bytes(), before)

    def test_own_numbers_stay_until_a_choice_is_picked(self):
        self.write({"taste": {"recommend_weight": 0.9, "radio_weight": 0.4}})
        self.assertEqual(S.values()[S.CLOSENESS], "own")
        self.save({S.CLOSENESS: "own", "taste.enabled": True})
        self.assertEqual(self.read()["taste"], {"recommend_weight": 0.9, "radio_weight": 0.4, "enabled": True})
        self.save({S.CLOSENESS: "balanced"})
        self.assertEqual(S.values()[S.CLOSENESS], "balanced")

    def test_wrong_values_are_refused(self):
        before = self.file.read_bytes()
        for bad in ({"mixes.auto_genre_mixes": 13}, {"mixes.auto_genre_mixes": "lots"}, {"mixes.auto_genre_mixes": 2.5}, {"mixes.auto_genre_mixes": True},
                    {"mixes.auto_genre_mixes": "nan"}, {"mixes.auto_genre_mixes": "inf"}, {"video_mixes.default": "often"}, {"video_mixes.default": ["list"]},
                    {"taste.enabled": "yes"}, {S.CLOSENESS: "own"}, {S.CLOSENESS: 1}, {"players.player_label": "x" * 41}, {"players.player_label": "<b>"},
                    {"players.player_label": "a\nb"}, {"players.stream_start_users": "ann"}, {"taste.recommend_weight": 1}, {"music": "/"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.save(bad)[0], 400)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual((P.act("save", {}, Ctx())[0], P.act("other", {}, Ctx())[0]), (400, 400))

    def test_the_environment_wins_and_says_so(self):
        with mock.patch.dict(os.environ, {"SONO_TASTE_ENABLED": "1", "SONO_DISCOVERY_SIMILAR_ARTISTS": "off", "SONO_PLAYERS_PLAYER_LABEL": "Feishin"}):
            d = S.current()
            self.assertEqual((d["values"]["taste.enabled"], d["values"]["discovery.similar_artists"], d["values"]["players.player_label"]), (True, False, "Feishin"))
            self.assertEqual(set(d["locked"]), {"taste.enabled", "discovery.similar_artists", "players.player_label"})
            code, got = self.save({"taste.enabled": False})
            self.assertEqual(code, 400)
            self.assertIn("SONO_TASTE_ENABLED", got["error"])

    def test_every_variable_is_one_the_jobs_read(self):
        src = "\n".join((ROOT / f).read_text(encoding="utf-8") for f in ("sonopaths.py", "sonomill/fetch/extsources.py", "sonomill/listening/taste.py",
                                                                            "sonomill/discovery/neighbours.py"))
        for f in S.SETTINGS.all.values():
            if f.env:
                self.assertTrue(f.env in src or f.env.startswith(("SONO_SOURCES_", "SONO_PLAYERS_", "SONO_REQ_")), f.env)

    def test_search_says_the_choice_in_words(self):
        said = {e["key"]: e["value"] for e in C.entries()}
        self.assertEqual((said["taste.recommend_weight"], said["video_mixes.default"]), ("Balanced", "YouTube mixes list"))
        self.write({"taste": {"radio_weight": 1}})
        self.assertEqual({e["key"]: e["value"] for e in C.entries()}["taste.recommend_weight"], "Your own numbers")


class PlainFields(Case):
    def test_a_top_level_setting_and_a_block_that_is_not_one(self):
        F = Fields(Field("clean", "clean", "switch", True), Field("a.b", "b", "number", 1, hi=5))
        self.write({"a": "text", "z": 1})
        self.assertEqual(F.values(), {"clean": True, "a.b": 1})
        self.assertTrue(F.save(F.clean({"clean": False, "a.b": "4"}), "t"))
        self.assertEqual(self.read(), {"a": {"b": 4}, "z": 1, "clean": False})
        self.assertFalse(F.save({}, "t"))


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Page(Case):
    CARDS = ["daily", "taste", "discovery", "radar", "test", "plays"]

    def cards(self, d):
        code = ("globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '' };"
                "globalThis.document = { addEventListener() {}, documentElement: { dataset: {} } }; globalThis.window = globalThis;\n"
                "const m = await import(%s); console.log(JSON.stringify(%s.map(c => m.cardHtml(c, %s)))); process.exit(0);"
                % (json.dumps((PAGES / "mixsettings.js").as_uri()), json.dumps(self.CARDS), json.dumps(d)))
        r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return dict(zip(self.CARDS, json.loads(r.stdout)))

    def test_every_setting_is_on_exactly_one_card_and_search_finds_it(self):
        html = "".join(self.cards(P.get()["data"]).values())
        self.assertEqual(sorted(re.findall(r'data-k="([\w.]+)"', html)), sorted(KEYS))
        ids = re.findall(r'\bid="([^"]+)"', html)
        for e in C._ENTRIES:
            if e["at"] == "settings/mixes":
                self.assertIn(e["find"][0][1:], ids)
        self.assertNotIn("undefined", html)

    def test_what_does_nothing_now_says_so(self):
        self.write({"mixes": {"genre_mixes": [{"name": "Daily - X", "genres": ["X"]}]}, "sources": {"bandcamp": False}, "taste": {"radio_weight": 1}})
        with mock.patch.dict(os.environ, {"SONO_TASTE_ENABLED": "0"}):
            h = self.cards(P.get()["data"])
        self.assertIn("this number is not used", h["daily"])
        self.assertIn("Bandcamp is off on", h["discovery"])
        self.assertNotIn("SoundCloud is off on", h["discovery"])
        self.assertRegex(h["taste"], r'id="mx-taste-enabled" data-k="taste.enabled" disabled')
        self.assertIn("SONO_TASTE_ENABLED", h["taste"])
        self.assertIn('<option value="own" selected>Your own numbers, from the file</option>', h["taste"])

    def test_a_name_from_the_file_is_escaped(self):
        self.write({"players": {"player_label": '"><img src=x>'}})
        self.assertNotIn("<img", self.cards(P.get()["data"])["plays"])


if __name__ == "__main__":
    unittest.main()
