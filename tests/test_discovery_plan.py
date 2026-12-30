r"""Discovery v2 plan tests (23 Nov 2026, docs/designs/discovery-v2.md, eng review T9-T13). Temporary folders and a mocked
yt-dlp only: no state file, music file, database, YouTube or model is touched.
    python -m unittest tests.test_discovery_plan -v
"""
import datetime as dt, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.discovery import engine as d  # noqa: E402
from sonomill.tags import songid  # noqa: E402
from sonomill.discovery import newsongs, similar  # noqa: E402

NOW = dt.datetime(2026, 11, 30, 3, 5, tzinfo=d.TZ_OFFSET)
COHORT = d.get_cohort(NOW)


def vid(n):
    """An 11-character YouTube-like id."""
    return ("v%010d" % n)[:11]


class FakeYtdlp:
    """Records every yt-dlp argv; answers Mix reads from `mixes` {seed: [(id, dur, channel, title)]} and url/search lookups
    from `lookups` {query: [(id, dur, channel, title)]}. A seed listed in `fail` fails its Mix read."""

    def __init__(self, mixes=None, lookups=None, fail=()):
        self.calls, self.mixes, self.lookups, self.fail = [], mixes or {}, lookups or {}, set(fail)

    def __call__(self, args):
        self.calls.append(list(args))
        target = args[-1]
        if "list=RD" in target:
            seed = target.split("list=RD", 1)[1]
            if seed in self.fail:
                return 1, "ERROR: [youtube:tab] RD%s: This playlist does not exist" % seed
            rows = self.mixes.get(seed, [])
        else:
            rows = self.lookups.get(target, [])
        return 0, "\n".join("%s|%s|%s|%s" % r for r in rows)


class FakeEngine:
    def __init__(self, tracks=None, lib=None):
        self.state = {"tracks": dict(tracks or {}), "cooldown": [], "weeks": {}}
        self._lib = lib if lib is not None else [("Library Artist", "Library Song", None, "FULL PLAYLIST V2/%s.mp3" % vid(999))]
        self.near = None
        self.saved = 0

    def get_library_tracks(self):
        return self._lib

    def save(self):
        self.saved += 1


class PlanCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="disc-plan-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "lib").mkdir()
        for name, value in (("DIGEST_DIR", self.tmp / "digest"), ("CANDIDATES_TSV", self.tmp / "live.tsv"),
                            ("LIBRARY_DIR", self.tmp / "lib"), ("WEEKLY_CAP", 20)):
            p = mock.patch.object(d, name, value)
            p.start()
            self.addCleanup(p.stop)
        (self.tmp / "digest").mkdir()
        for target, kw in ((songid, {"load_library": mock.DEFAULT}), (similar, {"META": self.tmp / "no-meta.jsonl"})):
            p = mock.patch.multiple(target, **kw)
            m = p.start()
            self.addCleanup(p.stop)
            if "load_library" in kw:
                m["load_library"].return_value = []
        p = mock.patch.object(songid, "load_tiers", return_value={}); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(songid, "load_measured", return_value={}); p.start(); self.addCleanup(p.stop)
        for target, name, value in ((newsongs, "heard_before", (set(), [])), (d, "taste_groups", {}), (d, "_browser_songs", [])):
            p = mock.patch.object(target, name, return_value=value); p.start(); self.addCleanup(p.stop)

    def run_plan(self, yt, seeds, engine=None, apply=False):
        engine = engine or FakeEngine()
        with mock.patch.object(d, "run_ytdlp", yt), mock.patch.object(d, "seed_ladder", return_value=seeds), \
             mock.patch("builtins.print"):
            rc = d.plan_week(engine, NOW, COHORT, apply=apply, listen=False)
        return rc, engine


class SeedLadder(PlanCase):
    def test_rungs_in_order_and_at_most_n(self):
        from sonomill.mixes import radio
        with mock.patch.object(radio, "read_plays", return_value=[]), \
             mock.patch.object(radio, "pick_seeds", return_value=([(vid(1), 5.0), ("not-a-youtube-id", 4.0)], set(), 2)), \
             mock.patch.object(d, "_starred_ids", return_value=[vid(2), vid(1)]), \
             mock.patch.object(d, "_playlist_adds", return_value=[vid(3), vid(4), vid(5)]):
            seeds = d.seed_ladder(NOW.timestamp(), n=4)
        self.assertEqual([(s, r) for s, _w, r in seeds], [(vid(1), "plays"), (vid(2), "stars"), (vid(3), "playlist"), (vid(4), "playlist")])

    def test_listener_with_no_plays_seeds_from_playlist_adds(self):
        from sonomill.mixes import radio
        with mock.patch.object(radio, "read_plays", side_effect=RuntimeError("no scrobbles")), \
             mock.patch.object(d, "_starred_ids", return_value=[]), \
             mock.patch.object(d, "_playlist_adds", return_value=[vid(7), vid(8)]), mock.patch("builtins.print"):
            seeds = d.seed_ladder(NOW.timestamp())
        self.assertEqual([s for s, _w, _r in seeds], [vid(7), vid(8)])
        self.assertTrue(all(r == "playlist" for _s, _w, r in seeds))

    def test_empty_ladder_plans_from_fallbacks_without_crashing(self):
        yt = FakeYtdlp(lookups={})
        rc, _eng = self.run_plan(yt, seeds=[])
        self.assertEqual(rc, 0)

    def test_a_short_week_is_filled_with_songs_by_similar_artists(self):
        """22 Dec 2026: from neighbours.py, with no key; one song per similar artist, the next title when one isn't found."""
        class Near:
            def around(self, artist):
                yield "Moth", ["Nowhere", "Far Out"]
                yield "Echo", ["Lamp"]
        eng = FakeEngine(lib=[("Tide", "Blue Hour", None, "FULL PLAYLIST V2/%s.mp3" % vid(999))])
        eng.near = Near()
        yt = FakeYtdlp(lookups={"ytsearch5:Moth Far Out audio": [(vid(1), 200, "Moth - Topic", "Far Out")],
                                "ytsearch5:Echo Lamp audio": [(vid(2), 210, "Echo - Topic", "Lamp")]})
        self.run_plan(yt, seeds=[], engine=eng, apply=True)
        self.assertEqual({(t["artist"], t["title"], t["source"], t["why"]) for t in eng.state["tracks"].values()},
                         {("Moth", "Far Out", "similar", "similar to Tide"), ("Echo", "Lamp", "similar", "similar to Tide")})


class MixRows(unittest.TestCase):
    def test_parsing_keeps_pipes_in_titles_and_skips_the_seed(self):
        seed = vid(1)
        out = "\n".join([f"{seed}|200|Ch|seed itself", "-Fp0aTedjwI|223|Gorillaz - Topic|Feel Good Inc.",
                         f"{vid(2)}|NA|Ch|A | B title", "short|100|Ch|bad id"])
        with mock.patch.object(d, "run_ytdlp", return_value=(0, out)):
            rows, why = d.mix_rows(seed)
        self.assertEqual(why, "")
        self.assertEqual(rows, [("-Fp0aTedjwI", 223.0, "Gorillaz - Topic", "Feel Good Inc."), (vid(2), None, "Ch", "A | B title")])

    def test_failed_read_gives_none_and_a_reason(self):
        with mock.patch.object(d, "run_ytdlp", return_value=(1, "WARNING: x\nERROR: video unavailable")):
            rows, why = d.mix_rows(vid(1))
        self.assertIsNone(rows)
        self.assertIn("video unavailable", why)


class Plan(PlanCase):
    def mix(self, seed, n0, count, channel=None, title="Song %d (Slowed)", dur=180):
        return [(vid(n), dur, channel or "Chan%d" % n, title % n) for n in range(n0, n0 + count)]

    def test_preview_writes_nothing_and_apply_writes(self):
        seeds = [(vid(1), 3.0, "plays")]
        yt = FakeYtdlp(mixes={vid(1): self.mix(vid(1), 100, 3)})
        rc, eng = self.run_plan(yt, seeds, apply=False)
        self.assertEqual((rc, eng.saved, eng.state["tracks"]), (0, 0, {}))
        self.assertEqual(list((self.tmp / "digest").iterdir()), [])
        rc, eng = self.run_plan(yt, seeds, apply=True)
        self.assertEqual(eng.saved, 1)
        self.assertEqual(len(eng.state["tracks"]), 3)
        self.assertTrue((self.tmp / "digest" / f"plan-{COHORT}.tsv").exists())
        self.assertTrue((self.tmp / "digest" / f"plan-{COHORT}-skipped.tsv").exists())

    def test_at_most_three_picks_per_seed(self):
        seeds = [(vid(1), 5.0, "plays"), (vid(2), 1.0, "plays")]
        yt = FakeYtdlp(mixes={vid(1): self.mix(vid(1), 100, 10), vid(2): self.mix(vid(2), 200, 10)})
        _rc, eng = self.run_plan(yt, seeds, apply=True)
        per = {}
        for t in eng.state["tracks"].values():
            per[t["seed"]] = per.get(t["seed"], 0) + 1
        self.assertEqual(per, {vid(1): 3, vid(2): 3})

    def test_not_for_me_lowers_its_seed_and_holds_its_artist(self):
        # 20 Dec 2026 (roadmap 68): a pick from seed 1 the listener dropped last week -> seed 1 gives one pick fewer, and
        # nothing from that pick's artist; a kept pick is passed to the seed ladder.
        told = (NOW - dt.timedelta(days=6)).isoformat()
        engine = FakeEngine(tracks={vid(900): {"status": "removed", "choice": "drop", "decided": told, "seed": vid(1),
                                               "artist": "Chan201", "title": "x"},
                                    vid(901): {"status": "kept", "choice": "keep", "decided": told, "artist": "k", "title": "k"}})
        seeds = [(vid(1), 5.0, "plays"), (vid(2), 1.0, "plays")]
        yt = FakeYtdlp(mixes={vid(1): self.mix(vid(1), 100, 10), vid(2): self.mix(vid(2), 200, 10)})
        with mock.patch.object(d, "run_ytdlp", yt), mock.patch.object(d, "seed_ladder", return_value=seeds) as ladder, \
             mock.patch("builtins.print"):
            d.plan_week(engine, NOW, COHORT, apply=True, listen=False)
        self.assertEqual(ladder.call_args.kwargs.get("kept"), [vid(901)])
        new = [t for k, t in engine.state["tracks"].items() if k not in (vid(900), vid(901))]
        per = {}
        for t in new:
            per[t["seed"]] = per.get(t["seed"], 0) + 1
        self.assertEqual(per, {vid(1): 2, vid(2): 3})
        self.assertNotIn("Chan201", [t["artist"] for t in new])

    def test_one_pick_per_channel(self):
        seeds = [(vid(1), 5.0, "plays"), (vid(2), 4.0, "plays")]
        yt = FakeYtdlp(mixes={vid(1): self.mix(vid(1), 100, 3, channel="Same Channel"), vid(2): self.mix(vid(2), 200, 3)})
        _rc, eng = self.run_plan(yt, seeds, apply=True)
        self.assertEqual(sum(1 for t in eng.state["tracks"].values() if t.get("channel") == "Same Channel"), 1)

    def test_word_list_skipped_for_mix_rows_but_kept_for_searches(self):
        seeds = [(vid(1), 2.0, "plays")]
        (self.tmp / "live.tsv").write_text("artist\ttitle\tplays\tdays\tfirst\tlast\turl\nSome Artist\tSome Song\t3\t2\t2026-11-20\t2026-11-22\t\n", encoding="utf-8")
        yt = FakeYtdlp(mixes={vid(1): [(vid(50), 200, "Fixupboy - Topic", "tesla (slowed electro mix)")]},
                       lookups={"ytsearch5:Some Artist Some Song audio": [(vid(60), 200, "X", "Some Song (1 hour mix)")]})
        _rc, eng = self.run_plan(yt, seeds, apply=True)
        self.assertIn(vid(50), eng.state["tracks"])
        self.assertNotIn(vid(60), eng.state["tracks"])
        skipped = (self.tmp / "digest" / f"plan-{COHORT}-skipped.tsv").read_text(encoding="utf-8")
        self.assertIn("search result looks like a mix", skipped)

    def test_failed_mix_read_is_recorded_and_others_continue(self):
        seeds = [(vid(1), 5.0, "plays"), (vid(2), 1.0, "plays")]
        yt = FakeYtdlp(mixes={vid(2): self.mix(vid(2), 200, 2)}, fail=[vid(1)])
        _rc, eng = self.run_plan(yt, seeds, apply=True)
        self.assertEqual(len(eng.state["tracks"]), 2)
        skipped = (self.tmp / "digest" / f"plan-{COHORT}-skipped.tsv").read_text(encoding="utf-8")
        self.assertIn("Mix read failed for this seed", skipped)

    def test_filters_duration_amv_owned_and_held(self):
        held = vid(103)
        eng = FakeEngine(tracks={held: {"status": "trial", "artist": "A", "title": "Held", "cohort": "2026-47"}})
        (self.tmp / "lib" / ("%s.mp3" % vid(104))).write_bytes(b"x")
        rows = [(vid(100), 60, "C0", "Too Short"), (vid(101), 1200, "C1", "Too Long"), (vid(102), 200, "C2", "Naruto AMV edit"),
                (held, 200, "C3", "Held Song"), (vid(104), 200, "C4", "Owned Song"), (vid(105), None, "C5", "Live Now"),
                (vid(106), 200, "C6", "Good Song")]
        yt = FakeYtdlp(mixes={vid(1): rows})
        _rc, eng = self.run_plan(yt, [(vid(1), 2.0, "plays")], engine=eng, apply=True)
        new = [v for v, t in eng.state["tracks"].items() if t.get("cohort") == COHORT]
        self.assertEqual(new, [vid(106)])

    def test_browser_repeats_go_first_then_mix_and_no_frontier_slots(self):
        (self.tmp / "live.tsv").write_text("artist\ttitle\tplays\tdays\tfirst\tlast\turl\nLive Artist\tLive Song\t9\t3\t2026-11-20\t2026-11-22\thttps://youtu.be/%s\n" % vid(30), encoding="utf-8")
        yt = FakeYtdlp(mixes={vid(1): self.mix(vid(1), 100, 3)},
                       lookups={"https://youtu.be/%s" % vid(30): [(vid(30), 200, "Live Artist", "Live Artist - Live Song")]})
        _rc, eng = self.run_plan(yt, [(vid(1), 2.0, "plays")], apply=True)
        order = [t["video_id"] for t in eng.state["tracks"].values()]
        self.assertEqual(order[0], vid(30))
        self.assertEqual(eng.state["tracks"][vid(30)]["slot"], "listen")
        self.assertTrue({t["slot"] for t in eng.state["tracks"].values()} <= {"listen", "match", "fresh", "version", "fallback"})

    def test_songs_heard_in_a_video_mix_are_offered_on_their_own_a_few_a_week(self):
        rows = ["artist\ttitle\tplays\tdays\tfirst\tlast\turl\tfrom"]
        lookups = {}
        for i in range(8):
            rows.append("Set Artist%d\tSet Song%d\t2\t2\t2026-11-20\t2026-11-22\t\tmix" % (i, i))
            lookups["ytsearch5:Set Artist%d Set Song%d audio" % (i, i)] = [
                (vid(40 + i), 200, "Best Of", "Another tune"), (vid(50 + i), 200, "Set Artist%d" % i, "Set Song%d (Slowed)" % i),
                (vid(60 + i), 200, "Set Artist%d" % i, "Set Artist%d - Set Song%d" % (i, i))]
        (self.tmp / "live.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        _rc, eng = self.run_plan(FakeYtdlp(lookups=lookups), [], apply=True)
        got = {v: t for v, t in eng.state["tracks"].items() if t["source"] == "video-mix"}
        self.assertEqual(sorted(got), [vid(60 + i) for i in range(d.MIX_SONG_CAP)], "the song itself, not another tune or a slowed copy")

    def test_bad_browser_split_is_named_from_the_real_title(self):
        (self.tmp / "live.tsv").write_text(
            "artist\ttitle\tplays\tdays\tfirst\tlast\turl\nMONTAGEM X (Blue Lock manga\tanime edit)\t5\t4\t2026-11-18\t2026-11-23\thttps://youtu.be/%s\n" % vid(31),
            encoding="utf-8")
        yt = FakeYtdlp(lookups={"https://youtu.be/%s" % vid(31): [(vid(31), 160, "Edit Channel", "MONTAGEM X (Blue Lock manga - anime edit)")]})
        _rc, eng = self.run_plan(yt, [], apply=True)
        t = eng.state["tracks"][vid(31)]
        self.assertEqual((t["artist"], t["title"]), ("Edit Channel", "MONTAGEM X (Blue Lock manga - anime edit)"))

    def test_mix_reads_and_previews_never_send_cookies(self):
        yt = FakeYtdlp(mixes={vid(1): self.mix(vid(1), 100, 2)})
        self.run_plan(yt, [(vid(1), 2.0, "plays")])
        self.assertTrue(yt.calls)
        self.assertFalse(any("--cookies-from-browser" in c for c in yt.calls))
        work = self.tmp / "previews"
        work.mkdir()
        with mock.patch.object(d, "run_ytdlp", yt):
            d.download_previews([{"vid": "-Fp0aTedjwI", "dur": 223.0}], work, deadline=1e18)
        last = yt.calls[-1]
        self.assertNotIn("--cookies-from-browser", last)
        self.assertEqual(last[-2:], ["--", "-Fp0aTedjwI"])          # a dash-led id is not read as flags
        self.assertIn("*89-134", last)                               # the middle 45 s, like the library fingerprints


class Fetch(PlanCase):
    def test_dash_id_and_failed_download_exit_code(self):
        trial = self.tmp / "trial"
        trial.mkdir()
        eng = FakeEngine(tracks={"-Fp0aTedjwI": {"video_id": "-Fp0aTedjwI", "artist": "Gorillaz", "title": "Feel Good Inc.",
                                                  "status": "planned", "cohort": COHORT}})
        yt = FakeYtdlp()
        yt_fail = lambda args: (yt.calls.append(list(args)), (2, "yt-dlp: error: account username missing"))[1]
        with mock.patch.object(d, "DiscoveryEngine", return_value=eng), mock.patch.object(d, "run_ytdlp", yt_fail), \
             mock.patch.object(d, "TRIAL_DIR", trial), mock.patch.object(d, "KEEP_DIR", self.tmp / "keep"), \
             mock.patch.object(d, "ID_LOCK_DIR", self.tmp / "locks"), mock.patch.object(d, "STOP_FILE", self.tmp / "STOP"), \
             mock.patch.object(sys, "argv", ["discovery.py", "fetch", "--apply", "--now", NOW.isoformat()]), \
             mock.patch.object(sys.stdout, "reconfigure", create=True), mock.patch("builtins.print") as pr:
            rc = d.main()
        self.assertEqual(rc, 1)
        argv = yt.calls[-1]
        self.assertEqual(argv[-2:], ["--", "-Fp0aTedjwI"])
        said = " ".join(str(c.args[0]) for c in pr.call_args_list if c.args)
        self.assertIn("account username missing", said)


class RunScript(unittest.TestCase):
    def test_monday_script_plans_with_apply(self):
        text = (ROOT / "run-discovery.ps1").read_text(encoding="utf-8")
        self.assertEqual(text.count("@('plan', '--apply')"), 2)
        self.assertNotIn("@('plan')", text)


class Placement(unittest.TestCase):
    """flow.place_trials: trial songs go right after the mix song they sound most like (synthetic unit vectors)."""

    def setUp(self):
        import numpy as np
        from sonomill.mixes import flow
        self.flow, self.np = flow, np
        saved = dict(flow._cache)
        self.addCleanup(lambda: (flow._cache.clear(), flow._cache.update(saved)))
        mats = {"clap_general": np.eye(3, dtype=np.float32)}
        flow._cache["d"] = {"weights": {"clap_general": 1.0}, "mats": mats, "index": {"a": 0, "b": 1, "c": 2}}
        flow._cache["t"] = {"t1": {"clap_general": np.array([0, 1, 0], np.float32)},
                            "t2": {"clap_general": np.array([0, 0, 1], np.float32)}}

    def test_inserted_after_nearest_neighbour(self):
        tracks = ["FULL PLAYLIST V2/a.mp3", "FULL PLAYLIST V2/b.mp3", "FULL PLAYLIST V2/c.mp3"]
        out, chosen = self.flow.place_trials(tracks, ["Discovery Trial/t1.mp3", "Discovery Trial/t2.mp3"], 2)
        self.assertEqual(out, ["FULL PLAYLIST V2/a.mp3", "FULL PLAYLIST V2/b.mp3", "Discovery Trial/t1.mp3",
                               "FULL PLAYLIST V2/c.mp3", "Discovery Trial/t2.mp3"])
        self.assertEqual(sorted(chosen), ["Discovery Trial/t1.mp3", "Discovery Trial/t2.mp3"])

    def test_no_vector_means_caller_falls_back(self):
        tracks = ["FULL PLAYLIST V2/a.mp3"]
        self.assertEqual(self.flow.place_trials(tracks, ["Discovery Trial/zz.mp3"], 2), (tracks, []))

    def test_unused_trial_song_preferred(self):
        tracks = ["FULL PLAYLIST V2/b.mp3", "FULL PLAYLIST V2/c.mp3"]
        _out, chosen = self.flow.place_trials(tracks, ["Discovery Trial/t1.mp3", "Discovery Trial/t2.mp3"], 1,
                                              avoid={"Discovery Trial/t1.mp3"})
        self.assertEqual(chosen, ["Discovery Trial/t2.mp3"])

    def test_two_trials_with_the_same_nearest_song_are_never_back_to_back(self):
        np = self.np
        ids = "abcdef"
        self.flow._cache["d"] = {"weights": {"clap_general": 1.0}, "mats": {"clap_general": np.eye(6, dtype=np.float32)},
                                 "index": {k: i for i, k in enumerate(ids)}}
        near_b = lambda extra: np.array([0, 1, 0, 0, 0, extra], np.float32) / np.sqrt(1 + extra * extra)
        self.flow._cache["t"] = {"t1": {"clap_general": near_b(0.1)}, "t2": {"clap_general": near_b(0.3)}}
        tracks = ["FULL PLAYLIST V2/%s.mp3" % k for k in ids]
        out, chosen = self.flow.place_trials(tracks, ["Discovery Trial/t1.mp3", "Discovery Trial/t2.mp3"], 2)
        self.assertEqual(len(chosen), 2)
        trial_pos = [i for i, t in enumerate(out) if t.startswith("Discovery Trial/")]
        self.assertTrue(all(b - a > 1 for a, b in zip(trial_pos, trial_pos[1:])), out)
        self.assertEqual(out[out.index("Discovery Trial/t1.mp3") - 1], "FULL PLAYLIST V2/b.mp3")   # the closer one keeps b
        self.assertEqual([t for t in out if not t.startswith("Discovery Trial/")], tracks)


class FreshArtist(PlanCase):
    """Found 23 Nov 2026 in a live preview: 'Mr.Kitty - After Dark' was a 'fresh' pick although the library has
    'Mr. Kitty • The Neighbourhood'. A credited name inside a collab credit counts as known."""

    def plan_slot(self, channel, title):
        eng = FakeEngine(lib=[("Mr. Kitty • The Neighbourhood", "Other Song", None, "FULL PLAYLIST V2/%s.mp3" % vid(998))])
        yt = FakeYtdlp(mixes={vid(1): [(vid(70), 200, channel, title)]})
        _rc, eng = self.run_plan(yt, [(vid(1), 2.0, "plays")], engine=eng, apply=True)
        return eng.state["tracks"][vid(70)]["slot"]

    def test_artist_known_only_from_a_collab_is_not_fresh(self):
        self.assertEqual(self.plan_slot("Mr.Kitty", "After Dark"), "match")
        self.assertEqual(self.plan_slot("Mr.Kitty - Topic", "Habits"), "match")

    def test_unknown_artist_is_fresh(self):
        self.assertEqual(self.plan_slot("Somebody New", "Brand New Song"), "fresh")

    def test_artist_names_splits_credits(self):
        cases = {"Mr. Kitty • The Neighbourhood": ["Mr. Kitty", "The Neighbourhood"],
                 "Mareux • Mr.Kitty • The Neighborhood": ["Mareux", "Mr.Kitty", "The Neighborhood"],
                 "A, B & C": ["A", "B", "C"], "DJ MH x LAVINHO": ["DJ MH", "LAVINHO"], "Drake feat. Rihanna": ["Drake", "Rihanna"],
                 "Simon and Garfunkel": ["Simon and Garfunkel"], "AC/DC": ["AC/DC"], "Pastel Ghost (Official)": ["Pastel Ghost"],
                 "": []}
        for credit, want in cases.items():
            self.assertEqual(songid.artist_names(credit), want, credit)


class TrialList(unittest.TestCase):
    """discovery.py mix (the "Daily - Discovery" list). Found 23 Nov 2026: with no trial song played, every score tied and the
    list kept the same 14 oldest songs from 16 Nov on; the 23 Nov batch never reached it."""

    def make(self, now):
        tmp = Path(tempfile.mkdtemp(prefix="disc-mix-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        eng = object.__new__(d.DiscoveryEngine)
        old = (NOW - dt.timedelta(days=14)).isoformat()
        new = (NOW - dt.timedelta(days=1)).isoformat()
        eng.state = {"tracks": {**{vid(n): {"status": "trial", "added": old, "artist": "Old", "title": "o%d" % n} for n in range(20)},
                                **{vid(100 + n): {"status": "trial", "added": new, "artist": "New", "title": "n%d" % n} for n in range(20)}}}
        eng.now = now
        eng.get_signals = lambda v: {"scrobbles": 0, "skips": 0}
        eng.nd_user = lambda conn: "u"
        conn = mock.MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        patches = [mock.patch.object(d, "DIGEST_DIR", tmp), mock.patch.object(d.sqlite3, "connect", return_value=conn),
                   mock.patch("builtins.print")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return eng, tmp

    def listed(self, tmp):
        return [l.split("\t")[0] for l in (tmp / "trial-mix.tsv").read_text(encoding="utf-8").splitlines()[1:]]

    def test_newest_batch_first_and_rotates_daily(self):
        eng, tmp = self.make(NOW)
        eng.mix(14, None)
        day1 = self.listed(tmp)
        self.assertEqual(len(day1), 14)
        self.assertTrue(all(v.startswith("v00000001") for v in day1), day1)          # all 14 from the newest batch (vid 100+)
        eng.now = NOW + dt.timedelta(days=1)
        eng.mix(14, None)
        self.assertNotEqual(set(self.listed(tmp)), set(day1))                       # 20 new songs, 14 slots: the set changes


class Listen(unittest.TestCase):
    def test_missing_model_python_keeps_the_mix_ranking(self):
        with mock.patch.object(d, "AI_PY", Path(tempfile.gettempdir()) / "no-such-python.exe"):
            score, note, new = d.listen_scores([{"vid": vid(1), "dur": 200}], [(vid(9), 1.0, "plays")])
        self.assertEqual((score, new), ({}, {}))
        self.assertIn("sound check off", note)

    def test_switch_off(self):
        with mock.patch.dict(os.environ, {"DISCOVERY_LISTEN": "0"}):
            score, note, _new = d.listen_scores([{"vid": vid(1), "dur": 200}], [(vid(9), 1.0, "plays")])
        self.assertEqual(score, {})
        self.assertIn("DISCOVERY_LISTEN=0", note)


class BusyComputer(unittest.TestCase):
    """30 Dec 2026: the sync ran, or a big model was in use, at the moment Discovery wanted to listen, and it gave up at once."""
    BUSY = mock.Mock(returncode=3, stdout="CLIPS_SKIP pipeline run active", stderr="")
    SHORT = mock.Mock(returncode=3, stdout="CLIPS_SKIP memory short: free RAM 1.2 GiB, commit headroom 9.0 GiB", stderr="")

    def listen(self, answers, env=None, takes=1):
        """listen_scores() with a clock of its own. answers: what each try at the fingerprints gives (the last one stays), None = it works."""
        import numpy as np
        tmp = Path(tempfile.mkdtemp(prefix="busy-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.clock, self.tries, self.limits = [1000.0], 0, []
        vec = np.array([1, 0], np.float32)

        def run(cmd, timeout=0, **k):
            self.tries += 1
            self.limits.append(timeout)
            self.clock[0] += takes
            r = answers[min(self.tries, len(answers)) - 1]
            if r is None:
                np.savez(tmp / "u" / "vectors.npz", ids=np.array([vid(1)]), clap_general=np.array([vec]))
            return r or mock.Mock(returncode=0, stdout="", stderr="")
        clock = mock.Mock(time=lambda: self.clock[0], sleep=lambda s: self.clock.__setitem__(0, self.clock[0] + s))
        lib = {vid(8): -vec, vid(9): vec}
        with mock.patch.object(d, "time", clock), mock.patch("subprocess.run", run), mock.patch.object(d, "PREVIEW_DIR", tmp), \
             mock.patch.object(similar, "pick_models", return_value=({"clap_general": 1.0}, "")), mock.patch.object(similar, "load_vecs", return_value=lib), \
             mock.patch.object(d, "AI_PY", Path(sys.executable)), mock.patch.object(d._users, "current", return_value="u"), \
             mock.patch.object(d, "download_previews", side_effect=lambda c, w, t: {n: w / "x.mp3" for n in range(3)}), \
             mock.patch.dict(sys.modules, {"sonomill.models.lmroom": mock.Mock(make_room=lambda *a, **k: "kept big", restore=lambda: None)}), \
             mock.patch.dict("os.environ", dict({"DISCOVERY_LISTEN": "1"}, **(env or {}))):
            if not env:
                os.environ.pop("DISCOVERY_WAIT_UNTIL", None)
            return d.listen_scores([{"vid": vid(1), "dur": 200}], [(vid(9), 1.0, "plays")])

    def test_it_waits_for_the_other_job_and_then_listens(self):
        score, note, _new = self.listen([self.BUSY, self.SHORT, None])
        self.assertEqual((list(score), self.tries), ([vid(1)], 3))
        self.assertIn("sound check on", note)
        self.assertIn("waited 62 s", note)
        self.assertIsNone(d.sound_off(note))
        self.assertGreater(self.limits[-1], self.limits[0] - 5)                 # the wait doesn't eat the time to listen

    def test_a_computer_that_stays_busy_is_not_waited_for_forever(self):
        score, note, _new = self.listen([self.SHORT])
        self.assertEqual(score, {})
        self.assertLessEqual(self.clock[0] - 1000, d.LISTEN_WAIT_S)
        self.assertGreater(self.clock[0] - 1000, d.LISTEN_WAIT_S - 2 * d.LISTEN_RETRY_S)
        self.assertEqual(d.sound_off(note), ("there wasn't enough free memory", True))

    def test_late_in_the_weekly_run_nobody_waits(self):
        for until, tries in (("900", 1), ("1040", 2)):
            self.listen([self.BUSY], {"DISCOVERY_WAIT_UNTIL": until})
            self.assertEqual(self.tries, tries, until)

    def test_a_real_failure_is_not_repeated(self):
        note = self.listen([mock.Mock(returncode=1, stdout="", stderr="RuntimeError: no model")])[1]
        self.assertEqual((self.tries, d.sound_off(note)), (1, ("it failed", True)))

    def test_every_reason_has_plain_words(self):
        for note, want in (("sound check off: CLIPS_SKIP pipeline run active (kept big)", ("another Sonomill job was running", True)),
                           ("sound check off (DISCOVERY_LISTEN=0)", ("it is switched off", False)),
                           ("sound check off: no seed song has a vector yet", ("there is no sound data of their songs yet", False)),
                           ("sound check off: only 2 of 24 previews downloaded", ("too few previews could be downloaded", True)),
                           ("sound check off: previews used the 300 s budget", ("it ran out of time", True))):
            self.assertEqual(d.sound_off(note), want)


class SaidOnThePage(PlanCase):
    """Settings > Alerts and Home called a run OK whose songs had been ranked without the sound check (28 Dec 2026)."""
    def plan(self, note, sound=None):
        yt = FakeYtdlp(mixes={vid(1): [(vid(n), 180, "Chan%d" % n, "Song %d (Slowed)" % n) for n in range(100, 103)]})
        with mock.patch.object(d, "run_ytdlp", yt), mock.patch.object(d, "seed_ladder", return_value=[(vid(1), 1.0, "plays")]), \
             mock.patch.object(d, "listen_scores", return_value=(sound or {}, note, {})), mock.patch("builtins.print") as said:
            d.plan_week(FakeEngine(), NOW, COHORT, apply=True)
        return json.loads((self.tmp / "digest" / d.LAST_PLAN).read_text(encoding="utf-8")), str(said.call_args_list)

    def test_the_plan_leaves_a_note(self):
        note, log = self.plan("sound check off: CLIPS_SKIP memory short: free RAM 1.2 GiB (kept big)")
        self.assertEqual((note["sound"], note["why"], note["moment"], note["planned"]), (False, "there wasn't enough free memory", True, 3))
        self.assertIn("ranked without the sound check, because there wasn't enough free memory", log)
        note, log = self.plan("sound check on: 3 of 3 candidates heard in 9 s", {vid(100): 0.5, vid(101): 0.5, vid(102): 0.5})
        self.assertEqual((note["sound"], note["why"], note["moment"]), (True, "", False))
        self.assertNotIn("without the sound check", log)

    def row(self, plans, log="[%s] status exit 0: Cohort"):
        from sonomill.ops import feedhealth
        now = dt.datetime.now()
        for uid, plan in plans.items():
            f = self.tmp / "state" / ("users/%s/discovery" % uid if uid != "u1" else "discovery")
            f.mkdir(parents=True, exist_ok=True)
            if log:
                (f / "run.log").write_text(log % now.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
            if plan is not None:
                (f / d.LAST_PLAN).write_text(json.dumps(dict({"t": int(now.timestamp()) - 60, "planned": 5}, **plan)), encoding="utf-8")
        with mock.patch.object(feedhealth, "DIGEST", self.tmp / "state"), mock.patch.object(d._users, "OWNER_UID", "u1"), \
             mock.patch.object(d._users, "all", return_value=[{"uid": u} for u in plans]):
            return feedhealth._discovery_row()

    def test_the_page_says_it(self):
        on, busy = {"sound": True, "why": ""}, {"sound": False, "why": "another Sonomill job was running", "moment": True}
        short = {"sound": False, "why": "there wasn't enough free memory", "moment": True}
        r = self.row({"u1": busy, "u2": busy, "u3": short})
        self.assertEqual(r["level"], "info")                                    # said on the page, but no message to a phone
        self.assertIn("The new songs of all 3 people were ranked without the sound check", r["text"])
        self.assertTrue(r["text"].endswith("another Sonomill job was running; there wasn't enough free memory"), r["text"])
        self.assertIn("of 1 of 3 people", self.row({"u1": on, "u2": on, "u3": short})["text"])
        self.assertIn("The new songs were ranked", self.row({"u1": short})["text"])
        r = self.row({"u1": on, "u2": on, "u3": on})
        self.assertEqual((r["level"], "sound check" in r["text"]), ("ok", False))

    def test_an_install_without_sound_data_is_not_nagged(self):
        r = self.row({"u1": {"sound": False, "why": "there is no sound data of their songs yet", "moment": False}})
        self.assertEqual(r["level"], "ok")

    def test_a_broken_or_old_note(self):
        self.assertEqual(self.row({"u1": {"t": "yesterday", "why": "x", "moment": True}})["level"], "ok")
        self.assertEqual(self.row({"u1": {"t": dt.datetime.now().timestamp() - 7 * 86400, "why": "x", "moment": True}})["level"], "ok")

    def test_docker_has_no_run_log(self):
        r = self.row({"u1": {"sound": False, "why": "it ran out of time", "moment": True}}, log="")
        self.assertIn("it ran out of time", r["text"])
        self.assertNotIn("exit 0", r["text"])


if __name__ == "__main__":
    unittest.main()
