"""Cleanup sweep (roadmap item 32, 13 Dec 2026): leftovers removed from the repo stay removed.

Each entry is a file that a cleanup PR took out because nothing loaded, routed or imported it any more.
The test fails if one comes back, or if live code starts pointing at it again."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from tests.repofiles import files, present  # noqa: E402  (live installs: only tracked files count)

REMOVED = {
    # old copy of the cover review page; /review (cover_review.py, cover-review.html) replaced it
    "dashboard/coverreview.py": "coverreview",
    "dashboard/static/covers-review.html": "covers-review",
    # 15 Dec 2026 (owner's decision): the classic cover review and its tools; Library > Cover review replaced them
    "dashboard/cover_review.py": "cover_review as",
    "dashboard/static/cover-review.html": "cover-review.html",
    "dashboard/panels/review.py": "panel/review'",
    "dashboard/static/app/js/widgets/covreview.js": "covreview",
    "covers-apply.py": "covers-apply.py",
    "covers_checker.py": "import covers_checker",
    "covers_checker_score.py": "covers_checker_score",
    "covers_precheck.py": "covers_precheck",
    # placeholder page from the UI redesign; every page it stood in for is built
    "dashboard/static/app/js/pages/stub.js": "stub.js",
}


class RemovedStaysRemoved(unittest.TestCase):
    def test_files_are_gone(self):
        for rel in REMOVED:
            self.assertFalse(present(ROOT / rel), rel)

    def test_nothing_live_points_at_them(self):
        for rel, needle in REMOVED.items():
            hits = []
            for p in files(ROOT / "dashboard", "*", recursive=True):
                if p.suffix not in (".py", ".js", ".html") or "__pycache__" in p.parts:
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
                # coverreview.js is the live page; only the bare module or old route name counts
                if needle == "coverreview":
                    if "import coverreview" in text or "from coverreview" in text:
                        hits.append(str(p))
                elif needle in text:
                    hits.append(str(p))
            self.assertEqual(hits, [], rel)


if __name__ == "__main__":
    unittest.main()
