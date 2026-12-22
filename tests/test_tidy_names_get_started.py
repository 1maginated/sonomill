"""Roadmap 48g step 4 (19 Dec 2026): Get started offers Tidy names next to the 48c switch ("Songs you already have").
Off by default: the step only asks for a look when there are songs of the owner's own and the switch lets Sonomill
touch them, and it counts the songs a rename moved (undone renames don't count).
    python -m unittest tests.test_tidy_names_get_started -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.settings import admin_setup as A  # noqa: E402


def step(**f):
    base = {"own_songs": 0, "tag_others_chosen": False, "tag_others": False, "renamed": 0}
    return {s["id"]: s for s in A.evaluate(dict(base, **f), {})}["tidy_names"]


class Step(unittest.TestCase):
    def test_sits_right_after_the_switch_and_links_tidy_names(self):
        ids = [s[0] for s in A.STEPS]
        self.assertEqual(ids.index("tidy_names"), ids.index("own_songs") + 1)
        self.assertEqual(A.KINDS["tidy_names"], A.RECOMMENDED)
        self.assertEqual(next(s for s in A.STEPS if s[0] == "tidy_names")[4], "library/names")

    def test_status(self):
        self.assertEqual(step()["status"], "done")                                  # no songs of their own
        self.assertEqual(step(own_songs=None)["status"], "unknown")
        self.assertEqual(step(own_songs=50)["status"], "done")                      # switch off: nothing to offer
        self.assertIn("switch", step(own_songs=50)["text"])
        s = step(own_songs=50, tag_others_chosen=True, tag_others=True)
        self.assertEqual(s["status"], "todo")
        self.assertIn("preview", s["text"])
        s = step(own_songs=50, tag_others_chosen=True, tag_others=True, renamed=12)
        self.assertEqual((s["status"], s["text"]), ("done", "Renamed 12 songs. Undo is on Library > Tidy names."))

    def test_skip_works_on_the_offer(self):
        f = {"own_songs": 50, "tag_others_chosen": True, "tag_others": True, "renamed": 0}
        s = {x["id"]: x for x in A.evaluate(f, {"skipped": ["tidy_names"]})}["tidy_names"]
        self.assertEqual(s["status"], "skipped")

    def test_not_the_next_step_while_off(self):
        f = {"own_songs": 50, "tag_others_chosen": True, "tag_others": False, "renamed": 0}
        nxt = A.summary(A.evaluate(f, {}))["next"]
        self.assertNotEqual((nxt or {}).get("id"), "tidy_names")


class Renamed(unittest.TestCase):
    def test_counts_done_renames_only(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "rename-undo-20261218-100000.json").write_text(json.dumps({"status": "done", "moved": 5}), encoding="utf-8")
            (d / "rename-undo-20261218-110000.json").write_text(json.dumps({"status": "undone", "moved": 7}), encoding="utf-8")
            (d / "rename-undo-20261218-120000.json").write_text(json.dumps({"status": "done", "moved": 3}), encoding="utf-8")
            with mock.patch.object(A.sonopaths, "DIGEST", d):
                self.assertEqual(A._renamed(), 8)
        with tempfile.TemporaryDirectory() as t, mock.patch.object(A.sonopaths, "DIGEST", Path(t) / "none"):
            self.assertEqual(A._renamed(), 0)

    def test_facts_has_renamed(self):
        self.assertIn("renamed", A.facts())


if __name__ == "__main__":
    unittest.main()
