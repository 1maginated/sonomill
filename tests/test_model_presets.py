r"""Light model preset (14 Dec 2026, roadmap item 38). Temp config only; no model server, no nvidia-smi.
    python -m unittest tests.test_model_presets -v
"""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.models import presets as P  # noqa: E402

GB = 1024 ** 3


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name) / "config.json"
        p = mock.patch.object(P, "CONFIG", self.cfg)
        p.start()
        self.addCleanup(p.stop)

    def write(self, d):
        self.cfg.write_text(json.dumps(d), encoding="utf-8")

    def read(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))


class Suggest(unittest.TestCase):
    def test_small_machine_gets_light(self):
        name, why = P.suggest({"ram_gb": 8, "cores": 4, "vram_gb": 0})
        self.assertEqual(name, "light")
        self.assertIn("8 GB", why)
        self.assertIn("weaker", why)          # the design note: say plainly that small models answer less well

    def test_few_cores_gets_light(self):
        self.assertEqual(P.suggest({"ram_gb": 32, "cores": 2, "vram_gb": 0})[0], "light")

    def test_16gb_four_cores_gets_standard(self):
        self.assertEqual(P.suggest({"ram_gb": 16, "cores": 4, "vram_gb": 0})[0], "standard")

    def test_graphics_card_lifts_a_small_ram_machine(self):
        self.assertEqual(P.suggest({"ram_gb": 12, "cores": 4, "vram_gb": 8})[0], "standard")

    def test_unknown_hardware_is_standard_with_a_reason(self):
        name, why = P.suggest({"ram_gb": None, "cores": None, "vram_gb": None})
        self.assertEqual(name, "standard")
        self.assertTrue(why)

    def test_windows_reports_a_bit_under_16(self):
        # a 16 GB PC reports about 15.8 GB usable; that is still a 16 GB machine
        self.assertEqual(P.suggest({"ram_gb": 15.8, "cores": 8, "vram_gb": 0})[0], "standard")


class Detect(unittest.TestCase):
    def test_reads_memory_cores_and_gpu(self):
        with mock.patch.object(P, "_ram_bytes", return_value=8 * GB), mock.patch.object(P.os, "cpu_count", return_value=6), \
                mock.patch.object(P, "_vram_gb", return_value=6.0):
            hw = P.detect()
        self.assertEqual(hw, {"ram_gb": 8.0, "cores": 6, "vram_gb": 6.0})

    def test_nothing_readable(self):
        with mock.patch.object(P, "_ram_bytes", return_value=None), mock.patch.object(P.os, "cpu_count", return_value=None), \
                mock.patch.object(P, "_vram_gb", return_value=None):
            self.assertEqual(P.detect(), {"ram_gb": None, "cores": None, "vram_gb": None})

    def test_nvidia_smi_missing_is_no_gpu(self):
        with mock.patch.object(P.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(P._vram_gb())

    def test_nvidia_smi_largest_card(self):
        out = mock.Mock(returncode=0, stdout="6144\n12288\n")
        with mock.patch.object(P.subprocess, "run", return_value=out):
            self.assertEqual(P._vram_gb(), 12.0)


class Apply(Base):
    def test_light_sets_every_model_and_turns_cover_ai_off(self):
        self.write({"ai_model": "x", "cover_processing": {"ai_where": "local", "preset": "best"},
                    "playlist_box": {"enabled": True}})
        P.apply("light", backend="lmstudio")
        d = self.read()
        self.assertEqual(d["model_preset"], "light")
        self.assertEqual(d["local_models"]["small"], "qwen/qwen3.5-2b")
        self.assertEqual(d["local_models"]["tagger"], "qwen/qwen3.5-2b")
        self.assertEqual(d["local_models"]["big"], "")
        self.assertEqual(d["playlist_box"]["model"], "qwen/qwen3.5-2b")
        self.assertTrue(d["playlist_box"]["enabled"])            # other keys are left alone
        self.assertEqual(d["assistant"]["model"], "qwen/qwen3.5-2b")
        self.assertEqual(d["cover_processing"]["ai_where"], "off")
        self.assertEqual(d["cover_processing"]["preset"], "best")
        self.assertEqual(d["ai_model"], "x")

    def test_ollama_names(self):
        self.write({})
        P.apply("light", backend="ollama")
        d = self.read()
        self.assertEqual(d["local_models"]["small"], "qwen3.5:2b")
        self.assertEqual(d["playlist_box"]["model"], "qwen3.5:2b")

    def test_standard_puts_back_what_was_there(self):
        before = {"local_models": {"small": "my/own-8b"}, "cover_processing": {"ai_where": "remote"},
                  "assistant": {"enabled": True}}
        self.write(before)
        P.apply("light", backend="lmstudio")
        P.apply("light", backend="lmstudio")                      # applying twice must not lose the saved values
        P.apply("standard")
        d = self.read()
        self.assertEqual(d["model_preset"], "standard")
        self.assertEqual(d["local_models"], {"small": "my/own-8b"})
        self.assertEqual(d["cover_processing"], {"ai_where": "remote"})
        self.assertEqual(d["assistant"], {"enabled": True})
        self.assertNotIn("playlist_box", d)
        self.assertNotIn(P.PREV_KEY, d)

    def test_unknown_preset(self):
        self.write({})
        with self.assertRaises(ValueError):
            P.apply("tiny")

    def test_current(self):
        self.write({})
        self.assertEqual(P.current(), "standard")
        P.apply("light", backend="lmstudio")
        self.assertEqual(P.current(), "light")

    def test_status_lists_models_and_suggestion(self):
        self.write({})
        with mock.patch.object(P, "detect", return_value={"ram_gb": 8.0, "cores": 4, "vram_gb": None}):
            s = P.status(backend="lmstudio")
        self.assertEqual(s["current"], "standard")
        self.assertEqual(s["suggested"], "light")
        self.assertEqual([p["id"] for p in s["presets"]], ["standard", "light"])
        light = s["presets"][1]
        self.assertEqual(light["model"], "qwen/qwen3.5-2b")
        self.assertTrue(light["note"])


class Readers(Base):
    """The settings the preset writes are the ones the pipelines read."""

    def test_localmodels_reads_the_light_small_model(self):
        from sonomill.models import local as localmodels
        self.write({})
        P.apply("light", backend="lmstudio")
        r = localmodels.roles(self.read())
        self.assertEqual(r["SMALL"], "qwen/qwen3.5-2b")
        self.assertEqual(r["TAGGER"], "qwen/qwen3.5-2b")

    def test_extras_follow_the_preset(self):
        from sonomill.models import extras as models
        self.assertEqual(models.model_for("chat", "ollama", preset="standard"), "qwen3:8b")
        self.assertEqual(models.model_for("chat", "ollama", preset="light"), "qwen3.5:2b")
        self.assertEqual(models.model_for("tagger", "lmstudio", preset="light"), "qwen/qwen3.5-2b")


class Cli(Base):
    def test_cli_prints_suggestion_and_applies(self):
        self.write({})
        out = []
        with mock.patch.object(P, "detect", return_value={"ram_gb": 8.0, "cores": 4, "vram_gb": None}):
            self.assertEqual(P.main([], out=out.append), 0)
            self.assertIn("light", "\n".join(out))
            self.assertEqual(P.main(["--apply", "light", "--backend", "lmstudio"], out=out.append), 0)
        self.assertEqual(self.read()["model_preset"], "light")


class Panel(Base):
    """Settings > AI models (dashboard/panels/model_presets.py)."""

    def setUp(self):
        super().setUp()
        sys.path.insert(0, str(ROOT / "dashboard"))
        from panels import model_presets as panel
        self.panel = panel
        d = mock.patch.object(P, "detect", return_value={"ram_gb": 8.0, "cores": 4, "vram_gb": None})
        d.start()
        self.addCleanup(d.stop)

    def ctx(self, local=True):
        class Confirm(Exception):
            pass

        class Ctx:
            is_local, is_tailnet, proxied = local, False, False
            def need_confirm(self, body, sentence):
                if body.get("confirmed") is not True:
                    raise Confirm(sentence)
            def log(self, msg):
                pass
        return Ctx(), Confirm

    def test_get_shows_suggestion(self):
        self.write({})
        r = self.panel.get()
        self.assertEqual(r["data"]["suggested"], "light")
        self.assertIn("standard", r["summary"])

    def test_apply_asks_first_then_switches(self):
        self.write({})
        ctx, Confirm = self.ctx()
        with self.assertRaises(Confirm):
            self.panel.act("apply", {"preset": "light"}, ctx)
        self.assertEqual(P.current(), "standard")
        code, out = self.panel.act("apply", {"preset": "light", "confirmed": True}, ctx)
        self.assertEqual(code, 200)
        self.assertEqual(P.current(), "light")
        self.assertIn("qwen/qwen3.5-2b", out["message"])

    def test_not_from_outside(self):
        self.write({})
        ctx, _ = self.ctx(local=False)
        code, _ = self.panel.act("apply", {"preset": "light", "confirmed": True}, ctx)
        self.assertEqual(code, 403)
        self.assertEqual(P.current(), "standard")

    def test_unknown_preset(self):
        self.write({})
        ctx, _ = self.ctx()
        self.assertEqual(self.panel.act("apply", {"preset": "tiny", "confirmed": True}, ctx)[0], 400)


if __name__ == "__main__":
    unittest.main()
