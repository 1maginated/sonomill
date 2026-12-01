"""The dashboard prompt box is off unless config.json "prompt_box" "enabled" is true (security audit, 1 Dec 2026)."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT))
import common  # noqa: E402


class PromptBoxSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-pb-"))
        self.cfg = self.tmp / "config.json"
        real_open = open

        def fake_open(path, *a, **k):
            if str(path).endswith(os.sep + "config.json") and Path(path).parent.name == "dashboard":
                return real_open(self.cfg, *a, **k)
            return real_open(path, *a, **k)
        self.p = mock.patch("builtins.open", fake_open)
        self.p.start()
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop("SONO_PROMPT_BOX", None)

    def tearDown(self):
        self.p.stop()
        self.env.stop()

    def write(self, d):
        self.cfg.write_text(json.dumps(d), encoding="utf-8")

    def test_off_without_a_block_or_file(self):
        self.assertFalse(common.prompt_box_enabled())
        self.write({"nav": "x"})
        self.assertFalse(common.prompt_box_enabled())

    def test_on_only_when_enabled(self):
        self.write({"prompt_box": {"enabled": True}})
        self.assertTrue(common.prompt_box_enabled())
        self.write({"prompt_box": {"enabled": "no"}})
        self.assertFalse(common.prompt_box_enabled())
        self.write({"prompt_box": True})                 # not a block: stays off
        self.assertFalse(common.prompt_box_enabled())

    def test_env_wins(self):
        self.write({"prompt_box": {"enabled": True}})
        os.environ["SONO_PROMPT_BOX"] = "0"
        self.assertFalse(common.prompt_box_enabled())
        os.environ["SONO_PROMPT_BOX"] = "1"
        self.write({})
        self.assertTrue(common.prompt_box_enabled())

    def test_example_config_ships_it_off(self):
        ex = json.loads((ROOT / "config.example.json" if (ROOT / "config.example.json").exists()
                         else ROOT / "docs" / "public" / "config.example.json").read_text(encoding="utf-8-sig"))
        self.assertIs(ex["prompt_box"]["enabled"], False)


if __name__ == "__main__":
    unittest.main()
