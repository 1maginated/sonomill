"""README Quick start is Docker first (design and marketing audit item 5, 17 Dec 2026), from the two files attached
to each release (23 Dec 2026)."""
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
        blocks = re.findall(r"```sh\n(.*?)```", qs, re.S)
        lines = [l.strip() for b in blocks for l in b.splitlines()]
        release = "https://github.com/1maginated/sonomill/releases/latest/download/"
        self.assertEqual(lines, ["mkdir sonomill", "cd sonomill", "curl -fLO " + release + "docker-compose.yml",
                                 "curl -fL -o .env " + release + "env.example", "docker compose up -d"])
        self.assertLess(qs.index("docker compose up -d"), qs.index("Without Docker"))

    def test_points_to_get_started_not_json_edits(self):
        qs = quick_start()
        self.assertIn("Settings > Get started", qs)
        self.assertNotIn("users.secrets.json", qs)
        self.assertNotIn("users.json", qs)

    def test_ready_made_image_is_named(self):
        qs = quick_start()
        self.assertIn("ghcr.io/1maginated/sonomill", qs)
        self.assertIn("SONO_IMAGE", (ROOT / ".env.example").read_text(encoding="utf-8"))
        self.assertIn("ARM", qs)   # the image is built for Intel and AMD only

    def test_env_settings_named_exist(self):
        env = (ROOT / ".env.example").read_text(encoding="utf-8")
        for name in set(re.findall(r"`(SONO_[A-Z_]+|TZ)`", quick_start())):
            self.assertRegex(env, r"(?m)^" + name + "=", name)

    def test_existing_library_guide_linked(self):
        self.assertIn("guides/existing-library/", quick_start())


if __name__ == "__main__":
    unittest.main()
