r"""worker_free.py (14 Dec 2026): Sonomill unloads the models it loaded on the Worker when the Worker is paused, busy or unused.
Owner report: ComfyUI models stayed loaded on the laptop and slowed it down. Fake HTTP, temp state file, nothing online.
    python -m unittest tests.test_worker_free -v
"""
import json, sys, tempfile, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.worker import free as WF  # noqa: E402
from sonomill.worker import settings as WS  # noqa: E402

LAPTOP = "http://10.0.0.5:8188"
LAPTOP_LMS = "http://10.0.0.5:1234/v1"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(WF, "STATE", str(Path(self.tmp.name) / "worker-loaded.json"))
        p.start()
        self.addCleanup(p.stop)
        self.posts = []

    def fake_post(self, fail=None):
        def post(url, body, timeout=8):
            if fail:
                raise fail
            self.posts.append((url, body))
            return 200
        return mock.patch.object(WF, "_post", side_effect=post)


class MarkAndFreeTest(Base):
    def test_nothing_marked_frees_nothing(self):
        with self.fake_post():
            self.assertEqual(WF.free(["the Worker is paused"]), [])
        self.assertEqual(self.posts, [])

    def test_comfy_free_uses_the_free_route(self):
        WF.mark("comfy", url=LAPTOP + "/prompt", now=100)
        with self.fake_post():
            notes = WF.free(["a fullscreen app or game is open (state 3)"])
        self.assertEqual(self.posts, [(LAPTOP + "/free", {"unload_models": True, "free_memory": True})])
        self.assertIn("unloaded", notes[0])
        self.assertEqual(WF.load(), {})

    def test_unreachable_stays_marked_for_the_next_try(self):
        WF.mark("comfy", url=LAPTOP, now=100)
        with self.fake_post(fail=OSError("down")):
            notes = WF.free(["the Worker is paused"])
        self.assertIn("will try again", notes[0])
        self.assertIn(LAPTOP, WF.load()["comfy"])

    def test_own_comfy_queue_leaves_comfy_alone_but_unloads_lm_studio(self):
        WF.mark("comfy", url=LAPTOP)
        WF.mark("lms", name="gemma", url=LAPTOP_LMS)
        with self.fake_post():
            WF.free(["your ComfyUI has 2 job(s) running or queued"])
        self.assertEqual(self.posts, [("http://10.0.0.5:1234/api/v1/models/unload", {"instance_id": "gemma"})])
        self.assertIn(LAPTOP, WF.load()["comfy"])
        self.assertNotIn("lms", WF.load())

    def test_lm_studio_not_loaded_any_more_counts_as_done(self):
        WF.mark("lms", name="gemma", url=LAPTOP_LMS)
        err = urllib.error.HTTPError("u", 404, "not found", {}, None)
        with self.fake_post(fail=err):
            WF.free(["idle"])
        self.assertEqual(WF.load(), {})

    def test_link_model_unloaded_only_while_on_the_laptop(self):
        from sonomill.models import lmgate
        WF.mark("link", name="big")
        WF.mark("link", name="moved")
        places = {"big": ("laptop", ""), "moved": ("local", "")}
        with mock.patch.object(lmgate, "placement", side_effect=lambda m: places[m]), mock.patch.object(lmgate, "_lms") as lms:
            WF.free(["the Worker is paused"])
        lms.assert_called_once_with("unload", "big", timeout=60)     # the server's own copy ("local") is never unloaded
        self.assertEqual(WF.load(), {})

    def test_cover_run_frees_only_its_own_comfy(self):
        WF.mark("comfy", url=LAPTOP)
        WF.mark("lms", name="gemma", url=LAPTOP_LMS)
        with self.fake_post():
            WF.free(["the cover run ended"], kinds=("comfy",), urls=[LAPTOP])
        self.assertEqual([p[0] for p in self.posts], [LAPTOP + "/free"])
        self.assertIn("lms", WF.load())


class WatchTest(Base):
    def setUp(self):
        super().setUp()
        from sonomill.worker import llm as laptop_llm
        from sonomill.worker import switch as laptop_switch
        self.LL, self.LS = laptop_llm, laptop_switch
        for p in (mock.patch.object(laptop_switch, "configured", return_value=True),
                  mock.patch.object(laptop_switch, "LAPTOP_HOST", "10.0.0.5"),
                  mock.patch.object(WF, "idle_sec", return_value=900)):
            p.start()
            self.addCleanup(p.stop)

    def test_nothing_marked_makes_no_connection(self):
        with mock.patch.object(self.LL, "check", side_effect=AssertionError("connected")):
            self.assertEqual(WF.watch_once(now=1000), "nothing")

    def test_pause_or_game_unloads(self):
        WF.mark("comfy", url=LAPTOP, now=1000)
        with mock.patch.object(self.LL, "check", return_value=(False, ["the Worker is paused (until you resume it)"])) as c, \
                self.fake_post():
            out = WF.watch_once(now=1010)
        c.assert_called_once_with("running", fresh=True, net=False)
        self.assertTrue(out.startswith("freed: the Worker is paused"))
        self.assertEqual(self.posts[0][0], LAPTOP + "/free")

    def test_free_worker_in_use_keeps_models(self):
        WF.mark("comfy", url=LAPTOP, now=1000)
        with mock.patch.object(self.LL, "check", return_value=(True, [])), self.fake_post():
            self.assertEqual(WF.watch_once(now=1300), "in use")
        self.assertEqual(self.posts, [])

    def test_idle_unloads_but_waits_for_a_cover_in_progress(self):
        WF.mark("comfy", url=LAPTOP, hold=1200, now=1000)
        with mock.patch.object(self.LL, "check", return_value=(True, [])), self.fake_post():
            self.assertEqual(WF.watch_once(now=2000), "in use")          # 16 min since use, but the cover holds it to 2200
            self.assertEqual(WF.watch_once(now=2300), "freed: not used for 15 minutes")
        self.assertEqual(len(self.posts), 1)

    def test_other_comfy_gets_only_the_idle_rule(self):
        WF.mark("comfy", url="http://192.168.1.9:8188", now=1000)
        with mock.patch.object(self.LL, "check", side_effect=AssertionError("rules")), self.fake_post():
            self.assertEqual(WF.watch_once(now=1100), "in use")


class GuardTest(Base):
    def setUp(self):
        super().setUp()
        from sonomill.worker import llm as laptop_llm
        self.LL = laptop_llm

    def test_pause_unloads_then_reloads(self):
        answers = iter([(False, ["a fullscreen app or game is open (state 3)"]), (True, [])])
        reload = mock.Mock(return_value=(True, ""))
        with mock.patch.object(self.LL, "check", side_effect=lambda *a, **k: next(answers)), \
                mock.patch.object(self.LL.time, "sleep"), mock.patch.object(WF, "free", return_value=[]) as free:
            why = self.LL.guard(note=lambda s: None, reload=reload)
        self.assertIsNone(why)
        free.assert_called_once()
        self.assertIn("game", free.call_args[0][0][0])
        reload.assert_called_once_with()

    def test_failed_reload_stops_the_job(self):
        answers = iter([(False, ["GPU hot (90 C)"]), (True, [])])
        with mock.patch.object(self.LL, "check", side_effect=lambda *a, **k: next(answers)), \
                mock.patch.object(self.LL.time, "sleep"), mock.patch.object(WF, "free", return_value=[]):
            why = self.LL.guard(reload=lambda: (False, "no memory"))
        self.assertIn("could not load the model again", why)

    def test_hard_stop_unloads(self):
        with mock.patch.object(self.LL, "check", return_value=(False, ["the Worker is paused (until you resume it)"])), \
                mock.patch.object(WF, "free", return_value=[]) as free:
            why = self.LL.guard()
        self.assertIn("paused", why)
        free.assert_called_once()

    def test_free_worker_no_unload_no_reload(self):
        reload = mock.Mock()
        with mock.patch.object(self.LL, "check", return_value=(True, [])), mock.patch.object(WF, "free") as free:
            self.assertIsNone(self.LL.guard(reload=reload))
        free.assert_not_called()
        reload.assert_not_called()

    def test_watch_check_skips_the_link_test_and_the_cache(self):
        self.LL._cache.clear()
        with mock.patch.object(self.LL.LS, "enabled", return_value=True), \
                mock.patch.object(self.LL.WR, "schedule_block", return_value=None), \
                mock.patch.object(self.LL, "evaluate", return_value=[]) as ev:
            self.LL.check("running", fresh=True, net=False)
        ev.assert_called_once_with("running", net=False)
        self.assertNotIn("running", self.LL._cache)


class SettingTest(unittest.TestCase):
    def test_unload_idle_min_default_and_limits(self):
        self.assertEqual(WS.clean({})["unload_idle_min"], 15)
        self.assertEqual(WS.clean({"unload_idle_min": 0})["unload_idle_min"], 0)
        self.assertEqual(WS.clean({"unload_idle_min": 99999})["unload_idle_min"], 15)
        self.assertIn("unload_idle_min", WS.EDITABLE)


class CoverRunTest(Base):
    """cover_ai.run on the Worker's ComfyUI: obeys the Worker rules and unloads at the end."""
    def setUp(self):
        super().setUp()
        from sonomill.covers import ai as A
        from sonomill.covers import router as R
        from sonomill.covers import settings as S
        from tests.test_cover_ai import FakeComfy, jpeg, NIGHT
        self.A, self.S, self.FakeComfy, self.NIGHT = A, S, FakeComfy, NIGHT
        cfg = Path(self.tmp.name) / "config.json"
        cfg.write_text(json.dumps({"laptop_ip": "10.0.0.5"}), encoding="utf-8")
        self.cov = Path(self.tmp.name) / "covers"
        for p in (mock.patch.object(S, "CONFIG", cfg), mock.patch.object(A, "_on_worker", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        S._cache["v"] = None
        for vid in ("a1", "b2"):
            R.save_original(vid, jpeg(1280, 720), covers=self.cov)
            R.queue_ai(vid, {"method": "ai_outpaint", "shape": "wide_title", "why": "t"}, covers=self.cov)
        S.save({"preset": "best", "ai_where": "remote"})

    def test_busy_worker_starts_nothing(self):
        from sonomill.worker import llm as LL
        fake = self.FakeComfy()
        with mock.patch.object(LL, "check", return_value=(False, ["busy program running: obs64.exe"])):
            res = self.A.run(self.cov, log=lambda *_: None, now=self.NIGHT, comfy=fake)
        self.assertEqual(res["skipped"], "worker busy")
        self.assertEqual(fake.graphs, [])

    def test_run_marks_then_unloads_at_the_end(self):
        from sonomill.worker import llm as LL
        with mock.patch.object(LL, "check", return_value=(True, [])), mock.patch.object(LL, "guard", return_value=None), \
                self.fake_post():
            res = self.A.run(self.cov, log=lambda *_: None, now=self.NIGHT, comfy=self.FakeComfy())
        self.assertEqual(res["done"], 2)
        self.assertEqual(self.posts, [(LAPTOP + "/free", {"unload_models": True, "free_memory": True})])
        self.assertEqual(WF.load(), {})

    def test_worker_gets_busy_mid_run_stops_and_unloads(self):
        from sonomill.worker import llm as LL
        fake = self.FakeComfy()
        with mock.patch.object(LL, "check", return_value=(True, [])), \
                mock.patch.object(LL, "guard", side_effect=[None, "not on AC power (battery)"]), self.fake_post():
            res = self.A.run(self.cov, log=lambda *_: None, now=self.NIGHT, comfy=fake)
        self.assertEqual(res["done"], 1)
        self.assertEqual(len(fake.graphs), 1)
        self.assertEqual(self.posts[-1][0], LAPTOP + "/free")


class StateFileStaysOutOfGit(unittest.TestCase):
    """14 Dec 2026: worker-loaded.json is rewritten at run time. While git tracked it, the first job that marked a model
    made the checkout "edited", and updater.py refused every update."""

    def test_ignored_and_not_shipped(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn("worker-loaded.json", (root / ".gitignore").read_text(encoding="utf-8").splitlines())
        if (root / ".git").exists():
            import subprocess
            out = subprocess.run(["git", "-C", str(root), "ls-files", "worker-loaded.json"], capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
