r"""lmwake.py (13 Dec 2026, roadmap item 24): the Ask box starts LM Studio and loads its model by itself. A fake LM Studio
(models list), a fake `lms` and fake free RAM; nothing real is started or loaded.
    python -m unittest tests.test_lmwake -v
"""
import sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.models import lmwake  # noqa: E402

LOCAL = "http://127.0.0.1:1234/v1"
REMOTE = "http://laptop.tail:1234/v1"


class Fake:
    """LM Studio that is up or down, with downloaded models and their states; `lms` that can start it and load models."""

    def __init__(self, up=True, have=None, starts=True, loads=True, estimate="Estimated Total Memory: 17.2 GB", free=40.0):
        self.up, self.have, self.starts, self.loads, self.estimate, self.free = up, dict(have or {}), starts, loads, estimate, free
        self.calls = []

    def models(self, base, headers=None):
        return dict(self.have) if self.up else None

    def lms(self, *args, timeout=0):
        self.calls.append(list(args))
        if args[:2] in (("daemon", "up"), ("server", "start")):
            self.up = self.up or self.starts
            return (0 if self.starts else 1), ""
        if args[0] == "load" and "--estimate-only" in args:
            return 0, self.estimate
        if args[0] == "load":
            if self.loads:
                self.have[args[1]] = "loaded"
            return (0 if self.loads else 1), ""
        return 1, ""


class Base(unittest.TestCase):
    def setUp(self):
        lmwake._state.update(failed_at=0.0, last=None)
        self.addCleanup(lmwake._state.update, failed_at=0.0, last=None)

    def run_with(self, fake, fn, *a, exe="/x/lms", docker=False, room=False, **kw):
        with mock.patch.object(lmwake, "models", fake.models), mock.patch.object(lmwake, "_lms", fake.lms), \
                mock.patch.object(lmwake, "_lms_exe", return_value=exe), mock.patch.object(lmwake, "in_docker", return_value=docker), \
                mock.patch.object(lmwake, "_room_taken", return_value=room), \
                mock.patch.object(lmwake, "_free_gb", return_value=fake.free):
            return fn(*a, **kw)


class Ensure(Base):
    def test_ready_changes_nothing(self):
        f = Fake(have={"qwen": "loaded"})
        self.assertEqual(self.run_with(f, lmwake.ensure, LOCAL, "qwen", sleep=lambda s: None)["state"], "ready")
        self.assertEqual(f.calls, [])

    def test_second_copy_counts_as_loaded(self):
        f = Fake(have={"qwen": "not-loaded", "qwen:2": "loaded"})
        self.assertEqual(self.run_with(f, lmwake.check, LOCAL, "qwen")["state"], "ready")

    def test_not_running_is_started_then_loaded_with_idle_timeout(self):
        f = Fake(up=False, have={"qwen": "not-loaded"})
        res = self.run_with(f, lmwake.ensure, LOCAL, "qwen", ttl_s=1800, sleep=lambda s: None)
        self.assertEqual(res["state"], "ready")
        self.assertEqual(f.calls[0], ["daemon", "up"])
        self.assertIn(["load", "qwen", "--ttl", "1800"], f.calls)

    def test_failed_start_says_so_and_cools_down(self):
        f = Fake(up=False, starts=False, have={"qwen": "not-loaded"})
        res = self.run_with(f, lmwake.ensure, LOCAL, "qwen", wait_s=0, sleep=lambda s: None)
        self.assertEqual(res["state"], "start_failed")
        f.calls.clear()
        res = self.run_with(f, lmwake.ensure, LOCAL, "qwen", wait_s=0, sleep=lambda s: None)
        self.assertEqual(res["state"], "cooldown")
        self.assertEqual(f.calls, [], "nothing is tried again during the cool-down")

    def test_never_starts_from_docker_or_for_a_remote_machine(self):
        for base, docker in ((LOCAL, True), (REMOTE, False)):
            f = Fake(up=False)
            res = self.run_with(f, lmwake.ensure, base, "qwen", docker=docker, sleep=lambda s: None)
            self.assertEqual(res["state"], "unreachable")
            self.assertEqual(f.calls, [])

    def test_remote_load_uses_rest_api(self):
        f = Fake(have={"qwen": "not-loaded"})
        with mock.patch.object(lmwake, "_load", return_value=True) as load:
            res = self.run_with(f, lmwake.ensure, REMOTE, "qwen", sleep=lambda s: None)
        self.assertEqual(res["state"], "ready")
        self.assertFalse(any(c[0] == "load" for c in f.calls), "no lms estimate or load for another machine")
        load.assert_called_once()

    def test_no_model_named_is_not_guessed(self):
        f = Fake(have={"a": "not-loaded", "b": "not-loaded"})
        res = self.run_with(f, lmwake.ensure, LOCAL, "", sleep=lambda s: None)
        self.assertEqual(res["state"], "no_model")
        self.assertEqual(res["downloaded"], ["a", "b"])
        self.assertEqual(f.calls, [])

    def test_not_downloaded(self):
        f = Fake(have={"a": "not-loaded"})
        res = self.run_with(f, lmwake.ensure, LOCAL, "qwen", sleep=lambda s: None)
        self.assertEqual(res["state"], "not_downloaded")
        self.assertIn("qwen", res["message"])

    def test_not_enough_memory_loads_nothing(self):
        f = Fake(have={"qwen": "not-loaded"}, free=10.0)
        res = self.run_with(f, lmwake.ensure, LOCAL, "qwen", sleep=lambda s: None)
        self.assertEqual(res["state"], "no_memory")
        self.assertFalse(any(c[0] == "load" and "--estimate-only" not in c for c in f.calls))

    def test_discovery_holding_the_room_loads_nothing(self):
        f = Fake(have={"qwen": "not-loaded"})
        res = self.run_with(f, lmwake.ensure, LOCAL, "qwen", room=True, sleep=lambda s: None)
        self.assertEqual(res["state"], "room_busy")
        self.assertEqual(f.calls, [])

    def test_failed_load(self):
        f = Fake(have={"qwen": "not-loaded"}, loads=False)
        self.assertEqual(self.run_with(f, lmwake.ensure, LOCAL, "qwen", sleep=lambda s: None)["state"], "load_failed")

    def test_estimate_parsing(self):
        f = Fake(estimate="Model: x\nEstimated GPU Memory: 0 GB\nEstimated Total Memory: 512 MiB\n")
        with mock.patch.object(lmwake, "_lms", f.lms):
            self.assertAlmostEqual(lmwake.estimate_gb("x"), 0.5)
        with mock.patch.object(lmwake, "_lms", side_effect=FileNotFoundError):
            self.assertIsNone(lmwake.estimate_gb("x"))


class Prepare(Base):
    def test_ready_answers_now(self):
        f = Fake(have={"qwen": "loaded"})
        self.assertEqual(self.run_with(f, lmwake.prepare, LOCAL, "qwen"), (True, ""))

    def test_not_ready_starts_in_background_and_answers_with_facts(self):
        f = Fake(have={"qwen": "not-loaded"})
        with mock.patch.object(lmwake, "wake_async", return_value=True) as w:
            ready, note = self.run_with(f, lmwake.prepare, LOCAL, "qwen")
        self.assertFalse(ready)
        self.assertIn("Starting the AI model", note)
        w.assert_called_once()

    def test_wake_off_only_reports(self):
        f = Fake(have={"qwen": "not-loaded"})
        with mock.patch.object(lmwake, "wake_async") as w:
            ready, note = self.run_with(f, lmwake.prepare, LOCAL, "qwen", wake=False)
        self.assertFalse(ready)
        self.assertIn("isn't loaded", note)
        w.assert_not_called()

    def test_not_installed(self):
        f = Fake(up=False)
        ready, note = self.run_with(f, lmwake.prepare, LOCAL, "qwen", exe=None)
        self.assertEqual((ready, note), (False, lmwake.MESSAGES["not_installed"]))

    def test_other_backend_is_left_alone(self):
        self.assertEqual(lmwake.prepare(LOCAL, "llama3", backend="ollama"), (True, ""))

    def test_last_failure_shown_during_cool_down(self):
        f = Fake(up=False, starts=False)
        self.run_with(f, lmwake.ensure, LOCAL, "qwen", wait_s=0, sleep=lambda s: None)
        with mock.patch.object(lmwake, "wake_async") as w:
            ready, note = self.run_with(f, lmwake.prepare, LOCAL, "qwen")
        self.assertIn("didn't start", note)
        w.assert_not_called()


class Async(Base):
    def test_one_wake_at_a_time(self):
        import threading
        gate, done = threading.Event(), threading.Event()
        with mock.patch.object(lmwake, "ensure", side_effect=lambda *a, **k: gate.wait(5) and {"state": "ready"}):
            self.assertTrue(lmwake.wake_async(LOCAL, "qwen", on_done=lambda r: done.set()))
            self.assertFalse(lmwake.wake_async(LOCAL, "qwen"))
            gate.set()
            self.assertTrue(done.wait(5))
        self.assertFalse(lmwake.busy())


if __name__ == "__main__":
    unittest.main()
