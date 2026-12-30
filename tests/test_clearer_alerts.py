"""30 Dec 2026, from a check of a real server's alerts: the memory alert names the AI model behind it and is only a note while a
scheduled job uses that model; the direct link is a warning, not a problem, while songs still play through Funnel; and a server's own
scheduled task is watched from its configuration file, not from this code."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard"), str(ROOT / "dashboard" / "panels")]
import feedkit  # noqa: E402
import serverhealth as SH  # noqa: E402
import sonopaths  # noqa: E402
import tasks as T  # noqa: E402
from sonomill.models import inram, lmroom  # noqa: E402
from sonomill.ops import funnelstat, publicpath, scheduler  # noqa: E402
from sonomill.settings import watch  # noqa: E402

RAM = (94.0, 30.1, 32.0)


def model(gb=17, busy=True, idle=0, name="qwen3.6-35b-a3b"):
    return {"name": name, "gb": gb, "busy": busy, "idle_min": idle}


class MemoryWords(unittest.TestCase):
    def say(self, models, jobs=()):
        return inram.words(RAM, {"models": models, "jobs": list(jobs)}, " (over 90% for 5 min)")

    def test_a_note_while_a_job_uses_the_model(self):
        level, text = self.say([model()], ["Cover New"])
        self.assertEqual(level, "info")
        self.assertEqual(text, "RAM usage high: 94% (over 90% for 5 min). That is expected: qwen3.6-35b-a3b (17 GB) is in use while Cover New runs.")

    def test_a_warning_when_the_model_sits_idle(self):
        level, text = self.say([model(busy=False, idle=42)], ["Cover New"])
        self.assertEqual(level, "warn")
        self.assertIn("qwen3.6-35b-a3b (17 GB) is loaded and hasn't been used for 42 min", text)

    def test_a_warning_when_no_job_is_behind_it(self):
        level, text = self.say([model()])
        self.assertEqual(level, "warn")
        self.assertIn("not by a scheduled job", text)

    def test_a_warning_when_the_model_is_too_small_to_be_the_cause(self):
        level, text = self.say([model(gb=1.0)], ["Cover New"])
        self.assertEqual(level, "warn")
        self.assertIn("don't explain it", text)

    def test_a_small_model_in_use_doesnt_excuse_a_big_idle_one(self):
        level, text = self.say([model(busy=False, idle=20), model(gb=0.8, name="small")], ["Cover New"])
        self.assertEqual(level, "warn")
        self.assertIn("qwen3.6-35b-a3b (17 GB) is loaded and hasn't been used", text)

    def test_a_warning_without_any_model_or_answer(self):
        self.assertEqual(self.say([])[0], "warn")
        self.assertIn("something else fills it", self.say([])[1])
        self.assertEqual(inram.words(RAM, None), ("warn", "RAM usage high: 94%"))
        self.assertEqual(self.say(None), ("warn", "RAM usage high: 94% (over 90% for 5 min)"))

    def test_ollama_doesnt_say_when_a_model_was_used(self):
        level, text = self.say([model(busy=None, idle=None)])
        self.assertEqual((level, "is loaded." in text), ("warn", True))


class MemoryLook(unittest.TestCase):
    def test_lm_studio(self):
        now = 1_800_000_000
        rows = [{"identifier": "small", "sizeBytes": 2 ** 30, "status": "idle", "lastUsedTime": (now - 1800) * 1000},
                {"identifier": "big", "sizeBytes": 17 * 2 ** 30, "status": "generating", "lastUsedTime": now * 1000},
                {"identifier": "laptop's", "sizeBytes": 9 * 2 ** 30, "status": "idle", "deviceIdentifier": "x"}]
        with mock.patch.object(sonopaths, "AI_BACKEND", "lmstudio"), mock.patch.object(inram, "_answers", return_value=True), \
                mock.patch.object(lmroom, "loaded", return_value=rows):
            self.assertEqual(inram.models(now), [model(name="big"), model(gb=1, busy=False, idle=30, name="small")])

    def test_lm_studio_is_never_started(self):
        with mock.patch.object(sonopaths, "AI_BACKEND", "lmstudio"), mock.patch.object(inram, "_answers", return_value=False), \
                mock.patch.object(lmroom, "loaded", side_effect=AssertionError("asked")):
            self.assertIsNone(inram.models())

    def test_ollama_counts_only_what_is_in_memory(self):
        asked = []
        got = inram._ollama("http://127.0.0.1:11434/v1", lambda u: asked.append(u) or {"models": [{"name": "m", "size": 8 * 2 ** 30, "size_vram": 6 * 2 ** 30}]})
        self.assertEqual(asked, ["http://127.0.0.1:11434/api/ps"])
        self.assertEqual(got, [model(gb=2, busy=None, idle=None, name="m")])

    def test_windows_jobs(self):
        def t(name, cmd, r=0x41301):
            return {"n": name, "r": r, "a": [{"x": "python.exe", "g": cmd, "w": ""}]}
        rows = [t("Cover New", r"C:\navidrome\local\scripts\covers-new.py"), t("Library Digest", r"C:\navidrome\run-digest.ps1", 0),
                t("YouTube Listen Receiver", r"C:\navidrome\listen_receiver.py"), t("Sonomill Backup", "-m sonomill.ops.backup run"),
                t("My sync", r"D:\Music\task-wrapper.ps1")]
        self.assertEqual(inram._windows(rows), ["Cover New", "My sync"])

    def test_sonomills_own_scheduler(self):
        st = {"jobs": {"nightly-digest": {"state": "running", "title": "Nightly digest"}, "dashboard": {"state": "running"},
                       "mine": {"state": "running"}, "discovery-weekly": {"state": "idle"}}}
        with mock.patch.object(scheduler, "read_status", return_value=st), \
                mock.patch.object(scheduler, "_read", return_value={"extra_jobs": [{"name": "mine"}]}):
            self.assertEqual(inram._own_scheduler(), ["mine", "Nightly digest"])

    def test_jobs_are_only_looked_up_for_a_model_in_use(self):
        with mock.patch.object(inram, "models", return_value=[model(busy=False)]), \
                mock.patch.object(inram, "running_jobs", side_effect=AssertionError("asked")):
            self.assertEqual(inram.seen()["jobs"], [])

    def test_tasks_that_cannot_be_read(self):
        with mock.patch.object(sonopaths, "SCHEDULER", "windows"), mock.patch.object(inram.os, "name", "nt"), \
                mock.patch.object(inram, "_windows", side_effect=subprocess.TimeoutExpired("powershell", 60)):
            self.assertEqual(inram.running_jobs(), [])


class MemoryAlert(unittest.TestCase):
    def feed(self, pct, look):
        answers = {"serverhealth.docker": {"ok": None, "rows": []}, "serverhealth.models": look}
        asked = []
        with mock.patch.object(feedkit, "bg", lambda key, fn, ttl, wait=0: asked.append(key) or answers.get(key)), \
                mock.patch.object(feedkit, "ram", return_value=(pct, pct * 0.32, 32.0)), mock.patch.object(feedkit, "cpu_pct", return_value=5.0), \
                mock.patch.object(SH, "stability_alert", return_value=None):
            alerts = [a for a in SH.feed()["alerts"] if a["key"] == "ram-high"]
        return alerts, "serverhealth.models" in asked

    def test_the_feed(self):
        busy = {"models": [model()], "jobs": ["Cover New"]}
        with mock.patch.dict(SH._high, {}, clear=True):
            self.assertEqual(self.feed(50, None), ([], False))           # nothing is asked while memory is fine
            self.assertEqual(self.feed(95, None), ([], True))            # over the mark: look, so the answer is there in five minutes
            SH._high["ram"]["since"] = time.time() - SH.HIGH_HOLD_S - 1
            (alert,), _ = self.feed(95, busy)
            self.assertEqual((alert["level"], alert["link"]), ("info", "#/server"))
            self.assertIn("Cover New", alert["text"])
            (alert,), _ = self.feed(95, {"models": [model(busy=False, idle=12)], "jobs": []})
            self.assertEqual(alert["level"], "warn")


class DirectLink(unittest.TestCase):
    def row(self, front, **st):
        s = dict({"configured": True, "service": True, "dns_ok": True, "https_ok": False, "cert_days": None, "error": "TimeoutError", "port": 40000,
                  "lan": {}, "ddns_task": None}, **st)
        with mock.patch.object(publicpath, "status", return_value=s), mock.patch.object(publicpath, "front_probe", return_value=front), \
                mock.patch.object(publicpath, "flag_state", return_value={"age_min": 1}), \
                mock.patch.object(publicpath, "FLAG", mock.Mock(exists=lambda: front["redirect"])), \
                mock.patch.object(funnelstat, "failed_logins", return_value={"error": "x"}):
            return publicpath.health_row()

    OFF = {"up": True, "redirect": False, "to_port": None}

    def test_a_warning_while_songs_use_funnel(self):
        r = self.row(self.OFF)
        self.assertEqual(r["level"], "warn")
        self.assertEqual(r["text"], "Enter your router's new outside port in Settings > Connections. Songs use the slower link until then.")
        self.assertEqual(r["link"], "#/settings/connect")                # where the port goes, with the steps
        for words in ("Port 40000 doesn't answer from outside (TimeoutError)", "External Port in the router's PCP row", "listeners need no change"):
            self.assertIn(words, r["detail"])

    def test_the_first_line_is_short_and_says_what_to_do(self):
        """30 Dec 2026: a list shows about this much of an alert, and the fix was behind the end of it."""
        on = {"up": True, "redirect": True, "to_port": 40000}
        for front, st in ((self.OFF, {}), (self.OFF, {"error": publicpath.CERT_MISMATCH}), (self.OFF, {"service": False}), (self.OFF, {"dns_ok": False}),
                          (on, {"https_ok": True, "dns_ok": False}), (self.OFF, {"error": "Caddy's certificate not found under C:\\caddy\\data"}),
                          (dict(on, to_port=None), {"https_ok": True})):
            r = self.row(front, **st)
            with self.subTest(r["text"]):
                self.assertLessEqual(len(r["text"].split(". ")[0]), 90)
                self.assertRegex(r["text"], r"^(Enter|Start|Change|Check|Let) ")
                self.assertNotRegex(r["text"], r"PCP|icacls|HTTPS|TimeoutError|127\.0")
                self.assertTrue(r["detail"].endswith("."))

    def test_the_wrong_address_comes_before_the_port(self):
        """A name that points elsewhere makes every port look dead: a new port wouldn't help."""
        r = self.row(self.OFF, dns_ok=False)
        self.assertTrue(r["text"].startswith("Check the DuckDNS updates"), r["text"])
        self.assertNotIn("Enter your router's", r["text"])
        self.assertIn("If it still fails with the right address: Port 40000", r["detail"])

    def test_the_lists_get_the_detail_and_the_link(self):
        row = dict(self.row(self.OFF))
        answers = {"serverhealth.feeds": [row, {"key": "feed:x", "name": "x", "level": "warn", "text": "t"}], "serverhealth.docker": {"ok": None, "rows": []}}
        with mock.patch.object(feedkit, "bg", lambda key, fn, ttl, wait=0: answers.get(key)), mock.patch.object(feedkit, "ram", return_value=None), \
                mock.patch.object(feedkit, "cpu_pct", return_value=5.0), mock.patch.object(SH, "stability_alert", return_value=None), \
                mock.patch.dict(SH._high, {}, clear=True):
            f = SH.feed()
        direct, other = [a for a in f["alerts"] if a["key"].startswith("feed:")]
        self.assertEqual((direct["link"], direct["detail"], other["link"]), ("#/settings/connect", row["detail"], "#/system/backups"))
        import feedlib
        self.assertEqual(feedlib._alert("serverhealth", direct)["detail"], row["detail"])
        self.assertNotIn("detail", feedlib._alert("serverhealth", other))
        safe = {c["key"]: c for c in f["metrics"]["safety_checks"]}
        self.assertEqual(safe["feed:direct"]["detail"], row["detail"])
        self.assertNotIn("detail", safe["feed:x"])

    def test_still_a_problem_when_listeners_notice(self):
        on = {"up": True, "redirect": True, "to_port": 40000}
        for front, more in ((on, {}), (dict(self.OFF, up=False), {}), (self.OFF, {"service": False})):
            with self.subTest(front=front, more=more):
                self.assertEqual(self.row(front, **more)["level"], "bad")

    def test_somebody_elses_certificate_is_always_a_problem(self):
        self.assertEqual(self.row(self.OFF, error=publicpath.CERT_MISMATCH)["level"], "bad")

    def test_nothing_changes_while_it_works(self):
        r = self.row({"up": True, "redirect": True, "to_port": 40000}, https_ok=True, error=None, cert_days=60)
        self.assertEqual(r["level"], "ok")
        self.assertEqual(r["text"], "songs go direct (port 40000); HTTPS ok, name matches, certificate 60 days left")


class OwnTasks(unittest.TestCase):
    """The names here are made up: the real one belongs to one server."""
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "config.json"
        self.scripts = []
        for p in (mock.patch.object(sonopaths, "CONFIG_FILE", self.file), mock.patch.object(sonopaths, "SCHEDULER", "windows"),
                  mock.patch.dict(T._asked, {"old": False}),
                  mock.patch.object(watch, "left_out", side_effect=lambda names: ["Night copy", "Not here"])):
            p.start()
            self.addCleanup(p.stop)

    def panel(self, here=("Night copy",), answer=None):
        def ps(script):
            self.scripts.append(script)
            names = [n.strip("'") for n in script[script.index("(") + 1:script.index(");")].split(",")]
            return json.dumps([{"name": n, "state": "Ready", "result": 0} if n in here or n in T.NAMES else {"name": n, "state": "Missing"}
                               for n in names]) if answer is None else answer
        with mock.patch.object(T.c, "ps", ps):
            res = T.get()
        return [r[0]["v"] for b in res["blocks"] for r in b.get("rows", [])], res["alerts"]

    def test_an_update_keeps_watching_what_it_watched(self):
        self.file.write_text('{"music": "D:/Music"}', encoding="utf-8")
        rows, alerts = self.panel()
        self.assertEqual(rows, T.NAMES + ["Night copy"])                 # and no alert for the one that never was on this computer
        self.assertEqual(alerts, [])
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"music": "D:/Music", "watch_tasks": ["Night copy"]})
        self.assertEqual(self.panel()[0], T.NAMES + ["Night copy"])      # now from the file
        self.assertNotIn("Not here", self.scripts[-1])

    def test_an_unreadable_answer_is_asked_again(self):
        self.file.write_text("{}", encoding="utf-8")
        self.panel(answer="")
        self.assertEqual(self.panel()[0], T.NAMES + ["Night copy"])

    def test_a_file_that_cannot_be_read_is_left_alone(self):
        self.file.write_text('{"music": "D:/Mus', encoding="utf-8")
        for _ in range(2):
            self.assertEqual(self.panel()[0], T.NAMES + ["Night copy"])
        self.assertEqual(self.file.read_text(encoding="utf-8"), '{"music": "D:/Mus')

    def test_other_servers_notice_nothing(self):
        self.file.write_text("{}", encoding="utf-8")
        self.assertEqual(self.panel(here=()), (T.NAMES, []))
        self.assertEqual(self.file.read_text(encoding="utf-8"), "{}")
        self.panel(here=())
        self.assertEqual(watch.left_out.call_count, 1)

    def test_an_emptied_list_stays_empty(self):
        self.file.write_text('{"watch_tasks": []}', encoding="utf-8")
        self.assertEqual(self.panel()[0], T.NAMES)

    def test_a_listed_task_that_is_gone_is_an_alert(self):
        self.file.write_text(json.dumps({"watch_tasks": ["Milo's copy", 3, "", "a\nb", T.NAMES[0]]}), encoding="utf-8")
        _rows, alerts = self.panel()
        self.assertIn("'Milo''s copy'", self.scripts[0])
        self.assertEqual(len(alerts), 1)
        self.assertIn("is not registered", alerts[0]["text"])


class TheOldList(unittest.TestCase):
    def out(self, text, code=0):
        return watch.left_out(["A"], lambda *a, **k: subprocess.CompletedProcess(a, code, text, ""))

    def test_reading_it(self):
        self.assertEqual(self.out('import json\nNAMES = ["A", "B"]\n'), ["B"])
        for text, code in (("", 128), ("NAMES = [", 0), ("x = 1", 0)):
            self.assertEqual(self.out(text, code), [])

    def test_without_git(self):
        self.assertEqual(watch.left_out([], mock.Mock(side_effect=FileNotFoundError)), [])

    def test_against_the_real_history(self):
        r = subprocess.run(["git", "cat-file", "-e", watch.OLD_LIST], cwd=ROOT, capture_output=True) if (ROOT / ".git").exists() else None
        if r is None or r.returncode:
            self.skipTest("this checkout doesn't have that version")
        with mock.patch.object(sonopaths, "NAV", ROOT):
            self.assertEqual(len(watch.left_out(T.NAMES)), 1)


if __name__ == "__main__":
    unittest.main()
