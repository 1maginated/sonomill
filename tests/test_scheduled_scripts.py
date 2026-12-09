r"""Scripts the scheduler ran on the owner's server but that were missing from the repo until 9 Dec 2026:
nowplaying-capture.py, replaygain-scan.py, speed-tiers.py (lyrics-sync.py has its own test file).
Nothing here calls docker, ffmpeg or the network, and nothing touches a real library."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402

NP = load_script("nowplaying-capture.py", "nowplaying_capture_under_test")
RG = load_script("replaygain-scan.py", "replaygain_scan_under_test")
ST = load_script("speed-tiers.py", "speed_tiers_under_test")

NOW_LINE = ('time="2026-11-15T04:27:00Z" level=info msg="Now Playing" artist="A \\"B\\"" player="AmpSonic" '
            'requestId=x title="Song" user=milo')
STREAM_LINE = 'time="2026-11-15T04:27:01Z" level=info msg="Streaming file" title="Song" artist=A user=milo requestId=abc'


class NowPlayingTest(unittest.TestCase):
    def test_parse_now_playing_and_stream_lines(self):
        r = NP.parse_line(NOW_LINE)
        self.assertEqual((r["artist"], r["title"], r["user"], r["player"]), ('A "B"', "Song", "milo", "AmpSonic"))
        self.assertIsNone(NP.parse_line('time="2026-11-15T04:27:00Z" msg="Scanner" title=x'))
        s = NP.parse_stream(STREAM_LINE)
        self.assertEqual((s["title"], s["req"]), ("Song", "abc"))

    def test_from_file_saves_each_start_once(self):
        tmp = Path(tempfile.mkdtemp())
        log = tmp / "nd.log"
        log.write_text(NOW_LINE + "\n" + STREAM_LINE + "\n" + NOW_LINE + "\n", encoding="utf-8")
        with mock.patch.object(NP, "OUT", tmp / "np.jsonl"), mock.patch.object(NP, "STREAMS", tmp / "st.jsonl"):
            NP.main(["--from-file", str(log)])
            NP.main(["--from-file", str(log)])
            self.assertEqual(len((tmp / "np.jsonl").read_text().splitlines()), 1)
            self.assertEqual(len((tmp / "st.jsonl").read_text().splitlines()), 1)

    def test_no_docker_command_is_not_a_failure(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(NP, "OUT", tmp / "np.jsonl"), mock.patch.object(NP, "STREAMS", tmp / "st.jsonl"), \
                mock.patch.object(NP.shutil, "which", return_value=None):
            self.assertEqual(NP.main([]), 0)
        self.assertFalse((tmp / "np.jsonl").exists())


SUMMARY = """[Parsed_ebur128_0 @ 0x1] Summary:

  Integrated loudness:
    I:         -9.4 LUFS
    Threshold: -19.6 LUFS

  Loudness range:
    LRA:         5.1 LU

  True peak:
    Peak:        1.2 dBFS
"""


class ReplayGainTest(unittest.TestCase):
    def test_parse_ffmpeg_summary(self):
        m, why = RG.parse_summary("noise\n" + SUMMARY)
        self.assertEqual((m["lufs"], m["lra"], m["tp_db"], why), (-9.4, 5.1, 1.2, ""))
        self.assertEqual(RG.parse_summary("Summary:\n I: -inf LUFS")[1], "silent")
        self.assertEqual(RG.parse_summary("garbage")[1], "unreadable")

    def test_gain_never_boosts_past_zero_peak(self):
        self.assertEqual(RG.gain_for({"lufs": -9.4, "tp_db": 1.2}), -8.6)
        self.assertEqual(RG.gain_for({"lufs": -24.0, "tp_db": -2.0}), 2.0)
        self.assertEqual(RG.gain_for({"lufs": -12.0, "tp_db": -1.0}, gym=True), 1.0)

    def test_fresh_install_has_no_genre_results(self):
        with mock.patch.object(RG, "RESULTS", Path(tempfile.mkdtemp()) / "none.jsonl"):
            self.assertEqual(RG.load_gym(), set())

    @unittest.skipIf(os.name == "nt", "the Linux path")
    def test_ffmpeg_runs_at_low_priority_without_windows_flags(self):
        kw = RG._low_priority()
        self.assertNotIn("creationflags", kw)    # non-zero creationflags raise ValueError off Windows
        self.assertTrue(callable(kw["preexec_fn"]))

    def test_no_hard_coded_server_paths(self):
        src = (Path(RG.__file__)).read_text(encoding="utf-8")
        for p in ("D:\\\\Music", "C:\\\\navidrome", "D:\\\\navidrome-ai", r"D:\Music", r"C:\navidrome"):
            self.assertNotIn(p, src)


class SpeedTiersTest(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(ST.label_of("Song (Super Slowed + Reverb)"), "super slowed")
        self.assertEqual(ST.label_of("Song (sped up)"), "sped up")
        self.assertEqual(ST.label_of("Song - nightcore"), "nightcore")
        self.assertEqual(ST.label_of("Song"), "?")

    def test_tiers_cut_at_widest_gaps(self):
        vals = [0.70, 0.71, 0.72, 0.73, 0.74, 0.85, 0.86, 0.87, 0.88, 0.89]
        self.assertEqual(ST.tiers(vals, 0.03, 5), [0.795])
        self.assertEqual(ST.tiers(vals[:6], 0.03, 5), [])

    def test_no_database_yet_is_fine(self):
        out = Path(tempfile.mkdtemp())
        self.assertEqual(ST.main(["--db", str(out / "none.db"), "--out", str(out)]), 0)

    def test_report_only_writes_summary(self):
        out = Path(tempfile.mkdtemp())
        recs = [{"edit_id": str(i), "orig_id": "o%d" % i, "edit": "S %d slowed" % i, "edit_artist": "A", "orig": "S", "orig_artist": "A",
                 "label": "slowed", "factor": 0.8 + i / 100, "mode": "resample", "score": 0.9, "margin": 0.2, "match": True}
                for i in range(6)]
        (out / "speed-tiers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
        self.assertEqual(ST.main(["--report-only", "--out", str(out)]), 0)
        md = (out / "speed-tiers.md").read_text(encoding="utf-8")
        self.assertIn("| slowed | 6 |", md)
        self.assertEqual(len((out / "speed-tiers.tsv").read_text(encoding="utf-8").splitlines()), 7)


if __name__ == "__main__":
    unittest.main()
