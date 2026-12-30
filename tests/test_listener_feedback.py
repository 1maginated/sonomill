"""Listener page: loading placeholders and the Undo toast (roadmap, 11 Dec 2026).

The listener page is plain JavaScript with no build step, so these tests read the files. Where Node is installed, the
undo helper is also run for real with a tiny stand-in for the page.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "sonoweb" / "static"


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


class SkeletonTest(unittest.TestCase):
    def test_home_shows_placeholders_not_loading_text(self):
        js = read("home.js")
        self.assertNotIn("<p class=\"muted\">Loading...</p>", js)
        self.assertNotIn("<p class='muted'>Loading...</p>", js)
        self.assertIn("skel(", js)

    def test_genre_list_shows_placeholder_rows(self):
        self.assertNotIn('<li class="muted">Loading...</li>', read("app.js"))

    def test_placeholder_is_announced_once_and_hidden_from_reading(self):
        js = read("app.js")
        m = re.search(r"function skel\(.*?\n\}", js, re.S)
        self.assertIsNotNone(m, "app.js defines skel()")
        body = m.group(0)
        self.assertIn('aria-busy="true"', body)
        self.assertIn('aria-hidden="true"', body)   # the grey bars are not read out
        self.assertIn("Loading", body)              # one spoken word for screen readers

    def test_placeholder_shimmer_stops_for_reduced_motion_and_calm(self):
        css = read("style.css")
        self.assertIn(".skel", css)
        self.assertRegex(css, r"prefers-reduced-motion: reduce\)[^}]*\.skel")
        self.assertRegex(css, r":root\[data-calm\] \.skel")

    def test_no_inline_styles_added(self):
        # CSP allows style-src 'self' only
        for name in ("app.js", "home.js", "box.js"):
            self.assertNotIn(" style=\"", read(name), name)


class UndoTest(unittest.TestCase):
    def test_box_delete_offers_undo_instead_of_tap_twice(self):
        self.assertNotIn("Tap again to delete", read("box.js"))
        self.assertRegex(read("mixes.js"), r"undoable\(`Deleted")       # 30 Dec 2026: from the list's own page

    def test_pending_delete_is_sent_when_the_page_closes(self):
        self.assertIn("pagehide", read("app.js"))
        self.assertIn("keepalive", read("box.js"))     # the request still reaches the server as the page closes

    def test_toast_button_is_clickable_only_while_shown(self):
        css = read("style.css")
        self.assertRegex(css, r"#toast\.show[^{]*\{[^}]*pointer-events: auto")

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_undo_helper_runs(self):
        js = read("app.js")
        helper = re.search(r"// undo:start.*?// undo:end", js, re.S)
        self.assertIsNotNone(helper, "app.js marks the undo helper with // undo:start and // undo:end")
        script = r"""
const timers = []; let now = 0;
global.setTimeout = (f, ms) => { timers.push({ f, at: now + ms }); return timers.length; };
global.clearTimeout = (id) => { if (timers[id - 1]) timers[id - 1].f = null; };
const run = (ms) => { now += ms; for (const t of timers) if (t.f && t.at <= now) { const f = t.f; t.f = null; f(); } };
const listeners = {}; global.addEventListener = (n, f) => { listeners[n] = f; };
const shown = []; global.toast = (msg, opt) => shown.push({ msg, opt });
""" + helper.group(0) + r"""
const log = [];
undoable("Deleted A", () => log.push("doA"), () => log.push("undoA"), 5000);
run(4999); const early = log.slice();
run(1); const afterA = log.slice();
undoable("Deleted B", () => log.push("doB"), () => log.push("undoB"), 5000);
shown[shown.length - 1].opt.onAction(); run(10000); const afterB = log.slice();
undoable("Deleted C", () => log.push("doC"), () => log.push("undoC"), 5000);
listeners.pagehide(); const afterC = log.slice(); run(10000);
undoable("Deleted D", () => log.push("doD"), () => log.push("undoD"), 5000);
undoable("Deleted E", () => log.push("doE"), () => log.push("undoE"), 5000);
const afterE = log.slice();
console.log(JSON.stringify({ early, afterA, afterB, afterC, end: log, afterE, label: shown[0].opt.action }));
"""
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertEqual(r["early"], [])                          # nothing is sent while Undo is still offered
        self.assertEqual(r["afterA"], ["doA"])                    # then it is sent once
        self.assertEqual(r["afterB"], ["doA", "undoB"])           # Undo puts it back and nothing is sent
        self.assertEqual(r["afterC"], ["doA", "undoB", "doC"])    # leaving the page sends it at once
        self.assertEqual(r["afterE"].count("doD"), 1)             # a second delete sends the first one straight away
        self.assertEqual(r["end"].count("doC"), 1)                # and never twice
        self.assertEqual(r["label"], "Undo")


if __name__ == "__main__":
    unittest.main()
