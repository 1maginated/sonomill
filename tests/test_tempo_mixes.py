"""daily-mixes.py with tempo tags (roadmap item 15, 9 Dec 2026): a listener who picked "none" gets no Slowed songs in a
genre mix; "mixed" keeps them. Runs the real script on a temporary library.
    python -m unittest tests.test_tempo_mixes -v
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import TempCase, make_mp3  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.audio import tempo_tags as tt  # noqa: E402


class DailyMixTempo(TempCase):
    def setUp(self):
        super().setUp()
        self.nav = Path(self.t("nav"))
        (self.nav / "digest").mkdir(parents=True)
        self.music = Path(self.t("music"))
        self.lib = self.music / "library"
        main = self.lib / "FULL PLAYLIST V2"
        main.mkdir(parents=True)
        for i in range(30):
            p = make_mp3(str(main / ("song%07d.mp3" % i)), {"TIT2": "Song %d" % i})
            tt.write_genres(p, ["Phonk", "Slowed"] if i < 15 else ["Phonk"])
        self.cfg = Path(self.t("config.json"))

    def run_mixes(self, tempo_cfg, pref=None):
        cfg = {"nav": str(self.nav), "music": str(self.music), "library": str(self.lib), "nd_data": self.t("nd"),
               "mixes": {"genre_mixes": [{"name": "Daily - Phonk", "genres": ["Phonk"], "count": 40}]},
               "tempo_tags": tempo_cfg}
        self.cfg.write_text(json.dumps(cfg), encoding="utf-8")
        prefs = self.nav / "digest" / "listener-prefs.json"
        if pref:
            prefs.write_text(json.dumps({"tempo_in_mixes": pref}), encoding="utf-8")
        elif prefs.exists():
            prefs.unlink()
        env = dict(os.environ, SONO_CONFIG=str(self.cfg), SONO_NAV=str(self.nav), SONO_MUSIC=str(self.music),
                   SONO_LIB=str(self.lib), DISCOVERY="0", PYTHONPATH=str(ROOT))
        r = subprocess.run([sys.executable, "-m", "sonomill.mixes.daily", "--library", str(self.lib),
                            "--state", self.t("state.json"), "--cache", self.t("cache.json"), "--audio", self.t("none.jsonl"),
                            "--no-nsp", "--today", "2026-12-10"], env=env, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        m3u = self.lib / "Daily - Phonk.m3u8"
        lines = [l for l in m3u.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
        os.remove(m3u)
        os.remove(self.t("state.json"))
        return {int(Path(l).stem[4:]) for l in lines}

    def test_mixed_none_and_fewer(self):
        got = self.run_mixes({})
        self.assertEqual(len(got), 30)
        got = self.run_mixes({"mixes": "mixed"}, pref="none")
        self.assertEqual(got, set(range(15, 30)))
        got = self.run_mixes({"mixes": "fewer"})
        self.assertEqual(len([i for i in got if i < 15]), 5)      # 15 untagged * 0.25 / 0.75
        got = self.run_mixes({"mixes": "none", "enabled": False})
        self.assertEqual(len(got), 30)                             # switch off: as before


if __name__ == "__main__":
    unittest.main()
