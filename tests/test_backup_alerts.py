"""2 Dec 2026: backup.py (restic) and health_alerts.py (ntfy, webhooks, check-in). restic is replaced by a small fake program."""
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.ops import backup  # noqa: E402
from sonomill.ops import health_alerts  # noqa: E402

FAKE_RESTIC = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
repo = Path(os.environ["RESTIC_REPOSITORY"])
log = Path(os.environ["FAKE_RESTIC_LOG"])
with log.open("a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "pw": bool(os.environ.get("RESTIC_PASSWORD"))}) + "\n")
cmd = sys.argv[1]
if cmd == "cat":
    sys.exit(0 if (repo / "config").exists() else 10)
if cmd == "init":
    repo.mkdir(parents=True, exist_ok=True); (repo / "config").write_text("x"); sys.exit(0)
if cmd == "backup":
    print(json.dumps({"message_type": "status"}))
    for n in (0.1, 0.43):
        print(json.dumps({"message_type": "status", "percent_done": n}), flush=True)
    print("not json", flush=True)
    print(json.dumps({"message_type": "summary", "snapshot_id": "abcdef1234567890", "total_files_processed": 42,
                      "data_added": 2500000, "total_bytes_processed": 9000000}))
    sys.exit(int(os.environ.get("FAKE_BACKUP_EXIT", "0")))
if cmd == "snapshots":
    print(json.dumps([{"id": "a"}, {"id": "b"}])); sys.exit(0)
sys.exit(0)
'''


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sonobackup-"))
        self.home = self.tmp / "home"; (self.home / "digest").mkdir(parents=True)
        (self.home / "users.json").write_text("{}")
        self.nd = self.tmp / "nd"; (self.nd / "backup").mkdir(parents=True)
        (self.nd / "backup" / "navidrome_backup_2026.db").write_bytes(b"db")
        self.covers = self.tmp / "music" / "covers"; self.covers.mkdir(parents=True)
        fake = self.tmp / "restic.py"; fake.write_text(FAKE_RESTIC.replace("#!/usr/bin/env python3", "#!" + sys.executable))
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.log = self.tmp / "restic.log"
        env = {"SONO_KEYS_FILE": str(self.tmp / "keys.secrets.json"), "SONO_BACKUP_DIR": str(self.tmp / "repo"),
               "FAKE_RESTIC_LOG": str(self.log), "SONO_BACKUP_REPOSITORY": "", "SONO_BACKUP_PASSWORD": ""}
        self.patches = [mock.patch.dict(os.environ, env),
                        mock.patch.object(backup, "HERE", self.home), mock.patch.object(backup, "STATUS", self.home / "digest" / "backup-status.json"),
                        mock.patch.object(backup, "LOCK", self.home / "digest" / "backup.lock"),
                        mock.patch.object(backup, "STAGE", self.home / "digest" / "backup-stage"),
                        mock.patch.object(backup, "restic_bin", lambda: str(fake)),
                        mock.patch.object(backup.sonopaths, "ND_BACKUPS", self.nd / "backup"),
                        mock.patch.object(backup.sonopaths, "NDB", self.nd / "navidrome.db"),
                        mock.patch.object(backup.sonopaths, "MUSIC", self.tmp / "music"),
                        mock.patch.object(backup.sonopaths, "COVERS", self.covers),
                        mock.patch.object(backup.sonopaths, "LIB", self.tmp / "music" / "library"),
                        mock.patch.object(backup.sonopaths, "CONFIG_FILE", self.tmp / "config.json")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()]

    def test_an_old_navidrome_copy_is_not_todays_database(self):
        """23 Dec 2026: with Navidrome's nightly copies switched off, the last one it made was saved every night."""
        f, live = self.nd / "backup" / "navidrome_backup_2026.db", self.nd / "navidrome.db"
        live.write_bytes(b"live")
        with mock.patch.object(backup.sonopaths, "NDB", live):
            self.assertEqual(backup.navidrome_source(), (f, False))
            os.utime(f, (time.time() - 3 * 86400,) * 2)
            self.assertEqual(backup.navidrome_source(), (live, True))
            live.unlink()
            self.assertEqual(backup.navidrome_source(), (f, False), "an old copy beats none")

    def test_first_run_makes_the_repo_and_a_password_and_saves_the_right_folders(self):
        self.assertEqual(backup.run(), 0)
        calls = self.calls()
        cmds = [c["args"][0] for c in calls]
        self.assertEqual(cmds[:3], ["cat", "init", "backup"])
        self.assertIn("forget", cmds)
        self.assertTrue(all(c["pw"] for c in calls))
        b = next(c["args"] for c in calls if c["args"][0] == "backup")
        self.assertIn(str(self.home), b)
        self.assertIn(str(self.nd / "backup" / "navidrome_backup_2026.db"), b)
        self.assertIn(str(self.covers), b)
        self.assertEqual(b[b.index("--host") + 1], "sonomill")
        st = backup.read_status()
        self.assertTrue(st["ok"]); self.assertTrue(st["local_only"]); self.assertEqual(st["snapshots"], 2)
        self.assertEqual(st["snapshot"], "abcdef12")
        self.assertTrue(backup.password())                         # made and kept in keys.secrets.json
        row = backup.health_row()
        self.assertEqual(row["level"], "ok"); self.assertIn("this computer only", row["text"])
        self.assertEqual(backup.run(), 0)                          # second run: no new init
        self.assertEqual([c["args"][0] for c in self.calls()].count("init"), 1)

    def test_a_running_backup_says_where_it_is(self):
        """Roadmap 47b: the update page shows this; the file is gone once the backup ends, also a failed one."""
        seen = []
        real = backup.show_progress

        def show(phase, percent=None):
            seen.append((phase, percent))
            real(phase, percent)
            self.assertEqual(backup.progress_file().exists(), phase is not None)
        with mock.patch.object(backup, "show_progress", show):
            self.assertEqual(backup.run(), 0)
            with mock.patch.dict(os.environ, {"FAKE_BACKUP_EXIT": "1"}):
                self.assertEqual(backup.run(), 1)
        first = seen[:seen.index((None, None))]
        self.assertEqual([x for x in first if x[0] != "check"], [("database", None), ("files", None), ("files", 10), ("files", 43), ("tidy", None)])
        self.assertEqual(seen[-1], (None, None))
        self.assertFalse(backup.progress_file().exists())

    def test_a_backup_over_its_time_is_stopped(self):
        slow = self.tmp / "slow.py"
        slow.write_text("import time\nprint('x', flush=True)\ntime.sleep(30)\n")
        lines = []
        with mock.patch.object(backup, "restic_bin", lambda: str(slow)), self.assertRaises(backup.subprocess.TimeoutExpired):
            backup.restic_live(["backup"], 0.7, lines.append)
        self.assertEqual([x.strip() for x in lines], ["x"])

    def test_failure_is_a_bad_row_and_music_is_opt_in(self):
        (self.tmp / "config.json").write_text(json.dumps({"backup": {"music": True, "covers": False}}))
        (self.tmp / "music" / "library").mkdir()
        with mock.patch.dict(os.environ, {"FAKE_BACKUP_EXIT": "1"}):
            self.assertEqual(backup.run(), 1)
        b = next(c["args"] for c in self.calls() if c["args"][0] == "backup")
        self.assertIn(str(self.tmp / "music" / "library"), b)
        self.assertNotIn(str(self.covers), b)
        self.assertEqual(backup.health_row()["level"], "bad")

    def test_partial_backup_warns_and_still_prunes(self):
        """BUG-03 (7 Dec 2026): exit 3 (unreadable files) is a warning; retention still runs so the repo cannot grow forever."""
        self.assertEqual(backup.run(), 0)
        with mock.patch.dict(os.environ, {"FAKE_BACKUP_EXIT": "3"}):
            self.assertEqual(backup.run(), 0)
        st = backup.read_status()
        self.assertTrue(st["ok"]); self.assertTrue(st["partial"])
        self.assertEqual([c["args"][0] for c in self.calls()].count("forget"), 2)
        self.assertEqual(backup.health_row()["level"], "warn")

    def test_missing_restic_and_never_run(self):
        with mock.patch.object(backup, "restic_bin", lambda: None):
            self.assertEqual(backup.run(), 1)
        self.assertIn("restic is not installed", backup.read_status()["message"])
        (self.home / "digest" / "backup-status.json").unlink()
        with mock.patch.object(backup.sonopaths, "SCHEDULER", "windows", create=True):
            self.assertIsNone(backup.health_row())                 # the original server keeps its own backup
        with mock.patch.object(backup.sonopaths, "SCHEDULER", "builtin", create=True):
            self.assertEqual(backup.health_row()["level"], "warn")

    def test_restore_refuses_a_folder_with_files(self):
        t = self.tmp / "target"; t.mkdir(); (t / "x").write_text("x")
        self.assertEqual(backup.main(["restore", "latest", "--target", str(t)]), 2)

    def test_mask_never_shows_users_or_keys(self):
        self.assertEqual(backup.mask_repo("sftp:me@nas.local:/srv/backup"), "sftp: nas.local:/srv/backup")
        self.assertNotIn("SECRET", backup.mask_repo("s3:https://s3.example.com/bucket?key=SECRET"))
        self.assertTrue(backup.mask_repo("/backups").startswith("this computer"))
        with mock.patch.dict(os.environ, {"SONO_BACKUP_REPOSITORY": "rclone:gdrive:sonomill"}):
            self.assertEqual(backup.repository(), ("rclone:gdrive:sonomill", False))


class AlertsPlanTest(unittest.TestCase):
    CFG = dict(health_alerts.DEFAULTS)

    def setUp(self):                    # send() records each delivery; never in the real digest/alerts-delivery.json
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(health_alerts, "DELIVERY", Path(tmp.name) / "alerts-delivery.json")
        p.start()
        self.addCleanup(p.stop)

    def test_new_problem_once_then_repeat_and_fixed(self):
        rows = [{"key": "feed:backup", "name": "Sonomill backup", "level": "bad", "text": "Last backup FAILED"},
                {"key": "feed:disk", "name": "disk", "level": "ok", "text": "fine"}]
        msgs, st = health_alerts.plan(rows, {}, self.CFG, now=1000)
        self.assertEqual([m[2] for m in msgs], ["bad"])
        msgs, st2 = health_alerts.plan(rows, st, self.CFG, now=1600)
        self.assertEqual(msgs, [])                                 # same problem 10 minutes later: quiet
        msgs, _ = health_alerts.plan(rows, st, self.CFG, now=1000 + 25 * 3600)
        self.assertEqual(len(msgs), 1)                             # reminder after repeat_hours
        rows[0]["level"] = "ok"
        msgs, st3 = health_alerts.plan(rows, st2, self.CFG, now=2000)
        self.assertEqual(msgs[0][0], "Fixed: Sonomill backup")
        self.assertEqual(st3, {})

    def test_changing_numbers_are_the_same_problem(self):
        row = {"key": "feed:drive-upload", "name": "Google Drive uploads", "level": "warn",
               "text": "12 Drive changes still waiting to upload 13 h after the last backup"}
        msgs, st = health_alerts.plan([row], {}, self.CFG, now=1000)
        self.assertEqual(len(msgs), 1)
        row = dict(row, text="15 Drive changes still waiting to upload 13.5 h after the last backup")
        msgs, _ = health_alerts.plan([row], st, self.CFG, now=1600)
        self.assertEqual(msgs, [])                                 # only the numbers moved: no second alert

    def test_a_check_that_disappears_sends_fixed_once(self):
        row = {"key": "feed:drive-upload", "name": "Google Drive uploads", "level": "warn", "text": "waiting"}
        _, st = health_alerts.plan([row], {}, self.CFG, now=1000)
        msgs, st2 = health_alerts.plan([], st, self.CFG, now=1600)
        self.assertEqual([m[0] for m in msgs], ["Fixed: Google Drive uploads"])
        self.assertEqual(msgs[0][2], "ok")
        self.assertEqual(st2, {})
        self.assertEqual(health_alerts.plan([], st2, self.CFG, now=2200)[0], [])   # and only once

    def test_old_state_without_a_name_still_says_fixed(self):
        msgs, _ = health_alerts.plan([], {"feed:deps": {"sig": "warn|x", "sent": 1}}, self.CFG, now=1000)
        self.assertEqual(msgs[0][0], "Fixed: feed:deps")

    def test_quiet_key_that_disappears_stays_quiet(self):
        msgs, _ = health_alerts.plan([], {"feed:deps": {"sig": "warn|x", "sent": 1}}, dict(self.CFG, quiet=["feed:deps"]))
        self.assertEqual(msgs, [])

    def test_quiet_keys_and_min_level(self):
        rows = [{"key": "feed:deps", "name": "dependencies", "level": "warn", "text": "x"}]
        self.assertEqual(health_alerts.plan(rows, {}, dict(self.CFG, quiet=["feed:deps"]))[0], [])
        self.assertEqual(health_alerts.plan(rows, {}, dict(self.CFG, min_level="bad"))[0], [])

    def test_send_formats_for_discord_and_ntfy(self):
        sent = []
        with mock.patch.object(health_alerts, "_post", lambda url, data, headers, timeout=15: sent.append((url, data, headers)) or 200):
            n = health_alerts.send({"ntfy": "https://ntfy.sh/t", "webhook": "https://discord.com/api/webhooks/1/x"}, "Sonomill: x", "body", "bad")
        self.assertEqual(n, 2)
        self.assertEqual(sent[0][2]["Priority"], "high")
        self.assertEqual(json.loads(sent[1][1]), {"content": "**Sonomill: x**\nbody"})

    def test_checkin_runs_even_without_alert_targets(self):
        hits = []
        with mock.patch.object(health_alerts, "targets", lambda: {"ntfy": "", "webhook": "", "heartbeat": "https://hc-ping.com/u"}), \
                mock.patch.object(health_alerts, "heartbeat", lambda url, fail=False: hits.append(url)), \
                mock.patch.object(health_alerts, "settings", lambda: dict(self.CFG)):
            self.assertEqual(health_alerts.main([]), 0)
        self.assertEqual(hits, ["https://hc-ping.com/u"])


class ScheduleTest(unittest.TestCase):
    def test_jobs_are_in_the_default_schedule(self):
        jobs = {j["name"]: j for j in json.loads((ROOT / "schedule.default.json").read_text())["jobs"]}
        self.assertEqual(jobs["backup"]["steps"][0]["run"], "backup.py")
        self.assertEqual(jobs["health-alerts"]["every"], "10m")


if __name__ == "__main__":
    unittest.main()
