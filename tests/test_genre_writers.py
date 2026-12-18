r"""Genre writers on temporary copies (OPS-03): genre-api-apply.py (adds API genres to TCON, rollback) and the TCON writer
of the nightly genre-tagger.py. Only the genre frame may change; everything else, cover art and audio stay as they were."""
import json, os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import TempCase, load_rooted, load_script, make_mp3, make_db, tags, audio_digest, file_digest, jpeg_bytes

PIC = jpeg_bytes()
BASE = {"TIT2": "Song", "TPE1": "Artist", "TPE2": "Artist", "TALB": "Album", "TDRC": "2020"}
SONGS = {   # id -> (genres in the file, proposal artist, current_genres in the proposal, added)
    "gen00000001": (["Pop"], "Artist One", "Pop", "synth-pop"),
    "gen00000002": (["Pop", "Gym"], "Artist Two", "Pop", "synth-pop, r&b"),      # r&b is on 1 song only: dropped (MIN_SONGS 3)
    "gen00000003": (["Rock"], "Artist Three", "Rock", "synth-pop"),
    "gen00000004": (["Pop"], "Jack Harlow", "Pop", "synth-pop"),                 # reviewed-out artist: dropped
    "gen00000005": (["Rock"], "Artist Five", "Pop", "synth-pop"),                # file changed since the proposal: skipped
    "gen00000006": ([], "Artist Six", "", "synth-pop"),                          # no genres at all
}


class GenreApiApplyTest(TempCase):
    def setUp(self):
        super().setUp()
        lib = self.t("library"); os.makedirs(os.path.join(lib, "FULL PLAYLIST V2"))   # Sonomill's folder (48c switch off)
        self.files = {}
        for i, (g, *_r) in SONGS.items():
            p = make_mp3(os.path.join(lib, "FULL PLAYLIST V2", i + ".mp3"), BASE, PIC)
            self.files[i] = p
        with open(self.t("proposals.tsv"), "w", encoding="utf-8") as f:
            f.write("id\tartist\ttitle\tcurrent_genres\tadded\n")
            for i, (_, artist, cur, added) in SONGS.items(): f.write("%s\t%s\tSong\t%s\t%s\n" % (i, artist, cur, added))
        m = load_rooted("sonomill/tags/genre_api_apply.py", "genre_api_apply_under_test")
        for i, (g, *_r) in SONGS.items(): m.write_genres(self.files[i], g)
        m.PROPOSALS, m.FINAL, m.BACKUP, m.LOGF, m.LOCK = (self.t("proposals.tsv"), self.t("final.tsv"), self.t("backup.jsonl"),
                                                          self.t("log.jsonl"), self.t("apply.lock"))
        m.LIB, m.ROOT = lib, self.tmp
        m.P = lambda n: os.path.join(self.tmp, n)
        m.pipeline_busy = lambda: None
        self.assertNoLivePaths(m, ["PROPOSALS", "FINAL", "BACKUP", "LOGF", "LOCK", "LIB", "ROOT"])
        self.m = m
        self.before = {i: (tags(p), audio_digest(p)) for i, p in self.files.items()}

    def run_main(self, *args):
        with mock.patch.object(sys, "argv", ["genre-api-apply.py"] + list(args)):
            try:
                return self.m.main()
            finally:
                if os.path.exists(self.m.LOCK): os.remove(self.m.LOCK)

    def genres(self, i):
        return self.m.read_state(self.files[i])["TCON"]

    def test_dry_run_builds_the_final_list_and_writes_no_music_file(self):
        d = {i: file_digest(p) for i, p in self.files.items()}
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(d, {i: file_digest(p) for i, p in self.files.items()})
        rows = [l.split("\t") for l in open(self.m.FINAL, encoding="utf-8").read().splitlines()[1:]]
        ids = [r[0] for r in rows]
        self.assertNotIn("gen00000004", ids, "a reviewed-out artist was kept")
        added = {r[0]: r[5] for r in rows}
        self.assertEqual(added["gen00000002"], "Synth-Pop", "a genre on fewer than 3 songs was kept, or the name was not prettified")

    def test_apply_refused_without_a_db_copy_choice(self):
        self.assertEqual(self.run_main("--apply"), 3)
        self.assertEqual(self.genres("gen00000001"), ["Pop"])

    def test_apply_adds_genres_and_keeps_everything_else(self):
        self.assertEqual(self.run_main("--apply", "--no-db-backup"), 0)
        self.assertEqual(self.genres("gen00000001"), ["Pop", "Synth-Pop"])
        self.assertEqual(self.genres("gen00000002"), ["Pop", "Gym", "Synth-Pop"], "existing styles such as Gym must stay")
        self.assertEqual(self.genres("gen00000003"), ["Rock", "Synth-Pop"])
        self.assertEqual(self.genres("gen00000004"), ["Pop"], "reviewed-out artist was written")
        self.assertEqual(self.genres("gen00000005"), ["Rock"], "a file that changed since the proposal was written")
        for i in SONGS:
            (text, pics), audio = tags(self.files[i]), audio_digest(self.files[i])
            (old_text, old_pics), old_audio = self.before[i]
            text.pop("TCON", None); old_text.pop("TCON", None)
            self.assertEqual(text, old_text, "%s: a frame other than Genre changed" % i)
            self.assertEqual(pics, old_pics); self.assertEqual(audio, old_audio)
        log = [json.loads(l) for l in open(self.m.LOGF, encoding="utf-8")]
        self.assertTrue(any(r.get("event") == "skip" and r.get("id") == "gen00000005" for r in log), "the skip is not logged")

    def test_apply_with_db_copy(self):
        db = make_db(self.t("navidrome.db"))
        self.assertEqual(self.run_main("--apply", "--navidrome-db", db), 0)
        self.assertTrue([x for x in os.listdir(self.tmp) if x.startswith("genre-api-navidrome-db-")])

    def test_second_apply_changes_nothing(self):
        self.run_main("--apply", "--no-db-backup")
        d = {i: file_digest(p) for i, p in self.files.items()}
        self.assertEqual(self.run_main("--apply", "--no-db-backup"), 0)
        self.assertEqual(d, {i: file_digest(p) for i, p in self.files.items()})

    def test_rollback_restores_the_original_genres(self):
        self.run_main("--apply", "--no-db-backup")
        self.assertEqual(self.run_main("--rollback"), 0)
        for i in SONGS:
            self.assertEqual(tags(self.files[i]), self.before[i][0], "%s not restored" % i)

    def test_song_without_any_genre_gets_the_api_genre(self):
        # Bug found by this test and fixed 20 Nov 2026: an empty current_genres split into [''], so every genre-less song was skipped.
        self.run_main("--apply", "--no-db-backup")
        self.assertEqual(self.genres("gen00000006"), ["Synth-Pop"])


class GenreTaggerWriterTest(TempCase):
    """genre-tagger.py's own TCON writer (used by the nightly genre pass)."""
    def setUp(self):
        super().setUp()
        self.gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_under_test")
        self.f = make_mp3(self.t("song.mp3"), dict(BASE, TCON="Old"), PIC)
        self.before = (tags(self.f), audio_digest(self.f))

    def test_writes_multi_valued_genres_and_keeps_other_frames(self):
        from pathlib import Path
        self.gt.write_genres(Path(self.f), ["Hip Hop", "Phonk", "Gym"])
        self.assertEqual(self.gt.read_tags(Path(self.f))["genre"], ["Hip Hop", "Phonk", "Gym"])
        (text, pics), audio = tags(self.f), audio_digest(self.f)
        text.pop("TCON"); old = dict(self.before[0][0]); old.pop("TCON")
        self.assertEqual(text, old); self.assertEqual(pics, self.before[0][1]); self.assertEqual(audio, self.before[1])

    def test_empty_list_removes_the_genre_frame(self):
        from pathlib import Path
        self.gt.write_genres(Path(self.f), [])
        self.assertEqual(self.gt.read_tags(Path(self.f))["genre"], [])
        self.assertNotIn("TCON", tags(self.f)[0])

    def test_read_tags_of_a_file_without_tags(self):
        from pathlib import Path
        p = self.t("bare.mp3")
        with open(p, "wb") as f: f.write(b"\xff\xfb\x90\x00" + b"\x00" * 413)
        self.assertEqual(self.gt.read_tags(Path(p)), {"title": "", "artist": "", "genre": []})


class GymRedecideTest(TempCase):
    """BUG-02 (7 Dec 2026): phase B2 must not strip Gym from saved seed songs when the seed list cannot be read."""
    def setUp(self):
        super().setUp()
        import argparse
        from pathlib import Path
        self.gt = gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_b2_under_test")
        lib = Path(self.t("library")); (lib / "FULL PLAYLIST V2").mkdir(parents=True)
        self.vids = ["seed0000001", "plst0000001", "othr0000001"]
        for v in self.vids:
            (lib / "FULL PLAYLIST V2" / (v + ".mp3")).write_bytes(b"x")
        gt.STATE = Path(self.tmp)
        gt.LOG_FILE = Path(self.t("log.txt"))
        recs = [{"id": "seed0000001", "seed": True, "gym": True, "gym_src": "seed", "score": 0.1, "genres": ["Pop"], "tagged": ["Pop", "Gym"]},
                {"id": "plst0000001", "seed": False, "gym": True, "gym_src": "playlist", "score": 0.1, "genres": ["Pop"], "tagged": ["Pop", "Gym"]},
                {"id": "othr0000001", "seed": False, "gym": False, "gym_src": "-", "score": 0.1, "genres": ["Pop"], "tagged": ["Pop"]}]
        with open(self.t("genre-results.jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")
        self.args = argparse.Namespace(music_dir=str(lib), apply=True, limit=0, force=False, upgrade=False, redo_genres="",
                                       vocab=None, overwrite=False, no_llm=True, no_youtube=True, threshold=gt.GYM_THRESHOLD,
                                       lm_url="", model="auto", nd_url="http://127.0.0.1:1", nd_user=None, nd_pass=None,
                                       seed_playlist="Gym Seed", seed_file="", ytdlp="yt-dlp", ffmpeg="ffmpeg", cookies_browser="")

    def results(self):
        return self.gt.load_jsonl(self.gt.STATE / "genre-results.jsonl")

    def run_with(self, seed_ids, seed_err):
        gt = self.gt

        def gym_sources():
            gt.GYM_PL, gt.GYM_CLF, gt.GYM_OLD = {"plst0000001"} | {"p%010d" % i for i in range(60)}, {}, set()
        with mock.patch.object(gt, "fetch_seed_ids", return_value=(set(seed_ids), seed_err)), \
                mock.patch.object(gt, "refresh_gym_sources", side_effect=gym_sources), \
                mock.patch.object(gt, "read_tags", return_value={"genre": ["Pop"], "title": "t"}), \
                mock.patch.object(gt, "write_genres") as wg:
            gt.run(self.args)
        return wg

    def test_unreadable_seed_list_keeps_saved_seed_gym(self):
        self.run_with(set(), "could not read seed playlist: timed out")
        self.assertTrue(self.results()["seed0000001"]["gym"])

    def test_saved_seed_stays_gym_when_seed_list_is_empty(self):
        self.run_with(set(), None)
        self.assertTrue(self.results()["seed0000001"]["gym"])
        self.assertTrue(self.results()["plst0000001"]["gym"])
        self.assertFalse(self.results()["othr0000001"]["gym"])


if __name__ == "__main__":
    unittest.main()
