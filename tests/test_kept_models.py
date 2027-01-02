"""The sound models stay the version this computer has (roadmap 25b, SEC-14, 2 Jan 2027; sonomill/audio/kept.py).
    python -m unittest tests.test_kept_models -v
"""
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sonomill.audio import kept

AUDIO = Path(kept.__file__).parent
MERT, COMMIT = "m-a-p/MERT-v1-95M", "0123456789abcdef" * 2 + "01234567"


class Kind:
    asked = []

    @classmethod
    def from_pretrained(cls, mid, **kw):
        cls.asked.append((mid, kw))
        return cls()


class Kept(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.hub = Path(t.name); Kind.asked = []
        m = mock.patch.object(kept, "cache", lambda: self.hub); m.start(); self.addCleanup(m.stop)

    def have(self, text=COMMIT + "\n"):
        ref = self.hub / "models--m-a-p--MERT-v1-95M" / "refs" / "main"
        ref.parent.mkdir(parents=True); ref.write_text(text)

    def test_the_version_that_is_here_is_named(self):
        self.have()
        kept.load(Kind, MERT, trust_remote_code=True)
        self.assertEqual(Kind.asked, [(MERT, {"trust_remote_code": True, "revision": COMMIT})])

    def test_the_first_time_there_is_none_and_the_next_part_takes_what_came(self):
        kept.load(Kind, MERT); self.have(); kept.load(Kind, MERT)
        self.assertEqual([kw.get("revision") for _, kw in Kind.asked], [None, COMMIT])

    def test_anything_else_in_that_file_names_nothing(self):
        for text in ("", "main", "../../etc", COMMIT[:12]):
            with self.subTest(text), tempfile.TemporaryDirectory() as d:
                ref = Path(d) / "models--a--b" / "refs" / "main"
                ref.parent.mkdir(parents=True); ref.write_text(text)
                self.assertIsNone(kept.version("a/b", d))

    def test_no_sound_script_goes_past_it(self):
        for f in AUDIO.glob("*.py"):
            if f.name != "kept.py":
                self.assertIsNone(re.search(r"(?:Model|Processor|Extractor)\.from_pretrained", f.read_text(encoding="utf-8")), f.name)


if __name__ == "__main__":
    unittest.main()
