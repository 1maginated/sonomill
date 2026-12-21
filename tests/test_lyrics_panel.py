r"""Settings > Lyrics panel (dashboard/panels/lyrics.py, roadmap 16, 9 Dec 2026): every lyrics option editable from the Admin
dashboard, the transcriptions listed, Undo only for unchanged transcriptions. Temporary config, ledger and music folder."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
from sonomill.lyrics import marks as M  # noqa: E402
import sonopaths  # noqa: E402
from panels import lyrics as P  # noqa: E402


class Ctx:
    proxied = False
    is_local = True
    is_tailnet = False

    def __init__(self):
        self.logged = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, msg):
        self.logged.append(msg)


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"library": "x"}), encoding="utf-8")
        self.lib = self.tmp / "lib"
        self.lib.mkdir()
        for target, name, value in ((sonopaths, "CONFIG_FILE", self.cfg), (P, "LEDGER", self.tmp / "ledger.tsv"),
                                    (P, "STATE", self.tmp / "state.tsv"), (P, "SET_ASIDE", self.tmp / "undone")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.led = M.Ledger(self.tmp / "ledger.tsv")

    def transcribed(self, stem):
        (self.lib / (stem + ".mp3")).write_bytes(b"x")
        return M.write_new(self.lib / (stem + ".mp3"), ".lrc", M.render([(1.0, "words")]), self.led, engine="qwen")

    def test_get_offers_every_setting_with_its_rules(self):
        d = P.get()["data"]
        self.assertEqual(d["settings"]["engine"], "qwen")
        keys = [f["key"] for f in d["fields"]]
        self.assertIn("avoid_window", keys)
        self.assertIn("weight", keys)
        engine = next(f for f in d["fields"] if f["key"] == "engine")
        self.assertEqual(engine["choices"], ["qwen", "whisper"])
        self.assertIn("engines", d)
        self.assertIn("venv", d)

    def test_get_lists_transcriptions_newest_first_and_counts_edits(self):
        self.transcribed("a")
        b = self.transcribed("b")
        b.write_text("fixed by a person\n", encoding="utf-8")
        d = P.get()["data"]
        self.assertEqual([r["name"] for r in d["recent"]], ["b.lrc", "a.lrc"])
        self.assertEqual([r["ours"] for r in d["recent"]], [False, True])
        self.assertEqual(d["counts"]["transcribed"], 1)
        self.assertEqual(d["counts"]["edited"], 1)

    # 19 Dec 2026 (owner's notes): the list named songs by file name (a YouTube id) and had no way to read the lyrics
    def test_list_names_the_song_from_its_tags(self):
        a = self.transcribed("dQw4w9WgXcQ")
        with mock.patch("sonomill.tags.formats.supported", return_value=True), \
                mock.patch("sonomill.tags.formats.read", return_value={"title": "Low Tide", "artist": "Mara Vell", "genre": []}):
            row = P.get()["data"]["recent"][0]
        self.assertEqual((row["title"], row["artist"], row["name"]), ("Low Tide", "Mara Vell", "dQw4w9WgXcQ.lrc"))
        with mock.patch("sonomill.tags.formats.read", side_effect=OSError("bad tags")):
            row = P.get()["data"]["recent"][0]
        self.assertEqual((row["title"], row["artist"]), ("", ""))   # the page falls back to the file name
        self.assertTrue(a.exists())

    def test_show_gives_the_words_without_timestamps(self):
        a = self.transcribed("a")
        a.write_text("[ar:Someone]\n[ti:Song]\n[00:01.00]First line\n[00:02.50]<00:02.50>Second <00:03.00>line\n\n[00:05.00]\n",
                     encoding="utf-8")
        self.led.record(a, engine="qwen")
        code, out = P.act("show", {"key": P._key(a)}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(out["lyrics"], "First line\nSecond line")
        self.assertFalse(out["cut"])
        self.assertEqual(P.act("show", {"key": "nope"}, Ctx())[0], 404)

    def test_save_asks_first_then_writes_the_config(self):
        with self.assertRaises(RuntimeError):
            P.act("save", {"changes": {"engine": "whisper"}}, Ctx())
        code, out = P.act("save", {"changes": {"engine": "whisper", "transcribe_on": True}, "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual((raw["lyrics"]["engine"], raw["extras"]["lyrics_transcribe"]), ("whisper", True))

    def test_save_rejects_junk_with_the_reason(self):
        code, out = P.act("save", {"changes": {"budget_s": "lots"}, "confirmed": True}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("number", out["error"])

    def test_save_nothing_changed(self):
        code, out = P.act("save", {"changes": {"engine": "qwen"}}, Ctx())
        self.assertEqual((code, out["message"]), (200, "Nothing changed."))

    def test_undo_removes_one_unchanged_transcription(self):
        a = self.transcribed("a")
        code, _ = P.act("undo", {"key": P._key(a), "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertFalse(a.exists())

    def test_undo_refuses_an_edited_or_unknown_file(self):
        a = self.transcribed("a")
        a.write_text("fixed by a person\n", encoding="utf-8")
        self.assertEqual(P.act("undo", {"key": P._key(a), "confirmed": True}, Ctx())[0], 409)
        other = self.lib / "human.lrc"
        other.write_text("real", encoding="utf-8")
        self.assertEqual(P.act("undo", {"key": P._key(other), "confirmed": True}, Ctx())[0], 404)
        self.assertTrue(other.exists())

    def test_undo_by_key_picks_the_exact_song_of_two_with_one_name(self):
        sub = self.lib / "other"
        sub.mkdir()
        (sub / "a.mp3").write_bytes(b"x")
        human = M.write_new(sub / "a.mp3", ".lrc", M.render([(1.0, "words")]), self.led, engine="qwen")
        human.write_text("fixed by a person\n", encoding="utf-8")
        ours = self.transcribed("a")
        rows = {r["key"]: r for r in P.get()["data"]["recent"]}
        key = next(k for k, r in rows.items() if r["ours"])
        code, _ = P.act("undo", {"key": key, "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertFalse(ours.exists())
        self.assertTrue(human.exists())

    def test_undo_from_the_dashboard_stops_the_song_coming_back(self):
        a = self.transcribed("a")
        key = P.get()["data"]["recent"][0]["key"]
        P.act("undo", {"key": key, "confirmed": True}, Ctx())
        self.assertIn("a.mp3\tremoved", (self.tmp / "state.tsv").read_text(encoding="utf-8"))

    def test_listener_page_admins_may_save(self):
        ctx = Ctx()
        ctx.is_local, ctx.proxied = False, True
        self.assertEqual(P.act("save", {"changes": {"visible_note": False}, "confirmed": True}, ctx)[0], 200)

    def test_callers_outside_the_server_and_tailnet_may_not_change_anything(self):
        ctx = Ctx()
        ctx.is_local = False
        self.assertEqual(P.act("save", {"changes": {"visible_note": False}, "confirmed": True}, ctx)[0], 403)


if __name__ == "__main__":
    unittest.main()
