"""The original server's personal tools and finished experiments stay out of the app (critique verdict, Dec 2026),
and artist-tagger.py still matches artist names without them."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.repofiles import files, present  # noqa: E402  (live installs: only tracked files count)


class Removed(unittest.TestCase):
    def test_files_are_gone(self):
        for name in ("drivefs_status.py", "artist-web-test.py", "artist-tier-v2.py"):
            self.assertFalse(present(ROOT / name), name)

    def test_nothing_refers_to_them(self):
        for f in files(ROOT, "*.py") + files(ROOT / "dashboard", "*.py", recursive=True):
            src = f.read_text(encoding="utf-8", errors="ignore")
            for name in ("drivefs_status", "artist-web-test", "artist-tier-v2"):
                self.assertNotIn(name, src, f"{f.name} still names {name}")

    def test_experiment_key_is_gone(self):
        from sonomill.core import sonokeys
        self.assertNotIn("tavily_api_key", sonokeys.SERVICES)


class ArtistNames(unittest.TestCase):
    def setUp(self):
        from sonomill.tags import artist_names
        self.n = artist_names

    def test_fold_ignores_case_accents_and_punctuation(self):
        self.assertEqual(self.n.fold("Fousheé"), self.n.fold("foushee"))
        self.assertEqual(self.n.fold("AC/DC"), "acdc")

    def test_same_accepts_containment_and_rejects_empty(self):
        self.assertTrue(self.n.same("Daft Punk", "Daft Punk & Pharrell Williams"))
        self.assertFalse(self.n.same("", "Daft Punk"))
        self.assertFalse(self.n.same("Drake", "Kendrick Lamar"))

    def test_aliases_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "artist-aliases.tsv"
            p.write_text("kind\ta\tb\nalias\tКатя Лель\tKatya Lel\n", encoding="utf-8")
            al = self.n.load_aliases(p)
        self.assertIn(self.n.fold("Katya Lel"), al[self.n.fold("Катя Лель")])


if __name__ == "__main__":
    unittest.main()
