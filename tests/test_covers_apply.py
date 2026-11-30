r"""covers-apply.py on temporary copies: dry run writes nothing, apply swaps only the picture, rollback restores it (OPS-03)."""
import json, os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import TempCase, load_script, make_mp3, make_png, make_db, tags, audio_digest, file_digest, jpeg_bytes

OLD_PIC = jpeg_bytes((90, 90, 200))
FRAMES = {"TIT2": "Song", "TPE1": "Artist", "TALB": "Album", "TCON": "Pop"}
PATHS = ["LIB", "OUT", "JPG", "BAK", "MANIFEST", "LEAVE", "BACKUP", "LOGF", "LOCK", "ROUTING", "ROOT"]


class CoversApplyTest(TempCase):
    def setUp(self):
        super().setUp()
        lib, out = self.t("library", "a"), self.t("covers", "out")
        os.makedirs(lib); os.makedirs(out)
        self.files = {
            "withcover01": make_mp3(os.path.join(lib, "withcover01.mp3"), FRAMES, OLD_PIC),
            "nocover0002": make_mp3(os.path.join(lib, "nocover0002.mp3"), FRAMES, None),
            "square00003": make_mp3(os.path.join(lib, "square00003.mp3"), FRAMES, OLD_PIC),
            "leaveme0004": make_mp3(os.path.join(lib, "leaveme0004.mp3"), FRAMES, OLD_PIC),
        }
        for i in self.files: make_png(os.path.join(out, i + ".png"))
        make_png(os.path.join(out, "nomp3000005.png"))                       # finished cover, but no song in the library
        with open(self.t("covers", "covers-manifest.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"id": "square00003", "cls": "square"}) + "\n")
        with open(self.t("covers-leave-as-is.txt"), "w", encoding="utf-8") as f:
            f.write("leaveme0004  # owner said keep\n")
        m = load_script("covers-apply.py", "covers_apply_under_test")
        m.ROOT, m.LIB, m.COV = self.tmp, self.t("library"), self.t("covers")
        m.OUT, m.JPG, m.BAK = out, self.t("covers", "apply-jpg"), self.t("covers", "backup")
        m.MANIFEST, m.LEAVE = self.t("covers", "covers-manifest.jsonl"), self.t("covers-leave-as-is.txt")
        m.BACKUP, m.LOGF, m.LOCK = self.t("covers-apply-backup.jsonl"), self.t("covers-apply-log.jsonl"), self.t("covers-apply.lock")
        m.ROUTING = self.t("covers", "redo", "routing.json")
        m.P = lambda n: os.path.join(self.tmp, n)
        m.pipeline_busy = lambda: None
        self.assertNoLivePaths(m, PATHS)
        self.m = m
        self.before = {i: (tags(p), audio_digest(p)) for i, p in self.files.items()}

    def run_main(self, *args):
        with mock.patch.object(sys, "argv", ["covers-apply.py"] + list(args)):
            try:
                return self.m.main()
            finally:
                if os.path.exists(self.m.LOCK): os.remove(self.m.LOCK)

    def pics(self, i):
        return tags(self.files[i])[1]

    def test_dry_run_writes_nothing(self):
        d = {i: file_digest(p) for i, p in self.files.items()}
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(d, {i: file_digest(p) for i, p in self.files.items()})
        self.assertFalse(os.path.exists(self.m.BACKUP))

    def test_apply_refused_without_a_db_copy(self):
        self.assertEqual(self.run_main("--apply", "--deadline", "none"), 3)
        self.assertEqual(self.pics("withcover01"), [OLD_PIC])

    def test_apply_swaps_only_the_picture_and_skips_what_it_must(self):
        self.assertEqual(self.run_main("--apply", "--no-db-backup", "--deadline", "none"), 0)
        for i in ("withcover01", "nocover0002"):
            (text, pics), audio = tags(self.files[i]), audio_digest(self.files[i])
            self.assertEqual(len(pics), 1, "%s should hold exactly one picture" % i)
            self.assertNotEqual(pics[0], OLD_PIC)
            self.assertEqual(text, self.before[i][0][0], "%s: other frames changed" % i)
            self.assertEqual(audio, self.before[i][1], "%s: audio bytes changed" % i)
        self.assertEqual(self.pics("square00003"), [OLD_PIC], "a square cover was replaced")
        self.assertEqual(self.pics("leaveme0004"), [OLD_PIC], "a leave-as-is cover was replaced")
        rec = {json.loads(l)["id"]: json.loads(l) for l in open(self.m.BACKUP, encoding="utf-8")}
        self.assertEqual(sorted(rec), ["nocover0002", "withcover01"])
        saved = rec["withcover01"]["old"]
        self.assertEqual(len(saved), 1)
        self.assertEqual(open(saved[0]["file"], "rb").read(), OLD_PIC, "the old cover was not saved before the write")

    def test_apply_with_db_copy(self):
        db = make_db(self.t("navidrome.db"))
        self.assertEqual(self.run_main("--apply", "--navidrome-db", db, "--deadline", "none"), 0)
        self.assertTrue([f for f in os.listdir(self.tmp) if f.startswith("covers-apply-navidrome-db-")])

    def test_second_apply_skips_already_applied(self):
        self.run_main("--apply", "--no-db-backup", "--deadline", "none")
        d = {i: file_digest(p) for i, p in self.files.items()}
        self.assertEqual(self.run_main("--apply", "--no-db-backup", "--deadline", "none"), 0)
        self.assertEqual(d, {i: file_digest(p) for i, p in self.files.items()})

    def test_limit_caps_the_run(self):
        self.run_main("--apply", "--no-db-backup", "--deadline", "none", "--limit", "1")
        written = [json.loads(l) for l in open(self.m.LOGF, encoding="utf-8") if '"write"' in l]
        self.assertEqual(len(written), 1)

    def test_rollback_restores_the_old_picture(self):
        self.run_main("--apply", "--no-db-backup", "--deadline", "none")
        self.assertEqual(self.run_main("--rollback", "withcover01"), 0)
        self.assertEqual(self.pics("withcover01"), [OLD_PIC])
        self.assertEqual(tags(self.files["withcover01"])[0], self.before["withcover01"][0][0])

    def test_rollback_removes_a_cover_from_a_song_that_had_none(self):
        # Bug found and fixed 20 Nov 2026: rollback used to skip songs whose backup held no picture, so they kept the new cover.
        self.run_main("--apply", "--no-db-backup", "--deadline", "none")
        self.run_main("--rollback", "nocover0002")
        self.assertEqual(self.pics("nocover0002"), [])

    def test_rollback_marks_the_song_as_not_applied(self):
        self.run_main("--apply", "--no-db-backup", "--deadline", "none")
        self.run_main("--rollback", "withcover01")
        todo, _ = self.m.candidates(self.m.index_library(self.m.LIB))
        self.assertIn("withcover01", todo)

    def test_selftest_leaves_the_library_alone(self):
        d = {i: file_digest(p) for i, p in self.files.items()}
        with mock.patch.object(sys, "argv", ["covers-apply.py", "--selftest"]):
            self.assertEqual(self.m.main(), 0)
        self.assertEqual(d, {i: file_digest(p) for i, p in self.files.items()})


if __name__ == "__main__":
    unittest.main()
