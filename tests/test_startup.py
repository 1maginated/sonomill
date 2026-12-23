r"""Roadmap 64 step 2 (20 Dec 2026): "Start Sonomill with this PC" on Settings > Startup (sonomill/ops/startup.py,
dashboard/panels/startup.py) and in Get started. No scheduled task or service is made: the commands are recorded.
    python -m unittest tests.test_startup -v
"""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.settings import admin_setup as A  # noqa: E402
from sonomill import cli  # noqa: E402
from sonomill.ops import startup  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_startup_test", ROOT / "dashboard" / "panels" / "startup.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class Runner:
    """Stands in for subprocess: answers by the command's first words, and records every call."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, cmd, timeout=30):
        self.calls.append(list(cmd))
        for start, ans in self.answers.items():
            if " ".join(cmd).startswith(start):
                return ans
        return 1, "not found"


class Status(unittest.TestCase):
    def test_docker_and_the_old_windows_tasks_have_nothing_to_switch(self):
        run = Runner({})
        for lay, how in (("container", "docker"), ("windows", "tasks"), ("git", "git")):
            s = startup.status("/home/x", lay=lay, run=run)
            self.assertEqual((s["how"], s["can_switch"]), (how, False))
        self.assertEqual(run.calls, [])                        # nothing is asked of the system

    def test_pipx_on_windows_reads_the_scheduled_task(self):
        s = startup.status("C:/Users/a/Sonomill", lay="pipx", run=Runner({"schtasks /Query": (0, "Sonomill Ready")}), nt=True)
        self.assertEqual((s["how"], s["can_switch"], s["on"]), ("windows", True, True))
        self.assertIn("sign in to Windows", s["sentence"])
        s = startup.status("C:/Users/a/Sonomill", lay="pipx", run=Runner({}), nt=True)
        self.assertFalse(s["on"])

    def test_pipx_on_linux_reads_systemd_and_lingering(self):
        run = Runner({"systemctl --user is-enabled": (0, "enabled"), "loginctl show-user": (0, "Linger=no")})
        s = startup.status("/home/a/sonomill-home", lay="pipx", run=run, nt=False)
        self.assertEqual((s["how"], s["on"], s["linger"]), ("systemd", True, False))
        self.assertIn("enable-linger", s["sentence"])
        run.answers["loginctl show-user"] = (0, "Linger=yes")
        s = startup.status("/home/a/sonomill-home", lay="pipx", run=run, nt=False)
        self.assertEqual(s["title"], "Starts with the computer")
        s = startup.status("/home/a/sonomill-home", lay="pipx", run=Runner({"systemctl --user is-enabled": (1, "disabled")}), nt=False)
        self.assertFalse(s["on"])

    def test_a_missing_program_reads_as_off(self):
        code, out = startup._run(["no-such-program-sonomill-test"])
        self.assertNotEqual(code, 0)


class Switch(unittest.TestCase):
    def test_windows_install_and_remove_use_the_cli_steps(self):
        run = Runner({"schtasks": (0, "SUCCESS")})
        ok, out = startup.switch("C:/Users/a/Sonomill", True, run=run, nt=True)
        self.assertTrue(ok)
        self.assertEqual(run.calls[0][:6], ["schtasks", "/Create", "/F", "/TN", "Sonomill", "/XML"])
        self.assertFalse(Path(run.calls[0][6]).exists(), "the description file is gone afterwards")
        ok, _ = startup.switch("C:/Users/a/Sonomill", False, run=run, nt=True)
        self.assertEqual(run.calls[1], ["schtasks", "/Delete", "/F", "/TN", "Sonomill"])

    def test_a_failed_install_says_so(self):
        ok, out = startup.switch("C:/Users/a/Sonomill", True, run=Runner({"schtasks": (1, "ERROR: Access is denied.")}), nt=True)
        self.assertFalse(ok)
        self.assertIn("Access is denied", out)
        self.assertIn("as administrator", out)

    def test_the_cli_prints_and_calls_as_before(self):
        calls, said = [], []
        code = cli.service("C:/S", "remove", call=lambda c: calls.append(c) or 0, say=said.append, nt=True)
        self.assertEqual((code, calls[0][0], said[0].split()[0]), (0, "schtasks", "schtasks"))


class _Ask(Exception):
    pass


class Ctx:
    is_local = True

    def __init__(self):
        self.asked, self.logs = [], []

    def need_confirm(self, body, sentence):
        self.asked.append(sentence)
        if body.get("confirmed") is not True:
            raise _Ask(sentence)

    def log(self, m):
        self.logs.append(m)


class Panel(unittest.TestCase):
    def setUp(self):
        self.on = False
        self.switched = []

        def status(home, **k):
            return {"how": "windows", "can_switch": True, "on": self.on, "title": "t",
                    "sentence": "on" if self.on else "off"}

        def switch(home, on, **k):
            self.switched.append(on)
            self.on = on
            return True, ""
        for p in (mock.patch.object(startup, "status", status), mock.patch.object(startup, "switch", switch)):
            p.start()
            self.addCleanup(p.stop)

    def test_switching_on_asks_first(self):
        ctx = Ctx()
        with self.assertRaises(_Ask):
            P.act("set", {"on": True}, ctx)
        self.assertIn("scheduled task", ctx.asked[0])
        self.assertEqual(self.switched, [])
        code, r = P.act("set", {"on": True, "confirmed": True}, ctx)
        self.assertEqual((code, r["on"], self.switched), (200, True, [True]))
        self.assertEqual(P.act("set", {"on": True}, Ctx())[1]["changed"], False)     # already on: no question

    def test_the_icon_is_a_switch_of_its_own(self):
        from sonomill.ops import background
        with mock.patch.object(background, "shortcuts", return_value=(True, "made")) as made, mock.patch.object(background, "has_shortcuts", return_value=False):
            self.assertIs(P.get()["data"]["shortcuts"], False)
            self.assertEqual(P.act("shortcuts", {"on": True}, Ctx()), (200, {"ok": True, "message": "made"}))
        self.assertIs(made.call_args.args[1], True)
        self.assertEqual(self.switched, [], "the sign-in task is not touched")
        with mock.patch.object(startup, "status", lambda home, **k: {"how": "systemd", "can_switch": True, "on": False, "sentence": "", "title": ""}):
            self.assertEqual(P.act("shortcuts", {"on": True}, Ctx())[0], 400)

    def test_refusals(self):
        self.assertEqual(P.act("set", {"on": "yes"}, Ctx())[0], 400)
        self.assertEqual(P.act("nope", {}, Ctx())[0], 404)
        far = Ctx()
        far.is_local = False
        self.assertEqual(P.act("set", {"on": True, "confirmed": True}, far)[0], 403)
        with mock.patch.object(startup, "status", lambda home, **k: {"how": "docker", "can_switch": False, "on": True,
                                                                     "title": "Docker", "sentence": "Docker starts it."}):
            code, r = P.act("set", {"on": False, "confirmed": True}, Ctx())
        self.assertEqual((code, r["error"]), (400, "Docker starts it."))
        self.assertEqual(self.switched, [])

    def test_get(self):
        self.assertEqual(P.get()["data"]["how"], "windows")

    def test_page_and_tab(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages.js").read_text(encoding="utf-8")
        self.assertIn("{ id: 'startup', title: 'Startup' }", js)
        page = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "startupsettings.js").read_text(encoding="utf-8")
        self.assertIn("/api/action/startup/set", page)


class GetStarted(unittest.TestCase):
    def step(self, s):
        return {x["id"]: x for x in A.evaluate({"startup": s}, {})}["startup"]

    def test_the_step(self):
        self.assertEqual(self.step({"can_switch": True, "on": False})["status"], "todo")
        self.assertEqual(self.step({"can_switch": True, "on": True, "title": "Starts when you sign in"})["status"], "done")
        self.assertEqual(self.step({"can_switch": False, "title": "Docker starts it"})["text"], "Docker starts it")
        self.assertEqual(self.step(None)["status"], "unknown")
        self.assertEqual(A.KINDS["startup"], A.RECOMMENDED)
        self.assertEqual(next(s for s in A.STEPS if s[0] == "startup")[4], "settings/startup")


if __name__ == "__main__":
    unittest.main()
