r"""Pre-release audit fixes (8 Dec 2026, gate G1 + G2 before v0.1.0). Each test names its finding (PRE-01...).
No network, no Windows, no Navidrome: settings files are temporary and probes are faked.
    python -m unittest tests.test_prerelease_20261208 -v
"""
import importlib, importlib.util, json, os, re, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
from tests.repofiles import present  # noqa: E402  (live installs: only tracked files count)
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import serverdata as sd  # noqa: E402
from sonomill.ops import feedhealth  # noqa: E402

_spec = importlib.util.spec_from_file_location("worker_agent_pre", ROOT / "worker" / "worker-agent.py")
WA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(WA)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class HealthServices(unittest.TestCase):
    """PRE-01 / PRE-02: Server health probed 127.0.0.1:4533 for Navidrome (in Docker it is the navidrome container, so every
    Docker install said "Music is down"), and alerted on the owner's own Immich, FreeLLMAPI and Caddy on every install."""

    def services(self, config=None, nd_url="http://127.0.0.1:4533", backend=None, ai_url=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = Path(tmp.name) / "config.json"
        cfg.write_text(json.dumps(config or {}), encoding="utf-8")
        with mock.patch.object(sd, "_config_file", return_value=cfg), \
             mock.patch.object(sd, "_navidrome_url", return_value=nd_url), \
             mock.patch.object(sd, "_ai_target", return_value=(backend, ai_url)):
            return sd.services()

    def test_navidrome_address_comes_from_the_settings(self):
        svc = self.services(nd_url="http://navidrome:4533/music")
        nav = [s for s in svc if s[0] == "Navidrome"]
        self.assertEqual(nav, [("Navidrome", "navidrome", 4533, "bad")])

    def test_default_port_follows_the_scheme(self):
        nav = [s for s in self.services(nd_url="https://music.example.org") if s[0] == "Navidrome"]
        self.assertEqual(nav[0][1:3], ("music.example.org", 443))

    def test_owner_only_services_are_not_probed_by_default(self):
        names = [s[0] for s in self.services()]
        for owner_only in ("Immich", "FreeLLMAPI", "Caddy (direct link)"):
            self.assertNotIn(owner_only, names)

    def test_extra_services_come_from_config(self):
        svc = self.services({"health_services": [{"name": "Immich", "port": 2283, "level": "bad"},
                                                 {"name": "ComfyUI", "port": 8188, "level": None},
                                                 {"name": "Broken", "port": "x"}, "junk"]})
        self.assertIn(("Immich", "127.0.0.1", 2283, "bad"), svc)
        self.assertIn(("ComfyUI", "127.0.0.1", 8188, None), svc)
        self.assertFalse([s for s in svc if s[0] == "Broken"])

    def test_ai_server_follows_the_backend(self):
        svc = self.services({"extras": {"tagger": True}}, backend="ollama", ai_url="http://host.docker.internal:11434/v1")
        self.assertIn(("Ollama", "host.docker.internal", 11434, "warn"), svc)
        # 9 Dec 2026: with every AI extra off (a new install) the AI server is listed but never an alert
        self.assertIn(("Ollama", "host.docker.internal", 11434, None),
                      self.services(backend="ollama", ai_url="http://host.docker.internal:11434/v1"))
        self.assertFalse([s for s in self.services(backend="off") if s[0] in ("LM Studio", "Ollama", "AI server")])
        self.assertFalse([s for s in self.services(backend="laptop", ai_url="http://10.0.0.5:1234/v1")
                          if s[0] in ("LM Studio", "Ollama", "AI server")])

    def test_serverhealth_alert_names_the_real_address(self):
        import serverhealth as SH
        down = [{"name": "Navidrome", "host": "navidrome", "port": 4533, "open": False, "level": "bad", "ms": None}]
        with mock.patch.object(SH, "_probe_services", return_value=down):
            import feedkit as fk
            with mock.patch.object(fk, "bg", side_effect=lambda key, fn, ttl, **kw: fn() if key == "serverhealth.svc" else None):
                out = SH.feed()
        texts = [a["text"] for a in out["alerts"]]
        self.assertIn("Navidrome does not answer at navidrome:4533", texts)


class FeedTexts(unittest.TestCase):
    def test_no_navidrome_backup_reads_as_none_yet(self):
        # PRE-03: "Newest Navidrome DB backup is never old" on a fresh install
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(feedhealth, "ND_BACKUPS", Path(d) / "backup"), \
                    mock.patch.object(feedhealth, "_own_backup_age_h", return_value=None), \
                    mock.patch.object(feedhealth.sonopaths, "SCHEDULER", "windows"):
                row = feedhealth._nd_backup_row()
        self.assertEqual(row["level"], "warn")
        self.assertTrue(row["text"].startswith("No Navidrome database backup yet"), row["text"])
        self.assertNotIn("never old", row["text"])

    def test_sonomills_own_backup_covers_the_database(self):
        """23 Dec 2026 (fresh-install test): "Data at risk" on a new install, though Sonomill's own backup holds the database."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(feedhealth, "ND_BACKUPS", Path(d) / "backup"), \
                mock.patch.object(feedhealth.sonopaths, "SCHEDULER", "builtin"):
            for age, level, words in ((None, "info", "Backups step in Get started"), (5, "ok", "in Sonomill's own backup"), (90, "info", "isn't backed up")):
                with mock.patch.object(feedhealth, "_own_backup_age_h", return_value=age):
                    row = feedhealth._nd_backup_row()
                self.assertEqual(row["level"], level)
                self.assertIn(words, row["text"])

    def test_system_disk_label_fits_the_os(self):
        # PRE-04: the free-space row said "C:" on Linux and macOS
        with mock.patch.object(feedhealth.os, "name", "posix"):
            row = feedhealth._system_disk_row()
        self.assertFalse(row["text"].startswith("C:"), row["text"])
        self.assertTrue(row["text"].startswith("/ "), row["text"])
        self.assertEqual(feedhealth._system_drive_label("nt", {"SystemDrive": "D:"}), "D:")
        self.assertEqual(feedhealth._system_drive_label("nt", {}), "C:")


class BuiltinSchedulerJobs(unittest.TestCase):
    def test_no_status_yet_gives_a_note_not_an_endless_wait(self):
        # PRE-05: System > Jobs said "Reading Task Scheduler..." forever on Docker/pipx installs before the scheduler ran
        import tasks as T
        res = {"status": "warn", "summary": "scheduler not running",
               "blocks": [{"type": "text", "tone": "warn", "text": "No scheduler status yet (x). Start it: python scheduler.py run"}],
               "alerts": []}
        import feedkit as fk
        with mock.patch.object(fk, "bg", return_value=res), mock.patch.object(T, "_kind", return_value="builtin"):
            out = T.feed()
        self.assertEqual(out["metrics"]["scheduled_tasks"], [])
        self.assertIn("No scheduler status yet", out["metrics"]["scheduled_note"])
        self.assertEqual(out["metrics"]["scheduler_kind"], "builtin")

    def test_jobs_page_shows_the_note_and_names_the_scheduler(self):
        js = read("dashboard/static/app/js/pages/system.js")
        self.assertIn("scheduled_note", js)
        self.assertIn("scheduler_kind", js)


class WorkerFullscreen(unittest.TestCase):
    """PRE-06: the Worker rule "pause for fullscreen apps and games" never fired: the agent always sent notif_state None."""

    def test_status_reports_the_notification_state(self):
        with mock.patch.object(WA, "_notification_state", return_value=3), \
             mock.patch.object(WA, "_power", return_value=(True, 90)), mock.patch.object(WA, "_memory", return_value=(32.0, 20.0)), \
             mock.patch.object(WA, "_cpu_percent", return_value=5.0), mock.patch.object(WA, "_gpu", return_value={}), \
             mock.patch.object(WA, "_idle_seconds", return_value=1):
            st = WA._status("")
        self.assertEqual(st["notif_state"], 3)
        from sonomill.worker import rules as WR, settings as WS
        bad = WR.evaluate(st, WS.clean({}), "idle")
        self.assertTrue(any("fullscreen" in b for b in bad), bad)

    def test_notification_state_reads_shell32(self):
        class FakeShell:
            def SHQueryUserNotificationState(self, ref):
                ref._obj.value = 4
                return 0
        with mock.patch.object(WA.os, "name", "nt"), mock.patch.object(WA, "_shell32", return_value=FakeShell()):
            self.assertEqual(WA._notification_state(), 4)

        class Failing:
            def SHQueryUserNotificationState(self, ref):
                return -2147467259
        with mock.patch.object(WA.os, "name", "nt"), mock.patch.object(WA, "_shell32", return_value=Failing()):
            self.assertIsNone(WA._notification_state())
        with mock.patch.object(WA.os, "name", "posix"):
            self.assertIsNone(WA._notification_state())


class ListenerPage(unittest.TestCase):
    def test_active_tab_keeps_its_dark_pill_on_hover(self):
        # PRE-07 (#70): button:hover painted a light background over the black pill, so the current tab's white label
        # vanished under the mouse and after every tap on a phone (touch keeps :hover)
        css = read("sonoweb/static/style.css")
        self.assertRegex(css, r"\.tab:hover:not\(:disabled\)[^{]*\{[^}]*background:\s*transparent")

    def test_you_page_does_not_wait_for_home_data_without_a_listener_login(self):
        # PRE-08: an admin whose login is not a listener got "Loading..." forever on You (/api/home answers 403)
        js = read("sonoweb/static/app.js")
        self.assertRegex(js, r"ME\.user\.listener\s*&&\s*window\.loadHome")
        self.assertIn("SonoLook.render", js)

    def test_quiet_on_client_disconnects(self):
        # PRE-09: a phone closing a connection printed a BrokenPipe traceback into the log for every request
        from sonoweb import server as W
        srv = W.Server.__new__(W.Server)
        with mock.patch("sys.stderr") as err:
            try:
                raise BrokenPipeError(32, "Broken pipe")
            except BrokenPipeError:
                srv.handle_error(None, ("127.0.0.1", 1))
        self.assertFalse(err.write.called)


class AdminTab(unittest.TestCase):
    def test_today_skips_the_hidden_to_do_source(self):
        # PRE-10: through the Admin tab the To do tab was hidden, but Today still asked for its data (403 every minute).
        # 14 Dec 2026: the To do tab and its "next" panel are removed, so Today never asks for it or links to it.
        js = read("dashboard/static/app/js/pages/overview.js")
        self.assertNotIn("'next'", js)
        self.assertNotIn("#/overview/todo", js)
        self.assertFalse(present(ROOT / "dashboard" / "panels" / "next.py"))


class OwnerOnlyAlerts(unittest.TestCase):
    """Fresh installs (pipx, Docker) opened on alerts about things they never set up."""

    def test_immich_panel_is_gone(self):
        # PRE-13 alerted on Immich on every install; 14 Dec 2026 (roadmap item 35) the panel itself was removed.
        self.assertFalse(present(ROOT / "dashboard" / "panels" / "immich.py"))

    def test_docker_not_installed_is_not_a_warning(self):
        # PRE-14: pipx installs and the dashboard container have no docker command; that is not "Docker not available"
        import serverhealth as SH
        with mock.patch.object(SH.subprocess, "run", side_effect=FileNotFoundError("docker")):
            self.assertEqual(SH._docker_list(), {"ok": None, "rows": []})
        with mock.patch.object(SH.subprocess, "run", side_effect=OSError("boom")):
            self.assertFalse(SH._docker_list()["ok"])

    def test_laptop_switch_is_off_until_a_worker_is_set_up(self):
        # PRE-12: a missing switch file meant ON, so every install probed laptop_ip 127.0.0.1 and warned "Laptop not reachable"
        from sonomill.worker import switch as LS
        with tempfile.TemporaryDirectory() as d, mock.patch.object(LS, "PATH", str(Path(d) / "laptop-switch.json")):
            LS._c[0] = 0.0
            with mock.patch.object(LS, "LAPTOP_HOST", "127.0.0.1"):
                self.assertFalse(LS.configured())
                self.assertFalse(LS.enabled())
            LS._c[0] = 0.0
            with mock.patch.object(LS, "LAPTOP_HOST", ""):
                self.assertFalse(LS.enabled())
            LS._c[0] = 0.0
            with mock.patch.object(LS, "LAPTOP_HOST", "100.73.1.2"):
                self.assertTrue(LS.enabled())             # the owner's server: unchanged
            LS._c[0] = 0.0


class Docs(unittest.TestCase):
    def test_worker_setup_uses_the_default_port(self):
        # PRE-11: the covers-gate.json example used port 8190 (the owner's own), while the agent and server default to 8189
        doc = read("docs/WORKER-SETUP.md")
        block = doc[doc.index('"laptop": {'):]
        self.assertIn(":8189", block[:200])
        self.assertNotIn(":8190", block[:200])


if __name__ == "__main__":
    unittest.main()
