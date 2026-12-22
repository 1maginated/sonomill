"""15 Dec 2026, cleanup stage 4 (third area, covers): the cover pipeline lives in sonomill/covers/. cover_ai.py (a schedule step)
keeps its old file name as a forwarder, and the scheduler and `sonomill script` run the module for it, cover_router.py and
cover_vision.py. cover_ai_review, cover_settings, cover_text and covers_common were only ever imported, so their old files are
gone. The classic review tools (covers-apply.py, covers_checker*.py, covers_precheck.py) were removed on 15 Dec 2026."""
import importlib, importlib.util, json, os, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files, start  # noqa: E402

SCRIPTS = {"cover_ai.py": "sonomill.covers.ai", "cover_router.py": "sonomill.covers.router",
           "cover_vision.py": "sonomill.covers.vision"}
HELPERS = {"cover_ai_review": "sonomill.covers.ai_review", "cover_settings": "sonomill.covers.settings",
           "cover_text": "sonomill.covers.text", "covers_common": "sonomill.covers.common"}


class MovedCoversTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in old_files(SCRIPTS).items():
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in old_files(SCRIPTS):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3].replace("-", "_"), REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module(self):
        for old in SCRIPTS:
            out = subprocess.run(start(old, SCRIPTS[old]) + ["--help"], cwd=str(REPO), capture_output=True,
                                 text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr))
            self.assertIn("usage:", out.stdout, old)

    def test_old_helper_files_are_gone(self):
        for old, mod in HELPERS.items():
            self.assertFalse((REPO / (old + ".py")).exists(), old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)

    def test_lookup(self):
        from sonomill import moved
        for old, mod in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), mod)
            self.assertEqual(moved.module_for("./" + old), mod)
        self.assertIsNone(moved.module_for("cover_settings.py"))    # a helper, never a step

    def test_every_moved_module_imports(self):
        for mod in list(SCRIPTS.values()) + list(HELPERS.values()):
            importlib.import_module(mod)

    def test_no_module_puts_its_own_folder_on_the_import_path(self):
        # From sonomill/covers/ a settings.py or text.py first on sys.path would shadow anything else of that name, so the
        # package adds only the app folder (sonomill/covers/__init__.py). Paths that meant "the app folder" use app_folder().
        for p in (REPO / "sonomill" / "covers").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0, str(HERE))", src, p.name)
            self.assertNotIn("Path(__file__).resolve().parent", src, p.name)

    def test_scheduler_runs_the_module(self):
        from sonomill.ops import scheduler
        argv = scheduler.command({"name": "outpaint", "run": "cover_ai.py", "args": ["run"]})
        self.assertEqual(argv, [sys.executable, "-m", "sonomill.covers.ai", "run"])
        jobs = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        runs = [st["run"] for j in jobs for st in j["steps"] if st["run"] in SCRIPTS]
        self.assertIn("cover_ai.py", runs)
        for r in runs:
            self.assertTrue(scheduler.installed({"name": r, "run": r}), r)

    def test_app_files_are_still_found(self):
        # Before the move these were next to the code: the AI graph and dashboard/config.json are in the app folder.
        from sonomill.covers import ai, settings
        self.assertEqual(ai.WORKFLOW, REPO / "cover_ai_workflow.json")
        self.assertTrue(ai.WORKFLOW.exists())
        if not os.environ.get("SONO_CONFIG"):
            self.assertEqual(settings.CONFIG, REPO / "dashboard" / "config.json")

    def test_dashboard_starts_the_modules(self):
        for panel, mod in (("cover_review_ai.py", "sonomill.covers.vision"), ("cover_settings.py", "sonomill.covers.router")):
            src = (REPO / "dashboard" / "panels" / panel).read_text(encoding="utf-8")
            self.assertIn('"-m", "%s"' % mod, src, panel)

    def test_packaged(self):
        self.assertIn('"sonomill.covers"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        skip = set(SCRIPTS)
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in skip or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in HELPERS:
                self.assertNotRegex(src, r"(?m)^\s*import %s\b|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)


if __name__ == "__main__":
    unittest.main()
