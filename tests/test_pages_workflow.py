"""Pages workflow shape (11 Dec 2026). Three Pages runs failed (1, 7 and 10 Dec) because deploy-pages ran about a
second after upload-pages-artifact in the same job, before GitHub listed the new artifact ("No artifacts named
github-pages were found"). Re-running that job then uploaded a second copy and failed with "Multiple artifacts named
github-pages". GitHub's own Pages starter uploads in a build job and deploys in a separate job that needs it, so the
artifact is listed before deploy looks for it, and "Re-run failed jobs" re-runs only the deploy.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGES = REPO / ".github" / "workflows" / "pages.yml"


def _jobs(text):
    """Job name -> its block of text, from the two-space-indented keys under `jobs:`."""
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):\s*$", body)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


class PagesWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.jobs = _jobs(PAGES.read_text(encoding="utf-8"))

    def test_upload_and_deploy_are_separate_jobs(self):
        self.assertIn("build", self.jobs)
        self.assertIn("deploy", self.jobs)
        self.assertIn("actions/upload-pages-artifact@", self.jobs["build"])
        self.assertNotIn("actions/deploy-pages@", self.jobs["build"])
        self.assertIn("actions/deploy-pages@", self.jobs["deploy"])
        self.assertNotIn("actions/upload-pages-artifact@", self.jobs["deploy"])

    def test_deploy_waits_for_build(self):
        self.assertRegex(self.jobs["deploy"], r"(?m)^    needs: \[?build\]?\s*$")

    def test_deploy_runs_in_pages_environment(self):
        self.assertIn("name: github-pages", self.jobs["deploy"])


if __name__ == "__main__":
    unittest.main()
