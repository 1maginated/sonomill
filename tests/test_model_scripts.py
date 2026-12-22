r"""localmodels.py, model-compare.py and embed-compare.py (9 Dec 2026): the three model scripts that embed-songs.py,
embed-opening.py, genre-tagger.py and run-model-compare.ps1 load, which lived only on the original server until now.

Every test runs on made-up data in a temporary folder: no LM Studio, no `lms`, no torch, no real library.
"""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import REPO, load_script  # noqa: E402

import sonopaths  # noqa: E402

FILES = ("sonomill/models/local.py", "sonomill/models/compare.py", "sonomill/audio/embed_compare.py")   # 19 Dec 2026: the first two moved


class InstallAgnostic(unittest.TestCase):
    """The scripts are in the repo and name no machine, folder, model choice or key of the original server."""

    def test_files_exist(self):
        for f in FILES:
            self.assertTrue(os.path.isfile(os.path.join(REPO, f)), f)

    def test_no_owner_paths_or_addresses(self):
        bad = ("C:\\navidrome", "D:\\Music", "D:\\navidrome-ai", "D:\\NavidromeData", "freellm.key", "100.73.", "pizza",
               "WinGet\\Packages")
        for f in FILES:
            text = Path(REPO, f).read_text(encoding="utf-8")
            for b in bad:
                self.assertNotIn(b.lower(), text.lower(), "%s names %r" % (f, b))


class LocalModelRoles(unittest.TestCase):
    def setUp(self):
        self.lm = load_script("sonomill/models/local.py", "localmodels_roles_test")

    def test_repo_defaults_are_the_small_cpu_models(self):
        r = self.lm.roles({})
        self.assertEqual(r["SMALL"], "qwen/qwen3.5-4b")
        self.assertEqual(r["TAGGER"], r["SMALL"])        # INSTALL.md: genre tagging with Qwen3.5 4B is the repo default
        self.assertEqual(r["BIG"], "")                   # no large model unless the installer names one
        self.assertEqual(r["LAPTOP_BIG"], "")

    def test_config_block_overrides_each_role(self):
        r = self.lm.roles({"local_models": {"big": "my-35b", "tagger": "my-35b", "artist": "my-27b", "laptop_big": "lap"}})
        self.assertEqual((r["BIG"], r["TAGGER"], r["ARTIST"], r["LAPTOP_BIG"]), ("my-35b", "my-35b", "my-27b", "lap"))
        self.assertEqual(r["SMALL"], "qwen/qwen3.5-4b")

    def test_tagger_follows_big_only_when_set(self):
        self.assertEqual(self.lm.roles({"local_models": {"big": "b"}})["TAGGER"], "qwen/qwen3.5-4b")

    def test_env_wins_over_config(self):
        os.environ["SONO_MODEL_TAGGER"] = "env-model"
        try:
            self.assertEqual(self.lm.roles({"local_models": {"tagger": "cfg"}})["TAGGER"], "env-model")
        finally:
            del os.environ["SONO_MODEL_TAGGER"]

    def test_bad_block_falls_back_to_defaults(self):
        self.assertEqual(self.lm.roles({"local_models": "nonsense"})["TAGGER"], "qwen/qwen3.5-4b")

    def test_module_constants_exist_for_genre_tagger(self):
        self.assertTrue(self.lm.TAGGER)
        self.assertEqual(self.lm.DENSE27, self.lm.ARTIST)   # the server's older name keeps working


class LocalModelCheck(unittest.TestCase):
    def setUp(self):
        self.lm = load_script("sonomill/models/local.py", "localmodels_check_test")
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_lms_json_marks_device(self):
        out = self.lm.parse_lms(json.dumps([{"modelKey": "a"}, {"modelKey": "b", "deviceIdentifier": "lap1"},
                                            {"modelKey": "a", "deviceIdentifier": "lap1"}]))
        self.assertEqual(out, {"a": {"local", "laptop"}, "b": {"laptop"}})

    def test_server_id_found_only_on_laptop_is_a_miss(self):
        roles = {"TAGGER": "x", "SMALL": "y"}
        rows = self.lm.check(have={"x": {"laptop"}, "y": {"local"}}, roles=roles, root=self.tmp)
        by = {r["where"]: r for r in rows}
        self.assertFalse(by["role TAGGER"]["ok"])
        self.assertTrue(by["role SMALL"]["ok"])

    def test_empty_roles_are_not_checked(self):
        rows = self.lm.check(have={}, roles={"BIG": "", "SMALL": "y"}, root=self.tmp)
        self.assertEqual([r["where"] for r in rows], ["role SMALL"])

    def test_laptop_rows_skipped_when_no_laptop_is_linked(self):
        rows = self.lm.check(have={"y": {"local"}}, roles={"SMALL": "y", "LAPTOP_BIG": "lap"}, root=self.tmp)
        lap = [r for r in rows if r["where"] == "role LAPTOP_BIG"][0]
        self.assertIsNone(lap["ok"])
        self.assertEqual(self.lm.exit_code(rows), 0)

    def test_laptop_role_must_be_on_the_laptop_when_linked(self):
        rows = self.lm.check(have={"lap": {"local"}, "other": {"laptop"}}, roles={"LAPTOP_BIG": "lap"}, root=self.tmp)
        self.assertFalse(rows[0]["ok"])
        self.assertEqual(self.lm.exit_code(rows), 1)

    def test_http_list_without_device_info_counts_anywhere(self):
        rows = self.lm.check(have={"x": {"any"}}, roles={"TAGGER": "x"}, root=self.tmp)
        self.assertTrue(rows[0]["ok"])

    def test_scan_reads_quoted_ids_and_skips_comments_and_external_providers(self):
        (self.tmp / "sonomill" / "discovery").mkdir(parents=True)
        (self.tmp / "sonomill" / "discovery" / "curator.py").write_text(
            'MODEL = "qwen/qwen3.5-9b"\n'
            '# MODEL = "qwen/old-commented"\n'
            'CHAIN = [("local", "qwen3.6-x"), ("freellm", "qwen3.8-27b")]\n'
            'GEM = "gemini-flash"  # gemini goes to Google\n', encoding="utf-8")
        ids = [(r["id"], r["where"]) for r in self.lm.scan(self.tmp)]
        self.assertEqual(ids, [("qwen/qwen3.5-9b", "line 1"), ("qwen3.6-x", "line 3")])

    def test_scan_reads_agent_presets(self):
        (self.tmp / "dashboard").mkdir()
        (self.tmp / "dashboard" / "agent-presets.json").write_text(json.dumps({"tasks": [
            {"id": "laptop", "backend": "laptop", "models": ["lap-a"]},
            {"id": "cloud", "backend": "freellm", "models": ["ext"]}]}), encoding="utf-8")
        rows = self.lm.scan(self.tmp)
        self.assertEqual([(r["id"], r["where"]) for r in rows], [("lap-a", "preset laptop")])

    def test_available_falls_back_to_http_when_lms_is_missing(self):
        got = self.lm.available(lms_exe=str(self.tmp / "no-such-lms"), http_get=lambda url: {"data": [{"id": "m1"}]})
        self.assertEqual(got, {"m1": {"any"}})

    def test_available_returns_none_when_nothing_answers(self):
        def boom(url):
            raise OSError("refused")
        self.assertIsNone(self.lm.available(lms_exe=str(self.tmp / "no-such-lms"), http_get=boom))


class GenreTaggerUsesTagger(unittest.TestCase):
    def test_pick_model_prefers_localmodels_tagger(self):
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_pick_model_test")
        from sonomill.models import local as localmodels
        calls = []

        def fake(url, body=None, headers=None, timeout=1800):
            calls.append(url)
            return {"data": [{"id": "some-27b"}, {"id": localmodels.TAGGER}]}
        gt.http_json = fake
        self.assertEqual(gt.pick_model("http://127.0.0.1:1234/v1"), localmodels.TAGGER)


class _FakeTagger:
    """Stands in for genre-tagger.py in model-compare tests."""
    import re as _re
    PLACEHOLDER_NAME = _re.compile(r"^(unknown|n/?a)?$", _re.I)

    @staticmethod
    def read_tags(path):
        return {"title": Path(path).stem.upper(), "artist": "chan"}


class ModelCompare(unittest.TestCase):
    def setUp(self):
        self.mc = load_script("sonomill/models/compare.py", "model_compare_test")
        self.tmp = Path(tempfile.mkdtemp())
        self.mc.OUT = self.tmp / "model-compare"
        self.mc.RES = self.mc.OUT / "results.jsonl"
        self.mc.OUT.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults_come_from_config(self):
        self.assertEqual(self.mc.default_url(), sonopaths.LLM_BASE or "http://localhost:1234/v1")
        self.assertEqual(self.mc.DEFAULT_MUSIC, str(sonopaths.LIB))
        self.assertEqual(self.mc.OUT_DEFAULT, sonopaths.NAV / "model-compare")

    def test_pick_sample_strata(self):
        prod = {}
        for k in range(30):
            prod["b%d" % k] = {"score": 0.6, "llm": {"recognised": True, "artist": "A"}}
            prod["u%d" % k] = {"score": 0.1, "llm": {"recognised": False, "artist": "A"}}
            prod["r%d" % k] = {"score": 0.9, "llm": {"recognised": True, "artist": "A"}}
        prod["seed1"] = {"score": 0.6, "seed": True, "llm": {"recognised": True, "artist": "A"}}
        files = {v: Path(v + ".mp3") for v in prod}
        s = self.mc.pick_sample(_FakeTagger, files, prod, 9, 7)
        self.assertEqual(s["n"], 9)
        self.assertNotIn("seed1", s["ids"])
        self.assertEqual(sorted(s["strata"].values()).count("borderline"), 3)
        self.assertEqual(sorted(s["strata"].values()).count("unrecognised"), 3)
        self.assertEqual(s, self.mc.pick_sample(_FakeTagger, files, prod, 9, 7))   # same seed, same sample

    def test_report_compares_models(self):
        llm = lambda g, gym: {"genres": [g], "gym": gym, "confidence": 80, "recognised": True, "artist": "A", "title": "T"}
        prod = {"s1": {"llm": llm("Rock", 80)}, "s2": {"llm": llm("Pop", 20)}}
        with open(self.mc.RES, "w", encoding="utf-8") as f:
            for vid, g, gym in (("s1", "Rock", 75), ("s2", "Jazz", 30)):
                f.write(json.dumps({"model": "m1", "id": vid, "llm": llm(g, gym), "secs": 2.0, "warmup": False,
                                    "tokens_out": 100}) + "\n")
        files = {"s1": self.tmp / "s1.mp3", "s2": self.tmp / "s2.mp3"}
        self.mc.report(_FakeTagger, files, prod, ["s1", "s2"], {"s1": "random"})
        text = (self.mc.OUT / "report.md").read_text(encoding="utf-8")
        self.assertIn("| m1 | 2/2 |", text)
        self.assertIn("| stored(prod) | m1 | 2 | 50% |", text)
        tsv = (self.mc.OUT / "sidebyside.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(tsv), 3)

    def test_key_only_from_env_file(self):
        keyf = self.tmp / "k.txt"
        keyf.write_text(" secret \n", encoding="utf-8")
        self.assertEqual(self.mc.read_key({"LLM_KEY_FILE": str(keyf)}), "secret")
        self.assertEqual(self.mc.read_key({}), "")


class EmbedCompare(unittest.TestCase):
    def setUp(self):
        self.ec = load_script("sonomill/audio/embed_compare.py", "embed_compare_test")
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_folders_match_embed_songs(self):
        es = load_script("sonomill/audio/embed_songs.py", "embed_songs_paths_test")
        self.assertEqual(self.ec.CACHE, es.CACHE)        # embed-songs seeds its full cache from this sample cache
        self.assertEqual(self.ec.LIB, es.LIB)
        self.assertEqual(self.ec.OUT, sonopaths.NAV / "embed-compare")

    def test_windows_pads_short_clips(self):
        ws = self.ec.windows(np.ones(10, dtype=np.float32), 10, 3, 2)
        self.assertEqual(len(ws), 1)
        self.assertEqual(len(ws[0]), 20)

    def test_windows_spread_over_long_clips(self):
        y = np.arange(100, dtype=np.float32)
        ws = self.ec.windows(y, 10, 3, 2)
        self.assertEqual([int(w[0]) for w in ws], [0, 40, 80])
        self.assertTrue(all(len(w) == 20 for w in ws))

    def test_api_used_by_embed_songs(self):
        for name in ("load_clip", "windows", "FFMPEG"):
            self.assertTrue(hasattr(self.ec, name), name)

    def test_pick_sample_spreads_genres(self):
        lib = self.tmp / "lib"
        lib.mkdir()
        res, meta, audio = [], [], []
        for g in ("Rock", "Pop", "Jazz"):
            for k in range(4):
                i = "%s%d" % (g, k)
                (lib / (i + ".mp3")).write_bytes(b"")
                res.append({"id": i, "genres": [g]})
                meta.append({"id": i, "title": "T " + i})
                audio.append({"id": i, "ok": k != 3})
        for name, rows in (("res", res), ("meta", meta), ("audio", audio)):
            (self.tmp / (name + ".jsonl")).write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        self.ec.LIB, self.ec.RESULTS = lib, self.tmp / "res.jsonl"
        self.ec.META, self.ec.AUDIO = self.tmp / "meta.jsonl", self.tmp / "audio.jsonl"
        picked, queries, *_ = self.ec.pick_sample(6, 3, 7)
        self.assertEqual(len(picked), 6)
        self.assertFalse(any(p.endswith("3") for p in picked))      # audio analysis failed for those
        self.assertEqual(sorted(q.rstrip("0123456789") for q in queries), ["Jazz", "Pop", "Rock"])

    def test_playlist_entry_is_relative_to_library(self):
        self.ec.LIBROOT = self.tmp
        self.ec.LIB = self.tmp / "Some Folder"
        self.assertEqual(self.ec.playlist_entry("abc"), "Some Folder/abc.mp3")


if __name__ == "__main__":
    unittest.main()
