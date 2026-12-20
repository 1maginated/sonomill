r"""Settings > Worker > "Free its memory" (14 Dec 2026, roadmap item 41b): the idle-unload minutes from item 33 can be set
on the page instead of in config.json.
    python -m unittest tests.test_worker_unload_setting -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.worker import settings as WS  # noqa: E402


class _Confirm(Exception):
    pass


class Ctx:
    user = "owner"

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, msg):
        pass


class Save(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = Path(tmp.name) / "config.json"
        self.cfg.write_text(json.dumps({"music": "D:/Music"}), encoding="utf-8")
        for name, val in (("CONFIG", self.cfg), ("GATE_CFG", Path(tmp.name) / "covers-gate.json")):
            p = mock.patch.object(WS, name, val)
            p.start()
            self.addCleanup(p.stop)
        WS._cache.update(t=0.0, mt=None, v=None)
        self.addCleanup(WS._cache.update, t=0.0, mt=None, v=None)
        spec = importlib.util.spec_from_file_location("panel_worker_unload_test", ROOT / "dashboard" / "panels" / "worker.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)

    def saved(self):
        return json.loads(self.cfg.read_text(encoding="utf-8")).get("worker", {})

    def test_default_is_15(self):
        self.assertEqual(WS.load(refresh=True)["unload_idle_min"], 15)

    def test_save_asks_in_plain_words_then_saves(self):
        with self.assertRaises(_Confirm) as e:
            self.P.act("save", {"changes": {"unload_idle_min": 30}}, Ctx())
        self.assertIn("unload after unused minutes", str(e.exception))
        self.assertNotIn("unload idle min", str(e.exception))
        code, out = self.P.act("save", {"changes": {"unload_idle_min": 30}, "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(self.saved()["unload_idle_min"], 30)
        self.assertEqual(WS.load(refresh=True)["unload_idle_min"], 30)
        self.assertEqual(json.loads(self.cfg.read_text(encoding="utf-8"))["music"], "D:/Music")   # the rest of the file stays

    def test_zero_means_only_on_pause_and_limits_hold(self):
        self.P.act("save", {"changes": {"unload_idle_min": 0}, "confirmed": True}, Ctx())
        self.assertEqual(WS.load(refresh=True)["unload_idle_min"], 0)
        self.P.act("save", {"changes": {"unload_idle_min": 99999}, "confirmed": True}, Ctx())
        self.assertLessEqual(WS.load(refresh=True)["unload_idle_min"], 1440)

    def test_page_has_the_field(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "workersettings.js").read_text(encoding="utf-8")
        self.assertIn('id="wk-unload"', js)
        self.assertIn("draft.unload_idle_min", js)
        self.assertNotIn("style=", js)


if __name__ == "__main__":
    unittest.main()
