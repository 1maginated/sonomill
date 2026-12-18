r"""albums-apply.py on temporary copies: plan writes nothing, apply changes only the Album frame, rollback restores it (OPS-03)."""
import json, os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import TempCase, load_script, make_mp3, make_db, tags, audio_digest, file_digest, jpeg_bytes

PIC = jpeg_bytes()
SONGS = {  # vid -> (outcome, proposed_album, starting frames, has cover)
    "vidA0000001": ("A", "Real Album", {"TIT2": "Song A", "TPE1": "Artist A", "TPE2": "Artist A", "TALB": "Old A", "TDRC": "2020"}, True),
    "vidL0000002": ("L", "", {"TIT2": "Song L", "TPE1": "Artist L", "TALB": "Old L"}, False),
    "vidN0000003": ("C", "", {"TIT2": "Song N", "TPE1": "Artist N"}, True),                         # no Album frame at all
    "vidS0000004": ("S", "Never", {"TIT2": "Song S", "TPE1": "Artist S", "TALB": "Keep S"}, False),  # S rows are never written
    "vidU0000005": ("", "Never", {"TIT2": "Song U", "TPE1": "Artist U", "TALB": "Keep U"}, False),   # unclassified, never written
}


class AlbumsApplyTest(TempCase):
    def setUp(self):
        super().setUp()
        self.lib = self.t("library", "FULL PLAYLIST V2"); os.makedirs(self.lib)   # Sonomill's folder (48c switch off)
        self.files = {}
        for vid, (_, _, frames, pic) in SONGS.items():
            self.files[vid] = make_mp3(os.path.join(self.lib, vid + ".mp3"), frames, PIC if pic else None)
        plan = self.t("album-dryrun.tsv")
        with open(plan, "w", encoding="utf-8") as f:
            f.write("id\tvid\toutcome\tproposed_album\tartist\n")
            for vid, (o, alb, frames, _) in SONGS.items():
                f.write("id-%s\t%s\t%s\t%s\t%s\n" % (vid, vid, o, alb, frames["TPE1"]))
        m = load_script("sonomill/tags/albums_apply.py", "albums_apply_under_test")
        m.PLAN_TSV, m.BACKUP, m.LOGF, m.LOCK = plan, self.t("backup.jsonl"), self.t("log.jsonl"), self.t("apply.lock")
        m.NDB, m.LIB, m.ROOT = make_db(self.t("navidrome.db")), self.t("library"), self.tmp
        m.P = lambda n: os.path.join(self.tmp, n)
        m.pipeline_busy = lambda: None            # do not ask Task Scheduler or look at real locks
        self.assertNoLivePaths(m, ["PLAN_TSV", "BACKUP", "LOGF", "LOCK", "NDB", "LIB", "ROOT"])
        self.m = m
        self.before = {vid: (tags(p), audio_digest(p)) for vid, p in self.files.items()}

    def run_main(self, *args):
        with mock.patch.object(sys, "argv", ["albums-apply.py", "--music-dir", self.t("library")] + list(args)):
            try:
                return self.m.main()
            finally:
                if os.path.exists(self.m.LOCK): os.remove(self.m.LOCK)   # same process would otherwise see its own live lock

    def run_ids(self):
        return [json.loads(l)["run"] for l in open(self.m.LOGF, encoding="utf-8") if '"start"' in l]

    def album(self, vid):
        return tags(self.files[vid])[0].get("TALB")

    # ------------------------------------------------------------------ plan
    def test_plan_only_writes_nothing(self):
        digests = {vid: file_digest(p) for vid, p in self.files.items()}
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(digests, {vid: file_digest(p) for vid, p in self.files.items()})
        self.assertFalse(os.path.exists(self.m.BACKUP))

    def test_full_run_needs_yes(self):
        self.assertEqual(self.run_main("--apply"), 3)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])

    # ------------------------------------------------------------------ apply
    def test_test_batch_changes_only_the_album_frame(self):
        self.assertEqual(self.run_main("--apply", "--only", "id-vidA0000001"), 0)
        (text, pics), audio = tags(self.files["vidA0000001"]), audio_digest(self.files["vidA0000001"])
        (old_text, old_pics), old_audio = self.before["vidA0000001"]
        self.assertEqual(text.pop("TALB"), ["Real Album"])
        old_text.pop("TALB")
        self.assertEqual(text, old_text, "frames other than Album changed")
        self.assertEqual(pics, old_pics, "cover art changed")
        self.assertEqual(audio, old_audio, "audio bytes changed")
        self.assertEqual(self.album("vidL0000002"), ["Old L"], "a song outside --only was written")
        self.assertFalse([f for f in os.listdir(self.tmp) if f.startswith("album-apply-navidrome-db-")], "test batch should not copy the DB")
        rec = [json.loads(l) for l in open(self.m.BACKUP, encoding="utf-8")]
        self.assertEqual([r["id"] for r in rec], ["id-vidA0000001"])
        self.assertEqual(rec[0]["before"]["TALB"], ["Old A"])

    def test_full_run_writes_planned_rows_and_copies_db(self):
        self.assertEqual(self.run_main("--apply", "--yes"), 0)
        self.assertEqual(self.album("vidA0000001"), ["Real Album"])
        self.assertEqual(self.album("vidL0000002"), ["Singles"])
        self.assertEqual(self.album("vidN0000003"), ["Singles"])
        self.assertEqual(self.album("vidS0000004"), ["Keep S"], "an S row was written")
        self.assertEqual(self.album("vidU0000005"), ["Keep U"], "an unclassified row was written")
        copies = [f for f in os.listdir(self.tmp) if f.startswith("album-apply-navidrome-db-")]
        self.assertEqual(len(copies), 1, "a full run must take a DB copy first")
        for vid in SONGS:
            self.assertEqual(audio_digest(self.files[vid]), self.before[vid][1])

    def test_second_run_finds_nothing_left(self):
        self.run_main("--apply", "--yes")
        digests = {vid: file_digest(p) for vid, p in self.files.items()}
        self.assertEqual(self.run_main("--apply", "--yes"), 0)
        self.assertEqual(digests, {vid: file_digest(p) for vid, p in self.files.items()})

    def test_failed_verify_restores_the_old_album(self):
        real = self.m.set_album
        def bad_write(path, album):            # simulates a write that lands the wrong value
            real(path, "WRONG" if album == "Real Album" else album)
        self.m.set_album = bad_write
        self.assertEqual(self.run_main("--apply", "--only", "id-vidA0000001"), 5)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])
        log = [json.loads(l) for l in open(self.m.LOGF, encoding="utf-8")]
        self.assertIn("failed", [r["event"] for r in log])

    # ------------------------------------------------------------------ rollback
    def test_rollback_of_one_run_restores_every_song(self):
        self.run_main("--apply", "--yes")
        run = self.run_ids()[-1]
        self.assertEqual(self.run_main("--rollback", "--run", run), 0)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])
        self.assertEqual(self.album("vidL0000002"), ["Old L"])
        self.assertIsNone(self.album("vidN0000003"), "a song that had no Album frame must get none back")
        for vid in SONGS:
            self.assertEqual(tags(self.files[vid]), self.before[vid][0], "%s not back to its original tags" % vid)

    def test_rollback_all_needs_yes(self):
        self.run_main("--apply", "--yes")
        self.assertEqual(self.run_main("--rollback"), 0)
        self.assertEqual(self.album("vidA0000001"), ["Real Album"], "rollback all ran without --yes")
        self.assertEqual(self.run_main("--rollback", "--yes"), 0)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])

    def test_rollback_after_two_runs_returns_the_original_not_the_middle_state(self):
        self.run_main("--apply", "--only", "id-vidA0000001")
        with open(self.m.PLAN_TSV, "a", encoding="utf-8") as f:   # a later plan changes the same song again
            f.write("id-vidA0000001\tvidA0000001\tA\tSecond Album\tArtist A\n")
        self.run_main("--apply", "--yes")
        self.assertEqual(self.run_main("--rollback", "--yes"), 0)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])

    def test_plan_option_uses_another_plan_file(self):
        # 20 Nov 2026: singles-name-preview.py writes plans in the same columns; --plan applies one without touching the default plan
        alt = self.t("singles-plan-edits.tsv")
        with open(alt, "w", encoding="utf-8") as f:
            f.write("id\tvid\toutcome\tproposed_album\tartist\nalt-L\tvidL0000002\tA\tArtist L - Edits & Singles\tArtist L\n")
        self.assertEqual(self.run_main("--plan", alt, "--apply", "--only", "alt-L"), 0)
        self.assertEqual(self.album("vidL0000002"), ["Artist L - Edits & Singles"])
        self.assertEqual(self.album("vidA0000001"), ["Old A"], "a song from the default plan was written")
        run = self.run_ids()[-1]
        self.assertEqual(self.run_main("--rollback", "--run", run), 0)
        self.assertEqual(self.album("vidL0000002"), ["Old L"])

    def test_plan_option_refuses_a_missing_file(self):
        self.assertEqual(self.run_main("--plan", self.t("nope.tsv"), "--apply", "--yes"), 2)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])

    def test_refuses_while_pipeline_busy(self):
        self.m.pipeline_busy = lambda: "the YT Playlist Sync task is running"
        self.assertEqual(self.run_main("--apply", "--yes"), 4)
        self.assertEqual(self.album("vidA0000001"), ["Old A"])


if __name__ == "__main__":
    unittest.main()
