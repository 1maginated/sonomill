r"""Code scanning follow-up (14 Dec 2026): the last clear-text logging alerts that were not false-alarm-by-design.
    python -m unittest tests.test_code_scanning_20261214 -v
"""
import importlib.util, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TrustedProxiesLog(unittest.TestCase):
    def test_bad_entry_is_named_by_number_not_text(self):
        from sonoweb import server as W
        lines = []
        with mock.patch.object(W.S, "web", return_value={"trusted_proxies": ["10.0.0.0/8", "not-a-net-SECRETISH"]}), \
                mock.patch.object(W, "log", lines.append), mock.patch.dict(W._NETS, {"key": None, "nets": ()}):
            nets = W.trusted_nets()
        self.assertEqual(len(nets), 1)
        self.assertEqual(lines, ["listener_web.trusted_proxies: ignored entry 2 (not an address or range)"])


class LyricsSearchTrack(unittest.TestCase):
    def test_same_answers_after_rename(self):
        spec = importlib.util.spec_from_file_location("lyrics_sync_cs", ROOT / "sonomill/lyrics/sync.py")
        L = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(L)
        self.assertTrue(L.search_track("Doja Cat - Get Into It (Yuh)", "")["trusted"])
        self.assertTrue(L.search_track("Song", "Dua Lipa - Topic")["trusted"])
        self.assertFalse(L.search_track("Song", "A")["trusted"])


if __name__ == "__main__":
    unittest.main()
