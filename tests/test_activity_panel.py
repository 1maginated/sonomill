r"""Library > Activity tags (9 Dec 2026, roadmap item 12): the Admin panel that edits config.json "activity_tags".
Runs in a temp folder; the real config.json, Navidrome database and library are never read.
    python -m unittest tests.test_activity_panel -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_spec = importlib.util.spec_from_file_location("panel_activity_test", ROOT / "dashboard" / "panels" / "activity.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class _Confirm(Exception):
    pass


class Ctx:
    def __init__(self, proxied=False):
        self.proxied = proxied
        self.logs = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, m):
        self.logs.append(m)


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.cfg = self.dir / "config.json"
        self.cfg.write_text(json.dumps({"other": {"keep": 1}, "activity_tags": [
            {"name": "Gym", "energy": "high", "mix": True, "count": 40},
            {"name": "Study", "source": {"playlist": "Study", "ids_file": "C:\\private\\ids.txt"}}]}), encoding="utf-8")
        self.patches = [mock.patch.object(P, "_cfg_path", return_value=self.cfg),
                        mock.patch.object(P, "_folder", return_value=self.dir / "activity"),
                        mock.patch.object(P, "_playlists", return_value=[{"name": "Study", "songs": 12}]),
                        mock.patch.object(P, "_songs_by_id", side_effect=lambda ids: {i: {"title": "T " + i, "artist": "A"} for i in ids}),
                        mock.patch.object(P, "_library_counts", return_value=({"gym": 470, "study": 30}, 1000))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def cfgj(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))


class ListView(_Tmp):
    def test_rows_counts_and_gym_builtin(self):
        code, d = P.act("list", {}, Ctx())
        self.assertEqual(code, 200)
        gym, study = d["tags"]
        self.assertTrue(gym["gym_builtin"])
        self.assertFalse(gym["learns"])
        self.assertEqual(gym["songs"], 470)
        self.assertTrue(study["learns"])
        self.assertEqual(study["playlist"], "Study")
        self.assertEqual(d["library"], 1000)
        self.assertEqual(d["limits"]["min_examples"], 8)

    def test_owner_sees_the_ids_file_an_admin_does_not(self):
        study = P.act("list", {}, Ctx())[1]["tags"][1]
        self.assertEqual(study["ids_file"], "C:\\private\\ids.txt")
        study = P.act("list", {}, Ctx(proxied=True))[1]["tags"][1]
        self.assertNotIn("ids_file", study)
        self.assertTrue(study["has_ids_file"])

    def test_reports_attach_to_their_tag(self):
        (self.dir / "activity").mkdir()
        (self.dir / "activity" / "last-run.json").write_text(json.dumps(
            {"time": 100, "applied": True, "library": 1000, "tags": [{"name": "Study", "examples": 12, "expanded": 40, "add": 3, "remove": 0}]}))
        d = P.act("list", {}, Ctx())[1]
        self.assertEqual(d["tags"][1]["last"]["expanded"], 40)
        self.assertEqual(d["last_run"]["time"], 100)


class Save(_Tmp):
    def test_add_with_seeds_keeps_everything_else(self):
        code, r = P.act("save", {"name": "Run", "energy": "high", "mix": True, "seeds": ["a1", "b2", "a1"], "playlist": ""}, Ctx())
        self.assertEqual(code, 200, r)
        cfg = self.cfgj()
        self.assertEqual(cfg["other"], {"keep": 1})
        run = cfg["activity_tags"][2]
        self.assertEqual(run["source"], {"seeds": ["a1", "b2"]})
        self.assertEqual(run["energy"], "high")

    def test_admin_edit_keeps_the_owners_ids_file_and_other_keys(self):
        code, r = P.act("save", {"original": "Study", "name": "Study", "energy": "low", "playlist": "Focus", "seeds": [],
                                 "threshold": "0.6", "max_share": 0.1}, Ctx(proxied=True))
        self.assertEqual(code, 200, r)
        study = self.cfgj()["activity_tags"][1]
        self.assertEqual(study["source"], {"playlist": "Focus", "ids_file": "C:\\private\\ids.txt"})
        self.assertEqual(study["threshold"], 0.6)
        self.assertEqual(study["max_share"], 0.1)
        self.assertEqual(study["energy"], "low")

    def test_rename_and_clashes(self):
        self.assertEqual(P.act("save", {"original": "Study", "name": "gym"}, Ctx())[0], 400)
        self.assertEqual(P.act("save", {"name": "GYM"}, Ctx())[0], 400)
        self.assertEqual(P.act("save", {"original": "Nope", "name": "Nope"}, Ctx())[0], 400)
        self.assertEqual(P.act("save", {"original": "Study", "name": "Focus"}, Ctx())[0], 200)
        self.assertEqual([t["name"] for t in self.cfgj()["activity_tags"]], ["Gym", "Focus"])

    def test_gym_keeps_count_and_stays_builtin_without_a_source(self):
        code, r = P.act("save", {"original": "Gym", "name": "Gym", "energy": "high", "mix": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertIn("built-in", r["message"])
        gym = self.cfgj()["activity_tags"][0]
        self.assertNotIn("source", gym)
        self.assertEqual(gym["count"], 40)

    def test_bad_input_is_refused(self):
        for body in ({"name": "a/b"}, {"name": ""}, {"name": "X", "energy": "loud"}, {"name": "X", "seeds": ["..\\x"]},
                     {"name": "X", "threshold": 2}, {"name": "X", "max_share": "lots"}, {"name": "X", "seeds": ["s%d" % i for i in range(60)]}):
            self.assertEqual(P.act("save", body, Ctx())[0], 400, body)
        self.assertEqual(len(self.cfgj()["activity_tags"]), 2)


class DeleteAndUndo(_Tmp):
    def test_delete_asks_first_then_undo_puts_it_back_in_place(self):
        with self.assertRaises(_Confirm):
            P.act("delete", {"name": "Gym"}, Ctx())
        code, r = P.act("delete", {"name": "Gym", "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual([t["name"] for t in self.cfgj()["activity_tags"]], ["Study"])
        code, r2 = P.act("restore", {"row": r["removed"], "index": r["index"]}, Ctx())
        self.assertEqual(code, 200, r2)
        self.assertEqual(self.cfgj()["activity_tags"][0], {"name": "Gym", "energy": "high", "mix": True, "count": 40})

    def test_admin_never_gets_or_sets_a_server_path(self):
        code, r = P.act("delete", {"name": "Study", "confirmed": True}, Ctx(proxied=True))
        self.assertNotIn("ids_file", r["removed"].get("source", {}))
        bad = {"name": "Evil", "source": {"ids_file": "C:\\Windows\\x.txt"}}
        self.assertEqual(P.act("restore", {"row": bad}, Ctx(proxied=True))[0], 400)

    def test_restore_twice_is_refused(self):
        self.assertEqual(P.act("restore", {"row": {"name": "Gym"}}, Ctx())[0], 400)


class Preview(_Tmp):
    def test_running_marker(self):
        f = self.dir / "activity"
        f.mkdir()
        self.assertFalse(P._preview_running())
        (f / "preview.running").write_text("1")
        self.assertTrue(P._preview_running())
        (f / "preview.json").write_text(json.dumps({"time": 4102444800, "tags": []}))     # a newer report: finished
        self.assertFalse(P._preview_running())

    def test_preview_starts_one_dry_run(self):
        with mock.patch.object(P.subprocess, "Popen") as po:
            code, r = P.act("preview", {}, Ctx())
            self.assertEqual(code, 200)
            args = po.call_args[0][0]
            self.assertEqual(args[1:], ["-m", "sonomill.tags.activity_tags"])
            self.assertNotIn("--apply", args)
            P.act("preview", {}, Ctx())
            self.assertEqual(po.call_count, 1)                                         # already running


class Report(unittest.TestCase):
    def test_write_report_counts_only(self):
        from sonomill.tags import activity_tags as at
        with tempfile.TemporaryDirectory() as td:
            rows = [{"name": "Run", "want": {"a", "b"}, "info": {"examples": 9, "expanded": 1, "tagged": 2}}]
            rep = at.write_report(Path(td) / "preview.json", rows, {"Run": {"add": 2, "remove": 0, "deleted": False},
                                                                    "Old": {"add": 0, "remove": 5, "deleted": True}}, False, 10, True)
            saved = json.loads((Path(td) / "preview.json").read_text())
            self.assertEqual(saved, rep)
            self.assertEqual(saved["tags"][0]["add"], 2)
            self.assertTrue(saved["tags"][1]["deleted"])
            self.assertNotIn("want", json.dumps(saved))


if __name__ == "__main__":
    unittest.main()


class TempoCard(_Tmp):
    """Roadmap item 15 (9 Dec 2026): the "Slowed and sped-up versions" card edits config.json "tempo_tags"."""
    def setUp(self):
        super().setUp()
        p = mock.patch.object(P, "_tempo_folder", return_value=self.dir / "tempo")
        p.start()
        self.addCleanup(p.stop)

    def test_view_defaults(self):
        with mock.patch.object(P, "_library_genres", return_value={str(i): ["Pop"] for i in range(1000)}):
            code, d = P.act("tempo", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertTrue(d["settings"]["enabled"])
        self.assertEqual(d["settings"]["mixes"], "mixed")
        self.assertEqual(d["settings"]["names"]["slowed"], "Slowed")
        self.assertEqual(set(d["counts"]), {"Slowed", "Sped Up", "Nightcore"})
        self.assertEqual(d["library"], 1000)
        self.assertIsNone(d["last_run"])
        self.assertFalse(d["can_undo"])

    def test_the_switch_alone_keeps_the_options(self):
        P.act("tempo_save", {"mixes": "none", "own_mix": True}, Ctx())
        code, d = P.act("tempo_save", {"enabled": False}, Ctx())
        st = d["settings"]
        self.assertEqual((code, st["enabled"], st["mixes"], st["own_mix"]), (200, False, "none", True))

    def test_the_card_is_on_tagging(self):
        js = ROOT / "dashboard/static/app/js/pages"
        self.assertIn("mountTempo(root)", (js / "library.js").read_text(encoding="utf-8"))
        self.assertNotIn("tempotags.js", (js / "activitytags.js").read_text(encoding="utf-8"))

    def test_save_keeps_other_config_and_validates(self):
        code, d = P.act("tempo_save", {"enabled": True, "mixes": "fewer", "fewer_share": 0.3, "own_mix": True, "title_only": False, "tiers": False,
                                       "names": {"slowed": "Slowed", "sped": "Sped Up", "nightcore": "Nightcore"}}, Ctx())
        self.assertEqual(code, 200, d)
        cfg = self.cfgj()
        self.assertEqual(cfg["other"], {"keep": 1})
        self.assertEqual(cfg["tempo_tags"]["mixes"], "fewer")
        self.assertEqual(cfg["tempo_tags"]["fewer_share"], 0.3)
        self.assertTrue(cfg["tempo_tags"]["own_mix"])
        self.assertFalse(cfg["tempo_tags"]["title_only"])
        self.assertFalse(cfg["tempo_tags"]["tiers"])
        self.assertEqual(len(cfg["activity_tags"]), 2)
        for bad in ({"mixes": "lots"}, {"fewer_share": 2}, {"names": {"slowed": "a/b"}}, {"names": {"slowed": "Gym"}},
                    {"names": {"slowed": "Same", "sped": "same"}}):
            code, d = P.act("tempo_save", bad, Ctx())
            self.assertEqual(code, 400, bad)
        self.assertEqual(self.cfgj()["tempo_tags"]["mixes"], "fewer")

    def test_undo_needs_confirm_and_turns_switch_off(self):
        (self.dir / "tempo").mkdir()
        (self.dir / "tempo" / "changes.jsonl").write_text('{"id": "x"}\n', encoding="utf-8")
        self.assertTrue(P.act("tempo", {}, Ctx())[1]["can_undo"])
        with self.assertRaises(_Confirm):
            P.act("tempo_undo", {}, Ctx())
        with mock.patch.object(P, "_start_tempo") as st:
            code, d = P.act("tempo_undo", {"confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        st.assert_called_once_with("--undo")
        self.assertFalse(self.cfgj()["tempo_tags"]["enabled"])

    def test_preview_starts_a_dry_run(self):
        with mock.patch.object(P, "_start_tempo") as st:
            code, d = P.act("tempo_preview", {}, Ctx(proxied=True))
        self.assertEqual(code, 200)
        st.assert_called_once_with()


class TempoCounts(unittest.TestCase):
    """11 Dec 2026: the card showed Slowed 0 while 867 songs carried an older spelling such as "Slowed + Reverb"."""
    GENRES = {"a": ["Slowed + Reverb"], "b": ["Phonk", "slowed"], "c": ["Sped Up"], "d": ["Pop"],
              "e": ["sped-up", "Nightcore"], "f": ["ultra slowed"], "g": []}

    def test_legacy_spellings_count_under_their_family(self):
        from sonomill.audio import tempo_tags
        st = tempo_tags.settings({})
        counts, size = P._tempo_counts(st, tempo_tags.tempo_values(st), self.GENRES)
        self.assertEqual(size, 7)
        self.assertEqual(counts, {"Slowed": 3, "Sped Up": 2, "Nightcore": 0})

    def test_renamed_tags_count_under_the_new_name(self):
        from sonomill.audio import tempo_tags
        st = tempo_tags.settings({"tempo_tags": {"names": {"slowed": "Slowed Down"}}})
        counts, _ = P._tempo_counts(st, tempo_tags.tempo_values(st), {"a": ["Slowed Down"], "b": ["Slowed + Reverb"]})
        self.assertEqual(counts["Slowed Down"], 2)

    def test_view_uses_family_counts(self):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(P, "_tempo_folder", return_value=Path(td)), \
                mock.patch.object(P, "_read_cfg", return_value={}), \
                mock.patch.object(P, "_library_genres", return_value=self.GENRES):
            code, d = P.act("tempo", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(d["counts"], {"Slowed": 3, "Sped Up": 2, "Nightcore": 0})
        self.assertEqual(d["library"], 7)
