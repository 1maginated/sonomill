"""The album and song chooser's own logic (dashboard/static/app/js/ui/albumpicker.js, roadmap 53 step 4c), run in node.
    python -m unittest tests.test_album_picker -v
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "dashboard/static/app/js/ui/albumpicker.js"

RUN = """
const out = [];
const al = (rg, x = {}) => Object.assign({ rg, title: rg }, x);
let c = choice([al('a'), al('b', { have: true }), al('c', { got: true }), al('d')]);
out.push(c.result());                                              // library and earlier requests start unticked
c.setSongs('a', [{ id: '1' }, { id: '2' }]); c.song('a', '2', false);
out.push([c.state('a'), c.result()]);
c.song('a', '1', false); out.push([c.state('a'), c.count()]);        // the last song off takes the album off
c.song('a', '2', true); out.push([c.state('a'), c.result()]);        // one song ticked in an album that was off
c.album('a', true); out.push([c.state('a'), c.result().a]);
out.push(choice([al('a'), al('b'), al('c')], 2).result());         // never more ticked than one run takes
out.push(choice([al('a', { have: true })]).result());               // Get it on one release: ticked either way
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node isn't installed")
class Choice(unittest.TestCase):
    def test_choice(self):
        code = "\n".join(line for line in SRC.read_text(encoding="utf-8").splitlines() if not line.startswith("import "))
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "t.mjs"
            f.write_text(code + RUN, encoding="utf-8")
            r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), [
            {"a": None, "d": None},
            ["some", {"a": ["1"], "d": None}],
            ["off", 1],
            ["some", {"a": ["2"], "d": None}],
            ["on", None],
            {"a": None, "b": None},
            {"a": None}])


if __name__ == "__main__":
    unittest.main()
