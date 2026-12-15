r"""lyrics_settings.py (roadmap 16, 9 Dec 2026): the "lyrics" block of config.json and the two extras switches, as the
Settings > Lyrics page edits them. Everything happens on a temporary config file."""
import json, os, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.lyrics import settings as S  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = Path(tempfile.mkdtemp()) / "config.json"
        self.cfg.write_text(json.dumps({"library": "/music", "extras": {"lyrics_align": True}}), encoding="utf-8")

    def test_defaults_when_the_block_is_missing(self):
        s = S.load(self.cfg)
        self.assertEqual(s["engine"], "qwen")
        self.assertEqual(s["qwen_model"], "Qwen/Qwen3-ASR-1.7B")
        self.assertEqual(s["weight"], 0.0)
        self.assertFalse(s["transcribe_on"])
        self.assertFalse(s["similarity_on"])

    def test_junk_in_the_file_falls_back_to_defaults(self):
        self.cfg.write_text(json.dumps({"lyrics": {"budget_s": "abc", "engine": "nope", "weight": 9,
                                                   "avoid_window": "late"}}), encoding="utf-8")
        s = S.load(self.cfg)
        self.assertEqual((s["budget_s"], s["engine"], s["weight"], s["avoid_window"]),
                         (S.DEFAULTS["budget_s"], "qwen", 0.0, "01:00-03:00"))

    def test_validate_names_every_bad_value(self):
        clean, errors = S.validate({"engine": "nope", "budget_s": 5, "avoid_window": "25:00-01:00", "visible_note": False})
        self.assertEqual(clean, {"visible_note": False})
        self.assertEqual(len(errors), 3)
        self.assertTrue(any("engine" in e.lower() for e in errors))

    def test_unknown_keys_are_refused(self):
        clean, errors = S.validate({"library": "/elsewhere"})
        self.assertEqual(clean, {})
        self.assertTrue(errors)

    def test_save_keeps_the_rest_of_the_config_and_backs_up(self):
        s, errors = S.save({"engine": "whisper", "transcribe_on": True}, self.cfg)
        self.assertEqual(errors, [])
        self.assertEqual(s["engine"], "whisper")
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(raw["library"], "/music")
        self.assertEqual(raw["extras"], {"lyrics_align": True, "lyrics_transcribe": True})
        self.assertEqual(raw["lyrics"], {"engine": "whisper"})
        self.assertTrue(list(self.cfg.parent.glob("config.json.bak-lyrics-*")))

    def test_save_with_an_error_changes_nothing(self):
        before = self.cfg.read_bytes()
        _s, errors = S.save({"engine": "whisper", "budget_s": "lots"}, self.cfg)
        self.assertTrue(errors)
        self.assertEqual(self.cfg.read_bytes(), before)

    def test_budget_fits_inside_the_nightly_step_timeout(self):
        import json as _j
        sched = _j.loads((Path(__file__).resolve().parents[1] / "schedule.default.json").read_text(encoding="utf-8"))
        steps = sched if isinstance(sched, list) else sched.get("steps") or sched.get("jobs") or []
        text = _j.dumps(sched)
        self.assertIn("lyrics-transcribe", text)
        self.assertLess(S.EDITABLE["budget_s"]["range"][1], 2400 - 120)

    def test_longest_below_the_stored_shortest_is_refused(self):
        S.save({"min_seconds": 300}, self.cfg)
        s, errors = S.save({"max_seconds": 200}, self.cfg)
        self.assertTrue(errors)
        self.assertEqual((s["min_seconds"], s["max_seconds"]), (300, 720))

    def test_window_wraps_midnight(self):
        at = lambda h, m=0: datetime(2026, 12, 9, h, m)
        self.assertTrue(S.in_window("01:00-03:00", at(1, 30)))
        self.assertFalse(S.in_window("01:00-03:00", at(3, 0)))
        self.assertTrue(S.in_window("23:00-02:00", at(0, 15)))
        self.assertFalse(S.in_window("23:00-02:00", at(12)))
        self.assertFalse(S.in_window("", at(1, 30)))

    def test_editable_describes_every_setting(self):
        self.assertEqual(set(S.EDITABLE), set(S.DEFAULTS))
        for key, spec in S.EDITABLE.items():
            self.assertIn(spec["kind"], ("bool", "choice", "int", "float", "text", "window"), key)
            self.assertTrue(spec["label"], key)


if __name__ == "__main__":
    unittest.main()
