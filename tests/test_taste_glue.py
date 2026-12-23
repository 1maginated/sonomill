r"""Sonomill glue for the taste layer (taste.py, and its hooks in radio.py and curator.py; 30 Nov 2026, section B).
Made-up events and vectors in a temporary folder only: nothing here reads the live digest, plays, database or config.
    python -m unittest tests.test_taste_glue -v
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.listening import taste  # noqa: E402
from taste_layer import Event, TasteConfig, Track, run_nightly  # noqa: E402

DAY = 86400.0
NOW = 1_800_000_000.0


class _TempConfig(unittest.TestCase):
    """taste.py pointed at a temp config.json, with its settings cache and override cleared."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="taste-"))
        self.cfg = self.tmp / "config.json"
        self._p = mock.patch.object(taste, "CONFIG_FILE", self.cfg)
        self._p.start()
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop("SONO_TASTE_ENABLED", None)
        taste._cache.update(t=-1e9, v=None)
        taste.set_override(None)

    def tearDown(self):
        self._p.stop()
        self._env.stop()
        taste._cache.update(t=-1e9, v=None)
        taste.set_override(None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, block):
        self.cfg.write_text(json.dumps({"nav": "x", "taste": block}), encoding="utf-8")
        taste._cache.update(t=-1e9, v=None)


class Settings(_TempConfig):
    def test_off_by_default_and_without_a_file(self):
        glue, cfg, problems = taste.settings(refresh=True)
        self.assertFalse(glue["enabled"])
        self.assertEqual(problems, [])
        self.assertEqual(cfg.cluster_similarity, taste.SONOMILL_TUNING["cluster_similarity"])
        self.assertIsNone(taste.profile())

    def test_block_sets_switch_glue_and_tuning(self):
        self.write({"_note": "x", "enabled": True, "recommend_weight": 0.25, "short_half_life_days": 3,
                    "cluster_similarity": 0.4})
        glue, cfg, problems = taste.settings(refresh=True)
        self.assertTrue(glue["enabled"] and taste.enabled())
        self.assertEqual(glue["recommend_weight"], 0.25)
        self.assertEqual((cfg.short_half_life_days, cfg.cluster_similarity), (3, 0.4))
        self.assertEqual(problems, [])

    def test_env_wins_over_file(self):
        self.write({"enabled": True})
        os.environ["SONO_TASTE_ENABLED"] = "0"
        self.assertFalse(taste.settings(refresh=True)[0]["enabled"])
        os.environ["SONO_TASTE_ENABLED"] = "on"
        self.write({"enabled": False})
        self.assertTrue(taste.settings(refresh=True)[0]["enabled"])

    def test_bad_values_fall_back_and_are_reported(self):
        self.write({"enabled": "yes", "radio_weight": "lots", "colour": 3, "short_weight": 7})
        glue, cfg, problems = taste.settings(refresh=True)
        self.assertTrue(glue["enabled"])
        self.assertEqual(glue["radio_weight"], taste.DEFAULTS["radio_weight"])
        self.assertEqual(cfg.short_weight, TasteConfig().short_weight)
        self.assertEqual(len(problems), 3, problems)

    def test_profile_needs_switch_and_freshness(self):
        prof = self.tmp / "taste-profile.json"
        prof.write_text(json.dumps({"as_of": time.time() - 3600, "clusters": []}), encoding="utf-8")
        with mock.patch.object(taste, "profile_path", lambda uid=None: prof):
            self.assertIsNone(taste.profile())                     # switch off
            self.write({"enabled": True})
            self.assertIsNotNone(taste.profile())
            prof.write_text(json.dumps({"as_of": time.time() - 40 * 3600}), encoding="utf-8")
            self.assertIsNone(taste.profile(), "older than max_age_hours")
            prof.write_text("not json", encoding="utf-8")
            self.assertIsNone(taste.profile())
        taste.set_override({"as_of": 0, "x": 1})
        self.assertEqual(taste.profile()["x"], 1)
        taste.set_override(False)
        self.assertIsNone(taste.profile())


class Inputs(unittest.TestCase):
    def test_plugin_stops_this_user_skips_only(self):
        rows = [{"received": 100, "user": "me", "ended": {"navidrome_id": "nd1", "position_ms": 12000, "skipped": True}},
                {"received": 200, "user": "me", "ended": {"navidrome_id": "nd2", "position_ms": 200000, "skipped": False}},
                {"received": 300, "user": "other", "ended": {"navidrome_id": "nd1", "position_ms": 5000, "skipped": True}},
                {"received": 400, "user": "me", "ended": {"navidrome_id": "unknown", "position_ms": 5000, "skipped": True}},
                {"received": 500, "user": "me", "kind": "playing_now"}]
        out = taste.plugin_stops(rows, {"nd1": "v1", "nd2": "v2"}, lambda r: r.get("user") == "me")
        self.assertEqual(out, [(100.0, "v1", 12.0)])

    def test_gather_events(self):
        scrobbles = [(NOW - 5 * DAY, "a"), (NOW - 4 * DAY, "b")]
        browser = [(NOW - 3 * DAY, "c")]
        gap = [(NOW - 20 * DAY, "d")]
        stops = [(NOW - DAY + 12, "e", 12.0)]
        judged = [{"t": NOW - DAY, "id": "e", "outcome": "skipped", "listened": 10.0},      # same stop as the plugin's
                  {"t": NOW - 2 * DAY, "id": "f", "outcome": "skipped", "listened": 45.0},
                  {"t": NOW - 2 * DAY, "id": "g", "outcome": "completed", "listened": None},
                  {"t": NOW + DAY, "id": "h", "outcome": "skipped", "listened": 3.0}]           # future: dropped
        stars = {"a": NOW - 10 * DAY, "b": None}
        ev, counts = taste.gather_events(scrobbles, browser, gap, judged, stops, stars, {"z"}, NOW)
        kinds = sorted((e.track_id, e.kind, e.played_s) for e in ev)
        self.assertIn(("e", "play", 12.0), kinds)
        self.assertNotIn(("e", "play", 10.0), kinds, "the plugin's exact stop wins over the judged skip")
        self.assertIn(("f", "play", 45.0), kinds)
        self.assertNotIn("g", {e.track_id for e in ev}, "completed starts are the scrobbles, not counted twice")
        self.assertNotIn("h", {e.track_id for e in ev})
        like_b = next(e for e in ev if e.track_id == "b" and e.kind == "like")
        self.assertAlmostEqual(like_b.ts, NOW - taste.LIKE_AGE_DAYS * DAY)
        self.assertTrue(any(e.track_id == "z" and e.kind == "ban" for e in ev))
        self.assertEqual(counts["judged_skips"], 1)
        self.assertEqual(counts["scrobbles"], 2)
        self.assertEqual([e.ts for e in ev], sorted(e.ts for e in ev))

    def test_gather_uses_the_browser_merge(self):
        merge = mock.Mock(return_value=([(1.0, "a")], 0))
        ev, counts = taste.gather_events([(1.0, "a")], [(2.0, "a")], [], [], [], {}, set(), NOW, merge=merge)
        merge.assert_called_once()
        self.assertEqual(len(ev), 1)
        self.assertEqual(counts["browser_added"], 0)

    def test_parse_star_time(self):
        self.assertEqual(taste._parse_time("2026-11-20 03:04:05.123456+00:00"),
                         taste._parse_time("2026-11-20T03:04:05Z"))
        self.assertIsNone(taste._parse_time(None))
        self.assertIsNone(taste._parse_time("soon"))

    def test_build_tracks(self):
        songs = {"a": {"artist": "A", "title": "t", "genres": ["Phonk", "Gym"], "duration": 180},
                 "b": {"artist": "B", "title": "u", "genres": [], "duration": 0},
                 "m": {"artist": "M", "title": "mix", "genres": ["Mix"], "duration": 3600}}
        tr = taste.build_tracks(songs, ["a", "m"], np.eye(2, dtype=np.float32), skip_ids={"m"})
        self.assertEqual(set(tr), {"a", "b"})
        self.assertEqual((tr["a"].genre, tr["a"].tags), ("Phonk", ("Phonk", "Gym")))
        self.assertIsNone(tr["b"].embedding)
        self.assertEqual(tr["b"].duration_s, 210.0)


def _vec(*xs, dim=8):
    v = np.zeros(dim)
    v[:len(xs)] = xs
    return v / np.linalg.norm(v)


class Readers(unittest.TestCase):
    PROF = {"clusters": [{"cluster_id": "c1", "label": "Rock", "blended": 0.6, "rotation_slot": False},
                         {"cluster_id": "c2", "label": "Jazz", "blended": 0.2, "rotation_slot": True},
                         {"cluster_id": "c3", "label": "Old", "blended": 0.0}],
            "centroids": {"c1": list(_vec(1)), "c2": list(_vec(0, 1)), "c3": list(_vec(0, 0, 1))},
            "tracks": {"r1": ["c1", 0.5, 2.0], "j1": ["c2", 1.0, 0.2], "s1": ["c1", -1.0, 0.3]},
            "mixes": [{"kind": "daily", "cluster_id": "c1"}, {"kind": "rotation", "cluster_id": "c2"}]}

    def test_fit_scores(self):
        ids = ["rock", "jazz", "between", "other"]
        M = np.stack([_vec(1), _vec(0, 1), _vec(1, 1), _vec(0, 0, 0, 1)])
        fit, best = taste.fit_scores(self.PROF, ids, M, floor=0.2)
        self.assertEqual(fit["rock"], 1.0)
        self.assertEqual(fit["other"], 0.0)
        self.assertGreater(fit["rock"], fit["jazz"])
        self.assertEqual(best["rock"], "c1")
        self.assertEqual(best["jazz"], "c2")
        self.assertNotIn("other", best)
        self.assertEqual(taste.fit_scores({"clusters": []}, ids, M), ({}, {}))

    def test_seed_factor(self):
        self.assertEqual(taste.seed_factor(self.PROF, "s1", 0.4), 0.0, "mostly skipped: dropped")
        self.assertEqual(taste.seed_factor(self.PROF, "nobody", 0.4), 1.0)
        self.assertAlmostEqual(taste.seed_factor(self.PROF, "r1", 0.4), 1.0)
        self.assertAlmostEqual(taste.seed_factor(self.PROF, "j1", 0.4), 0.6 + 0.4 * 0.2 / 0.6)
        self.assertEqual(taste.seed_factor(self.PROF, "j1", 0.0), 1.0)

    def test_rotation_mixes(self):
        self.assertEqual([m["cluster_id"] for m in taste.rotation_mixes(self.PROF)], ["c2"])
        self.assertEqual(taste.rotation_mixes(None), [])

    def test_cluster_labels(self):
        tracks = {"a": Track("a", "x", tags=("Phonk",)), "b": Track("b", "x", tags=("Phonk", "Gym")),
                  "a2": Track("a2", "x", tags=("Phonk",)), "c2": Track("c2", "x", tags=("Phonk",)),
                  "c": Track("c", "x", tags=("Phonk",)), "d": Track("d", "x", tags=("Pop",)),
                  "e": Track("e", "x", tags=("Rock",)), "f": Track("f", "x", genre="", tags=())}
        assign = {"a": "c1", "b": "c1", "c": "c2", "d": "c3", "e": "c3", "f": "c4"}
        self.assertEqual(taste.cluster_labels(assign, tracks),
                         {"c1": "Phonk / Gym", "c2": "Phonk", "c3": "Pop / Rock", "c4": "Mixed"})
        assign = {"a": "c1", "a2": "c1", "b": "c1", "c": "c2", "c2": "c2"}
        self.assertEqual(taste.cluster_labels(assign, tracks), {"c1": "Phonk", "c2": "Phonk 2"})


class Profile(unittest.TestCase):
    def test_to_profile_is_json_and_readable(self):
        from taste_layer.synthetic import Listener, baseline, make_library, morning
        lib = make_library()
        L = Listener(lib, seed=1)
        baseline(L, 90)
        L.play_day(90, {"j-pop": 1.0}, 60, pool_size=15)
        r = run_nightly(L.events, lib, morning(91))
        p = taste.to_profile(r, TasteConfig(), dict(taste.DEFAULTS), {"scrobbles": 1}, "u1", lib)
        p = json.loads(json.dumps(p))
        self.assertTrue(any(c["rotation_slot"] for c in p["clusters"]))
        self.assertEqual(p["mixes"][0]["kind"], "rotation")
        self.assertTrue(p["mixes"][0]["name"].startswith("New in your rotation: "))
        self.assertEqual(set(p["tracks"]), set(r.assign))
        self.assertIn("New in your rotation", taste.render(p))
        ids = list(lib)
        M = np.stack([np.asarray(lib[t].embedding) for t in ids])
        fit, _best = taste.fit_scores(p, ids, M)
        rock = np.mean([fit[t] for t in ids if t.startswith("rock")])
        polka = np.mean([fit[t] for t in ids if t.startswith("polka")])
        self.assertGreater(rock, polka, "the long-term favourite fits better than a never-played genre")


class NewSound(unittest.TestCase):
    """A new sound that partly resembles two older clusters (as real CLAP+MERT vectors do) still shows as one burst."""
    def library(self):
        rng = np.random.default_rng(3)
        A, B, C = _vec(1, dim=16), _vec(0, 1, dim=16), _vec(0, 0, 1, dim=16)
        lib = {}

        def add(prefix, centre, n, noise=0.05):
            for i in range(n):
                v = centre + rng.normal(0, noise, 16)
                lib["%s-%02d" % (prefix, i)] = Track("%s-%02d" % (prefix, i), "%s%d" % (prefix, i % 6), tags=(prefix,),
                                                    genre=prefix, embedding=tuple(v / np.linalg.norm(v)))
        add("rock", A, 40)
        add("rap", B, 40)
        add("drill", 0.45 * A + 0.45 * B + 0.77 * C, 20)
        return lib

    def events(self, lib):
        ev = []
        for d in range(60):
            for k in range(20):
                ev.append(Event("%s-%02d" % ("rock" if k % 2 else "rap", (d + k) % 40), NOW - (60 - d) * DAY + k * 600, "play"))
        for k in range(40):
            ev.append(Event("drill-%02d" % (k % 10), NOW - 20 * 3600 + k * 240, "play"))
        return ev

    def test_new_sound_gets_its_own_cluster_and_slot(self):
        lib = self.library()
        ev = self.events(lib)
        cfg = TasteConfig(cluster_similarity=0.35, new_track_similarity=0.30)
        night_before = run_nightly([e for e in ev if e.ts < NOW - DAY], lib, NOW - DAY, None, cfg)
        r = run_nightly(ev, lib, NOW, night_before.state, cfg)
        drill = {r.assign[t] for t in r.assign if t.startswith("drill")}
        self.assertEqual(len(drill), 1, "the new sound stays together")
        c = next(x for x in r.clusters if x.cluster_id in drill)
        self.assertTrue(c.is_burst, c.burst_reasons)
        self.assertEqual(r.mixes[0].kind, "rotation")

    def test_switching_the_split_off_spreads_it(self):
        lib = self.library()
        ev = self.events(lib)
        cfg = TasteConfig(cluster_similarity=0.35, new_track_similarity=0.30, new_sound_split_similarity=-1.0)
        night_before = run_nightly([e for e in ev if e.ts < NOW - DAY], lib, NOW - DAY, None, cfg)
        r = run_nightly(ev, lib, NOW, night_before.state, cfg)
        self.assertFalse(any(m.kind == "rotation" for m in r.mixes))


class RadioSeeds(_TempConfig):
    def test_seeds_follow_taste_and_drop_skipped(self):
        from sonomill.mixes import radio
        now = NOW
        plays = [(now - 3600 * k, "liked") for k in range(3)] + [(now - 3600 * k, "skipped") for k in range(4)] + \
                [(now - 7200, "x%d" % i) for i in range(5)]
        before, _r, distinct_before = radio.pick_seeds(plays, now)
        self.assertIn("skipped", dict(before))
        taste.set_override({"clusters": [{"cluster_id": "c1", "blended": 0.5}],
                            "tracks": {"skipped": ["c1", -2.0, 0.1], "liked": ["c1", 3.0, 3.0]}})
        after, _r, distinct_after = radio.pick_seeds(plays, now)
        self.assertNotIn("skipped", dict(after))
        self.assertEqual(after[0][0], "liked")
        self.assertEqual(distinct_before, distinct_after, "the history count is not changed by the taste weights")
        taste.set_override(False)
        self.assertEqual(radio.pick_seeds(plays, now)[0], before, "off = exactly the old seeds")


class CuratorRotation(_TempConfig):
    def test_rotation_concept_from_profile(self):
        from sonomill.discovery import curator
        ids = ["s%02d" % i for i in range(20)]
        M = np.eye(20, dtype=np.float32)          # orthogonal: no near-duplicates
        saved = dict(curator.C)
        try:
            curator.C.clear()
            curator.C.update(rows={s: {"skip_penalty": 0.0, "artist": "A%d" % (i % 7)} for i, s in enumerate(ids)},
                             index={s: i for i, s in enumerate(ids)}, matrix=M)
            self.write({"enabled": True})
            taste.set_override({"as_of": time.time(), "clusters": [{"cluster_id": "c9", "label": "Drill / Hip Hop",
                                                                    "short_share": 0.3, "long_share": 0.02, "blended": 0.1}],
                                "mixes": [{"kind": "rotation", "cluster_id": "c9", "label": "Drill / Hip Hop",
                                           "tracks": [[s, True] for s in ids]}]})
            out = curator.gen_rotation()
            self.assertEqual(len(out), 1)
            c = out[0]
            self.assertEqual((c["type"], c["key"]), ("rotation", "rotation:c9"))
            self.assertEqual(c["name"], "New in your rotation (Drill & Hip Hop)")
            self.assertFalse(set(c["name"]) & curator.BAD_CHARS)
            self.assertEqual(len(c["songs"]), 20)
            self.write({"enabled": True, "rotation_playlist": False})
            self.assertEqual(curator.gen_rotation(), [])
            taste.set_override(False)
            self.write({"enabled": True})
            self.assertEqual(curator.gen_rotation(), [])
        finally:
            curator.C.clear()
            curator.C.update(saved)

    def test_rotation_sorts_first_on_the_slate(self):
        from sonomill.discovery import curator
        self.assertIn("rotation", curator.SLOT)
        self.assertIs(curator.GENERATORS[0], curator.gen_rotation)


if __name__ == "__main__":
    unittest.main()
