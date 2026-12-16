"""15 Dec 2026, cleanup stage 4 (fourth area, settings): the modules behind Settings > Schedule, Settings > Storage and
backups and Settings > Connections live in sonomill/settings/. exposure_settings.py has a command line, so it keeps its old
file name as a forwarder; schedule_settings and storage_settings were only ever imported, so their old files are gone."""
import importlib, importlib.util, os, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

SCRIPTS = {"exposure_settings.py": "sonomill.settings.exposure"}
HELPERS = {"schedule_settings": "sonomill.settings.schedule", "storage_settings": "sonomill.settings.storage"}


class MovedSettingsTest(unittest.TestCase):
    def test_old_script_only_forwards_to_the_module(self):
        for old, mod in SCRIPTS.items():
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in SCRIPTS:
            spec = importlib.util.spec_from_file_location("old_" + old[:-3], REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module(self):
        # `python exposure_settings.py` prints the settings in force, one "block.key" per line
        out = subprocess.run([sys.executable, str(REPO / "exposure_settings.py")], cwd=str(REPO), capture_output=True,
                             text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("listener_web.", out.stdout)

    def test_old_helper_files_are_gone(self):
        for old, mod in HELPERS.items():
            self.assertFalse((REPO / (old + ".py")).exists(), old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)

    def test_lookup(self):
        from sonomill import moved
        self.assertEqual(moved.module_for("exposure_settings.py"), "sonomill.settings.exposure")
        self.assertIsNone(moved.module_for("schedule_settings.py"))    # a helper, never a step

    def test_every_moved_module_imports(self):
        for mod in list(SCRIPTS.values()) + list(HELPERS.values()):
            importlib.import_module(mod)

    def test_no_module_puts_its_own_folder_on_the_import_path(self):
        # From sonomill/settings/ a schedule.py or storage.py first on sys.path would shadow anything else of that name, so
        # the package adds only the app folder (sonomill/settings/__init__.py).
        for p in (REPO / "sonomill" / "settings").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertNotIn("Path(__file__).resolve().parent", src, p.name)
            self.assertNotIn("_P(__file__)", src, p.name)

    def test_app_files_are_still_found(self):
        # Before the move schedule.default.json and schedule.json were next to the code; they stay in the app folder.
        from sonomill.settings import schedule
        self.assertEqual(schedule.DEFAULT_FILE, REPO / "schedule.default.json")
        self.assertTrue(schedule.DEFAULT_FILE.exists())
        if not os.environ.get("SONO_SCHEDULE"):
            self.assertEqual(schedule.USER_FILE, REPO / "schedule.json")
        self.assertTrue(schedule.rows())

    def test_panels_use_the_package(self):
        for panel, mod in (("schedule.py", "schedule"), ("storage_settings.py", "storage"), ("exposure.py", "exposure")):
            src = (REPO / "dashboard" / "panels" / panel).read_text(encoding="utf-8")
            self.assertIn("from sonomill.settings import %s as" % mod, src, panel)

    def test_packaged(self):
        self.assertIn('"sonomill.settings"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        names = list(HELPERS) + [s[:-3] for s in SCRIPTS]
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in SCRIPTS or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in names:
                self.assertNotRegex(src, r"(?m)^\s*import %s\b|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)


if __name__ == "__main__":
    unittest.main()
