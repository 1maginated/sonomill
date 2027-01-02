"""22 and 24 Dec 2026, cleanup stage 4: the app folder keeps an old script file only while something an update can't reach starts
or imports it by that name (KEPT). The other 89 are gone; every name still works in a schedule and in `sonomill script`."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "dashboard")]
from sonomill import moved  # noqa: E402

APP = {"setup.py", "sonopaths.py", "updatecheck.py", "updater.py"}       # code of their own, not forwarders
TASK = "a Windows task made with our own script or guide starts it by path"
MUSIC = "copies of task-wrapper.ps1, sync.ps1 and playlist.ps1 in a music folder run it"
OWN = "a server's own hand-run scripts or notes use it"                  # found on a real server, 24 Dec 2026
# old file -> what outside the app folder still needs it. An update can't change any of these callers.
KEPT = {
    "scheduler.py": "the docker-compose.yml people already have runs it as the health check",
    "listen_receiver.py": "docker/entrypoint.sh and `sonomill receiver` start it by name (sonomill/home.py REQUIRED_PAYLOAD)",
    **dict.fromkeys(("backup.py", "morning-check.py", "nowplaying_poll.py", "publicpath.py", "songid.py",
                     "speed-tiers.py"), TASK),
    **dict.fromkeys(("artist-new.py", "discovery.py", "genre-tagger.py", "listener_library.py", "lyrics-sync.py",
                     "nd_admin.py", "sources.py", "taste_sources.py", "users.py"), MUSIC),
    **dict.fromkeys(("dbsnap.py", "feedhealth.py", "ndread.py", "sonokeys.py"), OWN),
}
GONE = sorted(n for n in moved.MOVED if n not in KEPT)
HISTORY = ("CHANGELOG.md", "docs/ROADMAP.md", "docs/designs/", "changelog.d/", "tests/")


def tracked(*pats):
    out = subprocess.run(["git", "ls-files", *pats], cwd=str(REPO), capture_output=True, text=True).stdout.split("\n")
    return [f for f in out if f and (REPO / f).is_file()]


class RootFiles(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_every_file_in_the_app_folder_has_a_reason(self):
        have = {f for f in tracked("*.py") if "/" not in f} or {p.name for p in REPO.glob("*.py")}
        self.assertEqual(have, APP | set(KEPT))

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_nothing_in_the_app_needs_a_file_that_is_gone(self):
        """Our own Windows scripts, tasks and Docker files start the modules (or a file that stays)."""
        pat = re.compile(r"""(?:^|[\\/"' ])(%s)(?![\w.])""" % "|".join(map(re.escape, GONE)))
        bad = []
        for f in tracked("*.ps1", "*.vbs", "*.sh", "*.yml", "*.yaml", "Dockerfile"):
            for i, line in enumerate((REPO / f).read_text(encoding="utf-8-sig").split("\n"), 1):
                code = line.split(" #")[0]
                if not code.strip().startswith("#") and "Description" not in code and "$Music" not in code and "exit code" not in code and pat.search(code):
                    bad.append("%s:%d %s" % (f, i, code.strip()[:120]))
        self.assertEqual(bad, [])

    def test_the_windows_scripts_name_real_modules(self):
        n = 0
        for f in ("run-digest.ps1", "run-discovery.ps1", "boot-check.ps1"):
            text = (REPO / f).read_text(encoding="utf-8-sig")
            self.assertIn("Set-Location -LiteralPath $Nav", text, f)       # python -m looks from the folder it runs in
            for mod in re.findall(r"""(?<=['" ])sonomill\.\w+\.\w+""", text):
                self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).is_file(), (f, mod))
                n += 1
        self.assertGreater(n, 30)

    @unittest.skipUnless(os.name == "nt", "the nightly and weekly Windows scripts, run for real")
    def test_the_windows_scripts_start_their_steps(self):
        """Both run from another folder, in a stand-in app whose modules only note how they were started."""
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "an app"
            note = ("import os, sys\nfrom pathlib import Path\nopen(Path(%r), 'a').write(' '.join([__spec__.name if __spec__ else 'file'] + sys.argv[1:]"
                    " + [os.environ.get('SONO_UID', '')]).strip() + '\\n')\n" % str(Path(tmp) / "calls.txt"))
            for mod in set(moved.MOVED.values()) | {"sonomill.ops.follow", "sonoweb.grow"}:
                f = app / (mod.replace(".", "/") + ".py")
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(note + ("print('u2')\n" if mod == "sonomill.core.users" else ""), encoding="utf-8")
            for f in ("run-digest.ps1", "run-discovery.ps1"):
                shutil.copy(REPO / f, app / f)
                p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(app / f)],
                                   cwd=tmp, capture_output=True, text=True, timeout=240)
                self.assertEqual(p.returncode, 0, (f, p.stdout[-800:], p.stderr[-800:]))
            calls = (Path(tmp) / "calls.txt").read_text().splitlines()
        for want in ("sonomill.listening.nowplaying_capture", "sonomill.listening.digest", "sonomill.listening.digest u2",
                     "sonomill.audio.replaygain_scan --nightly", "sonomill.fetch.extsources covers all --apply",
                     "sonomill.mixes.video_mixes --build", "sonomill.discovery.curator_apply --apply --if-login u2",
                     "sonomill.discovery.engine plan --apply", "sonomill.discovery.engine fetch --apply u2",
                     "sonomill.listening.ytlistens u2", "sonomill.models.lmroom restore"):
            self.assertIn(want, calls)

    def test_a_name_without_a_file_still_runs(self):
        from sonomill import cli
        from sonomill.ops import scheduler
        self.assertEqual((len(GONE), len(KEPT)), (89, 21))
        for old in GONE:
            mod = moved.module_for(old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).is_file(), mod)
            self.assertEqual(scheduler.command({"name": "x", "run": old, "args": ["a"]}), [sys.executable, "-m", mod, "a"])
            self.assertTrue(scheduler.installed({"name": "x", "run": old}), old)
            with mock.patch.object(cli.subprocess, "call", return_value=0) as call:
                cli._py(REPO, old, ["a"])
            self.assertEqual(call.call_args[0][0], [sys.executable, "-m", mod, "a"])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_nothing_says_to_run_a_file_that_is_gone(self):
        pat = re.compile(r"python[\w.]* +(?:-\w+ +)*(?:[\w:.$%{}]*[\\/])*(" + "|".join(map(re.escape, GONE)) + r")\b")
        bad = []
        for f in tracked():
            if f.startswith(HISTORY) or f == "sonomill/covers/ai.py" or not f.endswith((".py", ".md", ".js", ".html", ".json", ".ps1", ".sh", ".txt", ".yml", ".yaml", ".toml")):
                continue
            for i, line in enumerate((REPO / f).read_text(encoding="utf-8-sig").split("\n"), 1):
                if pat.search(line):
                    bad.append("%s:%d %s" % (f, i, line.strip()[:120]))
        self.assertEqual(bad, [])

    def test_the_listeners_page_runs_the_modules(self):
        from panels import listeners
        done = mock.Mock(returncode=0, stdout="fine\n", stderr="")
        with mock.patch.object(listeners.subprocess, "run", return_value=done) as run:
            self.assertEqual(listeners._run(["users-admin.py", "check", "u2"]), (0, ["fine"]))
            self.assertEqual(run.call_args[0][0][1:], ["-m", "sonomill.accounts.admin", "check", "u2"])
            listeners._run(["somewhere/else.py", "x"])
            self.assertEqual(run.call_args[0][0][1:], ["somewhere/else.py", "x"])
        self.assertEqual(os.path.normcase(run.call_args[1]["cwd"]), os.path.normcase(str(listeners.c.NAV)))


if __name__ == "__main__":
    unittest.main()
