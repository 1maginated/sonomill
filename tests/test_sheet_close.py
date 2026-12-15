"""15 Dec 2026 bug: the mix songs sheet only closed with Esc. sonoweb/static/sheets.js closes any open
<dialog class="addsheet"> on a click or tap on the dimmed space around it.

Runs the real sheets.js in node with a tiny DOM stand-in; when Playwright's Chromium is installed, also in a real browser,
where a click on ::backdrop is what actually reaches the dialog.
"""
import pathlib
import unittest

from tests.test_per_user_look import NODE, run_node

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "sonoweb" / "static"
SHEETS = STATIC / "sheets.js"

DOM = r"""
const handlers = {};
globalThis.document = { addEventListener: (t, f) => { (handlers[t] = handlers[t] || []).push(f); } };
function sheet(cls) {
  return { tagName: "DIALOG", open: true, closed: 0, classList: { contains: (c) => cls.split(" ").includes(c) },
           getBoundingClientRect: () => ({ left: 100, right: 500, top: 50, bottom: 450 }),
           close() { this.open = false; this.closed += 1; } };
}
const fire = (type, target, x, y, detail = 1) => (handlers[type] || []).forEach((f) => f({ target, clientX: x, clientY: y, detail }));
const press = (target, x, y, x2 = x, y2 = y, upTarget = target) => { fire("pointerdown", target, x, y); fire("click", upTarget, x2, y2); };
"""


def run(steps):
    return run_node(DOM + SHEETS.read_text(encoding="utf-8") + "\nconst out = {};\n" + steps
                    + "\nconsole.log(JSON.stringify(out));")


@unittest.skipUnless(NODE, "node is not installed")
class OutsideClick(unittest.TestCase):
    def test_click_beside_the_sheet_closes_it(self):
        out = run('const d = sheet("glass addsheet mixsheet"); press(d, 20, 200); out.closed = d.closed;')
        self.assertEqual(out["closed"], 1)

    def test_tap_above_a_bottom_sheet_closes_it(self):
        out = run('const d = sheet("addsheet"); press(d, 300, 10); out.closed = d.closed;')
        self.assertEqual(out["closed"], 1)

    def test_click_in_the_sheet_padding_keeps_it_open(self):
        out = run('const d = sheet("addsheet"); press(d, 105, 60); press(d, 499, 449); out.closed = d.closed;')
        self.assertEqual(out["closed"], 0)

    def test_click_on_content_keeps_it_open(self):
        out = run('const d = sheet("addsheet"); press({ tagName: "BUTTON" }, 300, 300); out.closed = d.closed;')
        self.assertEqual(out["closed"], 0)

    def test_drag_from_inside_to_outside_keeps_it_open(self):
        out = run('const d = sheet("addsheet"); press(d, 300, 300, 20, 200); out.closed = d.closed;')
        self.assertEqual(out["closed"], 0)

    def test_keyboard_click_keeps_it_open(self):
        out = run('const d = sheet("addsheet"); fire("pointerdown", d, 0, 0, 0); fire("click", d, 0, 0, 0);'
                  ' out.closed = d.closed;')
        self.assertEqual(out["closed"], 0)

    def test_other_dialogs_are_left_alone(self):
        out = run('const d = sheet("glass"); press(d, 20, 200); out.closed = d.closed;')
        self.assertEqual(out["closed"], 0)

    def test_only_the_top_sheet_closes(self):
        out = run('const mix = sheet("addsheet mixsheet"), add = sheet("addsheet"); press(add, 20, 200);'
                  ' out.mix = mix.closed; out.add = add.closed;')
        self.assertEqual((out["mix"], out["add"]), (0, 1))


class Page(unittest.TestCase):
    def test_loaded_before_the_sheets_that_use_it(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("static/sheets.js"), html.index("static/addto.js"))
        self.assertIn('id="mixDlg" class="glass thick addsheet', html)
        self.assertIn('id="addDlg" class="glass thick addsheet', html)


_BROWSER = []


def _browser():
    """True when Playwright can start its Chromium here (checked once)."""
    if not _BROWSER:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                p.chromium.launch().close()
            _BROWSER.append(True)
        except Exception:  # noqa: BLE001 - any failure to start a browser means skip
            _BROWSER.append(False)
    return _BROWSER[0]


@unittest.skipUnless(_browser(), "Playwright and its Chromium are not installed")
class RealBrowser(unittest.TestCase):
    """The real thing: index.html's two dialogs, style.css, sheets.js, clicks by screen position."""
    def check(self, width, height, beside, inside):
        from playwright.sync_api import sync_playwright
        css, js = (STATIC / "style.css").read_text(encoding="utf-8"), SHEETS.read_text(encoding="utf-8")
        page_html = (f"<!doctype html><html><head><style>{css}</style></head><body>"
                     f'<dialog id="mixDlg" class="glass thick addsheet mixsheet"><h2>Mix</h2><p>{"song " * 400}</p>'
                     f'<button id="b">Close</button></dialog><script>{js}</script></body></html>')
        with sync_playwright() as p:
            b = p.chromium.launch()
            try:
                pg = b.new_page(viewport={"width": width, "height": height})
                pg.set_content(page_html)
                def is_open():
                    return pg.evaluate("document.getElementById('mixDlg').open")
                pg.evaluate("document.getElementById('mixDlg').showModal()")
                box = pg.evaluate("(() => { const r = document.getElementById('mixDlg').getBoundingClientRect();"
                                  " return [r.left, r.top, r.right, r.bottom]; })()")
                pg.mouse.click(*inside(box))
                still = is_open()
                pg.mouse.click(*beside(box))
                return still, is_open()
            finally:
                b.close()

    def test_desktop(self):
        still, after = self.check(1280, 800, lambda r: (r[0] / 2, 400), lambda r: (r[0] + 3, r[1] + 3))
        self.assertEqual((still, after), (True, False))

    def test_phone(self):
        still, after = self.check(375, 812, lambda r: (187, r[1] / 2), lambda r: (r[0] + 3, r[1] + 3))
        self.assertEqual((still, after), (True, False))


if __name__ == "__main__":
    unittest.main()
