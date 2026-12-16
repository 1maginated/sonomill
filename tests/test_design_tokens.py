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

    def test_listener_page_uses_the_shared_glass_material(self):
        # 8 Dec 2026 (Front room): the listener page ships an exact copy of design-system/tokens/glass.css, loaded after tokens
        self.assertEqual((ROOT / "sonoweb" / "static" / "glass.css").read_text(encoding="utf-8"),
                         (DS / "tokens" / "glass.css").read_text(encoding="utf-8"))
        html = (ROOT / "sonoweb" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("static/tokens.css"), html.index("static/glass.css"))
        self.assertLess(html.index("static/glass.css"), html.index("static/style.css"))
        self.assertTrue((ROOT / "sonoweb" / "static" / "fonts" / "Oswald-var.woff2").is_file())

    def test_listener_page_has_no_inline_styles(self):
        # the page's CSP is style-src 'self', so style attributes and <style> blocks would be ignored by the browser
        for name in ("index.html", "app.js", "home.js", "box.js", "look.js"):
            text = (ROOT / "sonoweb" / "static" / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"""style=["'`]|<style""", name)

    def test_website_uses_the_oto_press_brand(self):
        # The site moved to the Oto Press brand (owner pick, 7 Dec 2026) ahead of the app tokens:
        # its seal red must be the red in the orbit-note logo it ships, and its type is self-hosted Oswald.
        site = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        mark = (ROOT / "site" / "img" / "mark-color.svg").read_text(encoding="utf-8")
        seal = re.search(r"--seal:(#[0-9A-Fa-f]{6})", site).group(1)
        self.assertIn(f'fill="{seal}"', mark)
        self.assertIn("fonts/Oswald-var.woff2", site)
        self.assertTrue((ROOT / "site" / "fonts" / "Oswald-var.woff2").is_file())

    def test_app_tokens_use_the_oto_press_colours(self):
        # 16 Dec 2026: the app's press palette moves to the Oto Press colours the website and logo already use
        # (BRAND.md: ink #171616, paper #F5F6F6, seal red #D02229), so the brand reads the same everywhere.
        site = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        light = self.sync.block(self.css, ":root")
        for token, site_var in (("brand-seal", "seal"), ("brand-night", "ink-0"), ("brand-salt", "paper-0"),
                                ("brand-rose-300", "seal-hi"), ("brand-clay", "seal-lo")):
            want = re.search(r"--%s:(#[0-9A-Fa-f]{6})" % site_var, site).group(1).lower()
            self.assertEqual(light["brand-" + token[6:]].strip().lower(), want, token)

    def test_text_on_the_seal_is_readable(self):
        # Paper text on the darker Oto Press red; the old Night Port text would fall to 3.4:1.
        def lum(h):
            h = h.lstrip("#")
            c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        light = self.sync.block(self.css, ":root")
        dark = self.sync.block(self.css, ':root[data-theme="dark"]')

        def val(table, name):
            v = (table.get(name) or light[name]).strip()
            m = re.fullmatch(r"var\(--([\w-]+)\)", v)
            return val(table, m.group(1)) if m else v
        for table in (light, dark):
            a, b = lum(val(table, "brand")), lum(val(table, "on-brand"))
            self.assertGreaterEqual((max(a, b) + 0.05) / (min(a, b) + 0.05), 4.5)

    def test_website_loads_nothing_from_other_servers(self):
        # The privacy note promises fonts and scripts come from the site itself (8 Dec 2026 glass redesign keeps that).
        for name in ("index.html", "404.html", "site.js"):
            text = (ROOT / "site" / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r'(?:src=|url\()\s*["\']?https?://', text), [], name)
            self.assertEqual(re.findall(r'<link[^>]+rel="(?:stylesheet|preload)"[^>]+href="https?://', text), [], name)

    def test_shared_glass_material_ships(self):
        glass = (DS / "tokens" / "glass.css").read_text(encoding="utf-8")
        site = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        for role in ("--g-fill", "--g-edge", "--g-rim", "--g-sheen", "--g-shadow", "--g-blur"):
            self.assertIn(role + ":", glass)
            self.assertIn(role + ":", site)

    def test_no_raw_colours_in_component_styles(self):
        styles = (DS / "src" / "sonomill.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", styles), [])


class TypePairing(unittest.TestCase):
    """9 Dec 2026 (fonts drifting): one pairing and one scale on the dashboard, its Admin tab and the listener page.
    Manrope for reading, Oswald (--display) only for titles and numbers, sizes only from the --fs-* tokens."""

    APP_CSS = sorted((ROOT / "dashboard" / "static" / "app" / "css").glob("*.css")) + [ROOT / "sonoweb" / "static" / "style.css"]
    APP_JS = sorted((ROOT / "dashboard" / "static" / "app" / "js").rglob("*.js"))

    def test_both_apps_define_the_same_type_tokens(self):
        ds = (DS / "tokens" / "tokens.css").read_text(encoding="utf-8")
        light = _sync().block(ds, ":root")
        for name in ("font", "display", "fs-page", "fs-figure", "fs-title", "fs-body", "lh-body", "fw-press"):
            self.assertIn(name, light)
        dash = _sync().block((ROOT / "dashboard" / "static" / "app" / "css" / "tokens.css").read_text(encoding="utf-8"), ":root")
        for k, v in light.items():
            if k.startswith(("fs-", "lh-", "fw-")) and k not in ("fs-display", "fs-hero", "fw-display"):
                self.assertEqual(dash.get(k, "").strip(), v.strip(), k)

    def test_no_raw_font_sizes_or_stray_faces_in_app_styles(self):
        for path in self.APP_CSS + self.APP_JS:
            if path.name == "tokens.css":
                continue
            text = path.read_text(encoding="utf-8")
            body = re.sub(r"@font-face\s*\{[^}]*\}", "", text)
            name = str(path.relative_to(ROOT))
            self.assertNotRegex(body, r"font-size:\s*[\d.]+(px|em|rem)", name)
            self.assertNotRegex(body, r"font:\s*(\d{3}\s+)?[\d.]+(px|em|rem)", name)
            self.assertNotRegex(body, r"font-family:\s*['\"]?(Oswald|Manrope)", name)
            self.assertNotRegex(body, r"font-weight:\s*(800|900)", name)
            self.assertNotRegex(body, r"--display:", name)   # one definition, in tokens.css


if __name__ == "__main__":
    unittest.main()
