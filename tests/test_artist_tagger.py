r"""artist-tagger.py on temporary copies (OPS-03): plan writes nothing, apply writes only Artist / Album artist / Remixed by /
UPLOADER, the owner's "-" and implausible names are never written, rollback restores the original frames exactly."""
import json, os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import TempCase, load_rooted, make_mp3, make_db, tags, audio_digest, file_digest, jpeg_bytes

PIC = jpeg_bytes()
BASE = {"TIT2": "Some Song", "TALB": "Some Album", "TDRC": "2021"}
SONGS = {   # id -> (starting frames, the owner's answer in the review sheet)
    "vid00000001": (dict(BASE, TPE1="UploaderChannel"), "Real Artist; Guest Artist @remix Editor X"),
    "vid00000002": (dict(BASE, TPE1="Channel Two"), "-"),                       # "-" = leave this song alone
    "vid00000003": (dict(BASE, TPE1="Channel Three"), "Unknown Artist"),        # implausible name, never written
    "vid00000004": (dict(BASE, TPE1="Old Name"), "New Artist"),                 # has an UPLOADER already: it must not be overwritten
}
PATHS = ["BACKUP", "LOGF", "PLAN", "APPROVAL", "LOCK", "REVIEW_TSV", "EVID", "WEB", "CORRECTIONS", "LIB"]


class ArtistTaggerTest(TempCase):
    def setUp(self):
        super().setUp()
        lib = self.t("library"); os.makedirs(os.path.join(lib, "FULL PLAYLIST V2"))   # Sonomill's folder: written with the 48c switch off
        self.files = {i: make_mp3(os.path.join(lib, "FULL PLAYLIST V2", i + ".mp3"), fr, PIC) for i, (fr, _) in SONGS.items()}
        m = load_rooted("sonomill/tags/artist_tagger.py", "artist_tagger_under_test")
        m.set_frames(self.files["vid00000004"], {"UPLOADER": ["Original Uploader"]})
        with open(self.t("review.tsv"), "w", encoding="utf-8") as f:
            f.write("id\tcorrect artist (yours)\n" + "".join("%s\t%s\n" % (i, a) for i, (_, a) in SONGS.items()))
        m.BACKUP, m.LOGF, m.PLAN = self.t("backup.jsonl"), self.t("log.jsonl"), self.t("plan.tsv")
        m.APPROVAL, m.LOCK, m.REVIEW_TSV = self.t("approved.json"), self.t("tagger.lock"), self.t("review.tsv")
        m.EVID, m.WEB, m.CORRECTIONS, m.LIB = self.t("none-evidence.jsonl"), self.t("none-web.jsonl"), self.t("none-corr.tsv"), lib
        m.P = lambda n: os.path.join(self.tmp, n)
        m.pipeline_busy = lambda skip_task=False: None
        self.assertNoLivePaths(m, PATHS)
        self.m = m
        self.before = {i: (tags(p), audio_digest(p)) for i, p in self.files.items()}

    def run_main(self, *args):
        with mock.patch.object(sys, "argv", ["artist-tagger.py", "--music-dir", self.m.LIB] + list(args)):
            try:
                return self.m.main()
            finally:
                if os.path.exists(self.m.LOCK): os.remove(self.m.LOCK)

    def frames(self, i):
        return self.m.read_frames(self.files[i])

    def approve(self):
        with open(self.m.APPROVAL, "w", encoding="utf-8") as f: json.dump({"approved": True}, f)

    def assertOnlyArtistFramesChanged(self, i):
        (text, pics), audio = tags(self.files[i]), audio_digest(self.files[i])
        (old_text, old_pics), old_audio = self.before[i]
        for k in ("TIT2", "TALB", "TDRC"):
            self.assertEqual(text.get(k), old_text.get(k), "%s: %s changed" % (i, k))
        self.assertEqual(pics, old_pics, "%s: cover art changed" % i)
        self.assertEqual(audio, old_audio, "%s: audio bytes changed" % i)

    # ------------------------------------------------------------------ plan and gates
    def test_plan_writes_no_music_file(self):
        d = {i: file_digest(p) for i, p in self.files.items()}
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(d, {i: file_digest(p) for i, p in self.files.items()})
        planned = [l.split("\t")[0] for l in open(self.m.PLAN, encoding="utf-8").read().splitlines()[1:]]
        self.assertEqual(sorted(planned), ["vid00000001", "vid00000004"])

    def test_full_run_refused_without_sign_off(self):
        self.assertEqual(self.run_main("--apply", "--no-db-backup"), 3)
        self.assertEqual(self.frames("vid00000001")["TPE1"], ["UploaderChannel"])

    def test_full_run_refused_without_db_copy_choice(self):
        self.approve()
        self.assertEqual(self.run_main("--apply"), 3)

    def test_refused_while_pipeline_busy(self):
        self.approve()
        self.m.pipeline_busy = lambda skip_task=False: "the YT Playlist Sync task is running"
        self.assertEqual(self.run_main("--apply", "--no-db-backup"), 4)
        self.assertEqual(self.frames("vid00000001")["TPE1"], ["UploaderChannel"])

    # ------------------------------------------------------------------ apply
    def test_test_batch_writes_multi_artist_editor_and_uploader(self):
        self.assertEqual(self.run_main("--apply", "--only", "vid00000001"), 0)
        f = self.frames("vid00000001")
        self.assertEqual(f["TPE1"], ["Real Artist", "Guest Artist"], "multi-valued Artist")
        self.assertEqual(f["TPE2"], ["Real Artist"], "Album artist = primary artist")
        self.assertEqual(f["TPE4"], ["Editor X"], "Remixed by from @remix")
        self.assertEqual(f["UPLOADER"], ["UploaderChannel"], "UPLOADER keeps the old Artist")
        self.assertOnlyArtistFramesChanged("vid00000001")
        self.assertEqual(self.frames("vid00000004")["TPE1"], ["Old Name"], "a song outside --only was written")
        self.assertFalse([x for x in os.listdir(self.tmp) if x.startswith("artist-tags-navidrome-db-")])

    def test_full_run_respects_dash_and_implausible_names_and_keeps_uploader(self):
        self.approve()
        db = make_db(self.t("navidrome.db"))
        self.assertEqual(self.run_main("--apply", "--navidrome-db", db), 0)
        self.assertEqual(self.frames("vid00000002")["TPE1"], ["Channel Two"], "'-' answer was written")
        self.assertEqual(self.frames("vid00000003")["TPE1"], ["Channel Three"], "implausible name was written")
        f4 = self.frames("vid00000004")
        self.assertEqual(f4["TPE1"], ["New Artist"])
        self.assertEqual(f4["UPLOADER"], ["Original Uploader"], "an existing UPLOADER was overwritten")
        self.assertIsNone(f4["TPE4"], "no editor answer, so no Remixed by")
        for i in SONGS: self.assertOnlyArtistFramesChanged(i)
        self.assertTrue([x for x in os.listdir(self.tmp) if x.startswith("artist-tags-navidrome-db-")], "no DB copy before a full run")

    def test_failed_verify_restores_the_original_frames(self):
        real = self.m.set_frames
        def bad(path, values):
            v = dict(values)
            if v.get("TPE1") == ["Real Artist", "Guest Artist"]: v["TPE1"] = ["Wrong"]
            real(path, v)
        self.m.set_frames = bad
        self.assertEqual(self.run_main("--apply", "--only", "vid00000001"), 5)
        self.m.set_frames = real
        f = self.frames("vid00000001")
        self.assertEqual(f["TPE1"], ["UploaderChannel"])
        self.assertIsNone(f["UPLOADER"]); self.assertIsNone(f["TPE4"]); self.assertIsNone(f["TPE2"])

    # ------------------------------------------------------------------ rollback and recovery
    def test_rollback_of_a_run_restores_exactly(self):
        self.approve()
        self.run_main("--apply", "--no-db-backup")
        run = [json.loads(l)["run"] for l in open(self.m.LOGF, encoding="utf-8") if '"start"' in l][-1]
        self.assertEqual(self.run_main("--rollback", "--run", run), 0)
        for i in SONGS:
            self.assertEqual(tags(self.files[i]), self.before[i][0], "%s not back to its original frames" % i)
        self.assertIsNone(self.frames("vid00000001")["UPLOADER"], "rollback must remove an UPLOADER the run added")

    def test_rollback_all_needs_yes(self):
        self.approve()
        self.run_main("--apply", "--no-db-backup")
        self.run_main("--rollback")
        self.assertEqual(self.frames("vid00000001")["TPE1"], ["Real Artist", "Guest Artist"], "rollback all ran without --yes")
        self.run_main("--rollback", "--yes")
        self.assertEqual(self.frames("vid00000001")["TPE1"], ["UploaderChannel"])

    def test_interrupted_write_is_noticed_on_the_next_run(self):
        # a backup record with no write/failed log line = the run died mid-song; a readable file is logged, not touched
        before = self.m.read_frames(self.files["vid00000001"])
        self.m.append(self.m.BACKUP, {"run": "dead-run", "id": "vid00000001", "path": self.files["vid00000001"], "before": before})
        self.m.append(self.m.LOGF, {"run": "dead-run", "event": "start"})
        d = file_digest(self.files["vid00000001"])
        self.m.recover_interrupted()
        events = [json.loads(l) for l in open(self.m.LOGF, encoding="utf-8")]
        self.assertTrue(any(e.get("event") == "recovered" and e.get("id") == "vid00000001" for e in events))
        self.assertEqual(d, file_digest(self.files["vid00000001"]))


if __name__ == "__main__":
    unittest.main()
