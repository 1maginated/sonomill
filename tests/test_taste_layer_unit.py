r"""The taste layer (taste_layer\ engine, merged from prototypes/taste-layer on 30 Nov 2026). These are the prototype's 25
tests, ported to unittest, on its synthetic library: nothing here reads the real library, plays or database.
    python -m unittest tests.test_taste_layer_unit -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from taste_layer import Event, TasteConfig, Track, UserState, load_config, run_nightly  # noqa: E402
from taste_layer.models import classify, decay  # noqa: E402
from taste_layer.synthetic import BASE_MIX, START, Listener, baseline, make_library, morning  # noqa: E402

CFG = TasteConfig()
_LIB = {}


def lib():
    if "lib" not in _LIB:
        _LIB["lib"] = make_library()
    return _LIB["lib"]


def jpop_day():
    if "jpop" not in _LIB:
        L = Listener(lib(), seed=1)
        baseline(L, 90)
        L.play_day(90, {"j-pop": 1.0}, 60, pool_size=15)
        baseline(L, 12, start_day=91)
        _LIB["jpop"] = L
    return _LIB["jpop"]


def run_series(events, library, days, cfg=CFG):
    state, out = None, {}
    for d in days:
        r = run_nightly(events, library, morning(d), state, cfg)
        state, out[d] = r.state, r
    return out


class WeightsAndConfig(unittest.TestCase):
    def test_decay_halves_at_half_life(self):
        self.assertEqual(decay(0, 2), 1.0)
        self.assertAlmostEqual(decay(2, 2), 0.5)
        self.assertAlmostEqual(decay(180, 90), 0.25)
        self.assertEqual(decay(-1, 2), 1.0)          # clock skew never boosts a play

    def test_classify(self):
        cases = [(Event("t", 0, "play", 10), "skip", -0.5), (Event("t", 0, "play", 29.9), "skip", -0.5),
                 (Event("t", 0, "play", 100), "partial", 0.3), (Event("t", 0, "play", 160), "full", 1.0),
                 (Event("t", 0, "play", None), "full", 1.0), (Event("t", 0, "like"), "like", 3.0),
                 (Event("t", 0, "ban"), "ban", -5.0)]
        for ev, label, w in cases:
            with self.subTest(ev=ev):
                self.assertEqual(classify(ev, Track("t", "a", duration_s=200), CFG), (label, w))

    def test_unknown_event_kind_rejected(self):
        with self.assertRaises(ValueError):
            classify(Event("t", 0, "teleport"), Track("t", "a"), CFG)

    def test_tuning_file_matches_defaults(self):
        self.assertEqual(load_config(ROOT / "taste_layer" / "tuning.toml"), TasteConfig())

    def test_tuning_override_and_validation(self):
        p = Path(tempfile.mkdtemp(prefix="taste-")) / "t.toml"
        p.write_text("[memories]\nshort_half_life_days = 3.0\n")
        self.assertEqual(load_config(p).short_half_life_days, 3.0)
        p.write_text("shrot_weight = 0.2\n")
        with self.assertRaisesRegex(ValueError, "Unknown"):
            load_config(p)
        with self.assertRaises(ValueError):
            TasteConfig(short_weight=1.5)
        with self.assertRaises(ValueError):
            TasteConfig(short_half_life_days=100)


class Scenarios(unittest.TestCase):
    def test_jpop_day_gets_rotation_mix_next_morning(self):
        r = run_nightly(jpop_day().events, lib(), morning(91))
        j = r.cluster("j-pop")
        self.assertTrue(j.is_burst and j.rotation_slot and not j.permanent)
        self.assertTrue(0.08 <= j.blended <= 0.25, "noticeable but not a takeover")
        self.assertLess(j.long_share, 0.05)
        self.assertEqual((r.mixes[0].kind, r.mixes[0].label), ("rotation", "j-pop"))
        self.assertEqual(r.clusters[0].label, "rock")
        self.assertGreater(r.clusters[0].blended, 2 * j.blended)
        fam = sum(t.familiar for t in r.mixes[0].tracks)
        self.assertTrue(0 < fam < len(r.mixes[0].tracks), "rotation mix mixes played and new tracks")

    def test_rotation_slot_ends_after_interest_fades(self):
        res = run_series(jpop_day().events, lib(), range(91, 103))
        slot_days = [d for d, r in res.items() if r.cluster("j-pop").rotation_slot]
        self.assertEqual(slot_days[0], 91)
        self.assertEqual(slot_days, list(range(91, slot_days[-1] + 1)), "no gaps")
        self.assertLessEqual(slot_days[-1], 91 + 3 + 2 + CFG.burst_slot_days)
        self.assertFalse(any(m.label == "j-pop" for m in res[102].mixes))

    def test_sustained_interest_becomes_permanent_without_gap(self):
        L = Listener(lib(), seed=2)
        baseline(L, 90)
        L.play_day(90, {"j-pop": 1.0}, 60, pool_size=15)
        for d in range(91, 121):
            L.play_day(d, BASE_MIX, 30)
            L.play_day(d, {"j-pop": 1.0}, 8, pool_size=25)
        res = run_series(L.events, lib(), range(91, 121))
        kinds = [[m.kind for m in r.mixes if m.label == "j-pop"] for r in res.values()]
        self.assertTrue(all(len(k) == 1 for k in kinds), "exactly one J-pop mix every morning, never two")
        self.assertEqual((kinds[0], kinds[-1]), (["rotation"], ["daily"]))

    def test_one_off_play_does_not_take_over(self):
        L = Listener(lib(), seed=3)
        baseline(L, 90)
        L.play_track(60, "polka-000")
        r = run_nightly(L.events, lib(), morning(61))
        p = r.cluster("polka")
        self.assertFalse(p.is_burst or p.rotation_slot)
        self.assertLess(p.blended, 0.01)
        self.assertTrue(all(m.label != "polka" for m in r.mixes))

    def test_skipped_binge_is_not_a_burst(self):
        L = Listener(lib(), seed=4)
        baseline(L, 90)
        L.play_day(90, {"hyperpop": 1.0}, 60, pool_size=30, skip_rate=0.7)
        r = run_nightly(L.events, lib(), morning(91))
        h = r.cluster("hyperpop")
        self.assertFalse(h.is_burst)
        self.assertTrue(any("skip rate" in why for why in h.burst_reasons))
        self.assertTrue(all(m.label != "hyperpop" for m in r.mixes))

    def test_slow_drift_gets_daily_mix_without_burst(self):
        L = Listener(lib(), seed=5)
        for d in range(120):
            j = 0.4 * d / 119
            L.play_day(d, {"rock": 0.45 - j, "hip-hop": 0.35, "electronic": 0.20, "jazz": j}, 30)
        res = run_series(L.events, lib(), range(5, 121, 5))
        self.assertFalse(any(r.cluster("jazz") and r.cluster("jazz").is_burst for r in res.values()))
        self.assertTrue(any(m.label == "jazz" and m.kind == "daily" for m in res[120].mixes))
        self.assertGreater(res[120].cluster("jazz").blended, res[30].cluster("jazz").blended)


class MixSafety(unittest.TestCase):
    def test_mix_rules_artist_cap_no_dupes_no_bans(self):
        events = list(jpop_day().events)
        favourite = max((e for e in events if e.track_id.startswith("rock")), key=lambda e: e.ts).track_id
        events.append(Event(favourite, morning(91) - 60, "ban"))
        r = run_nightly(events, lib(), morning(91))
        seen = set()
        for m in r.mixes:
            ids = [t.track_id for t in m.tracks]
            self.assertEqual(len(ids), len(set(ids)), "no duplicates inside a mix")
            self.assertFalse(set(ids) & seen, "no track in two mixes")
            seen |= set(ids)
            counts = {}
            for t in m.tracks:
                counts[t.artist] = counts.get(t.artist, 0) + 1
            self.assertLessEqual(max(counts.values()), CFG.max_per_artist)
            self.assertLessEqual(len(m.tracks), CFG.mix_length)
        self.assertNotIn(favourite, seen, "banned track never appears")

    def test_heavily_skipped_track_is_dropped(self):
        L = Listener(lib(), seed=6)
        baseline(L, 30)
        for k in range(6):
            L.events.append(Event("rock-001", START + 29 * 86400 + k * 600, "play", 5))
        r = run_nightly(L.events, lib(), morning(30))
        self.assertTrue(all(t.track_id != "rock-001" for m in r.mixes for t in m.tracks if t.familiar))


class Robustness(unittest.TestCase):
    def test_future_events_are_ignored(self):
        ev = jpop_day().events
        before = run_nightly([e for e in ev if e.ts <= morning(80)], lib(), morning(80))
        self.assertEqual(before.to_dict(), run_nightly(ev, lib(), morning(80)).to_dict())

    def test_deterministic_and_state_round_trips(self):
        ev = jpop_day().events
        a = run_nightly(ev, lib(), morning(91))
        self.assertEqual(a.to_dict(), run_nightly(ev, lib(), morning(91)).to_dict())
        restored = UserState.from_json(a.state.to_json())
        self.assertEqual(run_nightly(ev, lib(), morning(92), restored).to_dict(),
                         run_nightly(ev, lib(), morning(92), a.state).to_dict())

    def test_cluster_ids_stable_across_nights(self):
        res = run_series(jpop_day().events, lib(), range(88, 95))
        ids = {d: {c.label: c.cluster_id for c in r.clusters} for d, r in res.items()}
        self.assertEqual(len({v["rock"] for v in ids.values()}), 1)

    def test_genre_fallback_without_embeddings(self):
        library = make_library(with_embeddings=False)
        L = Listener(library, seed=1)
        baseline(L, 90)
        L.play_day(90, {"j-pop": 1.0}, 60, pool_size=15)
        r = run_nightly(L.events, library, morning(91))
        self.assertIsNone(r.taste_vector)
        self.assertTrue(r.cluster("j-pop").rotation_slot)
        self.assertEqual(r.mixes[0].label, "j-pop")
        self.assertTrue(any(not t.familiar for t in r.mixes[0].tracks), "new tracks found by genre")

    def test_empty_history_and_unknown_tracks(self):
        r = run_nightly([], lib(), morning(1))
        self.assertEqual((r.clusters, r.mixes), ([], []))
        self.assertEqual(run_nightly([Event("deleted-track", START, "play", 200)], lib(), morning(1)).mixes, [])

    def test_tag_weights_sum_to_one(self):
        r = run_nightly(jpop_day().events, lib(), morning(91))
        self.assertAlmostEqual(sum(r.tag_weights.values()), 1.0)
        self.assertEqual(list(r.tag_weights)[0], "rock")

    def test_state_is_json_safe_with_numpy(self):
        r = run_nightly(jpop_day().events, lib(), morning(91))
        restored = UserState.from_json(r.state.to_json())
        self.assertEqual(set(restored.centroids), set(r.state.centroids))
        self.assertIsInstance(next(iter(restored.centroids.values()))[0], float)


if __name__ == "__main__":
    unittest.main()
