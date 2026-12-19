r"""Scripts the scheduler ran on the owner's server but that were missing from the repo until 9 Dec 2026:
nowplaying-capture.py, replaygain-scan.py, speed-tiers.py (lyrics-sync.py has its own test file).
Nothing here calls docker, ffmpeg or the network, and nothing touches a real library."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script, REPO as REPO_DIR  # noqa: E402

NP = load_script("sonomill/listening/nowplaying_capture.py", "nowplaying_capture_under_test")
RG = load_script("sonomill/audio/replaygain_scan.py", "replaygain_scan_under_test")
ST = load_script("sonomill/audio/speed_tiers.py", "speed_tiers_under_test")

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

    def test_nightly_runs_repair_then_apply(self):
        """17 Dec 2026 digest log: --nightly stopped with "'str' object has no attribute 'exists'" because REPAIR became a
        module name when the audio jobs moved (cleanup stage 4). The nightly pass now finds it as a module."""
        self.assertTrue(RG.repair_installed())
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout="repaired 0\n"))
        with mock.patch.object(RG.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                mock.patch.object(RG, "scan") as scan, mock.patch.object(RG, "song_files", return_value=[]), \
                mock.patch.object(RG.subprocess, "run", run), mock.patch.object(RG, "apply", return_value=0) as ap, \
                mock.patch("builtins.print"):
            self.assertEqual(RG.nightly(2), 0)
        scan.assert_called_once_with([], 2)
        self.assertEqual(run.call_args.args[0][1:], ["-m", RG.REPAIR])
        ap.assert_called_once()

    def test_nightly_skips_repair_when_it_is_not_installed(self):
        with mock.patch.object(RG.shutil, "which", return_value="/usr/bin/ffmpeg"), \
                mock.patch.object(RG, "REPAIR", "sonomill.audio.not_here"), mock.patch.object(RG, "scan"), \
                mock.patch.object(RG, "song_files", return_value=[]), mock.patch.object(RG.subprocess, "run") as run, \
                mock.patch.object(RG, "apply", return_value=0), mock.patch("builtins.print"):
            self.assertEqual(RG.nightly(2), 0)
        run.assert_not_called()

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


def _have(*mods):
    import importlib.util as u, shutil
    return shutil.which("ffmpeg") and all(u.find_spec(m) for m in mods)


@unittest.skipUnless(_have("numpy", "scipy"), "needs ffmpeg, numpy and scipy")
class SpeedMatchTest(unittest.TestCase):
    def test_measures_a_resampled_copy(self):
        import subprocess
        SM = load_script("sonomill/audio/speed_match.py", "speed_match_under_test")
        tmp = Path(tempfile.mkdtemp())
        o, e = str(tmp / "o.wav"), str(tmp / "e.wav")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "sine=frequency=220:duration=40,aeval=val(0)*(0.5+0.5*sin(2*PI*1.3*t))", "-ar", "44100", o], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", o, "-af", "asetrate=35280,aresample=44100", e], check=True)
        m = SM.measure(e, o, modes=("resample",), min_overlap=10)
        self.assertAlmostEqual(m["factor"], 0.80, delta=0.01)
        self.assertEqual(m["tier_hint"], "slowed, strong")


class ArtistStepsTest(unittest.TestCase):
    """artist-new.py and artist-evidence.py on a fresh install: nothing signed off, no caches yet."""

    def test_artist_new_waits_for_sign_off(self):
        AN = load_script("sonomill/tags/artist_new.py", "artist_new_under_test")
        with mock.patch.object(AN, "APPROVED", str(Path(tempfile.mkdtemp()) / "none.json")), \
                mock.patch.object(AN, "run", side_effect=AssertionError("must not run anything")):
            self.assertEqual(AN.main(), 0)

    def test_shipped_tiers_are_the_safe_default(self):
        rows = [l.strip() for l in (Path(REPO_DIR) / "artist-write-tiers.default.txt").read_text(encoding="utf-8-sig").splitlines()
                if l.strip() and not l.startswith("#")]
        self.assertEqual(rows, ["evidence:verified"])

    def test_own_tiers_file_wins_over_the_shipped_default(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("sonopaths.NAV", Path(d)):
                AN = load_script("sonomill/tags/artist_new.py", "artist_new_tiers_default")
                self.assertEqual(Path(AN.TIERF), Path(REPO_DIR) / "artist-write-tiers.default.txt")
                (Path(d) / "artist-write-tiers.txt").write_text("\ufeff# mine\nweb:likely2\n", encoding="utf-8")
                AN = load_script("sonomill/tags/artist_new.py", "artist_new_tiers_own")
                self.assertEqual(Path(AN.TIERF), Path(d) / "artist-write-tiers.txt")

    @unittest.skipUnless(_have("mutagen"), "needs mutagen")
    def test_evidence_on_fresh_install(self):
        from _fixtures import make_mp3
        tmp = Path(tempfile.mkdtemp())
        lib = tmp / "lib"
        lib.mkdir()
        make_mp3(str(lib / "aaaaaaaaaaa.mp3"), {"TIT2": "Some Artist - Song", "TPE1": "Some Artist - Topic"})
        env = {"ARTIST_EVIDENCE_OUTDIR": str(tmp)}
        with mock.patch.dict(os.environ, env):
            AE = load_script("sonomill/tags/artist_evidence.py", "artist_evidence_under_test")
        for name in ("META", "RESULTS", "AI_REVIEW", "AI_MATCH", "NAMES"):
            setattr(AE, name, tmp / getattr(AE, name).name)
        AE.LIB = lib
        self.assertEqual(AE.main(), 0)
        rec = json.loads((tmp / "artist-evidence.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((rec["tier"], rec["primary"]), ("verified", "Some Artist"))
        AE.LIB = tmp / "empty"
        AE.LIB.mkdir()
        self.assertEqual(AE.main(), 0)

    def test_protected_names_are_not_split(self):
        AE = load_script("sonomill/tags/artist_evidence.py", "artist_evidence_split")
        self.assertEqual(AE.split_names("Tyler, The Creator & Kali Uchis", AE.STARTER_PROTECTED), ["Tyler, The Creator", "Kali Uchis"])


class RepairTest(unittest.TestCase):
    def test_download_uses_the_cookie_setting(self):
        RB = load_script("sonomill/audio/repair_bad_audio.py", "repair_bad_audio_under_test")
        with mock.patch.object(RB.sonopaths, "ytdlp_cookie_args", return_value=[]):
            cmd = RB.download_cmd("aaaaaaaaaaa", Path("tmp"))
        self.assertNotIn("--cookies-from-browser", cmd)
        with mock.patch.object(RB.sonopaths, "ytdlp_cookie_args", return_value=["--cookies", "c.txt"]):
            self.assertIn("c.txt", RB.download_cmd("aaaaaaaaaaa", Path("tmp")))

    def test_no_hard_coded_server_paths(self):
        for f in ("sonomill/audio/repair_bad_audio.py", "sonomill/tags/artist_evidence.py", "sonomill/tags/artist_new.py", "sonomill/audio/speed_tiers.py", "sonomill/listening/nowplaying_capture.py", "sonomill/lyrics/sync.py"):
            src = (Path(REPO_DIR) / f).read_text(encoding="utf-8")
            for p in (r"D:\Music", r"C:\navidrome", r"D:\NavidromeData"):
                self.assertNotIn(p, src, f)


if __name__ == "__main__":
    unittest.main()
