"""11 Dec 2026, cleanup stage 4 (first area, ops): backup, health alerts, the morning check and the run log live in
sonomill/ops/. Their old file names keep working: the scheduler and `sonomill script` look them up in sonomill/moved.py
and run the module instead, so a user's own schedule.json and habits like `sonomill script backup.py status` still work."""
import importlib, json, sys, unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

OPS = {"backup.py": "sonomill.ops.backup", "health_alerts.py": "sonomill.ops.health_alerts",
       "morning-check.py": "sonomill.ops.morning_check", "runlog.py": "sonomill.ops.runlog"}


class MovedOpsTest(unittest.TestCase):
    def test_files_left_the_app_folder(self):
        for old, mod in OPS.items():
            self.assertFalse((REPO / old).exists(), old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)

    def test_lookup(self):
        from sonomill import moved
        for old, mod in OPS.items():
            self.assertEqual(moved.module_for(old), mod)
            self.assertEqual(moved.module_for("./" + old), mod)
        self.assertEqual(moved.module_for(".\\backup.py"), "sonomill.ops.backup")
        self.assertIsNone(moved.module_for("digest.py"))
        self.assertIsNone(moved.module_for("/somewhere/else/backup.py"))
        self.assertIsNone(moved.module_for("sonoweb/backup.py"))

    def test_every_moved_module_imports(self):
        for mod in OPS.values():
            importlib.import_module(mod)

    def test_scheduler_runs_the_module(self):
        import scheduler
        argv = scheduler.command({"name": "backup", "run": "backup.py", "args": ["run"]})
        self.assertEqual(argv, [sys.executable, "-m", "sonomill.ops.backup", "run"])
        argv = scheduler.command({"name": "digest", "run": "digest.py"})
        self.assertEqual(argv[1], str(scheduler.HERE / "digest.py"))

    def test_scheduler_counts_a_moved_step_as_installed(self):
        import scheduler
        with mock.patch.object(scheduler, "HERE", Path("/nonexistent-sonomill-home")):
            self.assertTrue(scheduler.installed({"name": "backup", "run": "backup.py"}))
            self.assertFalse(scheduler.installed({"name": "digest", "run": "digest.py"}))

    def test_every_shipped_step_is_installed(self):
        jobs = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        import scheduler
        for j in jobs:
            for st in j["steps"]:
                self.assertTrue(scheduler.installed(st), "%s step %s" % (j["name"], st["run"]))

    def test_sonomill_script_runs_the_module(self):
        import os, tempfile
        from sonomill import cli
        home = Path(tempfile.mkdtemp(prefix="sono-home-"))
        (home / "scheduler.py").write_text("")
        with mock.patch.dict(os.environ, {}), mock.patch.object(cli.subprocess, "call", return_value=0) as call:
            self.assertEqual(cli.main(["script", "--home", str(home), "backup.py", "status"]), 0)
            argv = call.call_args[0][0]
            self.assertEqual(argv[1:], ["-m", "sonomill.ops.backup", "status"])
            self.assertEqual(call.call_args[1]["cwd"], str(home))
            cli.main(["script", "--home", str(home), "users.py", "list"])
            self.assertEqual(call.call_args[0][0][1:], [str(home / "users.py"), "list"])

    def test_packaged(self):
        text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"sonomill.ops"', text)

    def test_callers_use_the_package(self):
        for f in ("scheduler.py", "feedhealth.py", "dashboard/server.py", "dashboard/panels/serverhealth.py"):
            src = (REPO / f).read_text(encoding="utf-8")
            for name in ("runlog", "backup", "health_alerts"):
                self.assertNotRegex(src, r"(?m)^\s*import %s\b" % name, f)
        self.assertNotIn("\\runlog.py", (REPO / "run-digest.ps1").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
