"""The design system's tokens stay in step with the dashboard, the listener page and the website."""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DS = ROOT / "design-system"


def _sync():
    spec = importlib.util.spec_from_file_location("sync_tokens", DS / "scripts" / "sync_tokens.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DesignTokens(unittest.TestCase):
    def setUp(self):
        self.sync = _sync()
        self.css = (DS / "tokens" / "tokens.css").read_text(encoding="utf-8")

    def test_dashboard_tokens_match(self):
        self.assertEqual(self.sync.dashboard_drift(self.css), [])

    def test_listener_page_copy_is_current(self):
        self.assertEqual((ROOT / "sonoweb" / "static" / "tokens.css").read_text(encoding="utf-8"), self.css)

    def test_json_is_current(self):
        self.assertEqual((DS / "tokens" / "tokens.json").read_text(encoding="utf-8"), self.sync.build_json(self.css))

    def test_dark_mode_defines_every_colour_it_overrides_in_both_places(self):
        explicit = self.sync.block(self.css, ':root[data-theme="dark"]')
        i = self.css.index(":root:not([data-theme])")
        system = dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+);", self.css[i:self.css.index("}", i)]))
        self.assertEqual(explicit, system)

    def test_listener_page_loads_tokens_before_its_styles(self):
        html = (ROOT / "sonoweb" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("static/tokens.css"), html.index("static/style.css"))
        self.assertTrue((ROOT / "sonoweb" / "static" / "fonts" / "Manrope-var.woff2").is_file())

    def test_brand_red_matches_website(self):
        site = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        light = self.sync.block(self.css, ":root")["brand"].strip()
        dark = self.sync.block(self.css, ':root[data-theme="dark"]')["brand"].strip()
        self.assertIn(f"--red:light-dark({light},{dark})", site)
        self.assertIn("Manrope", site)

    def test_no_raw_colours_in_component_styles(self):
        styles = (DS / "src" / "sonomill.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", styles), [])


if __name__ == "__main__":
    unittest.main()
