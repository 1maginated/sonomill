r"""The words of the song in the player (roadmap 79i, sonoweb/static/playerwords.js): which line is sung, and where nobody sings.
    python -m unittest tests.test_player_words -v
"""
import json
import pathlib
import shutil
import subprocess
import unittest

STATIC = pathlib.Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")
PAGE = """globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {} };
const el = () => ({ classList: { toggle() {} }, setAttribute() {}, addEventListener() {} });
globalThis.document = { createElement: el }; globalThis.SonoPlayer = { on() {}, get: () => ({}) };
"""


@unittest.skipUnless(NODE, "node is not installed")
class Words(unittest.TestCase):
    def build(self, *lines, at=()):
        js = PAGE + (STATIC / "playerwords.js").read_text(encoding="utf-8") + """
const W = SonoPlayerWords, l = W._build(%s); process.stdout.write(JSON.stringify([l.map((x) => [x.at, x.end === Infinity ? null : x.end, x.text]), %s.map((t) => W._find(l, t))]));
""" % (json.dumps([{"at": a, "text": t} for a, t in lines]), json.dumps(list(at)))
        r = subprocess.run([NODE, "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_the_line_of_each_moment(self):
        lines, found = self.build((1, "a"), (4, "b"), (6, "c"), at=(0, 1, 3.9, 4, 99))
        self.assertEqual(lines, [[1, 4, "a"], [4, 6, "b"], [6, None, "c"]])
        self.assertEqual(found, [-1, 0, 0, 1, 2])

    def test_dots_before_the_first_line_and_where_the_singing_stops(self):
        lines, _ = self.build((0, ""), (12, "a"), (15, ""), (25, "b"), (27, ""), (28, "c"), (30, ""))
        self.assertEqual(lines, [[0, 12, ""], [12, 25, "a"], [15, 25, ""], [25, 28, "b"], [28, None, "c"]])      # one second is no break, and the end is none either

    def test_a_long_silence_is_a_break_also_when_the_file_does_not_say_so(self):
        lines, _ = self.build((2, "one two"), (30, "three"), (36, "four"))
        self.assertEqual(lines, [[2, 30, "one two"], [5, 30, ""], [30, 36, "three"], [36, None, "four"]])

    def test_words_are_never_put_in_as_html(self):
        js = (STATIC / "playerwords.js").read_text(encoding="utf-8")
        self.assertNotIn("${x.text}", js)
        self.assertEqual(js.count("esc(x.text)"), 2)


if __name__ == "__main__":
    unittest.main()
