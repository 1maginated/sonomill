"""22 Dec 2026, cleanup stage 4: the app folder keeps an old script file only while something outside the package starts it or
imports it by that name. The other 45 forwarders are gone; their names still work in a schedule and in `sonomill script`."""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "dashboard")]
from sonomill import moved  # noqa: E402

APP = {"setup.py", "sonopaths.py", "updatecheck.py", "updater.py"}       # code of their own, not forwarders
OLD_MIXES = "older copies of daily-mixes.py in a music folder import it"
# old file -> what still needs it: a file here that names it, or words when the caller is outside this repository
KEPT = {
    "activity_tags.py": "run-digest.ps1", "artist-new.py": "task-wrapper.ps1", "brain.py": "run-digest.ps1",
    "curator.py": "run-digest.ps1", "curator_apply.py": "run-digest.ps1", "daily-mixes.py": "task-wrapper.ps1",
    "digest.py": "run-digest.ps1", "discovery.py": "run-discovery.ps1", "extsources.py": "run-digest.ps1",
    "funnelstat.py": "boot-check.ps1", "gap-notice.py": "run-digest.ps1", "genre-tagger.py": "task-wrapper.ps1",
    "gym-classify.py": "sync.ps1", "listen_receiver.py": "docker/entrypoint.sh", "listener_library.py": "task-wrapper.ps1",
    "lmroom.py": "run-discovery.ps1", "lyrics-align.py": "run-digest.ps1", "lyrics-embed.py": "run-digest.ps1",
    "lyrics-second.py": "run-digest.ps1", "lyrics-sync.py": "task-wrapper.ps1", "lyrics-transcribe.py": "run-digest.ps1",
    "mix-detect.py": "run-digest.ps1", "mixlist.py": "run-digest.ps1", "nd_admin.py": "task-wrapper.ps1",
    "nowplaying-capture.py": "run-digest.ps1", "nowplaying_poll.py": "contrib/windows/Register-NowPlayingPollTask.ps1",
    "replaygain-scan.py": "run-digest.ps1", "scheduler.py": "docker/entrypoint.sh",
    "songid.py": "contrib/windows/Register-TempoTiersTask.ps1", "sources.py": "task-wrapper.ps1",
    "speed-tiers.py": "contrib/windows/Register-TempoTiersTask.ps1", "talkclass.py": "run-digest.ps1", "taste.py": "run-digest.ps1",
    "taste_sources.py": "task-wrapper.ps1", "tempo_tags.py": "run-digest.ps1", "users.py": "task-wrapper.ps1",
    "worker_settings.py": "worker/install.ps1", "ytlistens.py": "run-discovery.ps1",
    # schedule steps: the scheduler and the Windows tasks of 0.3.0 start these by file
    "backup.py": "schedule.default.json", "cover_ai.py": "schedule.default.json", "diskguard.py": "schedule.default.json",
    "health_alerts.py": "schedule.default.json", "models.py": "schedule.default.json", "morning-check.py": "schedule.default.json",
    "sync.py": "schedule.default.json",
    # callers outside this repository
    "flow.py": OLD_MIXES, "freshness.py": OLD_MIXES, "mixplan.py": OLD_MIXES, "mixrefresh.py": OLD_MIXES, "ndread.py": OLD_MIXES,
    "radio.py": OLD_MIXES, "shared_collections.py": OLD_MIXES, "songkey.py": OLD_MIXES,
    "prune-removed.py": "older copies of playlist.ps1 run it", "repair-bad-audio.py": "older copies of run-digest.ps1 run it",
    "runlog.py": "run-digest.ps1 of 0.3.0 runs it",
    "publicpath.py": "docs/EXPOSURE.md had people make a Windows task that runs it every minute",
    "embed-songs.py": "nothing here starts it at night, so a server's own task may", "embed-opening.py": "the same",
    "model-compare.py": "a server's own run-model-compare.ps1 runs it",
    # found on a real server (22 Dec 2026): scripts of its own that updates never touch
    "deps-check.py": "a server's own backup script runs it first, and stops without it",
    "brain_radio.py": "a server's own Brain Radio job imports it",
    "dbsnap.py": "scripts an admin runs by hand import it", "feedhealth.py": "scripts an admin runs by hand import it",
    "sonokeys.py": "scripts an admin runs by hand import it",
}
GONE = sorted(n for n in moved.MOVED if n not in KEPT)
HISTORY = ("CHANGELOG.md", "docs/ROADMAP.md", "docs/designs/", "changelog.d/", "tests/")


def tracked(*pats):
    out = subprocess.run(["git", "ls-files", *pats], cwd=str(REPO), capture_output=True, text=True).stdout.split("\n")
    return [f for f in out if f and (REPO / f).is_file()]


class RootFiles(unittest.TestCase):
    def test_every_file_in_the_app_folder_has_a_reason(self):
        have = {f for f in tracked("*.py") if "/" not in f} or {p.name for p in REPO.glob("*.py")}
        self.assertEqual(have, APP | set(KEPT))

    def test_the_reasons_still_hold(self):
        for old, why in KEPT.items():
            if " " not in why:
                self.assertIn(old, (REPO / why).read_text(encoding="utf-8-sig"), (old, why))

    def test_a_name_without_a_file_still_runs(self):
        from sonomill import cli
        from sonomill.ops import scheduler
        self.assertGreaterEqual(len(GONE), 45)
        for old in GONE:
            mod = moved.module_for(old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).is_file(), mod)
            self.assertEqual(scheduler.command({"name": "x", "run": old, "args": ["a"]}), [sys.executable, "-m", mod, "a"])
            self.assertTrue(scheduler.installed({"name": "x", "run": old}), old)
            with mock.patch.object(cli.subprocess, "call", return_value=0) as call:
                cli._py(REPO, old, ["a"])
            self.assertEqual(call.call_args[0][0], [sys.executable, "-m", mod, "a"])

    def test_nothing_says_to_run_a_file_that_is_gone(self):
        pat = re.compile(r"python[\w.]* +(?:-\w+ +)*(?:[\w:.$%{}]*[\\/])*(" + "|".join(map(re.escape, GONE)) + r")\b")
        bad = []
        for f in tracked():
            if f.startswith(HISTORY) or not f.endswith((".py", ".md", ".js", ".html", ".json", ".ps1", ".sh", ".txt", ".yml", ".yaml", ".toml")):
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
