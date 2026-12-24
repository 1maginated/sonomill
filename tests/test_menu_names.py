"""Every "Settings > ..." and "Library > ..." that people read is a place that exists (24 Dec 2026, roadmap 78n).

The menu's names come from sonomill/settings/menu.py and pages.js; the guides, the website and the messages in the code name them
by hand, so a renamed row or tab shows up here."""
import ast
import re
import sys
import unittest
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sonomill.settings import menu as M  # noqa: E402

# other programs' own menus, by the words that follow "Settings > "
NOT_OURS = ("General", "Media Management", "Playback", "Users", "Libraries", "Plugins", "Apps", "Secrets", "Pages", "Personal")
PLACE = re.compile(r"\b(Settings|Library|Listeners|System) > (?:<b>|\*\*)?([A-Z][A-Za-z-]*(?: [A-Za-z-]+)*)")


def names():
    """{page: the names that may follow it}, read from the menu itself."""
    js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages.js").read_text(encoding="utf-8")
    out = {"Settings": {t for _g, rows in M.GROUPS for _id, t, _i in rows} | {"Get started"}}
    for page in ("Library", "Listeners", "System"):
        block = js[js.index("title: '%s'" % page):]
        out[page] = set(re.findall(r"title: '([^']+)'", block[:block.index("],\n")])) - {page}
    return out


def told(path):
    """[(line, text)] a person can read in this file: a page whole, code without its comments and docstrings."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        tree = ast.parse(text)
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                and n.body and isinstance(n.body[0], ast.Expr)}
        return [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
    if path.suffix == ".js":
        return [(i, re.sub(r"(^|\s)//.*", "", x)) for i, x in enumerate(text.splitlines(), 1)]
    return [(1 + text[:m.start()].count("\n"), re.sub(r"\s+", " ", m.group())) for m in re.finditer(r"[^\n]+(?:\n(?!\n)[^\n]+)*", text)]


def files():
    yield from (ROOT / n for n in ("README.md", "INSTALL.md"))
    yield from (p for p in (ROOT / "docs").glob("*.md") if p.name != "ROADMAP.md")
    yield from (ROOT / "site").rglob("*.html")
    for d in ("sonomill", "sonoweb", "dashboard"):
        yield from (p for p in (ROOT / d).rglob("*") if p.suffix in (".py", ".js") and "vendor" not in p.parts and "node_modules" not in p.parts)


class MenuNames(unittest.TestCase):
    def test_the_names_are_read_from_the_menu(self):
        n = names()
        self.assertIn("Storage and backups", n["Settings"])
        self.assertIn("File check", n["Library"])
        self.assertEqual(n["Listeners"], {"People", "Requests", "Add someone", "Collections"})

    def test_every_place_people_are_sent_to_exists(self):
        known, bad = names(), []
        for path in files():
            for line, text in told(path):
                for m in PLACE.finditer(unescape(text)):
                    page, rest = m.groups()
                    if page == "Settings" and rest.startswith(NOT_OURS):
                        continue
                    if not any(rest == k or rest.startswith(k + " ") for k in known[page]):
                        bad.append("%s:%d  %s > %s" % (path.relative_to(ROOT).as_posix(), line, page, rest[:40]))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
