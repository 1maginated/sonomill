r"""24 Dec 2026: Health says when a scheduled job on the computer needs a file that is gone, and an update says so before it
removes one. On one server the Artist Lookup job failed every night for ten days and Task Scheduler showed success. Everything
in temp folders; the git one makes its own small repository.
    python -m unittest tests.test_lost_files -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from _fixtures import TempCase  # noqa: E402
import sonopaths  # noqa: E402
from sonomill.ops import feedhealth, health_alerts, lost_files as L, scheduler  # noqa: E402


class Case(TempCase):
    def setUp(self):
        super().setUp()
        self.app, self.music, self.other = (Path(self.tmp).resolve() / n for n in ("app", "music", "my jobs"))
        for d in (self.app, self.music, self.other):
            d.mkdir()

    def put(self, folder, name, text=""):
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def task(self, args, program="powershell.exe", start_in="", name="Artist Lookup"):
        return {"n": name, "a": [{"x": program, "g": args, "w": str(start_in)}]}

    def found(self, *tasks):
        return [(r["job"], r["file"], r["in"]) for r in L.find(list(tasks), L.Disk(self.app), self.music)]

    def ps1(self, text):
        """What a task's own .ps1 in the app folder is found to miss: [file names]."""
        p = self.put(self.app, "mine.ps1", text)
        return [f for _j, f, _i in self.found(self.task('-NoProfile -File "%s"' % p))]


class TheRealOne(Case):
    """Artist Lookup as it was: a task > run-artist-maint.ps1 > run-artist-web.ps1 > artist-web-run.py > import durable."""
    def setUp(self):
        super().setUp()
        self.put(self.app, "run-artist-maint.ps1", "$Nav = $PSScriptRoot\n& powershell -NoProfile -File (Join-Path $Nav 'run-artist-web.ps1')\nexit 0\n")
        self.put(self.app, "run-artist-web.ps1", "$Nav = 'X'\n$dir = $PSScriptRoot\n$out = & $py ($dir + '\\artist-web-run.py') --new 2>&1 | Out-String\nLog $out\n")
        self.put(self.app, "artist-web-run.py", "import json, sys\nimport durable\nprint(durable)\n")
        self.t = self.task('-NoProfile -ExecutionPolicy Bypass -File "%s"' % (self.app / "run-artist-maint.ps1"))

    def test_it_is_found_and_says_what_to_write(self):
        self.assertEqual(self.found(self.t), [("Artist Lookup", "durable.py", "artist-web-run.py")])
        with mock.patch.object(L, "find", return_value=L.find([self.t], L.Disk(self.app), self.music)), mock.patch.object(L, "jobs"):
            row = L.health_row([self.t])
        self.assertEqual((row["key"], row["level"], row["sig"]), ("feed:lost-files", "warn", "Artist Lookup>durable.py"))
        self.assertIn('Artist Lookup needs durable.py (named in artist-web-run.py): use "from sonomill.core import durable" instead.', row["text"])
        self.assertNotIn(str(self.tmp), row["text"])                    # alerts leave the server: no paths

    def test_with_the_file_there_is_nothing_to_say(self):
        self.put(self.app, "durable.py")
        self.assertEqual(self.found(self.t), [])
        with mock.patch.object(L, "find", return_value=[]), mock.patch.object(L, "jobs"):
            self.assertIsNone(L.health_row([self.t]))

    def test_an_import_that_may_fail_or_lives_elsewhere(self):
        for text in ("try:\n    import durable\nexcept ImportError:\n    from sonomill.core import durable\n",
                     "try:\n    from durable import x\nexcept (ValueError, ModuleNotFoundError):\n    x = None\n",
                     "# import durable\nTEXT = 'import durable'\nfrom . import durable\n", "import durable as d (\n",
                     "import sys\nsys.path.insert(0, 'lib')\nimport durable\n"):
            self.put(self.app, "lib/durable.py")
            self.put(self.app, "artist-web-run.py", text)
            self.assertEqual(self.found(self.t), [], text)

    def test_a_helper_of_your_own_is_read_too(self):
        self.put(self.app, "artist-web-run.py", "import my_helper\n")
        self.put(self.app, "my_helper.py", "def f():\n    from laptop_switch import on\n")
        self.assertEqual(self.found(self.t), [("Artist Lookup", "laptop_switch.py", "my_helper.py")])

    def test_a_python_script_that_starts_an_old_name(self):
        self.put(self.app, "artist-web-run.py", "import subprocess, sys\nsubprocess.run([sys.executable, str(HERE / 'runlog.py'), 'record', 'users.py was here'])\n")
        self.assertEqual(self.found(self.t), [("Artist Lookup", "runlog.py", "artist-web-run.py")])


class Commands(Case):
    def test_the_file_a_task_names(self):
        gone = self.app / "cover_ai.py"
        for args in ('"%s" --night' % gone, '-u "%s"' % gone):
            self.assertEqual(self.found(self.task(args, r"C:\py\pythonw.exe", name="Covers")), [("Covers", "cover_ai.py", "")])
        self.assertEqual(self.found(self.task("cover_ai.py --night", "python.exe", self.app, "Covers")), [("Covers", "cover_ai.py", "")])
        self.assertEqual(self.found(self.task("cover_ai.py --night", "python.exe", "", "Covers")), [])        # from where? not known
        self.assertEqual(self.found(self.task('//B //Nologo "%s" "python.exe" "%s" --watch' % (self.app / "run-hidden.vbs", gone), "wscript.exe")),
                         [("Artist Lookup", "cover_ai.py", "")])
        self.put(self.app, "cover_ai.py")
        self.assertEqual(self.found(self.task('"%s" --night' % gone), self.task("cover_ai.py", "python.exe", self.app)), [])

    def test_a_module_that_moved_on(self):
        t = self.task("-m sonomill.ops.nope run", "pythonw.exe", self.app, "Backup")
        self.assertEqual(self.found(t), [("Backup", "sonomill.ops.nope", "")])
        self.put(self.app, "sonomill/ops/nope.py")
        self.assertEqual(self.found(t), [])

    def test_a_batch_file(self):
        p = self.put(self.other, "go.bat", '@echo off\nrem python "%~dp0old.py"\npython "%~dp0mine.py"\npython "' + str(self.app / "digest.py") + '" --x\n')
        self.put(self.other, "mine.py", "import users\n")
        self.assertEqual(self.found(self.task('/c "%s"' % p, "cmd.exe", name="Mine")), [("Mine", "users.py", "mine.py"), ("Mine", "digest.py", "go.bat")])

    def test_a_drive_that_is_not_there_says_nothing(self):
        with mock.patch.object(L.os.path, "isdir", return_value=False):
            self.assertTrue(L.Disk(self.app).exists(self.app / "nope.py"))
        with mock.patch.object(L.os, "stat", side_effect=PermissionError):
            self.assertTrue(L.Disk(self.app).exists(self.app / "nope.py"))

    def test_the_shape_task_scheduler_gives(self):
        one = {"n": "Backup", "r": 0, "t": "2026-12-24T03:00:00", "old": True, "a": [{"x": "python.exe", "g": None, "w": None}]}
        run = lambda *a, **k: mock.Mock(stdout=json.dumps(one))  # noqa: E731
        self.assertEqual(L.windows_tasks(run), [one])
        self.assertEqual(L.find([one], L.Disk(self.app), self.music), [])
        self.assertEqual(L.windows_tasks(lambda *a, **k: mock.Mock(stdout="")), [])

    @unittest.skipUnless(os.name == "nt", "reads the real Task Scheduler")
    def test_the_real_task_scheduler_answers(self):
        self.assertIsInstance(L.windows_tasks(), list)


class PowerShell(Case):
    """What counts as starting a file, and everything that only looks like it."""
    def test_every_way_to_name_a_file(self):
        for line in ("& $py ($Nav + '\\digest.py') --x", "& $py \"$Nav\\digest.py\"", "& $py (Join-Path $Nav 'digest.py')",
                     "& $py \"$PSScriptRoot\\digest.py\"", "& $py $Nav\\digest.py", "& 'python.exe' digest.py", "$x = python -u digest.py 2>&1",
                     "$null = Invoke-Extra 'digest' ($Nav + '\\digest.py') 300 '--if-login'", "$s = Join-Path $Nav 'digest.py'\n& $py $s",
                     "Start-Process -FilePath $py -ArgumentList ('\"{0}\" {1}' -f \"$Nav\\digest.py\", $x)",
                     "Start-Process python -ArgumentList '-u digest.py --x'", "if ($true) { & $py \"${Nav}\\digest.py\" }",
                     "foreach ($u in @(& $py ($Nav + '\\digest.py') others 2>$null | Where-Object { $_ })) { }",
                     "Set-Location (Split-Path -Parent \"$Nav\\x\"); & $py `\n  digest.py"):
            self.assertEqual(self.ps1("$Nav = $PSScriptRoot\n" + line), ["digest.py"], line)
        self.assertEqual(self.ps1("& \"$PSScriptRoot\\run-mine.ps1\""), ["run-mine.ps1"])
        self.assertEqual(self.ps1("& $py -m sonomill.ops.nope @a"), ["sonomill.ops.nope"])

    def test_what_is_left_alone(self):
        for line in ("# & $py ($Nav + '\\digest.py')", "<#\n& $py \"$Nav\\digest.py\"\n#>", "Log \"daily-mixes.py exit code $c\"",
                     "Log (\"python digest.py failed: \" + $Nav + '\\digest.py')", "RunLog @('record', '--name', 'python digest.py')",
                     "Invoke-Step -Name 'digest.py' -Script $s", "Write-Host \"see $Nav\\digest.py\"", "$note = \"$Nav\\digest.py\"",
                     "if (Test-Path \"$Nav\\digest.py\") { & $py \"$Nav\\digest.py\" }", "$s = \"$Nav\\digest.py\"\nif (Test-Path -LiteralPath $s) { & $py $s }",
                     "try { $n = [int](& $py \"$Nav\\digest.py\") } catch { }", "Copy-Item \"$Nav\\digest.py\" \"$Nav\\old\\digest.py\"", "$t = Get-Content \"$Nav\\digest.py\"", "if ((Get-Item \"$Nav\\digest.py\").Length) { }",
                     "& $py \"$Other\\digest.py\"", "& $py \"$($Nav)x\\digest.py\"", "& $py \"$env:NOPE\\digest.py\"", "Set-Location $Other\n& $py digest.py",
                     "$Nav = 'C:/somewhere'\n& $py \"$Nav\\digest.py\"", "$Nav += 'x'\n& $py \"$Nav\\digest.py\"", "$h = @{ Nav = '/x' }; & $py $h.digest.py",
                     "& $py \"$Nav\\digest.pyc\"", "& $py \"$Nav\\digest.json\""):
            self.assertEqual(self.ps1("$Nav = $PSScriptRoot\n" + line), [], line)

    def test_the_app_folder_found_the_way_sonomills_own_scripts_do(self):
        """task-wrapper.ps1 in the music folder: $Nav comes from sonomill-home.txt, $Music from Python."""
        p = self.put(self.music, "task-wrapper.ps1", (ROOT / "task-wrapper.ps1").read_text(encoding="utf-8-sig"))
        got = {f for _j, f, _i in self.found(self.task('-File "%s"' % p))}
        self.assertLessEqual({"users.py", "daily-mixes.py", "listener_library.py", "taste_sources.py", "nd_admin.py"}, got)
        for f in got:
            self.put(self.music if f == "daily-mixes.py" else self.app, f)
        self.assertEqual(self.found(self.task('-File "%s"' % p)), [])
        self.assertEqual(self.ps1("$Nav = $env:X\nif (-not $Nav) { $Nav = $PSScriptRoot }\n& $py \"$Nav\\my-own.py\"; & $py \"$Nav\\digest.py\""), ["digest.py"])

    def test_a_bare_name_in_the_music_folder(self):
        self.put(self.music, "digest.py")
        self.assertEqual(self.ps1("& python digest.py"), [])

    def test_a_loop_ends(self):
        self.assertEqual(self.ps1("& \"$PSScriptRoot\\mine.ps1\""), [])


class ThisRepo(unittest.TestCase):
    def test_nothing_sonomill_ships_is_reported(self):
        """Every script and every Windows task Sonomill makes, read as if this were the server."""
        files = [p for p in ROOT.glob("*.ps1")] + [p for p in ROOT.glob("*.py")] + list((ROOT / "sonoweb").glob("*.py")) + list((ROOT / "dashboard").glob("*.py"))
        with_tasks = []
        for reg in (ROOT / "contrib" / "windows").glob("Register-*.ps1"):
            for args in re.findall(r"-Argument '([^']+)' -WorkingDirectory", reg.read_text(encoding="utf-8-sig")):
                w = ROOT / "dashboard" if args == "server.py" else ROOT
                with_tasks.append({"n": reg.name, "a": [{"x": "pythonw.exe", "g": args, "w": str(w)}]})
        self.assertGreater(len(with_tasks), 4)
        with tempfile.TemporaryDirectory() as music:                         # task-wrapper.ps1 runs the one in the music folder
            shutil.copy(ROOT / "contrib" / "windows" / "old-name.py", Path(music) / "daily-mixes.py")
            rows = L.find([{"n": p.name, "files": [str(p)]} for p in files] + with_tasks, L.Disk(ROOT), music)
        self.assertEqual([(r["job"], r["file"], r["in"]) for r in rows], [])


class BuiltIn(Case):
    def test_your_own_job_whose_script_is_gone(self):
        """Sonomill's own scheduler skips such a step without a word."""
        mine = self.put(self.other, "schedule.json", json.dumps({"extra_jobs": [
            {"name": "lookup", "title": "Lookup", "daily": "03:00", "steps": [{"name": "a", "run": str(self.other / "gone.py")}, {"name": "b", "run": "digest.py"}]},
            {"name": "off", "enabled": False, "daily": "03:00", "steps": [{"name": "a", "run": "nope.py"}]}]}))
        with mock.patch.object(scheduler, "USER_FILE", mine), mock.patch.object(sonopaths, "SCHEDULER", "builtin"):
            self.assertEqual([(r["job"], r["file"]) for r in L.find(None, L.Disk(self.app), self.music)], [("Lookup", "gone.py")])
            self.assertIn("Lookup needs gone.py.", L.health_row()["text"])


@unittest.skipUnless(shutil.which("git"), "needs git")
class AfterAnUpdate(Case):
    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *a], cwd=self.app, check=True, capture_output=True)

    def setUp(self):
        super().setUp()
        for n in ("durable.py", "digest.py", "keep.py"):
            self.put(self.app, n)
        self.put(self.app, "sonomill/moved.py", "MOVED = {'durable.py': 'sonomill.core.durable'}\n")
        self.put(self.app, "run-digest.ps1", "& $py \"$PSScriptRoot\\digest.py\"\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "1")
        self.git("rm", "-q", "durable.py", "digest.py")
        self.put(self.app, "run-digest.ps1", "& $py -m sonomill.new\n")          # the app's own caller moves along
        self.put(self.app, "sonomill/new.py")
        self.put(self.app, "sonomill/moved.py", "MOVED = {'durable.py': 'sonomill.core.durable', 'digest.py': 'sonomill.new'}\n")
        self.git("add", ".")
        self.git("commit", "-qm", "2")
        self.git("tag", "v9")
        self.git("checkout", "-q", "HEAD~1")
        self.put(self.app, "mine.py", "import durable, keep\n")                   # not in git: yours
        self.jobs = [self.task('"%s"' % (self.app / "run-digest.ps1"), name="Digest"), self.task("mine.py", "python", self.app, "Mine"),
                     self.task("digest.py", "python", self.app, "Old digest"), self.task("gone.py", "python", self.app, "Broken already")]

    def test_only_what_the_update_breaks(self):
        rows = L.after_update("v9", self.app, self.jobs, self.music)
        self.assertEqual([(r["job"], r["file"], r["use"]) for r in rows], [("Mine", "durable.py", "sonomill.core.durable"), ("Old digest", "digest.py", "sonomill.new")])
        self.assertEqual(L.words(rows), 'Mine needs durable.py (named in mine.py): use "from sonomill.core import durable" instead. '
                                        'Old digest needs digest.py: use "python -m sonomill.new" instead.')
        self.assertEqual([r["file"] for r in L.find(self.jobs, L.Disk(self.app), self.music)], ["gone.py"])       # nothing changed here

    def test_no_such_release(self):
        with self.assertRaises(OSError):
            L.after_update("v10", self.app, self.jobs, self.music)


class InHealth(unittest.TestCase):
    def test_the_check_can_be_switched_in_settings_alerts(self):
        self.assertIn("feed:lost-files", {k for k, _n, _w in health_alerts.CATALOG})

    def test_the_task_check_judges_the_same_tasks_as_before(self):
        """The list also has tasks that name the app folder only in "Start in"; those are read for files, not judged."""
        tasks = [{"n": "Mine", "r": 1, "t": "x", "old": True, "a": [{"x": "python.exe", "g": "C:/navidrome/a.py", "w": None}]},
                 {"n": "Dashboard", "r": 1, "t": "x", "old": False, "a": [{"x": "pythonw.exe", "g": "server.py", "w": "C:/navidrome"}]}]
        with mock.patch.dict(feedhealth._task_cache, {"t": 0, "rows": None}), mock.patch.object(sonopaths, "SCHEDULER", "windows"), \
                mock.patch.object(L, "windows_tasks", return_value=tasks):
            rows = feedhealth._task_checks()
            self.assertEqual((rows[0]["level"], rows[0]["sig"]), ("bad", "Mine"))
            self.assertEqual(feedhealth._task_cache["commands"], ["python.exe C:/navidrome/a.py", "pythonw.exe server.py"])
            self.assertEqual(feedhealth._task_cache["tasks"], tasks)

    def test_health_asks_with_the_tasks_it_already_read(self):
        with mock.patch.dict(feedhealth._task_cache, {"tasks": [{"n": "x"}]}), mock.patch.object(L, "health_row", return_value=None) as h:
            self.assertIsNone(feedhealth._lost_files_row())
        h.assert_called_once_with([{"n": "x"}])


if __name__ == "__main__":
    unittest.main()
