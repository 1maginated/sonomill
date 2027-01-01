"""1 Jan 2027: admin pages that acted on the wrong card, lost what was typed or showed an older answer (Codex's list). The pages were
tried in a browser with made-up answers; here are the library panel's counts and the order of things in the pages that made it right.
    python -m unittest tests.test_admin_pages_keep -v
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests", ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js"


def code(name):
    return (JS / name).read_text(encoding="utf-8")


class LibraryPanel(TempCase):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_pipeline_counts", ROOT / "dashboard" / "panels" / "pipeline.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        self.nav, self.lib = Path(self.t("nav")), Path(self.t("lib"))
        self.nav.mkdir(parents=True)
        for name, rows in (("genre-results.jsonl", [{"id": i, "v": 99, "genres": ["Phonk"]} for i in ("a", "gone")]),
                           ("artist-evidence.jsonl", [{"id": "a", "tier": "verified"}, {"id": "gone", "tier": "weak"}])):
            (self.nav / name).write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")
        (self.nav / "replaygain-bad.json").write_text(json.dumps({"gone": {"gave_up": True}}), encoding="utf-8")
        for k, v in (("NAV", self.nav), ("LIB", self.lib)):
            p = mock.patch.object(self.P.c, k, v)
            p.start()
            self.addCleanup(p.stop)

    def figures(self):
        self.P._keys["root"] = None
        d = self.P.get()
        return d["data"]["artist_tiers"], d["data"]["evidence_songs"], [a for a in d["alerts"] if "bad.json" in a["text"]]

    def test_only_songs_that_are_here_count(self):
        self.lib.mkdir()
        (self.lib / "a.mp3").write_bytes(b"x")
        self.assertEqual(self.figures(), ({"verified": 1}, 1, []))

    def test_an_empty_library_has_no_old_figures(self):
        self.lib.mkdir()
        self.assertEqual(self.figures(), ({}, 0, []))

    def test_a_library_that_is_away_keeps_them(self):
        tiers, n, alerts = self.figures()
        self.assertEqual((n, len(alerts)), (2, 1))


class Pages(unittest.TestCase):
    def test_a_key_is_for_the_card_with_the_focus(self):
        on_key = code("pages/coverreview.js").split("const onKey = e =>")[1]
        self.assertLess(on_key.index("S.cur = +card.dataset.i"), on_key.index("const it = S.items[S.cur]"))
        self.assertLess(on_key.index("closest('button, a, summary, input')"), on_key.index("return compare(S.cur)"))

    def test_an_older_answer_is_left_out(self):
        for page in ("coverreview", "serverconfig", "requests", "events"):
            with self.subTest(page):
                self.assertRegex(code("pages/%s.js" % page), r"(mine|turn) !== (S\.)?turn\) return")

    def test_looking_again_keeps_what_is_typed(self):
        self.assertIn("setTimeout(() => load(true), 5000)", code("pages/tempotags.js"))
        self.assertNotIn("setTimeout(load, 5000)", code("pages/tempotags.js"))
        self.assertIn("if (feet) {", code("pages/sourcesettings.js"))
        self.assertIn("name === 'test') drawSent(", code("pages/alertsettings.js"))
        self.assertIn("raw(li) !== drawn.get(li.dataset.job)", code("pages/schedulesettings.js"))


if __name__ == "__main__":
    unittest.main()
