"""19 Dec 2026, cleanup stage 4 (eighth area, discovery and recommendations): the discovery engine, the recommendations
and their playlists, the brain's curator and "songs that sound like this" live in sonomill/discovery/. The six scripts keep
their old file names as forwarders (run-digest.ps1, run-discovery.ps1 or a habit may run them by their full path), and the
scheduler and `sonomill script` run the module instead. discovery.py became sonomill.discovery.engine."""
import importlib, importlib.util, json, re, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files  # noqa: E402

SCRIPTS = {"discovery.py": "sonomill.discovery.engine", "recommend.py": "sonomill.discovery.recommend",
           "recommend_apply.py": "sonomill.discovery.recommend_apply", "curator.py": "sonomill.discovery.curator",
           "curator_apply.py": "sonomill.discovery.curator_apply", "similar.py": "sonomill.discovery.similar"}
NEEDS = {"sonomill.discovery.recommend": "numpy", "sonomill.discovery.curator": "numpy", "sonomill.discovery.similar": "numpy",
         "sonomill.discovery.engine": "mutagen"}
NAMES = ["discovery", "recommend", "recommend_apply", "curator", "curator_apply", "similar"]


def importable(mod):
    need = NEEDS.get(mod)
    return need is None or importlib.util.find_spec(need) is not None


class MovedDiscoveryTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in old_files(SCRIPTS).items():
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in old_files(SCRIPTS):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3], REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module_from_any_folder(self):
        # run-digest.ps1 runs curator.py and curator_apply.py by full path, run-discovery.ps1 runs discovery.py
        for old in ("curator_apply.py",):
            out = subprocess.run([sys.executable, str(REPO / old), "--help"], cwd=str(REPO / "tests"), capture_output=True,
                                 text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr[-800:]))
            self.assertIn("usage:", out.stdout, old)

    def test_module_runs_from_the_app_folder(self):
        for mod in ("curator_apply", "recommend_apply"):
            out = subprocess.run([sys.executable, "-m", "sonomill.discovery." + mod, "--help"], cwd=str(REPO),
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (mod, out.stderr[-800:]))

    def test_lookup(self):
        from sonomill import moved
        for old, mod in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), mod)
            self.assertEqual(moved.module_for("./" + old), mod)

    def test_every_moved_module_imports(self):
        for mod in SCRIPTS.values():
            if importable(mod):
                importlib.import_module(mod)

    def test_no_module_puts_its_own_folder_on_the_import_path(self):
        for p in (REPO / "sonomill" / "discovery").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertNotIn("__file__", src, p.name)
            self.assertFalse(src.startswith("\ufeff"), p.name)

    def test_data_files_stay_in_the_app_folder(self):
        import sonomill.discovery as D
        app = D.app_folder()
        self.assertTrue((app / "sonopaths.py").is_file())
        for name in ("recommend", "curator"):
            src = (REPO / "sonomill" / "discovery" / (name + ".py")).read_text(encoding="utf-8")
            self.assertIn("HERE = sonomill.discovery.app_folder()", src, name)

    def test_schedule_steps_resolve(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        from sonomill import moved
        for old in ("discovery.py", "curator.py", "curator_apply.py"):
            self.assertIn(old, names)
            self.assertEqual(moved.module_for(old), SCRIPTS[old])

    def test_callers_start_modules_not_files(self):
        # the old files go after the next stable release, so code that starts these runs the module
        self.assertIn('"-m", DISCOVERY_MOD', (REPO / "sonomill/mixes/daily.py").read_text(encoding="utf-8"))
        self.assertIn('"-m", "sonomill.discovery.engine", "promote"', (REPO / "sonomill/fetch/sync.py").read_text(encoding="utf-8"))
        self.assertIn('"-m", CURATOR]', (REPO / "sonomill/mixes/brain_lists.py").read_text(encoding="utf-8"))
        self.assertIn('"sonomill/discovery/curator.py"', (REPO / "sonomill" / "models" / "local.py").read_text(encoding="utf-8"))

    def test_packaged(self):
        self.assertIn('"sonomill.discovery"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in SCRIPTS or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in NAMES:
                self.assertNotRegex(src, r"(?m)^\s*import (\w+, *)*%s\b(?!\.)|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)
            for old in SCRIPTS:       # loading the forwarder as a module raises ImportError
                self.assertNotRegex(src, r"(spec_from_file_location|load_script|load_rooted)\([^)\n]*\W%s[\"']" % re.escape(old), rel)


if __name__ == "__main__":
    unittest.main()
