r"""The station's picks and the score that decides about its rule (roadmap 79d, 30 Dec 2026). Made-up songs, sound and plays.
    python -m unittest tests.test_station -v
"""
import json
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sonomill.audio import similar_service  # noqa: E402
from sonomill.mixes import station as T, station_score as R  # noqa: E402

NOW = datetime(2026, 12, 20, 12).timestamp()
H, DAY = 3600, 86400
KINDS = ("House", "Jazz", "Ambient", "Drill")
N = 240


def library(n=N, sound=True, genres=True, artists=None, seed=1, **kw):
    """n songs in four kinds that sound alike within a kind; three songs by each artist."""
    rng = np.random.default_rng(seed)
    vec = rng.normal(size=(n, 24)) + 2.5 * rng.normal(size=(4, 24))[np.arange(n) % 4]
    vec -= vec.mean(0)
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    keys = ["s%03d" % i for i in range(n)]
    return T.Songs(keys, vec.astype(np.float32) if sound else None, artists=(np.arange(n) // 12) * 4 + np.arange(n) % 4 if artists is None else artists,
                   genres={k: [KINDS[i % 4]] for i, k in enumerate(keys)} if genres else None, **kw)


def listener(songs, familiar=40, now=NOW):
    """The first `familiar` songs finished every ten days, last five to nine days ago."""
    plays = [(now - DAY * (5 + i % 5 + 10 * k), songs.keys[i]) for i in range(familiar) for k in range(4)]
    return T.History(songs, plays).at(now)


def play(key, end="finished", listened=200, length=200, **kw):
    return dict(id=key, end=end, listened=listened, length=length, **kw)


def skip(key, listened=5):
    return play(key, "next", listened)


def kind(songs, key):
    return songs.group_names[songs.group[songs.pos[key]]]


class HardRules(unittest.TestCase):
    def may(self, songs, taste, plays=(), queue=(), blocked=()):
        ok = T.allowed(songs, taste, T.Session(songs, list(plays), (), queue), blocked)
        return {k for k, x in zip(songs.keys, ok) if x}

    def test_not_for_me_and_video_mixes_never_play(self):
        songs = library(videos={"s005"})
        got = self.may(songs, listener(songs, 0), blocked={"s004", "gone"})
        self.assertEqual(set(songs.keys) - got, {"s004", "s005"})

    def test_a_song_rests_for_half_its_usual_gap(self):
        songs = library()
        every = lambda key, days, last: [(NOW - last * H - d * DAY, key) for d in days]  # noqa: E731
        plays = (every("s000", (0, 1, 2, 3), 19) + every("s001", (0, 1, 2, 3), 21)              # daily: 20 hours at least
                 + every("s002", (0, 10, 20), 4 * 24) + every("s003", (0, 10, 20), 6 * 24)      # every ten days: five days
                 + every("s004", (0, 60, 120), 13 * 24) + every("s005", (0, 60, 120), 15 * 24)  # seldom: two weeks at most
                 + every("s006", (0,), 71) + every("s007", (0,), 73))                           # played once: three days
        got = self.may(songs, T.History(songs, plays).at(NOW))
        self.assertEqual([k for k in songs.keys[:8] if k in got], ["s001", "s003", "s005", "s007"])

    def test_other_versions_rest_too_and_one_version_plays_in_a_session(self):
        songs = library(families=[0, 0, 1, 1] + [-1] * (N - 4))
        taste = T.History(songs, [(NOW - H, "s000")]).at(NOW)
        got = self.may(songs, taste, [play("s002")])
        self.assertFalse(got & {"s000", "s001", "s002", "s003"})

    def test_a_song_skipped_at_once_stays_away_for_a_week(self):
        songs = library()
        gone = lambda days, b=0: {"t": NOW - days * DAY, "id": "s000", "outcome": "skipped", "bin": b}  # noqa: E731
        may = lambda e, plays=(): "s000" in self.may(songs, T.History(songs, plays, [e]).at(NOW))  # noqa: E731
        self.assertFalse(may(gone(6)))
        self.assertTrue(may(gone(8)))
        self.assertTrue(may(gone(6, 3)))                                        # left after more than half
        self.assertTrue(may(gone(6), [(NOW - 4 * DAY, "s000")]))                # finished since

    def test_artists_and_albums_keep_their_distance(self):
        songs = library(artists=np.arange(N) // 3, albums=np.arange(N) // 6)
        taste = listener(songs, 0)
        far = [songs.keys[30 + 6 * i] for i in range(20)]
        self.assertFalse(self.may(songs, taste, [play("s000")]) & {"s001", "s002", "s003", "s005"})     # 3 and 5: the same album
        eight = [play("s000")] + [play(k) for k in far[:8]]
        self.assertFalse(self.may(songs, taste, eight) & {"s001", "s003"})                              # the album still waits
        later = [play("s000")] + [play(k) for k in far[:15]]
        self.assertTrue({"s001", "s003"} <= self.may(songs, taste, later))
        self.assertNotIn("s002", self.may(songs, taste, later + [play("s001")] + [play(k) for k in far[15:20]]))   # twice in 20

    def test_in_a_small_library_the_rules_give_way_but_not_for_me_does_not(self):
        songs = library(n=8, artists=[0] * 8)
        got = self.may(songs, listener(songs, 0), [play("s000")], blocked={"s001"})
        self.assertEqual(got, set(songs.keys) - {"s000", "s001"})

    def test_the_queue_counts_as_heard(self):
        songs = library()
        self.assertFalse(self.may(songs, listener(songs, 0), queue=["s000"]) & {"s000", "s004"})


class Picks(unittest.TestCase):
    def more(self, songs, taste, plays=(), n=5, seed=3, **kw):
        kw.setdefault("rule", ("recipe", True))
        kw.setdefault("trial", False)
        return T.more(songs, taste, list(plays), kw.pop("queue", ()), n, np.random.default_rng(seed), **kw)

    def run_on(self, songs, taste, react, count=40, start=(), **kw):
        """Listen to `count` picks; react(key) says how each ends."""
        plays = []
        for n in range(count):
            got = self.more(songs, taste, plays, 1, seed=n, start=start, **kw)["picks"]
            if not got:
                break
            plays.append(dict(react(got[0]["id"]), pool=got[0]["pool"]))
        return plays

    def test_it_follows_what_was_finished_and_not_what_was_skipped(self):
        songs = library()
        taste = listener(songs, 0)
        for rule in (("recipe", True), ("near", True)):
            plays = [play("s001"), skip("s002"), play("s005"), skip("s010")]
            got = [kind(songs, p["id"]) for s in range(20) for p in self.more(songs, T.History(songs, [(NOW - 40 * DAY, k) for k in songs.keys[100:140]]).at(NOW),
                                                                              plays, 1, seed=s, rule=rule)["picks"]]
            self.assertGreaterEqual(got.count("Jazz"), 19, rule)
        self.assertTrue(taste.is_new)

    def test_one_skip_changes_little_and_three_change_the_direction(self):
        songs, taste = library(), listener(library(), 120)
        base = [play("s121"), play("s125")]                                                 # jazz
        after = lambda k: Counter(kind(songs, self.more(songs, taste, base + [skip(s) for s in ("s201", "s213", "s225")[:k]], 1, seed=s)["picks"][0]["id"])  # noqa: E731
                                  for s in range(30))
        self.assertGreater(after(0)["Jazz"], 25)
        self.assertEqual(after(3)["Jazz"], 0)
        self.assertGreater(len(after(3)), 1)

    def test_a_late_skip_an_error_and_another_choice_say_nothing(self):
        songs = library()
        for p in (skip("s002", 150), play("s002", "error", 0), play("s002", "chosen", 3), play("s002", "closed", 3)):
            s = T.Session(songs, [play("s001"), p])
            self.assertEqual((s.streak, s.away), (0, []), p)
        self.assertEqual(T.Session(songs, [skip("s001"), skip("s002"), play("s003", "next", 170)]).streak, 0)      # heard 85%: finished
        self.assertEqual([w for _i, w in T.Session(songs, [skip("s001", 5), skip("s002", 20), skip("s003", 60)]).away], [0.9, 0.7, 0.4])

    def test_six_skips_ask_instead_of_guessing(self):
        songs, taste = library(), listener(library(), 120)
        got = self.more(songs, taste, [skip(songs.keys[i]) for i in range(6)])
        self.assertEqual(got["picks"], [])
        self.assertEqual(sorted(kind(songs, k) for k in got["ask"]), sorted(KINDS))
        self.assertTrue(self.more(songs, taste, [skip(songs.keys[i]) for i in range(6)] + [play("s100")])["picks"])

    def test_the_share_of_familiar_songs(self):
        songs, taste = library(480), listener(library(480), 200)
        for share, want in (("favourites", (0.8, 1)), ("balanced", (0.65, 0.85)), ("explore", (0.3, 0.5))):
            plays = self.run_on(songs, taste, play, 40, share=share)
            self.assertEqual(len(plays), 40)
            have = np.mean([taste.familiar[songs.pos[p["id"]]] for p in plays])
            self.assertTrue(want[0] <= have <= want[1], (share, have))

    def test_every_eighth_song_is_another_taste(self):
        songs, taste = library(480), listener(library(480), 200)
        plays = self.run_on(songs, taste, play, 8, start=["s201"])
        self.assertEqual([p["pool"] for p in plays].count("step"), 1)
        self.assertEqual(plays[7]["pool"], "step")
        self.assertNotIn(kind(songs, plays[7]["id"]), {kind(songs, p["id"]) for p in plays[:7]})

    def test_more_like_this_steers_the_next_ten(self):
        songs = library()
        s = T.Session(songs, [play("s001", more=True)] + [play(songs.keys[i]) for i in range(20, 29)])
        self.assertIn((1, T.MORE), s.guides)
        self.assertNotIn((1, T.MORE), T.Session(songs, [play("s001", more=True)] + [play(songs.keys[i]) for i in range(20, 30)]).guides)

    def test_the_queue_is_filled_not_changed(self):
        songs, taste = library(), listener(library(), 120)
        got = self.more(songs, taste, [play("s121")], 5, queue=["s200", "s201"])["picks"]
        self.assertEqual(len(got), 3)
        self.assertEqual(len({p["id"] for p in got} | {"s200", "s201", "s121"}), 6)
        self.assertEqual(self.more(songs, taste, [], 2, queue=["s200", "s201"])["picks"], [])

    def test_the_saved_chance_is_the_real_one(self):
        songs, taste = library(), listener(library(), 120)
        for rule in (("recipe", True), ("near", False), ("random", False)):
            seen, said = Counter(), {}
            for s in range(3000):
                p = self.more(songs, taste, [play("s121")], 1, seed=s, rule=rule)["picks"][0]
                seen[p["id"]] += 1
                said[p["id"]] = p["chance"]
            top, n = seen.most_common(1)[0]
            self.assertAlmostEqual(n / 3000, said[top], delta=0.03)

    def test_the_plain_picker_takes_every_fifth_turn_only_beside_the_recipe(self):
        songs, taste = library(), listener(library(), 120)
        by = lambda **kw: [p["by"] for p in self.more(songs, taste, [], 5, trial=True, **kw)["picks"]]  # noqa: E731
        self.assertEqual(by(), ["recipe"] * 4 + ["plain"])
        self.assertEqual(by(rule=("near", True)), ["near"] * 5)

    def test_reasons_are_true(self):
        songs, taste = library(), listener(library(), 120)
        for p in self.more(songs, taste, [play("s121")], 12)["picks"]:
            why, i = p["why"], songs.pos[p["id"]]
            if not why:
                continue
            if why["kind"] == "like":
                self.assertEqual((why["song"], why["finished"]), ("s121", True))
                self.assertGreaterEqual(songs.like(121)[i], 0.4)
            elif why["kind"] == "habit":
                self.assertEqual(why["days"], 10)
            elif why["kind"] == "unplayed":
                self.assertEqual(taste.count[i], 0)
            else:
                self.assertEqual(why["genre"], kind(songs, p["id"]))

    def test_no_reason_names_the_song_itself_or_another_version_of_it(self):
        songs = library(families=[0, 0] + [-1] * (N - 2))
        taste, own = listener(songs, 0), 0
        for seed in range(150):                                                 # the song a station starts from may play in it too
            p = self.more(songs, taste, n=1, seed=seed, start=["s000"])["picks"][0]
            own += p["id"] in ("s000", "s001")
            if (p["why"] or {}).get("kind") == "like":
                self.assertEqual(p["why"]["song"], "s000")
                self.assertNotIn(p["id"], ("s000", "s001"))
        self.assertGreater(own, 3)

    def test_a_new_listener_hears_every_kind_until_something_is_finished(self):
        songs = library()
        taste = T.History(songs, []).at(NOW)
        plays = self.run_on(songs, taste, lambda k: play(k, "chosen", 1), 4)
        self.assertEqual({kind(songs, p["id"]) for p in plays}, set(KINDS))
        self.assertEqual(sorted(kind(songs, k) for k in T.starts(songs, taste, 4, np.random.default_rng(1))), sorted(KINDS))

    def test_without_sound_or_genres_it_still_plays(self):
        for kw in (dict(sound=False), dict(sound=False, genres=False), dict(genres=False)):
            songs = library(**kw)
            for familiar in (0, 120):
                plays = self.run_on(songs, listener(songs, familiar), play, 20, start=["s000"])
                self.assertEqual(len({p["id"] for p in plays}), 20)
            self.assertEqual(len(set(T.starts(songs, listener(songs, 0), 4, np.random.default_rng(1)))), 4)

    def test_genres_stand_in_for_sound(self):
        songs = library(sound=False)
        got = self.more(songs, listener(songs, 0), [play("s001")], 1)["picks"][0]
        self.assertEqual(kind(songs, got["id"]), "Jazz")

    def test_an_empty_library_and_songs_that_are_gone(self):
        songs = T.Songs([])
        self.assertEqual(self.more(songs, T.History(songs, [(1, "x")]).at(NOW), [play("x")], 5), {"picks": [], "ask": []})
        songs = library()
        self.assertEqual(len(self.more(songs, listener(songs, 0), [play("gone")], 5, start=["gone"], queue=["gone too"])["picks"]), 4)


class FromTheServer(unittest.TestCase):
    def test_only_the_songs_of_one_library_and_versions_belong_together(self):
        rows = {"n1": ("a", 1, "al", "ar1", "night drive", "kordhell"), "n2": ("b", 1, "al", "ar1", "night drive (slowed)", "kordhell"),
                "n3": ("c", 1, "", "", "other song", "[unknown artist]"), "n4": ("d", 2, "", "ar1", "theirs", "kordhell")}
        snap = similar_service.Snapshot(["b", "d"], np.eye(2), {"b": 120}, rows, genres={"a": ["House"]})
        songs = T.Songs.of(snap, 1, {"c"})
        self.assertEqual(songs.keys, ["a", "b", "c"])
        self.assertEqual(songs.row.tolist(), [-1, 0, -1])
        self.assertEqual(songs.families[0], songs.families[1])
        self.assertNotEqual(songs.families[0], songs.families[2])
        self.assertEqual((songs.artists[0] == songs.artists[1], songs.artists[2]), (True, -1))
        self.assertEqual(songs.video.tolist(), [False, False, True])


def evenings(songs, moods, days=30, seed=5):
    """A listener who stays with one kind per evening and skips the others (moods), or finishes and skips whatever comes."""
    rng, plays, events = np.random.default_rng(seed), [], []
    first = NOW - days * DAY
    for d in range(days):
        mood = int(rng.integers(4))
        for n, i in enumerate(rng.permutation(len(songs.keys))[:16].tolist()):
            t = first + d * DAY + n * 200
            fits = i % 4 == mood if moods else rng.random() < 0.5
            if n < 3 and moods:                                                 # the evening starts with songs of the mood
                i, fits = i - i % 4 + mood, True
            events.append({"t": t, "id": songs.keys[i], "outcome": "completed" if fits else "skipped", "bin": None if fits else 0})
            if fits:
                plays.append((t, songs.keys[i]))
    return plays, events


class Score(unittest.TestCase):
    def test_a_listener_who_follows_a_mood(self):
        songs = library(sound=True)
        r = R.measure(songs, *evenings(songs, True, 40), 60, NOW + 1)
        by = {tuple(x["rule"]): x for x in r["scores"]}
        self.assertGreater(by[("near", False)]["next"][0], 70)
        self.assertGreater(by[("recipe", False)]["skips"][0], 70)
        self.assertAlmostEqual(by[("random", False)]["next"][0], 50, delta=0.5)
        self.assertIn("The station's rule:", R.words(r))

    def test_a_listener_who_follows_nothing_gets_a_simple_rule(self):
        songs = library()
        r = R.measure(songs, *evenings(songs, False, 60), 60, NOW + 1)
        self.assertGreaterEqual(r["scores"][0]["pairs"], 200)
        self.assertNotEqual(r["rule"][0], "recipe")

    def test_the_recipe_has_to_win_both_ways(self):
        day = lambda place, skipped: [(d, d, p, done) for d in range(60) for p, done in ((place, True),) * 5 + ((skipped, False),)]  # noqa: E731
        rows = {r: day(0.5, 0.5) for r in R.TRIES}
        rows[("recipe", True)] = day(0.3, 0.6)
        self.assertEqual(R.decide(rows, N)[0], ("recipe", True))
        rows[("recipe", True)] = day(0.3, 0.2)                                  # finds what is finished, and what is skipped even more
        self.assertEqual(R.decide(rows, N)[0], T.DEFAULT)
        rows[("often", False)], rows[("recipe", True)] = day(0.2, 0.6), day(0.3, 0.6)
        self.assertEqual(R.decide(rows, N)[0], ("often", False))
        self.assertEqual(R.decide({r: x[:60] for r, x in rows.items()}, N)[:2], (T.DEFAULT, "too few songs to tell"))

    def test_what_is_left_out(self):
        songs = library(albums=[0, 0] + [-1] * (N - 2))
        ev = lambda t, k: {"t": NOW + t, "id": k, "outcome": "completed"}  # noqa: E731
        events = [ev(0, "s000"), ev(200, "s001"), ev(400, "s050"), ev(600, "s060"), ev(800, "s050")]
        rows, left = R.replay(songs, [(e["t"], e["id"]) for e in events], events, 5, NOW + 900, made=[(date.fromtimestamp(NOW), {"s060"})])
        self.assertEqual(left, {"mix": 1, "album": 1, "rested": 1})             # s050 again: it had just played
        self.assertEqual({len(x) for x in rows.values()}, {2})

    def test_a_song_is_judged_from_what_came_before_it(self):
        songs, seen, real = library(), [], T.History.at
        plays, events = evenings(songs, True, 3)
        with mock.patch.object(T.History, "at", autospec=True, side_effect=lambda self, now, *a: seen.append(now) or real(self, now, *a)):
            R.replay(songs, plays, events, 60, NOW + 1)
        self.assertEqual(seen, [e["t"] for e in events])

    def test_nothing_played(self):
        r = R.measure(library(), [], [], 60, NOW)
        self.assertEqual(tuple(r["rule"]), T.DEFAULT)
        self.assertIn("Nothing to score", R.words(r))

    def test_the_saved_rule(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(R, "_file", lambda uid: Path(d) / R.FILE):
            self.assertEqual(R.chosen("u1"), T.DEFAULT)
            for text, want in ((json.dumps({"rule": ["recipe", True]}), ("recipe", True)), ('{"rule": ["magic", true]}', T.DEFAULT),
                               ('{"rule": "near"}', T.DEFAULT), ("[]", T.DEFAULT), ("{", T.DEFAULT)):
                (Path(d) / R.FILE).write_text(text, encoding="utf-8")
                self.assertEqual(R.chosen("u1"), want, text)


if __name__ == "__main__":
    unittest.main()
