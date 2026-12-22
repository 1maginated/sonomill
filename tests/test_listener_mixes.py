"""22 Dec 2026 (roadmap 48i): the nightly mix finder reads every enabled listener's library, so a long mix only a listener has is
kept out of their song lists and its chapters count, like the owner's. Runs on a made-up Navidrome database.
    python -m unittest tests.test_listener_mixes -v
"""
import json
import os
import shutil
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase  # noqa: E402
from sonomill.core import ndread  # noqa: E402
from sonomill.core import users  # noqa: E402
from sonomill.audio import mix_detect as md  # noqa: E402
from sonomill.mixes import video_mixes as vm  # noqa: E402
from sonomill.tags import formats  # noqa: E402

LIBS = {"u1": 1, "u2": 2, "u3": 3}


class ListenerMixes(TempCase):
    def setUp(self):
        super().setUp()
        self.lib = Path(self.t("library"))
        for rel in ("Main/shared00001.mp3", "_store/theirs00001.mp3", "Main/01 Intro.flac"):
            (self.lib / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.lib / rel).write_bytes(b"x")
        self.db = self.t("nd.db")
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE media_file (id, path, title, artist, album, duration, missing, library_id)")
        con.executemany("INSERT INTO media_file VALUES (?,?,?,?,?,?,?,?)", [
            ("own1", "Main/shared00001.mp3", "Shared mix", "Up", "", 3600, 0, 1),
            ("own2", "Main/amv00000001.mp3", "Hero AMV edit", "Up", "", 200, 0, 1),
            ("u2-1", "songs/shared00001.mp3", "Shared mix", "Up", "", 3600, 0, 2),
            ("u2-2", "songs/theirs00001.mp3", "Late night mix", "DJ", "", 5400, 0, 2),
            ("u2-3", "songs/amv00000002.mp3", "Other AMV edit", "Up", "", 200, 0, 2),
            ("u2-4", "Album/01 Intro.flac", "Intro", "Band", "", 700, 0, 2),
            ("u2-5", "songs/gone0000001.mp3", "Gone mix", "DJ", "", 5400, 1, 2),
            ("u3-1", "songs/off00000001.mp3", "Switched off mix", "DJ", "", 5400, 0, 3)])
        con.commit()
        con.close()
        self.out = Path(self.t("digest"))
        self.out.mkdir()
        self.read, self.people = [], ["u1", "u2"]

        def copy(_db):
            dst = self.t("snap", "nd.db")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(self.db, dst)
            return dst

        def chapters(path):
            self.read.append(Path(path).relative_to(self.lib).as_posix())
            return [(0, "One"), (900, "Two")] if "theirs" in str(path) else []

        for p in (mock.patch.object(md, "db_copy", copy), mock.patch.object(formats, "chapters", chapters),
                  mock.patch.object(ndread, "lib_sql", lambda a="", uid=None, con=None, own_only=False: (" library_id = ? ", [LIBS[uid or "u1"]])),
                  mock.patch.object(ndread, "connect", lambda **k: sqlite3.connect(self.db)),
                  mock.patch.object(users, "all", lambda feature=None: [{"uid": u} for u in self.people]),
                  mock.patch.object(md, "OUT_TSV", self.out / "mix-candidates.tsv"), mock.patch.object(md, "OUT_MD", self.out / "c.md"),
                  mock.patch.object(md, "OUT_CHAPTERS", self.out / "mix-chapters.json"),
                  mock.patch.object(vm, "TSV", self.out / "mix-candidates.tsv"), mock.patch.object(vm, "OUT", self.out / "mix-exclude.json")):
            p.start()
            self.addCleanup(p.stop)

    def night(self):
        self.assertEqual(md.main(["--db", "unused", "--lib", str(self.lib)]), 0)
        vm.build()
        return (json.loads((self.out / "mix-chapters.json").read_text(encoding="utf-8"))["items"],
                {i["stem"]: i["class"] for i in json.loads((self.out / "mix-exclude.json").read_text(encoding="utf-8"))["items"]})

    def test_a_mix_only_a_listener_has(self):
        items, left_out = self.night()
        self.assertEqual(items["theirs00001"]["chapters"], [[0, "One"], [900, "Two"]])
        self.assertEqual(items["theirs00001"]["path"], "_store/theirs00001.mp3", "found in the shared store by its id")
        self.assertEqual(left_out["theirs00001"], "mix")
        self.assertNotIn("gone0000001", left_out)
        self.assertNotIn("off00000001", left_out, "a listener who is switched off isn't read")

    def test_a_song_in_two_libraries_is_read_once(self):
        _items, left_out = self.night()
        self.assertEqual(left_out["shared00001"], "mix")
        self.assertEqual(self.read.count("Main/shared00001.mp3"), 1)
        rows = (self.out / "mix-candidates.tsv").read_text(encoding="utf-8")
        self.assertIn("own1", rows)
        self.assertNotIn("u2-1", rows)

    def test_a_common_file_name_never_reads_someone_elses_song(self):
        self.night()
        self.assertNotIn("Main/01 Intro.flac", self.read)

    def test_the_anime_edit_rule_stays_with_the_owners_library(self):
        _items, left_out = self.night()
        self.assertEqual(left_out["amv00000001"], "amv_edit")
        self.assertNotIn("amv00000002", left_out)

    def test_multi_user_off_reads_the_owner_only(self):
        self.people = ["u1"]
        items, left_out = self.night()
        self.assertEqual((set(items), "theirs00001" in left_out), ({"shared00001"}, False))


if __name__ == "__main__":
    unittest.main()
