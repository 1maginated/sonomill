"""23 Dec 2026: every release carries the two files a Docker install needs, set up for the ready-made image."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release_files", ROOT / ".github" / "scripts" / "release_files.py")
RF = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RF)


class ReleaseFiles(unittest.TestCase):
    def test_writes_the_two_files(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(RF.write(Path(d) / "out"), ["docker-compose.yml", "env.example"])
            compose = (Path(d) / "out" / "docker-compose.yml").read_text(encoding="utf-8")
            env = (Path(d) / "out" / "env.example").read_text(encoding="utf-8").splitlines()
        self.assertEqual(compose, (ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        self.assertIn("SONO_IMAGE=ghcr.io/1maginated/sonomill:latest", env)
        self.assertIn("COMPOSE_PROFILES=sonomill", env)

    def test_only_the_image_line_differs_from_the_repository(self):
        old = (ROOT / ".env.example").read_text(encoding="utf-8")
        a, b = old.splitlines(), RF.env_example(old).splitlines()
        self.assertEqual(len(a), len(b))
        self.assertEqual([(x, y) for x, y in zip(a, b) if x != y],
                         [("# SONO_IMAGE=" + RF.IMAGE, "SONO_IMAGE=" + RF.IMAGE)])

    def test_stops_when_the_image_line_is_gone_or_doubled(self):
        for text in ("TZ=UTC\n", ("# SONO_IMAGE=%s\n" % RF.IMAGE) * 2):
            with self.assertRaises(ValueError):
                RF.env_example(text)

    def test_the_release_attaches_them(self):
        wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        make, create = wf.index("release_files.py docker-files"), wf.index("gh release create")
        self.assertLess(make, create)
        self.assertIn("docker-files/*", wf[create:])


if __name__ == "__main__":
    unittest.main()
