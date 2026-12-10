"""The website's mockup covers are real, freely licensed releases (10 Dec 2026). Every cover file needs a credit, every
cover the page uses must exist, and no cover may stand for two different songs or mixes."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
COVERS = SITE / "img" / "covers"
# the same song shown twice on purpose: a video turned into a library song, and one cover before and after its redo
SAME_SONG = {"autobiography": 2, "novi-sad": 2}


class SiteCovers(unittest.TestCase):
    def setUp(self):
        self.html = (SITE / "index.html").read_text(encoding="utf-8")
        self.credits = (COVERS / "CREDITS.md").read_text(encoding="utf-8")
        self.files = sorted(p.stem for p in COVERS.glob("*.webp"))

    def test_every_cover_is_credited_with_a_free_licence(self):
        self.assertTrue(self.files)
        for name in self.files:
            row = next((l for l in self.credits.splitlines() if l.startswith(f"| `{name}.webp`")), None)
            self.assertIsNotNone(row, name)
            self.assertIn("archive.org/details/", row)
            self.assertRegex(row, r"CC BY(-SA)? \d|CC0|Public Domain Mark")
            self.assertNotRegex(row, r"-NC|-ND", name)

    def test_page_covers_exist_and_are_not_reused(self):
        used = re.findall(r'img/covers/([a-z0-9-]+)\.webp', self.html)
        self.assertGreater(len(used), 20)
        for name in set(used):
            self.assertTrue((COVERS / f"{name}.webp").exists(), name)
            self.assertLessEqual(used.count(name), SAME_SONG.get(name, 1), f"{name} is used for more than one song")

    def test_credits_are_linked_from_the_page(self):
        self.assertIn("site/img/covers/CREDITS.md", self.html)


if __name__ == "__main__":
    unittest.main()
