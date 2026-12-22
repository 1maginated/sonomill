"""16 Dec 2026, cleanup stage 4 (sixth area, audio): loudness, speed, tempo tags, long mixes and talk tracks live in
sonomill/audio/. The seven scripts keep their old file names as forwarders (run-digest.ps1, the Sonomill Tempo Tiers task or a
habit may run them by their full path), and the scheduler and `sonomill script` run the module instead."""
import importlib, importlib.util, json, re, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files, start  # noqa: E402

SCRIPTS = {"replaygain-scan.py": "sonomill.audio.replaygain_scan", "repair-bad-audio.py": "sonomill.audio.repair_bad_audio",
           "speed-match.py": "sonomill.audio.speed_match", "speed-tiers.py": "sonomill.audio.speed_tiers",
           "tempo_tags.py": "sonomill.audio.tempo_tags", "mix-detect.py": "sonomill.audio.mix_detect",
           "talkclass.py": "sonomill.audio.talkclass"}
NEEDS = {"sonomill.audio.speed_match": "numpy", "sonomill.audio.talkclass": "numpy"}


def importable(mod):
    need = NEEDS.get(mod)
    return need is None or importlib.util.find_spec(need) is not None


class MovedAudioTest(unittest.TestCase):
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

    def test_old_script_runs_the_module(self):
        # run-digest.ps1 and the Sonomill Tempo Tiers task run these by their full paths
        for old, mod in SCRIPTS.items():
            if not importable(mod) or old in ("speed-match.py",):      # speed-match has no command line of its own
                continue
            out = subprocess.run(start(old, SCRIPTS[old]) + ["--help"], cwd=str(REPO), capture_output=True,
                                 text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr[-800:]))
            self.assertIn("usage:", out.stdout, old)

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
        for p in (REPO / "sonomill" / "audio").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertNotIn("Path(__file__).resolve().parent", src, p.name)
            self.assertNotIn("_P(__file__)", src, p.name)

    def test_data_files_stay_in_the_app_folder(self):
        for name in ("speed_tiers", "mix_detect", "talkclass"):
            src = (REPO / "sonomill" / "audio" / (name + ".py")).read_text(encoding="utf-8")
            self.assertIn("HERE = sonomill.audio.app_folder()", src, name)

    def test_repair_runs_as_a_module_from_the_app_folder(self):
        src = (REPO / "sonomill" / "audio" / "replaygain_scan.py").read_text(encoding="utf-8")
        self.assertIn('REPAIR = "sonomill.audio.repair_bad_audio"', src)
        self.assertIn('"-m", REPAIR], cwd=str(sonomill.audio.app_folder())', src)

    def test_dashboard_runs_tempo_tags_as_a_module(self):
        src = (REPO / "dashboard" / "panels" / "activity.py").read_text(encoding="utf-8")
        self.assertIn("'-m', 'sonomill.audio.tempo_tags'", src)
        self.assertNotIn('"tempo_tags.py"', src)

    def test_schedule_steps_resolve(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        from sonomill import moved
        for old in ("replaygain-scan.py", "tempo_tags.py", "mix-detect.py", "speed-tiers.py"):
            self.assertIn(old, names)
            self.assertEqual(moved.module_for(old), SCRIPTS[old])

    def test_packaged(self):
        self.assertIn('"sonomill.audio"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        names = ["tempo_tags", "talkclass"]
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
