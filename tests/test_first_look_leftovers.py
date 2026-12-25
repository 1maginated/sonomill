"""Leftovers of the look at every page (roadmap 86f, 25 Dec 2026): names instead of ids, true counts, empty charts, plain words.
    python -m unittest tests.test_first_look_leftovers -v
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import listenernames as L  # noqa: E402
from panels import listeners as P  # noqa: E402
from sonomill.core import users  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js"
PEOPLE = [{"uid": "u1", "display": "Milo"}, {"uid": "u2", "display": "Kia"}, {"uid": "music", "display": "Ana"}, {"uid": "u3", "display": " "}]


class Names(unittest.TestCase):
    def setUp(self):
        m = mock.patch.object(users, "all", return_value=PEOPLE)
        m.start()
        self.addCleanup(m.stop)

    def test_ids_become_names_and_ordinary_words_stay(self):
        who = L.names()
        self.assertEqual(who, {"u1": "Milo", "u2": "Kia"})
        self.assertEqual(L.say("u2: no plays; the music of u20 and u3", who), "Kia: no plays; the music of u20 and u3")

    def test_the_feed_is_renamed_as_a_copy(self):
        row = {"key": "users:u2", "name": "listener u2", "level": "warn", "text": "u2: no plays"}
        snap = {"events": [row], "journal": [dict(row, state="open")], "health": {"sentence": "x"},
                "metrics": {"safety_checks": {"owner": "serverhealth", "value": [row]}, "cpu_pct": {"owner": "serverhealth", "value": 3}}}
        before = json.dumps(snap)
        out = L.feed(snap)
        for got in (out["events"][0], out["journal"][0], out["metrics"]["safety_checks"]["value"][0]):
            self.assertEqual((got["key"], got["name"], got["text"]), ("users:u2", "listener Kia", "Kia: no plays"))
        self.assertEqual(out["metrics"]["cpu_pct"]["value"], 3)
        self.assertEqual(json.dumps(snap), before)       # the Ask box and the journal keep reading the ids

    def test_event_history_is_renamed_too(self):
        self.assertEqual(L.events({"rows": [{"text": "u2: gone"}], "total": 1}), {"rows": [{"text": "Kia: gone"}], "total": 1})

    def test_no_listener_list_changes_nothing(self):
        with mock.patch.object(users, "all", side_effect=OSError("gone")):
            snap = {"events": [{"text": "u2: x"}]}
            self.assertEqual(L.feed(snap), snap)

    def test_only_the_admin_pages_get_names(self):
        """Phone alerts, the journal on disk and the Ask box must not import the renaming."""
        for f in ("dashboard/askbox.py", "dashboard/events_journal.py", "dashboard/feedlib.py", "dashboard/admin_alert.py", "sonomill/ops/health_alerts.py", "sonomill/ops/feedhealth.py"):
            self.assertNotIn("listenernames", (ROOT / f).read_text(encoding="utf-8"), f)

    def test_a_persons_own_card_does_not_repeat_the_id(self):
        from sonomill.ops import feedhealth
        P._health.update(t=0, v={})
        self.addCleanup(P._health.update, t=0, v={})
        with mock.patch.object(feedhealth, "_user_checks", return_value=[{"key": "users:u2", "level": "info", "text": "u2: no browser listens"}]):
            self.assertEqual(P._health_lines(), {"u2": {"level": "info", "text": "No browser listens"}})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    PRE = """const els = {}; const el = k => els[k] ||= {textContent: '', innerHTML: '', attrs: {}, addEventListener(){}, setAttribute(a, v){ this.attrs[a] = v; }};
globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}}; globalThis.localStorage = {getItem(){return null}, setItem(){}};
globalThis.location = {hash: ''}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.window = globalThis;
"""

    def js(self, code):
        r = subprocess.run(["node", "--input-type=module", "-e", self.PRE + code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def chart(self, values):
        spec = {"labels": [1, 2, 3], "series": [{"name": "Navidrome", "values": values}], "unit": " ms"}
        return self.js("""const M = await import(%s); const yl = [el('y0'), el('y1'), el('y2')];
el('.lplot').querySelectorAll = () => yl;
M.mountLine({dataset: {line: JSON.stringify(%s)}, querySelector: s => s === '.lr' ? null : el(s), classList: {add(){}, remove(){}}, isConnected: true});
console.log(JSON.stringify({axis: yl.map(e => e.textContent), plot: el('.pa').innerHTML, label: el('.lplot').attrs['aria-label'], legend: el('.lleg').innerHTML})); process.exit(0);"""
                       % (json.dumps((JS / "blocks/line.js").as_uri()), json.dumps(spec)))

    def test_a_chart_with_only_gaps_says_so(self):
        c = self.chart([None, None, None])
        self.assertIn("No data yet.", c["plot"])
        self.assertEqual((c["axis"], c["legend"], c["label"]), (["", "", ""], "", "Line chart, no data yet"))

    def test_an_axis_never_shows_the_same_number_twice(self):
        self.assertEqual(self.chart([1, 1, 0.4])["axis"], ["1", "0.5", "0"])
        self.assertEqual(self.chart([None, 80, 41])["axis"], ["80", "40", "0"])

    def tiles(self, d):
        return self.js("const M = await import(%s); console.log(JSON.stringify(M.summaryHtml(%s))); process.exit(0);" % (json.dumps((JS / "pages/library.js").as_uri()), json.dumps(d)))

    def test_somebody_who_brought_their_own_music_sees_it_counted(self):
        d = {"library": 0, "verdicts": 0, "evidence_songs": 0}
        for libraries in (1, 2):
            h = self.tiles(dict(d, everyone={"songs": 4200, "libraries": libraries}))
            self.assertRegex(h, "4,?200</b><span>Songs in Navidrome")
            self.assertIn("none in Sonomill", h)
            self.assertNotIn("Songs in the library", h)
        self.assertIn("Songs in the library", self.tiles(dict(d, everyone={"songs": 0, "libraries": 1})))

    def test_the_genre_tile_speaks_plainly(self):
        d = {"library": 9, "verdicts": 9, "current": 6, "verdict_version": 3, "evidence_songs": 0}
        self.assertIn("6 of 9 from the newest version<", self.tiles(dict(d, gym=0)))
        self.assertIn("6 of 9 from the newest version · 2 tagged Gym<", self.tiles(dict(d, gym=2)))


class Words(unittest.TestCase):
    def test_the_covers_page_has_no_folder_names_or_shorthand(self):
        text = (ROOT / "dashboard/panels/covers.py").read_text(encoding="utf-8")
        for bad in ("in out\\\\ (", "wide + other, minus", "Leave-as-is list"):
            self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main()
