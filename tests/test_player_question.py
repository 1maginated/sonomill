"""Is the listener page a player too, or only for the library? (roadmap 79, 31 Dec 2026). Whoever is past the first steps is asked once
on Home. The same question at the first sign-in: tests/test_preview_onboarding.py; what is kept: tests/test_player_station_web.py.
    python -m unittest tests.test_player_question -v
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ST = Path(__file__).resolve().parents[1] / "sonoweb" / "static"
read = lambda f: (ST / f).read_text(encoding="utf-8")


def cut(text, a, b):
    return text[text.index(a):text.index(b, text.index(a))]


JS = r"""
const window = {}, h = String, VIDEO_OPTS = [], said = []; let ME = null, saved = [], fail = false;
const card = (id, title, sub, body) => `<section id="${id}"><h2>${title}</h2>${body}</section>`, api = async () => { throw new Error('asked the server past set()'); };
%s
%s
const top = () => `${useAsk() || videoAsk({ video_default: 'list' })}`, ids = () => [...top().matchAll(/section id="(\w+)"/g)].map((m) => m[1]);
window.SonoPlaying = { get: () => mine, set: async (c) => { saved.push(c); if (!fail) mine = Object.assign({}, mine, c, { asked: true }); } }; let mine = null;
(async () => {
  const out = {};
  out.off = ids(); mine = { on: false, asked: false }; out.new = ids(); out.html = top();
  mine = { on: false, asked: true }; out.no = ids(); mine = { on: true, asked: true }; out.yes = ids();
  mine = { on: false, asked: false }; fail = true; out.failed = [await useAs(true), ids()]; fail = false; out.worked = [await useAs(false), ids(), saved];
  mine = null; ME = { player: { on: false, asked: false } }; out.early = ids();
  console.log(JSON.stringify(out));
})();"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OnHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        js = JS % (cut(read("app.js"), "const playerChoice", "function onbUse("), cut(read("home.js"), "function videoAsk(", "function prefsCard("))
        r = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert r.returncode == 0, r.stderr
        cls.r = json.loads(r.stdout)

    def test_only_until_it_is_answered_and_only_where_the_admin_has_the_player_on(self):
        self.assertEqual((self.r["off"], self.r["new"]), (["hVideo"], ["hUse"]))            # and one question at a time
        self.assertEqual((self.r["no"], self.r["yes"], self.r["early"]), (["hVideo"], ["hVideo"], ["hUse"]))

    def test_two_answers_and_neither_is_chosen_beforehand(self):
        self.assertEqual(re.findall(r'data-use="(\d)"', self.r["html"]), ["1", "0"])
        self.assertNotIn("aria-pressed", self.r["html"])
        self.assertNotIn("primary", self.r["html"])
        self.assertIn("under You", self.r["html"])

    def test_it_stays_when_saving_failed(self):
        self.assertEqual(self.r["failed"], [False, ["hUse"]])
        self.assertEqual(self.r["worked"], [True, ["hVideo"], [{"on": True}, {"on": False}]])


class Files(unittest.TestCase):
    def test_no_inline_styles_and_no_colours(self):
        self.assertNotIn("style=", cut(read("app.js"), "const playerChoice", "function onbUse("))
        css = cut(read("style.css"), "/* A player too, or only the library?", "/* first login, History step")
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b(?!\s*\{)|\brgba?\(|\bhsla?\(", css))


if __name__ == "__main__":
    unittest.main()
