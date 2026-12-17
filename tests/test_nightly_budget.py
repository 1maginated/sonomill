r"""17 Dec 2026: the nightly Library Digest finishes inside its hour.

On 16 Dec the run took 70 minutes, so Windows stopped the task at its 60-minute limit (0x41306), because the lyrics writing
and lyrics matching steps were switched on. Lyrics matching also lost all its work, since it only saved at the very end.
run-digest.ps1 now gives the three lyrics steps what is left of the night, and every Python file compiles without
warnings (tempo_tags.py printed an invalid escape warning into the log every night)."""
import re
import shutil
import subprocess
import unittest
import warnings
from pathlib import Path

from tests.repofiles import files

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "run-digest.ps1").read_text(encoding="utf-8")


class NightBudget(unittest.TestCase):
    def test_the_night_ends_before_the_task_limit(self):
        task = (ROOT / "contrib" / "windows" / "Register-DigestTask.ps1").read_text(encoding="utf-8")
        limit_min = int(re.search(r"-ExecutionTimeLimit \(New-TimeSpan -Minutes (\d+)\)", task).group(1))
        night = int(re.search(r"^\$NightLimitSec = (\d+)$", SRC, re.M).group(1))
        after = int(re.search(r"^\$AfterLyricsSec = (\d+)$", SRC, re.M).group(1))
        self.assertLess(night, limit_min * 60)
        self.assertGreater(night - after, 0)

    def test_the_lyrics_steps_share_the_night(self):
        for line in ("Invoke-Lyrics 'lyrics-align' ($Nav + '\\lyrics-align.py') 900 300 '--budget {0}'",
                     "Invoke-Lyrics 'lyrics-embed' ($Nav + '\\lyrics-embed.py') 780 120 '--budget {0}'",
                     "Invoke-Lyrics 'lyrics-transcribe' ($Nav + '\\lyrics-transcribe.py') 2100 300 '--cap {0}'"):
            self.assertIn(line, SRC)
        self.assertNotRegex(SRC, r"Invoke-Extra 'lyrics-(align|embed|transcribe)'")

    def test_matching_runs_before_writing_and_both_before_the_playlists(self):
        embed = SRC.index("Invoke-Lyrics 'lyrics-embed'")
        write = SRC.index("Invoke-Lyrics 'lyrics-transcribe'")
        self.assertLess(SRC.index("Invoke-Lyrics 'lyrics-align'"), embed)
        self.assertLess(embed, write)
        self.assertLess(write, SRC.index("Invoke-Extra 'curator'"))

    def test_a_skipped_step_is_logged_and_never_a_failure(self):
        body = SRC[SRC.index("function Invoke-Lyrics"):SRC.index("$extraFail = 0")]
        self.assertIn("skipped: no time left tonight", body)
        self.assertIn("'--exit', '0'", body)
        self.assertIn("return 0", body)

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "PowerShell is not installed here")
    def test_run_digest_parses(self):
        ps = shutil.which("pwsh") or shutil.which("powershell")
        cmd = ("$e = $null; $null = [System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e); "
               "$e | ForEach-Object { $_.Message }; exit $e.Count" % str(ROOT / "run-digest.ps1").replace("'", "''"))
        p = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class NoCompileWarnings(unittest.TestCase):
    def test_every_python_file_compiles_without_warnings(self):
        bad = []
        for f in files(ROOT, "*.py"):
            if "node_modules" in f.parts:
                continue
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                try:
                    compile(f.read_text(encoding="utf-8-sig"), str(f), "exec")
                except SyntaxError as e:
                    bad.append("%s: %s" % (f.relative_to(ROOT), e))
                bad += ["%s: %s" % (f.relative_to(ROOT), x.message) for x in w]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
