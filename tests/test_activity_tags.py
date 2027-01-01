"""activity_tags.py (roadmap item 12, TODO-05, 9 Dec 2026): admin-made tags learned from examples and written to the
Genre field, plus genre-tagger.py's Gym hand-over. Temporary MP3s and made-up vectors only.
    python -m unittest tests.test_activity_tags -v
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _fixtures import TempCase, load_script, make_mp3, tags, audio_digest  # noqa: E402
from sonomill.tags import activity_tags as at  # noqa: E402


class Config(unittest.TestCase):
    def test_rows(self):
        cfg = {"activity_tags": [
            {"name": "Study", "source": {"seeds": ["a", " ", "b"], "playlist": "Study"}, "threshold": "0.7"},
            {"name": "Gym", "energy": "high"},
            {"name": "study"}, {"name": "x/y"}, "Run", {"name": "Run2", "max_share": 9}]}
        rows = at.tag_rows(cfg)
        self.assertEqual([r["name"] for r in rows], ["Study", "Gym", "Run2"])
        self.assertEqual(rows[0]["source"]["seeds"], ["a", "b"])
        self.assertTrue(rows[0]["learn"])
        self.assertEqual(rows[0]["threshold"], 0.7)
        self.assertFalse(rows[1]["learn"])
        self.assertEqual(rows[2]["max_share"], 1.0)
        self.assertFalse(at.gym_handed_over(cfg))
        self.assertTrue(at.gym_handed_over({"activity_tags": [{"name": "Gym", "source": {"ids_file": "g.txt"}}]}))
        self.assertEqual(at.tag_rows(None), [])


class Examples(TempCase):
    def test_seeds_file_and_playlist(self):
        ids = self.t("ids.txt")
        Path(ids).write_text("﻿aaa\nbbb\n\n", encoding="utf-8")
        con = sqlite3.connect(":memory:")
        con.executescript("create table playlist (id text, name text); create table playlist_tracks (playlist_id text, media_file_id text);"
                          "create table media_file (id text, path text);"
                          "insert into playlist values ('p1', 'Study'); insert into playlist_tracks values ('p1', 'm1');"
                          "insert into media_file values ('m1', 'FULL PLAYLIST V2/ccc.mp3');")
        tag = at.tag_rows({"activity_tags": [{"name": "Study", "source": {"seeds": ["ddd"], "ids_file": ids, "playlist": "Study"}}]})[0]
        got, notes = at.examples(tag, con)
        self.assertEqual(got, {"aaa", "bbb", "ccc", "ddd"})
        self.assertEqual(len(notes), 2)
        got, notes = at.examples(dict(tag, source=dict(tag["source"], playlist="Nope", ids_file="/no/file")), con)
        self.assertEqual(got, {"ddd"})
        self.assertIn("not found", " ".join(notes))
        con.close()


def clusters(n_pos=20, n_other=200, d=24, seed=0):
    rng = np.random.default_rng(seed)
    centre = rng.normal(size=d) * 3
    X = rng.normal(size=(n_pos + n_other, d))
    X[:n_pos] += centre
    X[n_pos:n_pos + 30] += centre               # 30 more songs that sound like the tag but are not examples yet
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    ids = ["s%03d" % i for i in range(n_pos + n_other)]
    return ids, X.astype(np.float32)


class Classifier(unittest.TestCase):
    def test_finds_the_songs_that_sound_alike(self):
        ids, X = clusters()
        pos = set(ids[:12])                      # the admin gave 12 of the 50 tag-like songs
        probs, a = at.probabilities(ids, X, pos)
        self.assertGreater(a, 0.8)    # the 38 unlabelled look-alikes count as negatives here, as in real use
        alike = [probs[i] for i in ids[12:50]]
        rest = [probs[i] for i in ids[50:]]
        self.assertGreater(np.mean(alike), np.mean(rest) + 0.3)

    def test_auc(self):
        self.assertEqual(at.auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]), 1.0)
        self.assertEqual(at.auc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]), 0.5)
        self.assertIsNone(at.auc([1, 1], [0.1, 0.2]))


class Decide(unittest.TestCase):
    TAG = {"name": "Study", "threshold": 0.5, "max_share": 0.25}

    def test_few_examples_only_tag_themselves(self):
        want, info = at.decide(self.TAG, ["a", "b", "c"], {"a", "zz"}, {"b": 0.99})
        self.assertEqual(want, {"a"})
        self.assertIn("needs 8", info["note"])

    def test_max_share_raises_the_threshold(self):
        lib = ["s%03d" % i for i in range(100)]
        pos = set(lib[:10])
        probs = {i: 0.9 - k * 0.001 for k, i in enumerate(lib)}          # everything above 0.5
        want, info = at.decide(self.TAG, lib, pos, probs)
        self.assertEqual(len(want), 25)
        self.assertEqual(info["expanded"], 15)
        self.assertIsNotNone(info["raised_to"])

    def test_plan_end_to_end(self):
        ids, X = clusters()
        files = {i: [Path(i + ".mp3")] for i in ids}
        cfg = {"activity_tags": [{"name": "Study", "source": {"seeds": ids[:12]}}, {"name": "Gym"}]}
        rows = at.plan(cfg, files, None, (ids, X), log=lambda s: None)
        self.assertEqual([r["name"] for r in rows], ["Study"])
        want = rows[0]["want"]
        self.assertTrue(set(ids[:12]) <= want)
        self.assertGreaterEqual(len(want & set(ids[12:50])), 15)
        self.assertLessEqual(len(want), int(0.25 * len(ids)))


class Writer(TempCase):
    def setUp(self):
        super().setUp()
        self.files = {}
        for sid, g in {"a": ["Pop"], "b": ["Rock", "Study"], "c": [], "d": ["Jazz"]}.items():
            p = make_mp3(self.t(sid + ".mp3"), {"TIT2": sid, **({"TCON": g[0]} if g else {})})
            at.write_genres(p, g)
            self.files[sid] = [Path(p)]
        self.log = []

    def genres(self, sid):
        return at.read_genres(self.files[sid][0])

    def test_dry_run_writes_nothing(self):
        before = {s: self.genres(s) for s in self.files}
        state = {}
        c = at.apply_changes(self.files, [("Study", {"a", "c"})], state, False, self.log.append)
        self.assertEqual(c["Study"]["add"], 2)
        self.assertEqual({s: self.genres(s) for s in self.files}, before)
        self.assertEqual(state, {"tags": {}})

    def test_add_keeps_other_values_and_audio(self):
        audio = audio_digest(str(self.files["a"][0]))
        state, log = {}, []
        at.apply_changes(self.files, [("Study", {"a", "b", "c"})], state, True, self.log.append, change_log=log)
        self.assertEqual(self.genres("a"), ["Pop", "Study"])
        self.assertEqual(self.genres("b"), ["Rock", "Study"])       # already there by hand: untouched
        self.assertEqual(self.genres("c"), ["Study"])
        self.assertEqual(audio_digest(str(self.files["a"][0])), audio)
        self.assertEqual(state["tags"]["Study"]["added"], ["a", "c"])  # b was hand-tagged, so not ours
        self.assertEqual([c["id"] for c in log], ["a", "c"])
        self.assertEqual(log[0]["before"], ["Pop"])

    def test_removes_only_what_it_added(self):
        state = {}
        at.apply_changes(self.files, [("Study", {"a", "b"})], state, True, self.log.append)
        at.apply_changes(self.files, [("Study", set())], state, True, self.log.append)
        self.assertEqual(self.genres("a"), ["Pop"])
        self.assertEqual(self.genres("b"), ["Rock", "Study"])        # a person's tag stays
        self.assertEqual(state["tags"]["Study"]["added"], [])

    def test_deleted_tag_is_undone(self):
        state = {}
        at.apply_changes(self.files, [("Study", {"a", "c"})], state, True, self.log.append)
        c = at.apply_changes(self.files, [], state, True, self.log.append)
        self.assertTrue(c["Study"]["deleted"])
        self.assertEqual(self.genres("a"), ["Pop"])
        self.assertEqual(self.genres("c"), [])
        self.assertEqual(self.genres("b"), ["Rock", "Study"])
        self.assertNotIn("Study", state["tags"])

    def test_legacy_gym_is_left_alone(self):
        state = {"tags": {"Gym": {"added": ["a"]}}}
        at.write_genres(self.files["a"][0], ["Pop", "Gym"])
        at.apply_changes(self.files, [], state, True, self.log.append, legacy_gym=True)
        self.assertEqual(self.genres("a"), ["Pop", "Gym"])
        self.assertIn("Gym", state["tags"])

    def test_with_tag(self):
        self.assertEqual(at.with_tag(["Pop", "study", "Rock"], "Study", False), ["Pop", "Rock"])
        self.assertEqual(at.with_tag(["Pop"], "Study", True), ["Pop", "Study"])


class Lock(TempCase):
    def test_waits_for_a_live_lock_and_ignores_a_stale_one(self):
        lock = Path(self.t("genre-tagger.lock"))
        lock.write_text("1")
        with mock.patch.object(at.time, "sleep"):
            self.assertFalse(at.take_lock(lock, wait=0, log=lambda s: None))
        old = at.time.time() - at.LOCK_MAX_AGE - 5
        os.utime(lock, (old, old))
        self.assertTrue(at.take_lock(lock, wait=0, log=lambda s: None))
        self.assertEqual(lock.read_text(), str(os.getpid()))


class RuleSongs(TempCase):
    """tag_songs() (22 Dec 2026, roadmap 41f): an automation gives new songs a tag; the nightly run keeps it there."""
    def setUp(self):
        super().setUp()
        import sonopaths as sp
        self.nav, self.cfg = Path(self.t("nav")), {"activity_tags": [{"name": "Study"}, {"name": "Gym"}]}
        self.nav.mkdir()
        self.have = {"a": ["Pop"], "b": ["Pop", "Study"], "c": ["Pop"], "mine": ["Pop"]}
        self.locked, writes = set(), self.have.__setitem__

        def write(path, genres):
            if Path(path).stem in self.locked:
                raise PermissionError("in use")
            writes(Path(path).stem, genres)
        lib = Path(self.t("lib"))
        files = {k: [lib / ("Own" if k == "mine" else "_store") / (k + ".mp3")] for k in self.have}
        for p in (mock.patch.object(sp, "NAV", self.nav), mock.patch.object(sp, "LIB", lib),
                  mock.patch.object(at, "library_files", return_value=files),
                  mock.patch.object(at, "read_genres", side_effect=lambda p: list(self.have[Path(p).stem])),
                  mock.patch.object(at, "write_genres", side_effect=write),
                  mock.patch.dict("os.environ", {"SONO_TAG_OTHERS": "0"})):
            p.start()
            self.addCleanup(p.stop)

    def tag(self, ids, on=True, name="study"):
        return at.tag_songs(name, ids, on, lambda m: None, self.cfg)

    def state(self):
        return json.loads((self.nav / "activity" / "state.json").read_text(encoding="utf-8"))["tags"]

    def nightly(self):
        import types
        sp = types.SimpleNamespace(NAV=self.nav, LIB=Path(self.t("lib")), CONFIG_FILE=self.t("config.json"))
        plan = types.SimpleNamespace(read_config=lambda f: self.cfg)
        with mock.patch.object(at, "vectors", return_value=([], None)):
            at._run(sp, plan, True, False, lambda m: None)

    def test_a_song_that_cant_be_written_is_not_counted(self):
        from sonomill.tags import activity_tags
        with mock.patch.object(activity_tags, "write_genres", side_effect=OSError("in use")):
            self.assertEqual(self.tag(["a"]), {"changed": 0, "alone": 0, "failed": 1})
        self.assertEqual(self.tag(["a"])["changed"], 1)

    def test_tags_and_takes_off_only_what_it_added(self):
        self.assertEqual(self.tag(["a", "b", "mine", "gone"]), {"changed": 1, "alone": 1})
        self.assertEqual((self.have["a"], self.have["mine"]), (["Pop", "Study"], ["Pop"]))
        self.assertEqual(self.state()["Study"]["added"], ["a"])
        self.assertEqual(self.tag(["a", "b"], on=False)["changed"], 1)
        self.assertEqual((self.have["a"], self.have["b"]), (["Pop"], ["Pop", "Study"]), "b had it before")
        log = [json.loads(x) for x in (self.nav / "activity" / "changes.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(c["id"], c["action"], c["by"]) for c in log], [("a", "added", "automation"), ("a", "removed", "automation")])
        self.assertFalse((self.nav / "genre-tagger.lock").exists())

    def test_the_nightly_run_leaves_them_tagged(self):
        self.tag(["a"])
        self.tag(["c"])
        self.nightly()
        self.assertEqual((self.have["a"], self.have["c"]), (["Pop", "Study"], ["Pop", "Study"]))
        self.assertEqual(self.state()["Study"]["by_rule"], ["a", "c"])
        rep = json.loads((self.nav / "activity" / "last-run.json").read_text(encoding="utf-8"))
        self.assertEqual([(t["name"], t["by_rule"], t["remove"]) for t in rep["tags"]], [("Study", 2, 0)])
        self.tag(["a"], on=False)
        self.nightly()
        self.assertEqual((self.have["a"], self.have["c"]), (["Pop"], ["Pop", "Study"]))
        self.cfg = {"activity_tags": []}
        self.nightly()
        self.assertEqual(self.have["c"], ["Pop"], "deleting the tag takes it off")
        self.assertEqual(self.state(), {})

    def test_they_never_teach_the_tag(self):
        self.cfg["activity_tags"][0]["source"] = {"seeds": ["b"]}
        self.tag(["a"])
        rows = at.with_rule_songs(self.cfg, at.plan(self.cfg, {k: [] for k in self.have}, log=lambda m: None),
                                  {"tags": self.state()}, self.have)
        self.assertEqual((rows[0]["want"], rows[0]["info"]["examples"], rows[0]["info"]["tagged"]), ({"a", "b"}, 1, 2))

    def test_a_file_in_use_is_still_ours(self):
        self.tag(["a"])
        self.locked.add("a")
        self.tag(["a"], on=False)
        self.nightly()
        self.assertEqual(self.state()["Study"]["added"], ["a"])
        self.locked.clear()
        self.nightly()
        self.assertEqual(self.have["a"], ["Pop"])

    def test_what_it_refuses(self):
        for name in ("Run", "Gym"):
            with self.assertRaises(LookupError):
                self.tag(["a"], name=name)
        (self.nav / "genre-tagger.lock").write_text("1")
        with self.assertRaises(at.Busy):
            self.tag(["a"])
        self.assertTrue((self.nav / "genre-tagger.lock").exists(), "someone else's lock")
        (self.nav / "genre-tagger.lock").unlink()
        (self.nav / "activity").mkdir()
        (self.nav / "activity" / "state.json").write_text("{bro", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            self.tag(["a"])
        self.assertEqual(self.have["a"], ["Pop"])


class GenreTaggerHandover(TempCase):
    """With a Gym source in config, genre-tagger.py neither adds nor removes Gym; it keeps the file's own value."""
    def setUp(self):
        super().setUp()
        self.gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_handover_under_test")

    def test_tag_values(self):
        gt = self.gt
        gt.GYM_EXTERNAL = False
        self.assertEqual(gt.tag_values({"genres": ["Pop"], "gym": True}), ["Pop", "Gym"])
        gt.GYM_EXTERNAL = True
        try:
            self.assertEqual(gt.tag_values({"genres": ["Pop"], "gym": True}), ["Pop"])
        finally:
            gt.GYM_EXTERNAL = False

    def test_gym_external_reads_config(self):
        cfg = self.t("config.json")
        Path(cfg).write_text(json.dumps({"activity_tags": [{"name": "Gym", "source": {"ids_file": "x.txt"}}]}))
        with mock.patch.object(self.gt._sp, "CONFIG_FILE", Path(cfg)):
            self.assertTrue(self.gt.gym_external())
        Path(cfg).write_text(json.dumps({"activity_tags": [{"name": "Gym"}]}))
        with mock.patch.object(self.gt._sp, "CONFIG_FILE", Path(cfg)):
            self.assertFalse(self.gt.gym_external())


class GenreTaggerActivityLabels(TempCase):
    """A new song an automation tagged "Study" still gets its genres that night, and keeps the tag (roadmap 41f)."""
    def test_first_time_genres_keep_the_label(self):
        import argparse
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_labels_run")
        lib = Path(self.t("library")); (lib / "FULL PLAYLIST V2").mkdir(parents=True)
        have = {"new00000001": ["Music", "Study"], "his00000001": ["Jazz"], "new00000002": ["Study"]}
        for v in have:
            (lib / "FULL PLAYLIST V2" / (v + ".mp3")).write_bytes(b"x")
        gt.STATE, gt.LOG_FILE = Path(self.tmp), Path(self.t("log.txt"))
        Path(self.t("genre-results.jsonl")).write_text(json.dumps({"id": "new00000001", "genres": ["Rock"]}) + "\n", encoding="utf-8")
        cfg = Path(self.t("config.json"))
        cfg.write_text(json.dumps({"activity_tags": [{"name": "Study"}]}), encoding="utf-8")
        args = argparse.Namespace(music_dir=str(lib), apply=True, limit=0, force=False, upgrade=False, redo_genres="",
                                  vocab=None, overwrite=False, no_llm=True, no_youtube=True, threshold=gt.GYM_THRESHOLD,
                                  lm_url="", model="auto", nd_url="http://127.0.0.1:1", nd_user=None, nd_pass=None,
                                  seed_playlist="Gym Seed", seed_file="", ytdlp="yt-dlp", ffmpeg="ffmpeg", cookies_browser="")
        logged = []
        with mock.patch.object(gt._sp, "CONFIG_FILE", cfg), mock.patch.object(gt, "log", side_effect=logged.append), \
                mock.patch.object(gt, "fetch_seed_ids", return_value=(set(), None)), \
                mock.patch.object(gt, "refresh_gym_sources"), \
                mock.patch.object(gt, "read_tags", side_effect=lambda p: {"genre": have[Path(p).stem], "title": "t"}), \
                mock.patch.object(gt, "write_genres") as wg:
            gt.run(args)
        wrote = {Path(c.args[0]).stem: c.args[1] for c in wg.call_args_list}
        self.assertEqual(wrote["new00000001"], ["Rock", "Study"])
        self.assertNotIn("his00000001", wrote)
        self.assertTrue(any("Skipped 1 file(s)" in m and "Jazz" in m for m in logged), logged)


class GenreTaggerHandoverRun(TempCase):
    """genre-tagger.run() with Gym handed over: a genre rewrite keeps the file's Gym value and never adds one."""
    def test_write_phase(self):
        import argparse
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_handover_run")
        lib = Path(self.t("library")); (lib / "FULL PLAYLIST V2").mkdir(parents=True)
        for v in ("keep0000001", "none0000001"):
            (lib / "FULL PLAYLIST V2" / (v + ".mp3")).write_bytes(b"x")
        gt.STATE, gt.LOG_FILE = Path(self.tmp), Path(self.t("log.txt"))
        with open(self.t("genre-results.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"id": "keep0000001", "gym": True, "genres": ["Rock"], "tagged": ["Pop", "Gym"]}) + "\n")
            f.write(json.dumps({"id": "none0000001", "gym": True, "genres": ["Rock"], "tagged": ["Pop"]}) + "\n")
        args = argparse.Namespace(music_dir=str(lib), apply=True, limit=0, force=False, upgrade=False, redo_genres="",
                                  vocab=None, overwrite=False, no_llm=True, no_youtube=True, threshold=gt.GYM_THRESHOLD,
                                  lm_url="", model="auto", nd_url="http://127.0.0.1:1", nd_user=None, nd_pass=None,
                                  seed_playlist="Gym Seed", seed_file="", ytdlp="yt-dlp", ffmpeg="ffmpeg", cookies_browser="")
        have = {"keep0000001": ["Pop", "Gym"], "none0000001": ["Pop"]}
        with mock.patch.object(gt, "gym_external", return_value=True), \
                mock.patch.object(gt, "fetch_seed_ids", return_value=(set(), None)), \
                mock.patch.object(gt, "refresh_gym_sources") as rgs, \
                mock.patch.object(gt, "read_tags", side_effect=lambda p: {"genre": have[Path(p).stem], "title": "t"}), \
                mock.patch.object(gt, "write_genres") as wg:
            gt.run(args)
        rgs.assert_not_called()
        wrote = {Path(c.args[0]).stem: c.args[1] for c in wg.call_args_list}
        self.assertEqual(wrote["keep0000001"], ["Rock", "Gym"])
        self.assertEqual(wrote["none0000001"], ["Rock"])
        gt.GYM_EXTERNAL = False



class WholeRun(unittest.TestCase):
    """_run end to end on an empty library: the state file and the Admin tab's report are written (9 Dec 2026: a Path passed
    to durable.atomic_write_json crashed the first --apply)."""
    def test_apply_writes_state_and_report(self):
        import types
        from sonomill.mixes import plan as mixplan
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "lib").mkdir()
            cfg = d / "config.json"
            cfg.write_text(json.dumps({"activity_tags": [{"name": "Run", "source": {"seeds": ["a", "b"]}}]}), encoding="utf-8")
            sp = types.SimpleNamespace(NAV=d, LIB=d / "lib", CONFIG_FILE=cfg)
            with mock.patch.object(at, "vectors", return_value=([], None)):
                self.assertEqual(at._run(sp, mixplan, True, False, lambda m: None), 0)
                at._run(sp, mixplan, False, False, lambda m: None)
            self.assertIn("Run", json.loads((d / "activity" / "state.json").read_text())["tags"])
            rep = json.loads((d / "activity" / "last-run.json").read_text())
            self.assertTrue(rep["applied"])
            self.assertEqual(rep["tags"][0]["name"], "Run")
            self.assertFalse(json.loads((d / "activity" / "preview.json").read_text())["applied"])


if __name__ == "__main__":
    unittest.main()


class Nightly(TempCase):
    """15 Dec 2026: the Windows nightly run (run-digest.ps1) calls --nightly. The first write on a library is the owner's:
    until a by-hand --apply has left last-run.json, the nightly run is a dry run and says how to make that first write."""
    def test_dry_run_until_the_first_write_by_hand(self):
        folder = Path(self.t("activity"))
        msgs = []
        self.assertFalse(at.nightly_apply(folder, "activity tags", "python activity_tags.py --apply", msgs.append))
        self.assertTrue(any("dry run only" in m and "python activity_tags.py --apply" in m for m in msgs))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "last-run.json").write_text("{}", encoding="utf-8")
        msgs = []
        self.assertTrue(at.nightly_apply(folder, "activity tags", "python activity_tags.py --apply", msgs.append))
        self.assertEqual(msgs, [])

    def test_cli_passes_nightly_and_keeps_it_apart_from_apply(self):
        with mock.patch.object(at, "run", return_value=0) as run:
            at.main(["--nightly"])
        self.assertEqual(run.call_args.kwargs.get("nightly"), True)
        self.assertFalse(run.call_args.args[0])
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            at.main(["--nightly", "--apply"])
