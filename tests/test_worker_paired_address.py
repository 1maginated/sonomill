r"""16 Dec 2026: after pairing, the server's Worker check still went to the address in covers-gate.json (from before
pairing) and said "laptop agent not reachable (URLError)" while the Worker was fine. Pairing writes config.json
laptop_ip and laptop_agent_port; the check must go there. Temp files, no network.
python -m unittest tests.test_worker_paired_address -v"""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.worker import settings as WS  # noqa: E402
from sonomill.worker import version as WV  # noqa: E402


class PairedAddressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name) / "config.json"
        self.gate = Path(self.tmp.name) / "covers-gate.json"
        self.gate.write_text(json.dumps({"laptop": {
            "agent_url": "http://10.0.0.9:8190", "comfy_url": "http://10.0.0.9:8188",
            "net": {"min_mbps": 0, "max_rtt_ms": 100000, "probe_kb": 1}}}), encoding="utf-8")
        from sonomill.worker import llm as laptop_llm
        self.LL = laptop_llm
        self.LL._cache.clear()
        env = {k: v for k, v in os.environ.items() if k not in ("LAPTOP_AGENT_HOST", "LAPTOP_AGENT_PORT", "SONO_LAPTOP_IP")}
        for p in (mock.patch.object(WS, "CONFIG", self.cfg), mock.patch.object(WS, "GATE_CFG", self.gate),
                  mock.patch.object(self.LL, "GATE_CFG", str(self.gate)),
                  mock.patch.object(self.LL.LC, "_headers", return_value={}),
                  mock.patch.object(WV, "SEEN", Path(self.tmp.name) / "worker-seen.json"),        # not the real one
                  mock.patch.dict(os.environ, env, clear=True)):
            p.start()
            self.addCleanup(p.stop)
        WS._cache["v"] = None

    def config(self, **kw):
        self.cfg.write_text(json.dumps(kw), encoding="utf-8")
        WS._cache["v"] = None

    def urls(self):
        seen = []

        def fake_get(url, timeout, headers=None):
            seen.append(url)
            if "/status" in url:
                return json.dumps({"on_ac": True}).encode(), 0.01
            if "/queue" in url:
                raise OSError("no comfy")
            return b"x" * 1024, 0.01
        with mock.patch.object(self.LL, "_get", side_effect=fake_get):
            self.LL.evaluate("idle")
        return seen

    def test_a_paired_worker_is_checked_at_its_paired_address(self):
        self.config(laptop_ip="100.64.0.87", laptop_agent_port="8189")
        seen = self.urls()
        status = [u for u in seen if "/status" in u]
        self.assertTrue(status and status[0].startswith("http://100.64.0.87:8189/status"), seen)
        self.assertFalse([u for u in seen if "10.0.0.9" in u], seen)

    def test_comfyui_follows_the_paired_address_and_keeps_its_port(self):
        self.config(laptop_ip="100.64.0.87", laptop_agent_port="8189")
        self.assertTrue([u for u in self.urls() if u.startswith("http://100.64.0.87:8188/queue")])

    def test_pairing_counts_without_a_restart(self):
        self.config(laptop_ip="10.0.0.9")
        self.assertTrue(self.LL._worker_urls(self.LL._cfg()[0])[0].startswith("http://10.0.0.9:8190"))
        self.config(laptop_ip="100.64.0.87", laptop_agent_port="8200")
        self.assertEqual(self.LL._worker_urls(self.LL._cfg()[0])[0], "http://100.64.0.87:8200")

    def test_an_unpaired_hand_set_address_still_works(self):
        self.config(laptop_ip="127.0.0.1")
        self.assertTrue([u for u in self.urls() if u.startswith("http://10.0.0.9:8190/status")])

    def test_the_environment_wins(self):
        self.config(laptop_ip="100.64.0.87", laptop_agent_port="8189")
        with mock.patch.dict(os.environ, {"LAPTOP_AGENT_HOST": "10.1.1.1", "LAPTOP_AGENT_PORT": "8300"}):
            self.assertEqual(self.LL._worker_urls(self.LL._cfg()[0])[0], "http://10.1.1.1:8300")

    def test_a_bad_paired_port_falls_back_to_the_default(self):
        self.config(laptop_ip="100.64.0.87", laptop_agent_port="99999")
        self.assertEqual(self.LL._worker_urls(self.LL._cfg()[0])[0], "http://100.64.0.87:8189")


if __name__ == "__main__":
    unittest.main()
