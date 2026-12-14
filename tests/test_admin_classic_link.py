r"""Admin footer link (roadmap item 23, bug 3a, 13 Dec 2026).

Through the listener page's Admin tab, "Classic dashboard" (/legacy) is refused by the proxy and the address lands on
Navidrome. There the link now says Navidrome; on the dashboard itself it still opens the classic dashboard.
    python -m unittest tests.test_admin_classic_link -v
"""
import json, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "dashboard" / "static" / "app" / "js"


class ClassicLinkTest(unittest.TestCase):
    def test_only_util_names_legacy(self):
        # as_posix: Windows CI returns pages\stub.js otherwise (13 Dec 2026). pages/stub.js goes away with PR 138's cleanup;
        # allowing it here keeps this test right whichever of the two merges first.
        hits = [p.relative_to(JS).as_posix() for p in JS.rglob("*.js")
                if "href=\"/legacy\"" in p.read_text(encoding="utf-8") or "href: '/legacy'" in p.read_text(encoding="utf-8")]
        self.assertEqual([h for h in hits if h not in ("util.js", "pages/stub.js")], [],
                         "every classic dashboard link goes through classicLink()")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_link_follows_where_the_page_is_opened(self):
        code = ("import { classicLink } from %s;\n"
                "const local = classicLink();\n"
                "globalThis.SONO_ADMIN = { home: '/sonomill/' };\n"
                "console.log(JSON.stringify([local, classicLink()]));") % json.dumps((JS / "util.js").as_uri())
        out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        local, proxied = json.loads(out.stdout)
        self.assertEqual((local["label"], local["href"]), ("Classic dashboard", "/legacy"))
        self.assertEqual((proxied["label"], proxied["href"]), ("Navidrome", "/"))


if __name__ == "__main__":
    unittest.main()
