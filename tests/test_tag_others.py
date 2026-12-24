r"""Roadmap 48c (18 Dec 2026): the switch "Write tags into songs Sonomill didn't add" (sonomill/tags/ownership.py).

Off unless config.json "tag_others" is true. While it is off, the genre tagger, ReplayGain, the tempo tags and the activity
tags write only into songs inside Sonomill's own folders. Library > Overview shows the switch (dashboard/panels/pipeline.py)
and Get started offers it as a step (admin_setup.py). Everything runs in a temporary folder.
    python -m unittest tests.test_tag_others -v
"""
import argparse
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sonopaths  # noqa: E402
from sonomill.tags import ownership  # noqa: E402
from _fixtures import load_script  # noqa: E402

MAIN = sonopaths.LEGACY_MAIN_NAME   # "FULL PLAYLIST V2": counts as Sonomill's whatever MAIN_NAME is set to


class _Tmp(unittest.TestCase):
    """A temporary library and config.json; SONO_TAG_OTHERS is cleared so only the file decides."""
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.lib = self.dir / "library"
        (self.lib / MAIN).mkdir(parents=True)
        (self.lib / "My Albums" / "Band").mkdir(parents=True)
        self.cfg = self.dir / "config.json"
        self.cfg.write_text(json.dumps({"keep": {"me": 1}}), encoding="utf-8")
        self.patches = [mock.patch.object(ownership, "_config_file", return_value=self.cfg),
                        mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": ""})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def switch(self, on):
        d = json.loads(self.cfg.read_text(encoding="utf-8"))
        d["tag_others"] = on
        self.cfg.write_text(json.dumps(d), encoding="utf-8")

    def song(self, *parts):
        p = self.lib.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p


class LibraryCounts(_Tmp):
    def test_only_songs_that_are_here_count(self):
        """22 Dec 2026: Library said "ReplayGain measured 110%", because songs that left the library stayed in the cache."""
        import common
        P = load_script("dashboard/panels/pipeline.py", "pipeline_counts")
        from sonomill.core import songkey
        self.song(MAIN, "aaaaaaaaaaa.mp3")
        self.song(MAIN, "bbbbbbbbbbb.mp3")
        self.song("My Albums", "Band", "01.flac")
        self.song("My Albums", "._01.flac")
        flac = songkey.of("My Albums/Band/01.flac")
        (self.dir / "ai").mkdir()
        (self.dir / "ai" / "replaygain-cache.json").write_text(json.dumps(
            {k: {} for k in ("aaaaaaaaaaa", flac, "gone0000001", "gone0000002", "gone0000003")}), encoding="utf-8")
        (self.dir / "genre-results.jsonl").write_text("".join(json.dumps({"id": k, "v": 3}) + "\n" for k in ("aaaaaaaaaaa", "gone0000001")),
                                                      encoding="utf-8")
        with mock.patch.object(common, "LIB", self.lib), mock.patch.object(common, "NAV", self.dir), \
                mock.patch.object(P._sp, "AI", self.dir / "ai"), mock.patch.object(P, "others", lambda: {}):
            d = P.get()["data"]
        self.assertEqual((d["library"], d["rg_measured"], d["verdicts"], d["current"]), (3, 2, 1, 1))


class Ownership(_Tmp):
    def test_sonomills_folders(self):
        for rel in (MAIN + "/a.mp3", "full playlist v2/a.mp3", "_store/x/a.flac", "Discovery Trial/a.mp3", "Sources/a.mp3",
                    str(sonopaths.MAIN_NAME) + "/a.mp3", "_quarantine\\a.mp3"):
            self.assertTrue(ownership.is_sonomills(rel), rel)
        for rel in ("a.mp3", "My Albums/a.mp3", MAIN, "_storefront/a.mp3", MAIN + "/../a.mp3", "", "Sources"):
            self.assertFalse(ownership.is_sonomills(rel), rel)

    def test_off_unless_set_true(self):
        self.assertFalse(ownership.write_others())
        for v in ("true", 1, "yes", None, False):
            self.switch(v)
            self.assertFalse(ownership.write_others(), v)
        self.switch(True)
        self.assertTrue(ownership.write_others())

    def test_environment_overrides_the_file(self):
        with mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": "1"}):
            self.assertTrue(ownership.write_others())
        self.switch(True)
        with mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": "off"}):
            self.assertFalse(ownership.write_others())

    def test_unreadable_config_is_off(self):
        self.cfg.write_text("{not json", encoding="utf-8")
        self.assertFalse(ownership.write_others())

    def test_filter_and_split(self):
        mine, theirs = self.song(MAIN, "a.mp3"), self.song("My Albums", "Band", "b.mp3")
        loose, outside = self.song("c.mp3"), self.dir / "elsewhere.mp3"
        ok = ownership.writable_filter(self.lib)
        self.assertEqual([ok(p) for p in (mine, theirs, loose, outside)], [True, False, False, False])
        self.assertEqual(ownership.split([mine, theirs, loose], self.lib), ([mine], [theirs, loose]))
        self.switch(True)
        ok = ownership.writable_filter(self.lib)
        self.assertTrue(all(ok(p) for p in (mine, theirs, loose, outside)))

    def test_note(self):
        self.assertEqual(ownership.note(0), "")
        self.assertIn("1 song Sonomill didn't add", ownership.note(1))
        self.assertIn("3 songs Sonomill didn't add", ownership.note(3))

    def test_set_keeps_the_rest_and_backs_up(self):
        self.assertTrue(ownership.set_write_others(True))
        d = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(d, {"keep": {"me": 1}, "tag_others": True})
        self.assertEqual(len(list(self.dir.glob("config.json.bak-tagothers-*"))), 1)
        self.assertFalse(ownership.set_write_others(True))
        self.assertTrue(ownership.set_write_others(False))
        self.assertIs(json.loads(self.cfg.read_text(encoding="utf-8"))["tag_others"], False)


class ActivityTags(_Tmp):
    def test_apply_changes_skips_and_holds(self):
        from sonomill.tags import activity_tags as at
        mine, theirs = self.song(MAIN, "aaaaaaaaaa1.mp3"), self.song("My Albums", "aaaaaaaaaa2.mp3")
        files = {"aaaaaaaaaa1": [mine], "aaaaaaaaaa2": [theirs]}
        genres = {str(mine): ["Pop"], str(theirs): ["Pop", "Study"]}
        state = {"tags": {"Study": {"added": ["aaaaaaaaaa2"]}}}
        may = ownership.writable_filter(self.lib)
        with mock.patch.object(at, "read_genres", side_effect=lambda p: list(genres[str(p)])), \
                mock.patch.object(at, "write_genres", side_effect=lambda p, g: genres.__setitem__(str(p), list(g))) as wg:
            at.apply_changes(files, [("Study", {"aaaaaaaaaa1"})], state, True, lambda m: None, may_write=may)
        self.assertEqual([Path(c.args[0]) for c in wg.call_args_list], [mine])
        self.assertEqual(genres[str(theirs)], ["Pop", "Study"])      # their file untouched
        # the song tagged earlier stays in the state, so the tag can come off once writing is allowed again
        self.assertEqual(state["tags"]["Study"]["added"], ["aaaaaaaaaa1", "aaaaaaaaaa2"])

    def test_without_a_filter_nothing_changes(self):
        from sonomill.tags import activity_tags as at
        theirs = self.song("My Albums", "aaaaaaaaaa2.mp3")
        with mock.patch.object(at, "read_genres", return_value=["Pop"]), mock.patch.object(at, "write_genres") as wg:
            at.apply_changes({"aaaaaaaaaa2": [theirs]}, [("Study", {"aaaaaaaaaa2"})], {}, True, lambda m: None)
        wg.assert_called_once()


class TempoTags(_Tmp):
    def go(self):
        from sonomill.audio import tempo_tags as tt
        mine, theirs = self.song(MAIN, "aaaaaaaaaa1.mp3"), self.song("My Albums", "aaaaaaaaaa2.mp3")
        changes = [{"id": p.stem, "file": str(p), "before": ["Phonk"], "after": ["Phonk", "Slowed"], "why": "title",
                    "title": p.stem} for p in (mine, theirs)]
        msgs = []
        with mock.patch.object(tt, "plan", return_value=(changes, {"Slowed": 2}, 0, {})), \
                mock.patch.object(tt, "write_genres") as wg:
            rep = tt._run({}, self.lib, self.dir / "tempo", True, False, msgs.append, tiers={})
        return [Path(c.args[0]) for c in wg.call_args_list], rep, msgs, mine

    def test_off_writes_only_sonomills_songs(self):
        wrote, rep, msgs, mine = self.go()
        self.assertEqual(wrote, [mine])
        self.assertEqual(rep["left_alone"], 1)
        self.assertTrue(any("1 song Sonomill didn't add" in m for m in msgs), msgs)

    def test_on_writes_both(self):
        self.switch(True)
        wrote, rep, _msgs, _mine = self.go()
        self.assertEqual(len(wrote), 2)
        self.assertEqual(rep["left_alone"], 0)


class GenreTagger(_Tmp):
    def go(self):
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_others")
        self.song(MAIN, "mine0000001.mp3")
        self.song("My Albums", "their000001.mp3")
        gt.STATE, gt.LOG_FILE = self.dir, self.dir / "log.txt"
        with open(self.dir / "genre-results.jsonl", "w", encoding="utf-8") as f:
            for v in ("mine0000001", "their000001"):
                f.write(json.dumps({"id": v, "gym": False, "genres": ["Rock"], "tagged": ["Pop"]}) + "\n")
        args = argparse.Namespace(music_dir=str(self.lib), apply=True, limit=0, force=False, upgrade=False, redo_genres="",
                                  vocab=None, overwrite=False, no_llm=True, no_youtube=True, threshold=gt.GYM_THRESHOLD,
                                  lm_url="", model="auto", nd_url="http://127.0.0.1:1", nd_user=None, nd_pass=None,
                                  seed_playlist="Gym Seed", seed_file="", ytdlp="yt-dlp", ffmpeg="ffmpeg", cookies_browser="")
        try:
            with mock.patch.object(gt, "gym_external", return_value=True), \
                    mock.patch.object(gt, "fetch_seed_ids", return_value=(set(), None)), \
                    mock.patch.object(gt, "refresh_gym_sources"), \
                    mock.patch.object(gt, "read_tags", return_value={"genre": ["Pop"], "title": "t"}), \
                    mock.patch.object(gt, "write_genres") as wg:
                gt.run(args)
        finally:
            gt.GYM_EXTERNAL = False
        return {Path(c.args[0]).stem for c in wg.call_args_list}, (self.dir / "log.txt").read_text(encoding="utf-8")

    def test_off_writes_only_sonomills_songs(self):
        wrote, log = self.go()
        self.assertEqual(wrote, {"mine0000001"})
        self.assertIn("1 song Sonomill didn't add", log)

    def test_on_writes_both(self):
        self.switch(True)
        wrote, _log = self.go()
        self.assertEqual(wrote, {"mine0000001", "their000001"})


class _FakeTags(dict):
    """Stands in for mutagen's ID3 in the ReplayGain test: tags live in STORE, keyed by file."""
    STORE = {}

    def __init__(self, path):
        super().__init__(self.STORE.get(path, {}))
        self.path = path

    def delall(self, key):
        self.pop(key, None)

    def add(self, frame):
        self[frame.key] = frame

    def save(self, path, **_k):
        self.STORE[path] = dict(self)


class _FakeTXXX:
    def __init__(self, encoding=3, desc="", text=()):
        self.key, self.text = "TXXX:" + desc, list(text)


class ReplayGain(_Tmp):
    def go(self):
        rg = load_script("sonomill/audio/replaygain_scan.py", "replaygain_others")
        mine, theirs = self.song(MAIN, "aaaaaaaaaa1.mp3"), self.song("My Albums", "aaaaaaaaaa2.mp3")
        cache = {p.stem: {"lufs": -12.0, "tp_db": -1.0} for p in (mine, theirs)}
        fake = types.ModuleType("mutagen.id3")
        fake.ID3, fake.TXXX = _FakeTags, _FakeTXXX
        fake.ID3NoHeaderError = type("ID3NoHeaderError", (Exception,), {})
        _FakeTags.STORE = {}
        with mock.patch.dict(sys.modules, {"mutagen.id3": fake}), \
                mock.patch.object(rg, "LIB", self.lib), mock.patch.object(rg, "BACKUP", self.dir / "rg-backup.jsonl"), \
                mock.patch.object(rg, "busy", return_value=[]), mock.patch.object(rg, "load_cache", return_value=cache), \
                mock.patch.object(rg, "load_gym", return_value=set()), mock.patch("builtins.print"):
            rg.apply(0, None, False)
        return {Path(k).stem for k in _FakeTags.STORE}

    def test_off_writes_only_sonomills_songs(self):
        self.assertEqual(self.go(), {"aaaaaaaaaa1"})

    def test_on_writes_both(self):
        self.switch(True)
        self.assertEqual(self.go(), {"aaaaaaaaaa1", "aaaaaaaaaa2"})


class _Confirm(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, m):
        self.logs.append(m)


class LibraryTaggingSwitch(_Tmp):
    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location("panel_pipeline_others", ROOT / "dashboard" / "panels" / "pipeline.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        self.P._own = lambda: ownership
        self.song("My Albums", "a.mp3")
        self.song("My Albums", "b.flac")
        self.song(MAIN, "c.mp3")
        self.libpatch = mock.patch.object(self.P._sp, "LIB", self.lib)
        self.libpatch.start()
        self.alert = mock.patch("admin_alert.notify")      # a real alert went to a server's owner from here (22 Dec 2026)
        self.alert.start()

    def tearDown(self):
        self.alert.stop()
        self.libpatch.stop()
        super().tearDown()

    def test_shows_the_switch_and_counts_their_songs(self):
        self.assertEqual(self.P.others(), {"tag_others": False, "tag_others_chosen": False, "others_songs": 2})

    def test_turning_on_asks_first_then_saves(self):
        with self.assertRaises(_Confirm) as cm:
            self.P.act("tag_others", {"value": "on"}, Ctx())
        self.assertIn("the 2 songs Sonomill didn't add", str(cm.exception))
        self.assertFalse(ownership.write_others())
        ctx = Ctx()
        code, r = self.P.act("tag_others", {"value": "on", "confirmed": True}, ctx)
        self.assertEqual((code, r["changed"], r["tag_others"]), (200, True, True))
        self.assertTrue(ownership.write_others())
        self.assertTrue(ctx.logs)
        self.assertEqual(self.P.others()["tag_others_chosen"], True)

    def test_choosing_off_counts_as_chosen(self):
        code, r = self.P.act("tag_others", {"value": "off", "confirmed": True}, Ctx())
        self.assertEqual((code, r["tag_others"]), (200, False))
        self.assertEqual(json.loads(self.cfg.read_text(encoding="utf-8"))["tag_others"], False)
        code, r = self.P.act("tag_others", {"value": "off"}, Ctx())   # already off and chosen: no question
        self.assertEqual((code, r["changed"]), (200, False))

    def test_bad_value_and_action(self):
        self.assertEqual(self.P.act("tag_others", {"value": "maybe"}, Ctx())[0], 400)
        self.assertEqual(self.P.act("tag_others", "on", Ctx())[0], 400)
        self.assertEqual(self.P.act("nope", {}, Ctx())[0], 404)


class GetStartedStep(unittest.TestCase):
    def test_own_songs_step(self):
        from sonomill.settings import admin_setup as A
        base = {"own_songs": 0, "tag_others_chosen": False, "tag_others": False}

        def step(**f):
            return {s["id"]: s for s in A.evaluate(dict(base, **f), {})}["own_songs"]
        self.assertEqual(step()["status"], "done")
        self.assertEqual(step(own_songs=None)["status"], "unknown")
        s = step(own_songs=120)
        self.assertEqual(s["status"], "todo")
        self.assertEqual(step(own_songs=120, tag_others_chosen=True)["status"], "done")
        self.assertEqual(step(own_songs=120, tag_others_chosen=True, tag_others=True)["status"], "done")


if __name__ == "__main__":
    unittest.main()
