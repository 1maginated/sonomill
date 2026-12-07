r"""Sonomill Worker (7 Dec 2026): the "worker" config block, the rule engine and the fallback route. Temp config, fake stats,
no network. python -m unittest tests.test_worker -v"""
import json, sys, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

import worker_settings as WS  # noqa: E402
import worker_rules as WR  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name) / "config.json"
        self.cfg.write_text(json.dumps({"laptop_ip": "10.0.0.5"}), encoding="utf-8")
        self.gate = Path(self.tmp.name) / "covers-gate.json"
        for name, val in (("CONFIG", self.cfg), ("GATE_CFG", self.gate)):
            p = mock.patch.object(WS, name, val)
            p.start()
            self.addCleanup(p.stop)
        WS._cache["v"] = None

    def write(self, blk):
        self.cfg.write_text(json.dumps({"laptop_ip": "10.0.0.5", "worker": blk}), encoding="utf-8")
        WS._cache["v"] = None


class SettingsTest(Base):
    def test_defaults_match_old_hard_coded_values(self):
        c = WS.load()
        self.assertEqual(c["profile"], "laptop")
        self.assertTrue(c["require_ac"])
        self.assertEqual((c["cpu_max_pct"], c["gpu_util_max_pct"], c["ram_free_min_gb"], c["vram_free_min_gb"]), (50, 30, 12.0, 3.0))
        self.assertEqual((c["gpu_temp_max_c"], c["running_ram_free_min_gb"], c["running_gpu_temp_max_c"]), (80, 1.5, 86))
        self.assertEqual(c["fallback"], ["server", "cloud"])
        self.assertEqual(c["wait_sec"], 0)
        self.assertEqual(c["active_hours"], "")
        self.assertEqual(c["paused_until"], "")

    def test_desktop_profile_defaults(self):
        self.write({"profile": "desktop"})
        c = WS.load()
        self.assertFalse(c["require_ac"])
        self.assertEqual(c["cpu_max_pct"], 70)
        self.assertEqual(c["ram_free_min_gb"], 8.0)

    def test_explicit_value_beats_profile(self):
        self.write({"profile": "desktop", "require_ac": True, "cpu_max_pct": 40})
        c = WS.load()
        self.assertTrue(c["require_ac"])
        self.assertEqual(c["cpu_max_pct"], 40)

    def test_legacy_laptop_llm_values_used(self):
        self.gate.write_text(json.dumps({"laptop": {"blocked_processes": ["obs64.exe"]},
                                         "laptop_llm": {"ram_free_min_gb": 6, "gpu_util_max_pct": 45}}), encoding="utf-8")
        c = WS.load(refresh=True)
        self.assertEqual(c["ram_free_min_gb"], 6.0)
        self.assertEqual(c["gpu_util_max_pct"], 45)
        self.assertIn("obs64.exe", c["blocked_programs"])
        self.write({"ram_free_min_gb": 10, "blocked_programs": ["vlc.exe"]})
        c = WS.load()
        self.assertEqual(c["ram_free_min_gb"], 10.0)       # the worker block wins over covers-gate.json
        self.assertEqual(c["blocked_programs"], ["vlc.exe", "obs64.exe"])

    def test_clean_repairs_bad_values(self):
        c = WS.clean({"profile": "toaster", "cpu_max_pct": "lots", "fallback": "cloud", "active_hours": "25:00-26:00",
                      "require_ac": "maybe", "blocked_programs": "x.exe", "wait_sec": -5, "junk": 1})
        self.assertEqual(c["profile"], "laptop")
        self.assertEqual(c["cpu_max_pct"], 50)
        self.assertEqual(c["fallback"], ["server", "cloud"])
        self.assertEqual(c["active_hours"], "")
        self.assertTrue(c["require_ac"])
        self.assertEqual(c["blocked_programs"], [])
        self.assertEqual(c["wait_sec"], 0)
        self.assertNotIn("junk", c)

    def test_fallback_keeps_order_and_drops_unknown(self):
        self.assertEqual(WS.clean({"fallback": ["cloud", "moon", "server", "cloud"]})["fallback"], ["cloud", "server"])
        self.assertEqual(WS.clean({"fallback": []})["fallback"], [])

    def test_active_hours_cross_midnight(self):
        d = datetime(2026, 12, 7)
        self.assertTrue(WS.in_active_hours("22:00-07:00", d.replace(hour=23, minute=30)))
        self.assertTrue(WS.in_active_hours("22:00-07:00", d.replace(hour=6, minute=59)))
        self.assertFalse(WS.in_active_hours("22:00-07:00", d.replace(hour=12)))
        self.assertTrue(WS.in_active_hours("09:00-17:00", d.replace(hour=12)))
        self.assertFalse(WS.in_active_hours("09:00-17:00", d.replace(hour=17)))
        self.assertTrue(WS.in_active_hours("", d))

    def test_pause_and_resume_round_trip(self):
        WS.pause(None)
        self.assertEqual(WS.load()["paused_until"], "forever")
        self.assertIn("paused", WS.paused(WS.load(), datetime.now()))
        WS.resume()
        self.assertEqual(WS.load()["paused_until"], "")
        self.assertIsNone(WS.paused(WS.load(), datetime.now()))

    def test_pause_expires(self):
        WS.pause(30)
        c = WS.load()
        self.assertIsNotNone(WS.paused(c, datetime.now()))
        self.assertIsNone(WS.paused(c, datetime.now() + timedelta(minutes=31)))

    def test_save_keeps_other_blocks_and_backs_up_outside_static(self):
        new, diff = WS.save({"cpu_max_pct": 60, "nonsense": 1})
        self.assertEqual(diff, ["cpu_max_pct"])
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(raw["laptop_ip"], "10.0.0.5")
        self.assertEqual(raw["worker"]["cpu_max_pct"], 60)
        baks = list(Path(self.tmp.name).glob("config.json.bak-worker-*"))
        self.assertEqual(len(baks), 1)
        self.assertNotIn("static", str(baks[0]))
        self.assertEqual(WS.save({"cpu_max_pct": 60})[1], [])


def stats(**kw):
    st = {"ac": True, "notif_state": 1, "idle_sec": 0, "watched_running": [], "cpu_pct": 10, "gpu_util": 5,
          "ram_free_gb": 20, "vram_total_gb": 16, "vram_used_gb": 2, "gpu_temp": 50}
    st.update(kw)
    return st


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.r = WS.clean({})

    def test_free_worker_passes(self):
        self.assertEqual(WR.evaluate(stats(), self.r, "idle"), [])

    def test_battery_blocks_when_ac_required(self):
        bad = WR.evaluate(stats(ac=False), self.r, "idle")
        self.assertTrue(bad and bad[0].startswith("not on AC"))

    def test_battery_ok_on_desktop_profile(self):
        self.assertEqual(WR.evaluate(stats(ac=None), WS.clean({"profile": "desktop"}), "idle"), [])

    def test_fullscreen_states(self):
        self.assertEqual(WR.evaluate(stats(notif_state=2), self.r, "idle"), [])
        self.assertTrue(WR.evaluate(stats(notif_state=3), self.r, "idle"))
        self.assertEqual(WR.evaluate(stats(notif_state=3), WS.clean({"block_fullscreen": False}), "idle"), [])

    def test_busy_program_and_comfy(self):
        self.assertTrue(any("busy program" in b for b in WR.evaluate(stats(watched_running=["game.exe"]), self.r, "idle")))
        self.assertTrue(any("ComfyUI" in b for b in WR.evaluate(stats(), self.r, "idle", comfy_jobs=2)))

    def test_idle_vs_running_limits(self):
        busy = stats(cpu_pct=90, gpu_util=90, ram_free_gb=4, vram_used_gb=15)
        self.assertEqual(len(WR.evaluate(busy, self.r, "idle")), 4)
        self.assertEqual(WR.evaluate(busy, self.r, "running"), [])       # a running model fills RAM/VRAM itself
        self.assertTrue(WR.evaluate(stats(ram_free_gb=1), self.r, "running"))
        self.assertTrue(WR.evaluate(stats(gpu_temp=90), self.r, "running"))

    def test_schedule_block(self):
        now = datetime(2026, 12, 7, 12, 0)
        self.assertIsNone(WR.schedule_block(self.r, now))
        self.assertIn("outside", WR.schedule_block(WS.clean({"active_hours": "22:00-07:00"}), now))
        self.assertIn("paused", WR.schedule_block(WS.clean({"paused_until": "forever"}), now))
        for why in (WR.schedule_block(WS.clean({"paused_until": "forever"}), now),
                    WR.schedule_block(WS.clean({"active_hours": "22:00-07:00"}), now)):
            self.assertTrue(why.startswith(WR.HARD_PREFIX))

    def test_route_worker_free(self):
        self.assertEqual(WR.route(True, [], self.r, True)[0], ["worker"])

    def test_route_owner_setting_server_then_cloud(self):
        targets, note = WR.route(False, ["GPU busy (64%)"], self.r, True)
        self.assertEqual(targets, ["server", "cloud"])
        self.assertIn("GPU busy", note)

    def test_route_wait_when_no_fallback(self):
        self.assertEqual(WR.route(False, ["CPU busy"], WS.clean({"fallback": [], "wait_sec": 300}), True)[0], ["wait"])

    def test_route_skips_cloud_without_key(self):
        targets, note = WR.route(False, ["CPU busy"], WS.clean({"fallback": ["cloud"]}), False)
        self.assertEqual(targets, [])
        self.assertIn("no cloud key", note)


class LaptopGateTest(Base):
    def setUp(self):
        super().setUp()
        import laptop_llm
        self.LL = laptop_llm
        self.LL._cache.clear()
        for p in (mock.patch.object(self.LL.LS, "enabled", return_value=True), mock.patch.object(self.LL, "GATE_CFG", str(self.gate))):
            p.start()
            self.addCleanup(p.stop)

    def test_check_paused_makes_no_connection(self):
        WS.pause(None)
        with mock.patch.object(self.LL, "_get", side_effect=AssertionError("connected")) as g:
            ok, bad = self.LL.check("idle", fresh=True)
        self.assertFalse(ok)
        self.assertIn("paused", bad[0])
        g.assert_not_called()

    def test_pause_is_hard(self):
        self.assertTrue(self.LL._is_hard(["the Worker is paused until 14:00"]))
        self.assertTrue(self.LL._is_hard(["outside the Worker's active hours (22:00-07:00)"]))
        self.assertFalse(self.LL._is_hard(["CPU busy (90%)"]))

    def test_evaluate_uses_worker_limits(self):
        self.gate.write_text(json.dumps({"laptop": {"agent_url": "http://10.0.0.5:8190", "comfy_url": "http://10.0.0.5:8188",
                                                    "net": {"min_mbps": 0, "max_rtt_ms": 100000, "probe_kb": 1}}}), encoding="utf-8")
        self.write({"cpu_max_pct": 20})
        st = json.dumps(stats(cpu_pct=30)).encode()

        def fake_get(url, timeout, headers=None):
            if "/status" in url:
                return st, 0.01
            if "/queue" in url:
                raise OSError("no comfy")
            return b"x" * 1024, 0.01
        with mock.patch.object(self.LL, "_get", side_effect=fake_get), mock.patch.object(self.LL.LC, "_headers", return_value={}):
            bad = self.LL.evaluate("idle")
        self.assertEqual(len(bad), 1)
        self.assertIn("CPU busy", bad[0])


class WaitTest(unittest.TestCase):
    def test_wait_for_worker_polls_until_free(self):
        import laptop_llm as LL
        answers = iter([(False, ["CPU busy"]), (False, ["CPU busy"]), (True, [])])
        rules = WS.clean({"fallback": [], "wait_sec": 60})
        with mock.patch.object(LL, "check", side_effect=lambda *a, **k: next(answers)), mock.patch.object(LL.time, "sleep"):
            ok, bad = LL.wait_free(rules, poll=1)
        self.assertTrue(ok)

    def test_wait_for_worker_skipped_with_fallback(self):
        import laptop_llm as LL
        with mock.patch.object(LL, "check", return_value=(False, ["CPU busy"])) as c:
            ok, bad = LL.wait_free(WS.clean({}), poll=1)
        self.assertFalse(ok)
        self.assertEqual(c.call_count, 1)

    def test_wait_stops_on_hard_reason(self):
        import laptop_llm as LL
        rules = WS.clean({"fallback": [], "wait_sec": 600})
        with mock.patch.object(LL, "check", return_value=(False, ["the Worker is paused (until you resume it)"])) as c, \
                mock.patch.object(LL.time, "sleep"):
            ok, bad = LL.wait_free(rules, poll=1)
        self.assertFalse(ok)
        self.assertEqual(c.call_count, 1)


class PromptBoxFallbackTest(unittest.TestCase):
    TASKS = [{"id": "private", "backend": "lmstudio", "models": ["qwen-local"]},
             {"id": "quick", "backend": "freellm", "models": ["auto"]}]

    def setUp(self):
        import agentcore
        self.A = agentcore

    def test_busy_laptop_goes_to_server(self):
        b, chain, note = self.A.pick_fallback(["GPU busy (64%)"], self.TASKS, {"lmstudio": ["qwen-local"], "freellm": ["auto"]},
                                              True, WS.clean({}))
        self.assertEqual((b, chain), ("lmstudio", ["qwen-local"]))
        self.assertIn("server", note)
        self.assertIn("GPU busy", note)

    def test_busy_laptop_no_server_model_goes_to_cloud(self):
        b, chain, note = self.A.pick_fallback(["CPU busy"], self.TASKS, {"lmstudio": [], "freellm": ["auto"]}, True, WS.clean({}))
        self.assertEqual((b, chain), ("freellm", ["auto"]))
        self.assertIn("cloud", note)

    def test_no_fallback_target_returns_error(self):
        b, chain, err = self.A.pick_fallback(["CPU busy"], self.TASKS, {"lmstudio": [], "freellm": ["auto"]}, False, WS.clean({}))
        self.assertIsNone(b)
        self.assertIn("CPU busy", err)

    def test_wait_setting_keeps_refusal(self):
        b, chain, err = self.A.pick_fallback(["CPU busy"], self.TASKS, {"lmstudio": ["qwen-local"]}, True, WS.clean({"fallback": []}))
        self.assertIsNone(b)


if __name__ == "__main__":
    unittest.main()


class Ctx:
    proxied = False

    def __init__(self):
        self.logged = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, msg):
        self.logged.append(msg)


class WorkerPanelTest(Base):
    def setUp(self):
        super().setUp()
        from panels import worker as P
        self.P = P
        p = mock.patch.object(P, "_view", return_value={"switch": True, "free": None, "reasons": [], "age": None, "active": 0})
        p.start()
        self.addCleanup(p.stop)

    def test_get_shows_settings_and_state(self):
        r = self.P.get()
        self.assertEqual(r["data"]["settings"]["fallback"], ["server", "cloud"])
        self.assertIn("laptop", r["data"]["profiles"])
        self.assertEqual(r["data"]["state"], "unknown")
        self.assertIn("server, then cloud", r["summary"])

    def test_paused_state(self):
        WS.pause(None)
        r = self.P.get()
        self.assertEqual(r["data"]["state"], "paused")
        self.assertIn("paused", r["data"]["why"])

    def test_pause_and_resume_actions(self):
        ctx = Ctx()
        code, out = self.P.act("pause", {"minutes": 60}, ctx)
        self.assertEqual(code, 200)
        self.assertTrue(WS.load(refresh=True)["paused_until"])
        code, out = self.P.act("resume", {}, ctx)
        self.assertEqual(WS.load(refresh=True)["paused_until"], "")
        self.assertEqual(len(ctx.logged), 2)

    def test_bad_pause_minutes(self):
        self.assertEqual(self.P.act("pause", {"minutes": "soon"}, Ctx())[0], 400)
        self.assertEqual(self.P.act("pause", {"minutes": -5}, Ctx())[0], 400)

    def test_save_asks_first_then_saves(self):
        with self.assertRaises(RuntimeError):
            self.P.act("save", {"changes": {"cpu_max_pct": 65}}, Ctx())
        self.assertEqual(WS.load(refresh=True)["cpu_max_pct"], 50)
        code, out = self.P.act("save", {"changes": {"cpu_max_pct": 65}, "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(WS.load(refresh=True)["cpu_max_pct"], 65)

    def test_save_nothing_changed(self):
        code, out = self.P.act("save", {"changes": {"cpu_max_pct": 50}}, Ctx())
        self.assertEqual((code, out["message"]), (200, "Nothing changed."))

    def test_save_rejects_non_dict(self):
        self.assertEqual(self.P.act("save", {"changes": "x"}, Ctx())[0], 400)

    def test_check_now_uses_fresh_view(self):
        with mock.patch.object(self.P, "_view", return_value={"switch": True, "free": False, "reasons": ["GPU busy (64%)"], "age": 0}) as v:
            code, out = self.P.act("check", {}, Ctx())
        v.assert_called_with(True)
        self.assertEqual(out["state"], "busy")
        self.assertIn("GPU busy", out["why"])
