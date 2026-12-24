"""Long YouTube mixes as their own kind of song (roadmap 48i step 2, 18 Dec 2026). Each listener chooses where video
mixes (mix-detect class "mix", never talk) go: "list" (the default: a "YouTube mixes" list, kept out of the Daily mixes),
"mixed" (the list, and in the Daily mixes too) or "never". Runs the real daily-mixes.py on a temporary library.
    python -m unittest tests.test_video_mixes -v
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import TempCase  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.mixes import video_mixes as mixlist  # noqa: E402

LIST = "YouTube mixes.m3u8"


class Choices(unittest.TestCase):
    def test_choice_and_default(self):
        self.assertEqual(mixlist.video_choice(None), "list")
        self.assertEqual(mixlist.video_choice("mixed"), "mixed")
        self.assertEqual(mixlist.video_choice("weird", {"video_mixes": {"default": "never"}}), "never")
        self.assertEqual(mixlist.video_default({"video_mixes": {"default": "bogus"}}), "list")
        self.assertEqual(mixlist.video_default(None), "list")


class DailyMixesVideo(TempCase):
    def setUp(self):
        super().setUp()
        self.nav = Path(self.t("nav"))
        (self.nav / "digest").mkdir(parents=True)
        self.music = Path(self.t("music"))
        self.lib = self.music / "library"
        main = self.lib / "FULL PLAYLIST V2"
        main.mkdir(parents=True)
        # genres come from daily-mixes.py's own scan cache (same mtime and size = not re-read), so no tag library is needed
        cache = {}
        for i in range(30):
            f = main / ("song%07d.mp3" % i)
            f.write_bytes(b"\0" * (100 + i))
            st = f.stat()
            cache["FULL PLAYLIST V2/" + f.name] = [int(st.st_mtime), st.st_size, ["Phonk"]]
        Path(self.t("cache.json")).write_text(json.dumps(cache), encoding="utf-8")
        # 0-2 are video mixes, 3 is only a likely mix, 4 is a mix that is also talk (talk comes first)
        items = [{"stem": "song%07d" % i, "class": "mix"} for i in (0, 1, 2, 4)] + [{"stem": "song0000003", "class": "likely_mix"}]
        (self.nav / "digest" / "mix-exclude.json").write_text(json.dumps(
            {"stems": sorted(i["stem"] for i in items), "items": items}), encoding="utf-8")
        (self.nav / "digest" / "talk.json").write_text(json.dumps(
            {"items": {"song0000004": {"verdict": "talk"}}}), encoding="utf-8")
        self.cfg = Path(self.t("config.json"))

    def run_mixes(self, pref=None, default=None):
        cfg = {"nav": str(self.nav), "music": str(self.music), "library": str(self.lib), "nd_data": self.t("nd"),
               "mixes": {"genre_mixes": [{"name": "Daily - Phonk", "genres": ["Phonk"], "count": 40}]}}
        if default:
            cfg["video_mixes"] = {"default": default}
        self.cfg.write_text(json.dumps(cfg), encoding="utf-8")
        prefs = self.nav / "digest" / "listener-prefs.json"
        if pref:
            prefs.write_text(json.dumps({"video_mixes": pref}), encoding="utf-8")
        elif prefs.exists():
            prefs.unlink()
        env = dict(os.environ, SONO_CONFIG=str(self.cfg), SONO_NAV=str(self.nav), SONO_MUSIC=str(self.music),
                   SONO_LIB=str(self.lib), DISCOVERY="0",
                   PYTHONPATH=os.pathsep.join([str(ROOT)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])))
        r = subprocess.run([sys.executable, "-m", "sonomill.mixes.daily", "--library", str(self.lib),
                            "--state", self.t("state.json"), "--cache", self.t("cache.json"), "--audio", self.t("none.jsonl"),
                            "--no-nsp", "--today", "2026-12-18"], env=env, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        m3u = self.lib / "Daily - Phonk.m3u8"
        daily = {int(Path(l).stem[4:]) for l in m3u.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")}
        os.remove(m3u)
        os.remove(self.t("state.json"))
        lst = self.lib / LIST
        videos = None
        if lst.exists():
            videos = {int(Path(l).stem[4:]) for l in lst.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")}
        return daily, videos

    def test_default_is_a_list_of_their_own(self):
        daily, videos = self.run_mixes()
        self.assertEqual(videos, {0, 1, 2})                    # not the likely mix, not the talk file
        self.assertEqual(daily, set(range(5, 30)))             # every mix, likely mix and talk stays out of the Daily mix

    def test_mixed_lets_video_mixes_into_the_daily_mixes(self):
        daily, videos = self.run_mixes("mixed")
        self.assertEqual(videos, {0, 1, 2})
        self.assertEqual(daily, {0, 1, 2} | set(range(5, 30)))   # the likely mix and the talk file still stay out

    def test_never_removes_the_list(self):
        self.run_mixes("list")
        self.assertTrue((self.lib / LIST).exists())
        daily, videos = self.run_mixes("never")
        self.assertIsNone(videos)
        self.assertEqual(daily, set(range(5, 30)))

    def test_server_default_applies_until_the_listener_picks(self):
        daily, videos = self.run_mixes(default="never")
        self.assertIsNone(videos)
        daily, videos = self.run_mixes("list", default="never")
        self.assertEqual(videos, {0, 1, 2})


if __name__ == "__main__":
    unittest.main()
