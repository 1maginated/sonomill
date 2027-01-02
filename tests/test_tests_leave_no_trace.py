"""22 Dec 2026: running the tests on a live server put "password changed for lena" in that server's own dashboard.log and
overwrote its list of delivered alerts. tests.yml checks after each run that nothing was written into the app folder; this
finds the most likely way back in, a test that starts the dashboard's server with its real log."""
import re
import shutil
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class NoTrace(unittest.TestCase):
    def test_a_test_that_loads_the_dashboard_server_turns_its_log_away(self):
        bad = []
        for p in sorted(HERE.glob("test_*.py")):
            for m in re.finditer(r"(?m)^[ \t]*import server(?: as (\w+))?[ \t]*(?:#.*)?\n(.*)", p.read_text(encoding="utf-8")):
                if not m.group(2).strip().startswith((m.group(1) or "server") + ".LOG ="):
                    bad.append(p.name)
        self.assertEqual(bad, [])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_no_real_tailnet_name_or_address_in_the_repo(self):
        """Examples use 100.64.0.x and tail1234; anything else is somebody's own server."""
        import subprocess
        files = subprocess.run(["git", "ls-files"], cwd=str(HERE.parent), capture_output=True, text=True).stdout.split("\n")
        bad = set()
        for f in files:
            p = HERE.parent / f
            if not f or not p.is_file() or p.suffix.lower() in (".png", ".webp", ".jpg", ".mp4", ".ndp", ".woff2", ".onnx"):
                continue
            bad.update("%s: %s" % (f, m) for m in re.findall(r"\btail[0-9a-f]{6}\.ts\.net\b", p.read_text(encoding="utf-8", errors="replace")))
        self.assertEqual(sorted(bad), [])

    def test_the_workflow_checks_what_a_run_leaves_behind(self):
        text = (HERE.parent / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("unittest discover"), text.index("git status --porcelain --ignored"))


if __name__ == "__main__":
    unittest.main()
