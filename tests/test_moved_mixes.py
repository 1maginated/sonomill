"""22 Dec 2026, cleanup stage 4 (twelfth area): the Daily mixes, Radio and the brain live in sonomill/mixes/, and song identity
in sonomill/tags/songid.py. Most old file names keep working two ways: run by name (task-wrapper.ps1, run-digest.ps1,
schedule.json, habits), and imported by name, because the original server runs its own older copy of daily-mixes.py from its
music folder and that copy imports them from the app folder."""
import importlib, importlib.util, json, os, shutil, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import TempCase, old_files, start  # noqa: E402

IMPORTED = {"mixplan": "sonomill.mixes.plan", "mixlist": "sonomill.mixes.video_mixes", "mixrefresh": "sonomill.mixes.refresh",
            "freshness": "sonomill.mixes.freshness", "brain": "sonomill.mixes.brain", "brainreg": "sonomill.mixes.brain_lists",
            "brain_radio": "sonomill.mixes.brain_radio", "radio": "sonomill.mixes.radio", "songid": "sonomill.tags.songid",
            "shared_collections": "sonomill.accounts.shared"}
RUN_ONLY = {"daily-mixes": "sonomill.mixes.daily", "nsp-pool": "sonomill.mixes.owner_pool"}
NEED_NUMPY = {"radio", "brain_radio"}


class MovedMixes(TempCase):
    def env(self, **more):
        """Another folder, no PYTHONPATH but a stand-in mutagen where the real one isn't installed."""
        stub = Path(self.t("stub"))
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SONO_NAV", "SONO_HOME")}
        if importlib.util.find_spec("mutagen") is None:
            (stub / "mutagen").mkdir(parents=True, exist_ok=True)
            (stub / "mutagen" / "__init__.py").write_text("", encoding="utf-8")
            (stub / "mutagen" / "id3.py").write_text("class ID3: pass\n", encoding="utf-8")
            env["PYTHONPATH"] = str(stub)
        return dict(env, **more)

    def run_py(self, *args, cwd=None, **more):
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(cwd or self.tmp), env=self.env(**more), capture_output=True,
                              text=True, timeout=120)

    def test_the_old_names_only_forward(self):
        for old, new in old_files({**IMPORTED, **RUN_ONLY}).items():
            text = (REPO / (old + ".py")).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % new, text, old)
            self.assertLess(len(text.splitlines()), 35, old)
            if old != "shared_collections":
                from sonomill import moved
                self.assertEqual(moved.module_for(old + ".py"), new)

    def test_a_copy_in_the_music_folder_still_imports_them(self):
        music = Path(self.t("music"))
        music.mkdir()
        have_numpy = importlib.util.find_spec("numpy") is not None
        names = {o: n for o, n in old_files(IMPORTED).items() if have_numpy or o not in NEED_NUMPY}
        (music / "old.py").write_text("import importlib, sys\nsys.path.append(%r)\n" % str(REPO) + "".join(
            "import %s as m\nassert m is importlib.import_module(%r), m\nassert m.__name__ == %r\n" % (o, n, n) for o, n in names.items())
            + "print('ok')\n", encoding="utf-8")
        r = self.run_py(music / "old.py")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr[-1500:])

    def test_the_stand_in_itself_works_from_the_music_folder(self):
        music = Path(self.t("music"))
        music.mkdir()
        shutil.copy(REPO / "contrib" / "windows" / "old-name.py", music / "daily-mixes.py")
        (music / "sonomill-home.txt").write_text(str(REPO) + "\n", encoding="utf-8")
        r = self.run_py(music / "daily-mixes.py", "--help")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertIn("--day-start-hour", r.stdout)
        shutil.copy(music / "daily-mixes.py", music / "my-mixes.py")
        r = self.run_py(music / "my-mixes.py")
        self.assertEqual((r.returncode, "isn't an old Sonomill script name" in r.stderr), (1, True), r.stderr[-800:])
        (music / "sonomill-home.txt").unlink()
        r = self.run_py(music / "daily-mixes.py")
        self.assertEqual((r.returncode, "Put a sonomill-home.txt beside daily-mixes.py" in r.stderr), (1, True), r.stderr[-800:])

    def test_the_other_scripts_run_by_name(self):
        for old in ("nsp-pool.py", "brain.py") + (("brain_radio.py",) if importlib.util.find_spec("numpy") else ()):
            mod = {**IMPORTED, **RUN_ONLY}[old[:-3]]
            r = self.run_py(*start(old, mod)[1:], "--help", cwd=None if old_files([old]) else REPO)
            self.assertEqual(r.returncode, 0, (old, r.stderr[-800:]))
            self.assertIn("usage:", r.stdout, old)
        r = self.run_py(REPO / "songid.py", "Some Song (slowed)", "Someone")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("slowed", r.stdout)

    def test_the_app_folder_stays_the_app_folder(self):
        import sonomill.mixes as M
        from sonomill.mixes import brain, brain_lists
        from sonomill.tags import songid
        self.assertEqual({M.app_folder(), brain.HERE, brain_lists.HERE, songid.HERE}, {REPO})
        for p in list((REPO / "sonomill" / "mixes").glob("*.py")) + [REPO / "sonomill" / "tags" / "songid.py"]:
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, p.name)
            self.assertNotIn("sys.path.insert(0", src, p.name)

    def test_nothing_in_the_repo_imports_the_old_names(self):
        import re
        old = re.compile(r"^\s*(?:import (?:%s)\b|from (?:%s) import)|__import__\(\"(?:%s)\"\)" % (("|".join(IMPORTED),) * 3), re.M)
        for folder in (REPO, REPO / "dashboard", REPO / "sonoweb", REPO / "sonomill", REPO / "tools"):
            for p in (folder.glob("*.py") if folder == REPO else folder.rglob("*.py")):
                self.assertIsNone(old.search(p.read_text(encoding="utf-8")), p)

    def test_the_schedule_still_finds_them(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        self.assertLessEqual({"daily-mixes.py", "brain.py", "mixlist.py", "songid.py"}, names)

    def test_packaged(self):
        self.assertIn('"sonomill.mixes"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
