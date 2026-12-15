"""Changelog fragments (15 Dec 2026): each PR adds changelog.d/<topic>.<kind>.md instead of editing CHANGELOG.md, so open
PRs stop conflicting. tools/changelog.py checks and folds them in; the release refuses while any are left.
    python -m unittest tests.test_changelog_fragments -v
"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CL = load("changelog_tool", REPO / "tools" / "changelog.py")
sys.path.insert(0, str(REPO / ".github" / "scripts"))
RN = load("release_notes", REPO / ".github" / "scripts" / "release_notes.py")

LOG = """# Changelog

Intro.

## [Unreleased]

### Added

- Old feature.

### Fixed

- Old fix.

## [0.2.0] - 2026-12-11

### Added

- Released thing.
"""


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "changelog.d").mkdir()
        (self.repo / "changelog.d" / "README.md").write_text("# how\n", encoding="utf-8")
        (self.repo / "CHANGELOG.md").write_text(LOG, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def frag(self, name, text):
        (self.repo / "changelog.d" / name).write_text(text, encoding="utf-8")


class Fragments(Tmp):
    def test_no_fragments_changes_nothing(self):
        self.assertEqual(CL.merge(LOG, []), LOG)
        self.assertEqual(CL.merge(REPO.joinpath("CHANGELOG.md").read_text(encoding="utf-8"), []),
                         REPO.joinpath("CHANGELOG.md").read_text(encoding="utf-8"))

    def test_collect_folds_into_unreleased_and_deletes(self):
        self.frag("wallpapers.added.md", "- New wallpapers.\n  Second line.\n")
        self.frag("curator.fixed.md", "- Curator fix.\n")
        self.frag("old-flag.removed.md", "- Old flag gone.\n")
        self.assertEqual(CL.main(["--collect"], repo=self.repo), 0)
        text = (self.repo / "CHANGELOG.md").read_text(encoding="utf-8")
        unreleased = text[text.index("## [Unreleased]"):text.index("## [0.2.0]")]
        self.assertIn("- Old feature.\n- New wallpapers.\n  Second line.\n", unreleased)
        self.assertIn("- Old fix.\n- Curator fix.\n", unreleased)
        self.assertIn("### Removed\n\n- Old flag gone.\n", unreleased)
        self.assertLess(unreleased.index("### Fixed"), unreleased.index("### Removed"))
        self.assertTrue(text.endswith("## [0.2.0] - 2026-12-11\n\n### Added\n\n- Released thing.\n"))
        left = sorted(p.name for p in (self.repo / "changelog.d").iterdir())
        self.assertEqual(left, ["README.md"])

    def test_bad_fragments_are_named(self):
        self.frag("whatever.md", "- x\n")
        self.frag("thing.improved.md", "- x\n")
        self.frag("empty.fixed.md", "\n")
        self.frag("head.added.md", "- x\n### Added\n")
        with self.assertRaises(ValueError) as e:
            CL.fragments(self.repo / "changelog.d")
        for name in ("whatever.md", "thing.improved.md", "empty.fixed.md", "head.added.md"):
            self.assertIn(name, str(e.exception))
        self.assertEqual(CL.main(["--collect"], repo=self.repo), 1)
        self.assertEqual((self.repo / "CHANGELOG.md").read_text(encoding="utf-8"), LOG, "nothing written on errors")

    def test_preview_writes_nothing(self):
        self.frag("x.added.md", "- X.\n")
        self.assertEqual(CL.main([], repo=self.repo), 0)
        self.assertEqual((self.repo / "CHANGELOG.md").read_text(encoding="utf-8"), LOG)
        self.assertTrue((self.repo / "changelog.d" / "x.added.md").exists())


class Release(Tmp):
    def setUp(self):
        super().setUp()
        (self.repo / "sonomill").mkdir()
        (self.repo / "sonomill" / "__init__.py").write_text('__version__ = "0.2.0"\n', encoding="utf-8")

    def test_release_refuses_while_fragments_are_left(self):
        self.frag("late.fixed.md", "- Late fix.\n")
        notes, err = RN.check("0.2.0", repo=self.repo)
        self.assertIsNone(notes)
        self.assertIn("late.fixed.md", err)
        (self.repo / "changelog.d" / "late.fixed.md").unlink()
        notes, err = RN.check("0.2.0", repo=self.repo)
        self.assertIsNone(err)
        self.assertIn("Released thing", notes)


class TheRealFolder(unittest.TestCase):
    def test_every_fragment_in_the_repo_is_valid(self):
        CL.fragments(REPO / "changelog.d")              # raises with every bad name or text

    def test_readme_explains_it(self):
        self.assertIn("<topic>.<kind>.md", (REPO / "changelog.d" / "README.md").read_text(encoding="utf-8"))
        self.assertIn("changelog.d", (REPO / "CHANGELOG.md").read_text(encoding="utf-8")[:900])


if __name__ == "__main__":
    unittest.main()
