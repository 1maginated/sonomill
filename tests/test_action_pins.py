r"""GitHub Actions pinned to commit SHAs (14 Dec 2026, roadmap item 25a, DEP-10).

A tag such as v7 can be moved to other code by whoever controls the action's repository; a full commit SHA can't. Each
pin keeps its version as a comment, which Dependabot ("github-actions" in .github/dependabot.yml) reads and updates.
    python -m unittest tests.test_action_pins -v
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$")


class ActionPins(unittest.TestCase):
    def test_every_outside_action_is_pinned_to_a_sha_with_its_version(self):
        seen = 0
        for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            for n, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
                m = USES.match(line)
                if not m or m.group(1).startswith("./"):
                    continue
                seen += 1
                ref, rest = m.group(1), m.group(2)
                self.assertRegex(ref, r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$", "%s:%d is not pinned to a full commit SHA" % (wf.name, n))
                self.assertRegex(rest, r"^\s+#\s+v\d+\.\d+\.\d+\s*$", "%s:%d needs its version as a comment" % (wf.name, n))
        self.assertGreater(seen, 0)

    def test_dependabot_still_updates_the_actions(self):
        self.assertIn('package-ecosystem: "github-actions"', (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
