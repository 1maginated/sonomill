"""README Quick start is Docker first (design and marketing audit item 5, 17 Dec 2026)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def quick_start():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.search(r"^## Quick start\n(.*?)^## ", text, re.S | re.M)
    assert m, "README has no Quick start section"
    return m.group(1)


class ReadmeQuickStart(unittest.TestCase):
    def test_docker_commands_come_first(self):
        qs = quick_start()
        block = re.search(r"```sh\n(.*?)```", qs, re.S)
        self.assertIsNotNone(block, "Quick start needs a copy-paste shell block")
        lines = [l.split("#")[0].strip() for l in block.group(1).splitlines()]
        self.assertEqual(lines, ["git clone https://github.com/1maginated/sonomill", "cd sonomill",
                                 "cp .env.example .env", "docker compose up -d"])
        self.assertLess(qs.index("docker compose up -d"), qs.index("Without Docker"))

    def test_points_to_get_started_not_json_edits(self):
        qs = quick_start()
        self.assertIn("Settings > Get started", qs)
        self.assertNotIn("users.secrets.json", qs)
        self.assertNotIn("users.json", qs)

    def test_ready_made_image_is_named_as_an_option(self):
        qs = quick_start()
        self.assertIn("ghcr.io/1maginated/sonomill", qs)
        self.assertIn("SONO_IMAGE", (ROOT / ".env.example").read_text(encoding="utf-8"))

    def test_existing_library_guide_linked(self):
        self.assertIn("guides/existing-library/", quick_start())


if __name__ == "__main__":
    unittest.main()
