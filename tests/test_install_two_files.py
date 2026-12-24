"""A Docker install needs only the two files attached to each release (23 Dec 2026). The guide, the website and the update
steps name the same two addresses, and the clone route stays for ARM machines and people who change the code."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "https://github.com/1maginated/sonomill/releases/latest/download/"
COMPOSE, ENV = RELEASE + "docker-compose.yml", RELEASE + "env.example"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class InstallFromTwoFiles(unittest.TestCase):
    def test_guide_and_website_name_both_files(self):
        for name in ("INSTALL.md", "site/index.html", "site/guides/youtube-playlist-to-navidrome/index.html"):
            text = read(name)
            self.assertIn("-fLO " + COMPOSE, text, name)
            self.assertIn("-fL -o .env " + ENV, text, name)
            self.assertIn("docker compose up -d", text[text.index(ENV):], name)

    def test_main_docker_steps_need_no_git(self):
        text = read("INSTALL.md")
        main = text[text.index("## A. Docker (recommended)"):text.index("### Build the image yourself")]
        self.assertNotIn("git clone", main)
        self.assertIn("ARM", main)

    def test_powershell_uses_the_real_curl(self):
        for block in re.findall(r"```powershell\n(.*?)```", read("INSTALL.md"), re.S):
            self.assertNotRegex(block, r"(?m)^curl ")     # in Windows PowerShell 5 "curl" is another command

    def test_clone_route_is_still_there(self):
        text = read("INSTALL.md")
        own = text[text.index("### Build the image yourself"):text.index("## B. pipx")]
        self.assertIn("git clone https://github.com/1maginated/sonomill", own)
        self.assertIn("cp .env.example .env", own)

    def test_updating_downloads_the_compose_file_again(self):
        for name in ("INSTALL.md", "docs/UPDATING.md"):
            self.assertIn("curl -fLO " + COMPOSE + "\ndocker compose pull && docker compose up -d", read(name), name)


if __name__ == "__main__":
    unittest.main()
