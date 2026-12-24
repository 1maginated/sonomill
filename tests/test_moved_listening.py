"""19 Dec 2026, cleanup stage 4 (seventh area, listening and taste): what listeners play and skip, and the taste built from
it, live in sonomill/listening/. The ten scripts keep their old file names as forwarders (run-digest.ps1, task-wrapper.ps1,
the Now Playing poll and receiver tasks or a habit may run them by their full path), and the scheduler and `sonomill script`
run the module instead."""
import importlib, importlib.util, json, re, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files  # noqa: E402

SCRIPTS = {"taste.py": "sonomill.listening.taste", "taste_dryrun.py": "sonomill.listening.taste_dryrun",
           "taste_sources.py": "sonomill.listening.taste_sources", "listenstats.py": "sonomill.listening.listenstats",
           "skipdata.py": "sonomill.listening.skipdata", "gapplays.py": "sonomill.listening.gapplays",
           "nowplaying-capture.py": "sonomill.listening.nowplaying_capture",
           "nowplaying_poll.py": "sonomill.listening.nowplaying_poll", "ytlistens.py": "sonomill.listening.ytlistens",
           "listen_receiver.py": "sonomill.listening.listen_receiver"}
NEEDS = {"sonomill.listening.taste_dryrun": "numpy"}
# the ones with a command line of their own; the others print or rebuild numbers when run
WITH_HELP = ("taste.py", "taste_sources.py", "nowplaying-capture.py", "nowplaying_poll.py", "ytlistens.py", "listen_receiver.py")
NAMES = ["taste", "taste_dryrun", "taste_sources", "listenstats", "skipdata", "gapplays", "nowplaying_poll", "ytlistens",
         "listen_receiver"]


def importable(mod):
    need = NEEDS.get(mod)
    return need is None or importlib.util.find_spec(need) is not None


class MovedListeningTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in old_files(SCRIPTS).items():
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in old_files(SCRIPTS):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3].replace("-", "_"), REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module_from_any_folder(self):
        # an old task-wrapper.ps1 and the logon tasks run these by their full paths
        for old in (o for o in WITH_HELP if (REPO / o).is_file()):
            out = subprocess.run([sys.executable, str(REPO / old), "--help"], cwd=str(REPO / "tests"), capture_output=True,
                                 text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr[-800:]))
            self.assertIn("usage:", out.stdout, old)

    def test_module_runs_from_the_app_folder(self):
        out = subprocess.run([sys.executable, "-m", "sonomill.listening.taste", "--help"], cwd=str(REPO),
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])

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
        for p in (REPO / "sonomill" / "listening").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertNotIn("__file__", src, p.name)

    def test_data_files_stay_in_the_app_folder(self):
        import sonomill.listening as L
        from sonomill.listening import listen_receiver, ytlistens
        app = L.app_folder()
        self.assertTrue((app / "sonopaths.py").is_file())
        self.assertEqual(listen_receiver.TOKEN_FILE, app / "listen-receiver.token")
        self.assertEqual(listen_receiver.DATA, ytlistens.DATA)
        self.assertEqual(ytlistens.DATA, app / "digest" / "youtube-listens.jsonl")
        for name in ("taste_sources", "gapplays", "nowplaying_capture", "listen_receiver", "ytlistens"):
            src = (REPO / "sonomill" / "listening" / (name + ".py")).read_text(encoding="utf-8")
            self.assertIn("HERE = sonomill.listening.app_folder()", src, name)
        src = (REPO / "sonomill" / "listening" / "nowplaying_poll.py").read_text(encoding="utf-8")
        self.assertIn("ROOT = sonomill.listening.app_folder()", src)

    def test_schedule_steps_resolve(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        from sonomill import moved
        for old in ("taste.py", "taste_sources.py", "nowplaying-capture.py", "nowplaying_poll.py", "listen_receiver.py"):
            self.assertIn(old, names)
            self.assertEqual(moved.module_for(old), SCRIPTS[old])

    def test_poll_counts_as_running_either_way(self):
        src = (REPO / "sonomill" / "ops" / "feedhealth.py").read_text(encoding="utf-8")
        self.assertIn('_proc_running("sonomill.listening.nowplaying_poll")', src)

    def test_packaged(self):
        self.assertIn('"sonomill.listening"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in SCRIPTS or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in NAMES:
                self.assertNotRegex(src, r"(?m)^\s*import (\w+, *)*%s\b|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)
            for old in SCRIPTS:       # loading the forwarder as a module raises ImportError
                self.assertNotRegex(src, r"(spec_from_file_location|load_script|load_rooted)\([^)\n]*\W%s[\"']" % re.escape(old), rel)


if __name__ == "__main__":
    unittest.main()
