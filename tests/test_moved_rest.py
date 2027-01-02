"""22 Dec 2026, cleanup stage 4: the scripts that were left next to areas already moved: digest.py (sonomill/listening/),
activity_tags.py (sonomill/tags/), admin_setup.py (sonomill/settings/), audiomuse_client.py and audiomuse_setup.py
(sonomill/mixes/), and scheduler.py (sonomill/ops/). run-digest.ps1 on a Windows server runs digest.py and activity_tags.py by path, so those
old files still work."""
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import TempCase, old_files  # noqa: E402

MOVED = {"digest": "listening.digest", "activity_tags": "tags.activity_tags", "admin_setup": "settings.admin_setup",
         "audiomuse_client": "mixes.audiomuse", "audiomuse_setup": "mixes.audiomuse_setup",
         "scheduler": "ops.scheduler"}
try:
    import numpy  # noqa: F401
    NUMPY = True
except ImportError:
    NUMPY = False
NEEDS_NUMPY = ("digest", "activity_tags")


class MovedRest(TempCase):
    def run_py(self, *args, **more):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SONO_NAV", "SONO_HOME")}
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(self.tmp), env=dict(env, **more), capture_output=True,
                              text=True, timeout=120)

    def test_the_old_names_only_forward(self):
        from sonomill import moved
        for old, new in MOVED.items():
            self.assertEqual(moved.module_for(old + ".py"), "sonomill." + new)
        for old, new in old_files(MOVED).items():
            text = (REPO / (old + ".py")).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("sonomill.%s", run_name="__main__", alter_sys=True)' % new, text, old)

    def test_the_modules_find_the_app_folder_through_the_import_path(self):
        for new in MOVED.values():
            src = (REPO / "sonomill" / (new.replace(".", "/") + ".py")).read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, new)
            self.assertNotIn("sys.path.insert(0", src, new)
            self.assertIn("import sonomill.%s  # noqa" % new.split(".")[0], src, new)

    def test_data_stays_in_the_app_folder(self):
        from sonomill.mixes import audiomuse, audiomuse_setup
        self.assertEqual((Path(audiomuse.ENV), Path(audiomuse_setup.ENV)), (REPO / "audiomuse" / ".env",) * 2)
        if NUMPY:
            from sonomill.listening import digest
            self.assertEqual((digest.OUT, digest.RESULTS), (REPO / "digest", REPO / "genre-results.jsonl"))

    def test_run_by_path_from_any_folder(self):
        home = {"PYTHONPATH": str(REPO)}                    # these two have no old file any more
        r = self.run_py("-m", "sonomill.mixes.audiomuse", "wrong-word", **home)   # it prints how to use it
        self.assertEqual((r.returncode, "python -m sonomill.mixes.audiomuse status" in r.stdout), (2, True), r.stderr[-800:])
        r = self.run_py("-m", "sonomill.mixes.audiomuse_setup", "--help", **home)
        self.assertEqual((r.returncode, "usage:" in r.stdout), (0, True), r.stderr[-800:])
        for old in ("scheduler",):
            if old in NEEDS_NUMPY and not NUMPY:
                continue
            r = self.run_py(REPO / (old + ".py"), "--help")
            self.assertEqual((r.returncode, "usage:" in r.stdout), (0, True), (old, r.stderr[-800:]))

    def test_the_old_name_hands_over_the_module(self):
        for old, new in old_files(MOVED).items():
            if old in NEEDS_NUMPY and not NUMPY:
                continue
            code = "import sys, importlib; sys.path.append(%r); import %s as m; assert m is importlib.import_module('sonomill.%s'); print('ok')" % (
                str(REPO), old, new)
            r = self.run_py("-c", code)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), (old, r.stderr[-800:]))

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_no_module_imports_an_old_name(self):
        import re
        pat = re.compile(r"(?m)^\s*(?:import|from) (%s)\b" % "|".join(MOVED))
        tracked = subprocess.run(["git", "ls-files", "*.py"], cwd=str(REPO), capture_output=True, text=True).stdout.split()
        bad = [f for f in tracked if (REPO / f).is_file() and pat.search((REPO / f).read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])

    def test_the_scheduler_works_from_the_app_folder(self):
        # Docker (docker/entrypoint.sh, the health check) and `sonomill run` start scheduler.py by name.
        from sonomill.ops import scheduler
        self.assertEqual((scheduler.HERE, scheduler.DEFAULT_FILE), (REPO, REPO / "schedule.default.json"))
        r = self.run_py(REPO / "scheduler.py", "health")
        self.assertEqual((r.returncode in (0, 1), "heartbeat" in r.stdout), (True, True), r.stderr[-800:])
        if importlib.util.find_spec("apscheduler"):
            r = self.run_py(REPO / "scheduler.py", "now", "no-such-job")
            self.assertEqual((r.returncode, "library-sync" in r.stdout), (2, True), r.stderr[-800:])

    def test_the_nightly_runs_the_modules(self):
        from sonomill.ops import scheduler
        jobs = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        runs = {st["name"]: st for j in jobs for st in j["steps"]}
        self.assertEqual(scheduler.command(runs["digest"])[1:3], ["-m", "sonomill.listening.digest"])
        self.assertEqual(scheduler.command(runs["activity-tags"])[1:3], ["-m", "sonomill.tags.activity_tags"])


if __name__ == "__main__":
    importlib.invalidate_caches()
    unittest.main()
