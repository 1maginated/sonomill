"""Roadmap item 45 (15 Dec 2026): a packaged install (pipx or Docker) must report its real version, not 0.0.0.

The home folder never gets the sonomill/ package folder (sonomill/home.py skips it), so reading sonomill/__init__.py
alone gave 0.0.0 there and the dashboard said "Sonomill 0.2.0 is out. You have 0.0.0." on a brand-new install. The
install manifest (.sonomill-manifest.json) already records the version, so installed() falls back to it."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import updatecheck as U  # noqa: E402
from sonomill import __version__ as PKG  # noqa: E402
from sonomill import home as H  # noqa: E402


class InstalledVersion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def manifest(self, version):
        (self.root / H.MANIFEST).write_text(json.dumps({"version": version, "files": {}}), encoding="utf-8")

    def test_checkout_reads_the_package(self):
        # on a server sitting on a Beta tag (Beta channel, 15 Dec 2026) the checkout reports that Beta instead
        self.assertIn(U.installed(ROOT), [PKG] + U.head_tags(ROOT))

    def test_home_without_package_reads_the_manifest(self):
        self.manifest("0.2.1")
        self.assertEqual(U.installed(self.root), "0.2.1")

    def test_package_wins_over_the_manifest(self):
        self.manifest("0.1.0")
        (self.root / "sonomill").mkdir()
        (self.root / "sonomill" / "__init__.py").write_text('__version__ = "0.3.0"\n', encoding="utf-8")
        self.assertEqual(U.installed(self.root), "0.3.0")

    def test_unknown_or_bad_manifest_gives_zero(self):
        self.manifest("unknown")
        self.assertEqual(U.installed(self.root), "0.0.0")
        (self.root / H.MANIFEST).write_text("not json", encoding="utf-8")
        self.assertEqual(U.installed(self.root), "0.0.0")

    def test_nothing_gives_zero(self):
        self.assertEqual(U.installed(self.root), "0.0.0")

    def test_fresh_home_reports_the_real_version(self):
        home = self.root / "home"
        H.install(home, payload=ROOT, log=lambda *a: None)
        self.assertFalse((home / "sonomill" / "__init__.py").exists())
        self.assertEqual(U.installed(home), PKG)
        self.assertFalse(U.newer(PKG, U.installed(home)))


if __name__ == "__main__":
    unittest.main()
