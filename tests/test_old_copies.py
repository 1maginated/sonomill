r"""Roadmap 74 and 42f (22 Dec 2026): the health checks name old copies of Sonomill's scripts in the music folder or behind a
scheduled task, and taste sources that nobody reads. On one server both went unnoticed for days. Everything in a temp folder.
    python -m unittest tests.test_old_copies -v
"""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from _fixtures import TempCase  # noqa: E402
from sonomill.ops import feedhealth, health_alerts, old_copies as O  # noqa: E402

STAND_IN = 'import runpy\nrunpy.run_module("sonomill.mixes.daily", run_name="__main__", alter_sys=True)\n'


class OldCopies(TempCase):
    def setUp(self):
        super().setUp()
        self.app, self.music, self.other = (Path(self.tmp) / n for n in ("app", "music", "other"))
        for d in (self.app, self.music, self.other):
            d.mkdir()
        for n, t in (("daily-mixes.py", STAND_IN), ("task-wrapper.ps1", "step 1\nstep 1c\n"), ("sync.ps1", "list=PLAYLIST_ID"),
                     ("backup.py", STAND_IN), ("boot-check.ps1", "check\n")):
            (self.app / n).write_text(t, encoding="utf-8")

    def names(self, commands=()):
        return [(r["name"], r["where"]) for r in O.find(self.app, self.music, commands)]

    def test_an_old_copy_is_named(self):
        (self.music / "daily-mixes.py").write_text("the whole old script\n", encoding="utf-8")
        (self.music / "task-wrapper.ps1").write_text("step 1\n", encoding="utf-8")
        self.assertEqual(sorted(self.names()), [("daily-mixes.py", "music"), ("task-wrapper.ps1", "music")])
        old = time.time() - 11 * 86400 - 60
        os.utime(self.music / "daily-mixes.py", (old, old))
        row = O.health_row(app=self.app, music=self.music)
        self.assertEqual((row["level"], row["sig"]), ("warn", "daily-mixes.py,task-wrapper.ps1"))
        self.assertIn("daily-mixes.py (in the music folder, last changed 11 days ago)", row["text"])
        self.assertNotIn(str(self.tmp), row["text"])                    # alerts leave the server: no paths

    def test_a_line_of_your_own_is_not_an_old_copy(self):
        app = ["step %d" % i for i in range(1, 41)] + ["$model = 'm-4b'"]
        (self.app / "task-wrapper.ps1").write_text("\n".join(app), encoding="utf-8")
        mine = self.music / "task-wrapper.ps1"
        mine.write_text("\n".join(app).replace("m-4b", "m-4b-mtp"), encoding="utf-8")
        row = O.health_row(app=self.app, music=self.music)
        self.assertEqual((row["level"], row["sig"]), ("info", ""))
        self.assertIn("task-wrapper.ps1 differs from the app's in one line", row["text"])
        # beside a real old copy, only that one is warned about
        (self.music / "daily-mixes.py").write_text("the whole old script\n", encoding="utf-8")
        row = O.health_row(app=self.app, music=self.music)
        self.assertEqual((row["level"], row["sig"]), ("warn", "daily-mixes.py"))
        self.assertIn("Updates don't reach this old copy of a Sonomill script: daily-mixes.py", row["text"])
        self.assertIn("in one line", row["text"])
        (self.music / "daily-mixes.py").unlink()
        # an update that adds a step, or changes more lines, makes it an old copy
        for newer in (app + ["step 42"], ["new " + s if i < 4 else s for i, s in enumerate(app)]):
            (self.app / "task-wrapper.ps1").write_text("\n".join(newer), encoding="utf-8")
            self.assertEqual(O.health_row(app=self.app, music=self.music)["level"], "warn")

    def test_what_is_left_alone(self):
        (self.music / "daily-mixes.py").write_text("# an earlier stand-in\n" + STAND_IN, encoding="utf-8")
        (self.music / "task-wrapper.ps1").write_bytes(b"\xef\xbb\xbfstep 1  \r\nstep 1c\r\n")            # the same text
        (self.music / "sync.ps1").write_text("an old sync with list=PLabc", encoding="utf-8")          # their own addresses
        (self.music / "boot-check.ps1").write_text("# sonomill: keep this copy\nmine\n", encoding="utf-8")
        (self.music / "my-own-tool.py").write_text("print()", encoding="utf-8")
        self.assertEqual(self.names(), [])
        self.assertIsNone(O.health_row(app=self.app, music=self.music))

    def test_the_starter_the_guide_hands_out_is_no_old_copy(self):
        """docs/UPDATING.md: replace an old .py copy with contrib/windows/old-name.py. The warning has to clear then (29 Dec 2026)."""
        starter, copy = ROOT / "contrib" / "windows" / "old-name.py", self.music / "prune-removed.py"
        with mock.patch.object(O.sonopaths, "MUSIC", self.music):       # the app is this repo, as shipped
            copy.write_text("the whole old script\n", encoding="utf-8")
            self.assertEqual([r["name"] for r in O.find(ROOT)], ["prune-removed.py"])
            shutil.copy(starter, copy)
            self.assertEqual(O.find(ROOT), [])
            self.assertIsNone(O.health_row(app=ROOT))
            copy.write_bytes(starter.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))      # as Windows git writes it
            self.assertEqual(O.find(ROOT), [])

    def test_every_script_sonomill_ships_as_a_whole_copy(self):
        """A script's full code never passes for a starter, whatever it mentions (lyrics-transcribe.py holds such a call)."""
        for name, path in O.app_scripts(ROOT).items():
            text = path.read_text(encoding="utf-8-sig")
            if name in O.OWN_ADDRESSES or path.parent == ROOT and path.suffix == ".py":        # those .py files are starters
                continue
            (self.music / name).write_text("an old first line\n" + text, encoding="utf-8")
            with self.subTest(name):
                self.assertIn(name, [r["name"].lower() for r in O.find(ROOT, self.music)])
            (self.music / name).unlink()

    def test_a_task_that_runs_a_copy_elsewhere(self):
        copy = self.other / "backup.py"
        copy.write_text("old backup\n", encoding="utf-8")
        cmd = 'python.exe "%s" run ; powershell.exe -File "%s"' % (copy, self.app / "boot-check.ps1")
        self.assertEqual(self.names([cmd, cmd, ""]), [("backup.py", "task")])
        self.assertEqual(O.paths_in([r'pwsh -File "D:\My Music\task-wrapper.ps1" -x', r"C:\py\python.exe C:\nav\sync.py now"]),
                         [r"D:\My Music\task-wrapper.ps1", r"C:\nav\sync.py"])

    def own_script(self):
        """This server's own script, run by a task from <app>/local/scripts, and an older one of that name left in the app folder."""
        (self.app / "local" / "scripts").mkdir(parents=True)
        mine = self.app / "local" / "scripts" / "docker-watchdog.ps1"
        mine.write_text("docker info\nrestart it\nlog it\n", encoding="utf-8")
        (self.app / "docker-watchdog.ps1").write_text("docker info\n", encoding="utf-8")
        copy = self.other / "backup.py"                                 # beside it, a real old copy of Sonomill's own
        copy.write_text("old backup\n", encoding="utf-8")
        return ['powershell.exe -File "%s"' % mine, 'python.exe "%s" run' % copy]

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=self.app, check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_a_script_of_your_own_is_no_old_copy(self):
        cmds = self.own_script()
        self.git("init", "-q")
        self.git("add", "daily-mixes.py", "task-wrapper.ps1", "sync.ps1", "backup.py", "boot-check.ps1")
        self.assertEqual(self.names(cmds), [("backup.py", "task")])
        self.assertEqual(self.names(cmds[:1]), [])
        self.assertIsNone(O.health_row(cmds[:1], app=self.app, music=self.music))

    def test_a_script_of_your_own_beside_an_installed_app(self):
        cmds = self.own_script()
        files = {n: "0" * 64 for n in ("daily-mixes.py", "backup.py", "sonomill/cli.py")}
        (self.app / O.MANIFEST).write_text(json.dumps({"version": "1", "files": files}), encoding="utf-8")
        self.assertEqual(self.names(cmds), [("backup.py", "task")])

    def test_without_git_or_a_list_it_still_warns(self):
        """Nothing says which files are Sonomill's: better one warning too many than a missed update."""
        cmds = self.own_script()
        self.assertIsNone(O.shipped(self.app))
        self.assertEqual(sorted(self.names(cmds)), [("backup.py", "task"), ("docker-watchdog.ps1", "task")])
        (self.app / ".git").mkdir()                                     # not a real one: git can't answer
        self.assertIn(("backup.py", "task"), self.names(cmds))

    def test_every_script_in_the_repo_counts_as_shipped(self):
        ours = O.shipped(ROOT)
        if ours is None:
            self.skipTest("not a checkout")
        self.assertLessEqual({"backup.py", "task-wrapper.ps1", "sync.ps1", "boot-check.ps1"}, ours)

    def test_no_music_folder(self):
        self.assertEqual(O.find(self.app, Path(self.tmp) / "nope"), [])


class TasteRow(unittest.TestCase):
    def row(self, waiting):
        from sonomill.core import users
        from sonomill.listening import taste_sources
        with mock.patch.object(users, "all", return_value=[{"uid": u} for u in waiting]), \
                mock.patch.object(taste_sources, "waiting", side_effect=lambda uid, now=None: waiting[uid]):
            return feedhealth._taste_row(now=1_000_000)

    def test_late_sources_are_named_without_people(self):
        r = self.row({"u1": {"lastfm": 1_000_000 - 3 * 86400}, "u2": {"mal": 1_000_000 - 7200, "lastfm": 1_000_000 - 7200}, "u3": {}})
        self.assertEqual((r["level"], r["sig"]), ("warn", "lastfm,mal"))
        self.assertIn("Last.fm, MyAnimeList of 2 listeners", r["text"])
        self.assertNotIn("u1", r["text"])

    def test_nothing_late(self):
        self.assertIsNone(self.row({"u1": {}}))

    def test_both_can_be_switched_in_settings_alerts(self):
        keys = {k for k, _n, _w in health_alerts.CATALOG}
        self.assertLessEqual({"feed:taste", "feed:old-copies"}, keys)


if __name__ == "__main__":
    unittest.main()
