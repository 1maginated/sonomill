"""16 Dec 2026, cleanup stage 4 (fifth area, tags): the Genre, Artist and Album tag writers and the Gym classifier live in
sonomill/tags/. The eight scripts keep their old file names as forwarders (task-wrapper.ps1, a Windows task or a habit may
run them by their full path), and the scheduler and `sonomill script` run the module instead. artist_names was only ever
imported, so its old file is gone."""
import importlib, importlib.util, json, re, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

SCRIPTS = {"albums-apply.py": "sonomill.tags.albums_apply", "artist-evidence.py": "sonomill.tags.artist_evidence",
           "artist-new.py": "sonomill.tags.artist_new", "artist-tagger.py": "sonomill.tags.artist_tagger",
           "genre-api-apply.py": "sonomill.tags.genre_api_apply", "genre-tagger.py": "sonomill.tags.genre_tagger",
           "gym-classify.py": "sonomill.tags.gym_classify", "tagclean.py": "sonomill.tags.tagclean"}
HELPERS = {"artist_names": "sonomill.tags.artist_names"}
NEEDS = {"sonomill.tags.genre_tagger": "numpy", "sonomill.tags.gym_classify": "numpy",
         "sonomill.tags.artist_evidence": "mutagen", "sonomill.tags.tagclean": "mutagen"}


def importable(mod):
    need = NEEDS.get(mod)
    return need is None or importlib.util.find_spec(need) is not None


class MovedTagsTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in SCRIPTS.items():
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in SCRIPTS:
            spec = importlib.util.spec_from_file_location("old_" + old[:-3].replace("-", "_"), REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module(self):
        # task-wrapper.ps1 runs C:\navidrome\genre-tagger.py and artist-new.py by their full paths
        for old, mod in SCRIPTS.items():
            if not importable(mod):
                continue
            out = subprocess.run([sys.executable, str(REPO / old), "--help"], cwd=str(REPO), capture_output=True,
                                 text=True, timeout=120)
            if old in ("artist-new.py", "artist-evidence.py", "tagclean.py"):    # no --help of their own
                continue
            self.assertEqual(out.returncode, 0, (old, out.stderr[-800:]))
            self.assertIn("usage:", out.stdout, old)

    def test_old_helper_files_are_gone(self):
        for old, mod in HELPERS.items():
            self.assertFalse((REPO / (old + ".py")).exists(), old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)

    def test_lookup(self):
        from sonomill import moved
        for old, mod in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), mod)
        self.assertIsNone(moved.module_for("artist_names.py"))      # a helper, never a step

    def test_every_moved_module_imports(self):
        for mod in list(SCRIPTS.values()) + list(HELPERS.values()):
            if importable(mod):
                importlib.import_module(mod)

    def test_no_module_puts_its_own_folder_on_the_import_path(self):
        # From sonomill/tags/ a folder first on sys.path would shadow anything of the same name, so the package adds only
        # the app folder (sonomill/tags/__init__.py).
        for p in (REPO / "sonomill" / "tags").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertNotIn("Path(__file__).resolve().parent", src, p.name)
            self.assertNotIn("_P(__file__)", src, p.name)

    def test_artist_steps_run_as_modules_from_the_app_folder(self):
        src = (REPO / "sonomill" / "tags" / "artist_new.py").read_text(encoding="utf-8")
        self.assertIn('SCRIPT("artist_evidence")', src)
        self.assertIn('SCRIPT("artist_tagger")', src)
        self.assertIn("cwd=str(app_folder())", src)

    def test_genre_state_stays_in_the_app_folder(self):
        # genre-results.jsonl, genre-tagger.log and its lock lived next to the code, which was the app folder
        src = (REPO / "sonomill" / "tags" / "genre_tagger.py").read_text(encoding="utf-8")
        self.assertIn("else app_folder()", src)
        self.assertIn('"-m", "sonomill.tags.gym_classify"', src)
        from sonomill.tags import app_folder
        self.assertEqual(app_folder(), REPO)

    def test_schedule_steps_resolve(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        from sonomill import moved
        for old in ("genre-tagger.py", "artist-new.py"):
            self.assertIn(old, names)
            self.assertEqual(moved.module_for(old), SCRIPTS[old])

    def test_packaged(self):
        self.assertIn('"sonomill.tags"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        names = list(HELPERS) + ["tagclean"]
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in SCRIPTS or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in names:
                self.assertNotRegex(src, r"(?m)^\s*import %s\b|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)
            for old in SCRIPTS:       # loading the forwarder as a module raises ImportError
                self.assertNotRegex(src, r"(spec_from_file_location|load_script|load_rooted)\([^)\n]*\W%s[\"']" % re.escape(old), rel)


if __name__ == "__main__":
    unittest.main()
