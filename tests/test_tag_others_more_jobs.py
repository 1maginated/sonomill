r"""Roadmap 48c (18 Dec 2026): the switch "Write tags into songs Sonomill didn't add" also covers the artist tagger
(run every night by artist-new.py once signed off), albums-apply and genre-api-apply. While it is off, a planned change
to a song outside Sonomill's own folders is skipped with that reason. Tag reads and writes are mocked.
    python -m unittest tests.test_tag_others_more_jobs -v
"""
import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sonopaths  # noqa: E402
from sonomill.tags import ownership  # noqa: E402
from _fixtures import load_script  # noqa: E402

MAIN = sonopaths.LEGACY_MAIN_NAME
REASON = "song Sonomill didn't add (Library > Overview switch is off)"


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.lib = self.dir / "library"
        self.cfg = self.dir / "config.json"
        self.cfg.write_text("{}", encoding="utf-8")
        for p in (mock.patch.object(ownership, "_config_file", return_value=self.cfg),
                  mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": ""})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.td.cleanup)
        self.mine = self.song(MAIN, "aaaaaaaaaa1.mp3")
        self.theirs = self.song("My Albums", "Band", "aaaaaaaaaa2.mp3")

    def song(self, *parts):
        p = self.lib.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p

    def switch(self, on):
        self.cfg.write_text(json.dumps({"tag_others": on}), encoding="utf-8")


class ArtistTagger(_Tmp):
    def plan(self):
        m = load_script("sonomill/tags/artist_tagger.py", "artist_tagger_others")
        dec = {k: {"tier": "evidence:verified", "artist": "Real Artist"} for k in ("aaaaaaaaaa1", "aaaaaaaaaa2")}
        with mock.patch.object(m, "decisions", return_value=(dec, 0)), mock.patch.object(m, "sane", return_value=""), \
                mock.patch.object(m, "read_frames", return_value={"UPLOADER": None}), \
                mock.patch.object(m, "wanted", return_value={"TPE1": ["Real Artist"]}):
            plan, skips, _n, _s = m.build_plan(str(self.lib))
        return {Path(p["path"]).stem for p in plan}, skips

    def test_off_plans_only_sonomills_songs(self):
        planned, skips = self.plan()
        self.assertEqual(planned, {"aaaaaaaaaa1"})
        self.assertEqual(skips[REASON], ["aaaaaaaaaa2"])

    def test_on_plans_both(self):
        self.switch(True)
        planned, skips = self.plan()
        self.assertEqual(planned, {"aaaaaaaaaa1", "aaaaaaaaaa2"})
        self.assertNotIn(REASON, skips)


class AlbumsApply(_Tmp):
    def plan(self):
        m = load_script("sonomill/tags/albums_apply.py", "albums_apply_others")
        tsv = self.dir / "plan.tsv"
        tsv.write_text("id\tvid\toutcome\tproposed_album\tartist\n"
                       "1\taaaaaaaaaa1\tA\tAlbum\tX\n2\taaaaaaaaaa2\tA\tAlbum\tX\n", encoding="utf-8")
        with mock.patch.object(m, "PLAN_TSV", str(tsv)), \
                mock.patch.object(m, "read_frames", return_value={"TALB": None}):
            plan, skips = m.build_plan(str(self.lib))
        return {Path(p["path"]).stem for p in plan}, skips

    def test_off_plans_only_sonomills_songs(self):
        planned, skips = self.plan()
        self.assertEqual(planned, {"aaaaaaaaaa1"})
        self.assertEqual(skips, Counter({REASON: 1}))

    def test_on_plans_both(self):
        self.switch(True)
        planned, _skips = self.plan()
        self.assertEqual(planned, {"aaaaaaaaaa1", "aaaaaaaaaa2"})


class GenreApiApply(unittest.TestCase):
    def test_apply_loop_checks_the_switch(self):
        src = (ROOT / "sonomill" / "tags" / "genre_api_apply.py").read_text(encoding="utf-8")
        self.assertIn("ownership.writable_filter(LIB)", src)
        self.assertIn("if not may_write(path): skipped += 1", src)


if __name__ == "__main__":
    unittest.main()
