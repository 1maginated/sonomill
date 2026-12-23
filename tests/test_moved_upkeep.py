"""22 Dec 2026, cleanup stage 4: feedhealth, funnelstat, publicpath, diskguard, sysstat, gap-notice and deps-check live in
sonomill/ops/. all but sysstat keep an old file, run by a task (boot-check.ps1, run-digest.ps1, the direct path's task) or
used by a server's own scripts; sysstat's name works in the schedule and `sonomill script`."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import TempCase, old_files  # noqa: E402

MOVED = {"feedhealth": "feedhealth", "funnelstat": "funnelstat", "sysstat": "sysstat", "diskguard": "diskguard", "publicpath": "publicpath",
         "gap-notice": "gap_notice", "deps-check": "deps_check"}


class MovedUpkeep(TempCase):
    def run_py(self, *args, cwd=None):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SONO_NAV", "SONO_HOME")}
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(cwd or self.tmp), env=env, capture_output=True, text=True,
                              timeout=120)

    def test_the_old_names_only_forward(self):
        from sonomill import moved
        for old, new in MOVED.items():
            self.assertEqual(moved.module_for(old + ".py"), "sonomill.ops." + new)
        for old, new in old_files(MOVED).items():
            text = (REPO / (old + ".py")).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("sonomill.ops.%s", run_name="__main__", alter_sys=True)' % new, text, old)
            self.assertLess(len(text.splitlines()), 16, old)

    def test_an_older_script_in_another_folder_still_imports_them(self):
        (Path(self.tmp) / "old.py").write_text("import importlib, sys\nsys.path.append(%r)\n" % str(REPO) + "".join(
            "import %s as m\nassert m is importlib.import_module('sonomill.ops.%s'), m\n" % (o, n) for o, n in old_files(MOVED).items() if "-" not in o)
            + "print('ok')\n", encoding="utf-8")
        r = self.run_py(Path(self.tmp) / "old.py")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr[-1500:])

    def test_run_by_name_from_any_folder(self):
        r = self.run_py(REPO / "gap-notice.py", "--help")
        self.assertEqual((r.returncode, "usage:" in r.stdout), (0, True), r.stderr[-800:])
        r = self.run_py(REPO / "funnelstat.py", "--json")                           # how boot-check.ps1 reads it
        self.assertIsInstance(json.loads(r.stdout.strip().splitlines()[-1]), dict, r.stderr[-800:])

    def test_the_app_folder_is_found_through_the_import_path(self):
        for new in MOVED.values():
            src = (REPO / "sonomill" / "ops" / (new + ".py")).read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, new)
            self.assertNotIn("sys.path.insert(0", src, new)


if __name__ == "__main__":
    unittest.main()
