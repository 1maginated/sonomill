"""Listener first login: the optional "Bring your listening history" step (roadmap 65, finding L1, 20 Dec 2026).

The listener page has no build step, so these tests read the files. Where Node is installed, onbHistory() also runs for
real against a tiny stand-in for the page, to check that it leaves itself out when the admin switched both sources off.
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


def fn(js, name):
    m = re.search(r"async function %s\(\) \{.*?\n\}\n" % name, js, re.S)
    assert m, name
    return m.group(0)


class HistoryStepTest(unittest.TestCase):
    def test_step_sits_between_artists_and_previews(self):
        js = read("app.js")
        self.assertIn('["Next", onbHistory, true]', fn(js, "onbArtists"))
        hist = fn(js, "onbHistory")
        self.assertIn('["Next", onbPreviews, true]', hist)
        self.assertIn("ONB.history ? onbHistory : onbArtists", js)

    def test_step_labels_match_step_numbers(self):
        html = read("index.html")
        labels = re.findall(r"<li>([^<]+)</li>", re.search(r'id="onbSteps">(.*?)</ol>', html).group(1))
        self.assertEqual(labels, ["Genres", "Artists", "History", "Keep or skip", "Done"])
        js = read("app.js")
        self.assertIn("steps(2)", fn(js, "onbHistory"))
        self.assertIn("steps(3)", fn(js, "onbPreviews"))
        self.assertIn("steps(4)", fn(js, "onbFinish"))

    def test_only_name_sources_and_the_existing_connect(self):
        hist = fn(read("app.js"), "onbHistory")
        self.assertIn('"/api/me/taste", { action: "connect"', hist)
        names = re.search(r"const HIST_NAME = \{(.*?)\};", read("app.js")).group(1)
        self.assertEqual(re.findall(r"(\w+):", names), ["listenbrainz", "lastfm"])   # file uploads stay on the You page
        self.assertIn("No password is needed", hist)

    def test_no_inline_styles(self):
        hist = fn(read("app.js"), "onbHistory")
        self.assertNotIn("style=", hist)
        self.assertIn("#histList", read("style.css"))


@unittest.skipUnless(shutil.which("node"), "Node isn't installed")
class HistoryStepRunTest(unittest.TestCase):
    def run_step(self, sources):
        js = read("app.js")
        src = "\n".join([
            "const out = {}; const body = { innerHTML: '' };",
            "const $ = (q) => q === '#onbBody' ? body : {};",
            "const $$ = () => [];",
            "const esc = (s) => String(s);",
            "const ONB = { history: null };",
            "function steps(n) { out.step = n; }",
            "function navButtons(b) { out.nav = b.map((x) => x[0]); }",
            "function toast() {}",
            "async function onbArtists() {}",
            "async function onbPreviews() { out.previews = true; }",
            "async function api() { return { sources: %s }; }" % json.dumps(sources),
            re.search(r"const HIST_NAME = .*?;\n", js).group(0),
            fn(js, "onbHistory"),
            "onbHistory().then(() => { out.history = ONB.history; out.html = body.innerHTML; "
            "console.log(JSON.stringify(out)); });",
        ])
        r = subprocess.run(["node", "-e", src], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_left_out_when_both_sources_are_off(self):
        out = self.run_step([{"id": "lastfm", "allowed": False, "connected": False},
                             {"id": "listenbrainz", "allowed": False, "connected": False},
                             {"id": "youtube", "allowed": True, "connected": False}])
        self.assertTrue(out["previews"])
        self.assertFalse(out["history"])

    def test_shows_a_form_per_allowed_source(self):
        out = self.run_step([{"id": "lastfm", "name": "Last.fm", "allowed": True, "connected": False},
                             {"id": "listenbrainz", "name": "ListenBrainz", "allowed": False, "connected": False}])
        self.assertTrue(out["history"])
        self.assertNotIn("previews", out)
        self.assertEqual(out["nav"], ["Back", "Next"])
        self.assertIn('data-hist="lastfm"', out["html"])
        self.assertNotIn('data-hist="listenbrainz"', out["html"])

    def test_lastfm_is_left_out_where_the_server_cannot_read_it(self):
        rows = [{"id": "listenbrainz", "name": "ListenBrainz", "allowed": True, "connected": False, "ready": True},
                {"id": "lastfm", "name": "Last.fm", "allowed": True, "connected": False, "ready": False}]
        out = self.run_step(rows)
        self.assertIn('data-hist="listenbrainz"', out["html"])
        self.assertNotIn("Last.fm", out["html"])
        out = self.run_step([rows[0], dict(rows[1], ready=True)])
        self.assertIn("If you use ListenBrainz or Last.fm, add", out["html"])
        self.assertLess(out["html"].index('data-hist="listenbrainz"'), out["html"].index('data-hist="lastfm"'))

    def test_a_connected_source_says_so(self):
        out = self.run_step([{"id": "listenbrainz", "name": "ListenBrainz", "allowed": True, "connected": True, "user": "ana"}])
        self.assertIn("Connected as ana", out["html"])


if __name__ == "__main__":
    unittest.main()
