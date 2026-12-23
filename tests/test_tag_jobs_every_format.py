r"""Roadmap 48a (18 Dec 2026): the genre tagger, the activity tags and the tempo tags list every format
sonomill/tags/formats.py reads and writes (MP3, FLAC, Ogg, Opus, M4A, MP4), not only MP3s. The 48c switch still decides
whether songs Sonomill didn't add are written. Everything runs in a temporary folder; tag reads and writes are mocked.
    python -m unittest tests.test_tag_jobs_every_format -v
"""
import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sonopaths  # noqa: E402
from sonomill.tags import formats, ownership  # noqa: E402
from _fixtures import load_script  # noqa: E402

MAIN = sonopaths.LEGACY_MAIN_NAME


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.lib = self.dir / "library"
        (self.lib / MAIN).mkdir(parents=True)
        self.cfg = self.dir / "config.json"
        self.cfg.write_text(json.dumps({"tag_others": True}), encoding="utf-8")
        self.patches = [mock.patch.object(ownership, "_config_file", return_value=self.cfg),
                        mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": ""})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def song(self, *parts):
        p = self.lib.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p


class AudioFiles(_Tmp):
    def test_lists_every_writable_format_and_skips_the_rest(self):
        keep = [self.song(MAIN, "aaaaaaaaaa1.mp3"), self.song("Albums", "Band", "01 Song.flac"),
                self.song("Albums", "Band", "02 Song.OGG"), self.song("Albums", "x.opus"),
                self.song("Albums", "y.m4a"), self.song("Albums", "z.mp4")]
        self.song("Albums", "cover.jpg")
        self.song("Albums", "old.wav")                      # read elsewhere, but no Genre field Sonomill writes
        self.song("Albums", "._01 Song.flac")               # macOS companion file
        self.song(".trash", "gone.mp3")                     # hidden folder
        (self.lib / "Albums" / "folder.mp3").mkdir()        # a folder named like a song
        self.assertEqual(formats.audio_files(self.lib), sorted(keep))

    def test_length_is_zero_when_unreadable(self):
        p = self.song("Albums", "broken.flac")
        with mock.patch.object(formats, "_open", side_effect=ValueError("nope")):
            self.assertEqual(formats.length(p), 0.0)


class ActivityTagsFiles(_Tmp):
    def test_library_files_keys_every_format(self):
        from sonomill.tags import activity_tags as at
        from sonomill.core import songkey
        mp3, flac = self.song(MAIN, "aaaaaaaaaa1.mp3"), self.song("Albums", "Band", "01 Song.flac")
        self.song("Albums", "old.wav")
        files = at.library_files(self.lib)
        self.assertEqual(files["aaaaaaaaaa1"], [mp3])
        self.assertEqual(files[songkey.of(flac)], [flac])
        self.assertEqual(len(files), 2)


class TempoTagsFiles(_Tmp):
    def test_run_plans_and_writes_a_flac(self):
        from sonomill.audio import tempo_tags as tt
        from sonomill.core import songkey
        flac = self.song("Albums", "Band", "Song (Slowed).flac")
        mp3 = self.song(MAIN, "aaaaaaaaaa1.mp3")
        titles = {str(flac): "Song (Slowed)", str(mp3): "Plain song"}
        with mock.patch.object(tt, "read_tags", side_effect=lambda p: {"title": titles[str(p)], "artist": "",
                                                                         "genre": ["Phonk"]}), \
                mock.patch.object(tt, "write_genres") as wg:
            rep = tt._run({}, self.lib, self.dir / "tempo", True, False, lambda m: None, tiers={})
        self.assertEqual(rep["library"], 2)
        self.assertEqual([(Path(c.args[0]), c.args[1]) for c in wg.call_args_list], [(flac, ["Phonk", "Slowed"])])
        row = json.loads((self.dir / "tempo" / "changes.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(row["id"], songkey.of(flac))

    def test_mp3_ids_keep_the_file_name(self):
        from sonomill.audio import tempo_tags as tt
        mp3 = self.song(MAIN, "aaaaaaaaaa1 (Slowed).mp3")
        with mock.patch.object(tt, "read_tags", return_value={"title": "x (Slowed)", "artist": "", "genre": []}):
            changes, *_ = tt.plan([mp3], tt.settings({}), {})
        self.assertEqual(changes[0]["id"], "aaaaaaaaaa1 (Slowed)")


class GenreTaggerFiles(_Tmp):
    def setUp(self):
        super().setUp()
        self.gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_every_format")

    def test_fetch_yt_meta_skips_names_that_are_not_youtube_ids(self):
        with mock.patch.object(self.gt.subprocess, "run") as run:
            rec = self.gt.fetch_yt_meta("f-0123456789abcdef", argparse.Namespace(ytdlp="yt-dlp", cookies_browser=""))
        import sonopaths                       # 23 Dec 2026: YouTube tags use the YouTube cookies setting, not always Firefox
        import types
        for browser, setting, want in ((None, [], False), (None, ["--cookies", "c.txt"], True), ("", ["--cookies", "c.txt"], False)):
            seen = []
            with mock.patch.object(self.gt.subprocess, "run", lambda cmd, **kw: (seen.append(cmd), types.SimpleNamespace(returncode=1, stdout=b"", stderr=b""))[1]), \
                    mock.patch.object(sonopaths, "ytdlp_cookie_args", lambda: setting):
                self.gt.fetch_yt_meta("aaaaaaaaaaa", argparse.Namespace(ytdlp="yt-dlp", cookies_browser=browser))
            self.assertEqual("c.txt" in seen[0], want)
            self.assertNotIn("firefox", seen[0])
        run.assert_not_called()
        self.assertFalse(rec["temporary"])
        self.assertIn("not a YouTube id", rec["error"])

    def test_audio_exts_cover_every_written_format(self):
        self.assertEqual(self.gt.AUDIO_EXTS, formats.EXTS)

    def test_run_writes_a_flac(self):
        gt = self.gt
        flac = self.song("Albums", "Band", "01 Song.flac")
        mp3 = self.song(MAIN, "mine0000001.mp3")
        gt.STATE, gt.LOG_FILE = self.dir, self.dir / "log.txt"
        with open(self.dir / "genre-results.jsonl", "w", encoding="utf-8") as f:
            for v in (gt.video_id(flac), gt.video_id(mp3)):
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
        self.assertEqual({Path(c.args[0]) for c in wg.call_args_list}, {flac, mp3})
        self.assertIn("2 songs found.", (self.dir / "log.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
