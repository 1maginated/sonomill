"""release_files.py (23 Dec 2026): the two files a Docker install needs, attached to every release.

.github/workflows/release.yml runs it before it creates the Release:
  - docker-compose.yml, exactly as in the repository;
  - env.example, the repository's .env.example with the ready-made image switched on, so `docker compose up -d` downloads
    Sonomill instead of building it. No dot in front: GitHub renames attached files that start with one.
People then need no copy of the repository, and the files always fit the release's image. .env.example in the repository
stays as it is: a clone builds its own code.

    python .github/scripts/release_files.py OUT_DIR
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
IMAGE = "ghcr.io/1maginated/sonomill:latest"
OFF = re.compile(r"^# (SONO_IMAGE=%s)$" % re.escape(IMAGE), re.M)


def env_example(text):
    """-> .env.example's text with the ready-made image switched on. Raises ValueError if its line isn't there once."""
    new, n = OFF.subn(r"\1", text)
    if n != 1:
        raise ValueError(".env.example: expected one line '# SONO_IMAGE=%s', found %d" % (IMAGE, n))
    return new


def write(out, repo=REPO):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    env = env_example((repo / ".env.example").read_text(encoding="utf-8"))
    compose = (repo / "docker-compose.yml").read_text(encoding="utf-8")
    for name, text in (("docker-compose.yml", compose), ("env.example", env)):
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    return sorted(p.name for p in out.iterdir())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: release_files.py OUT_DIR")
    try:
        print("\n".join(write(sys.argv[1])))
    except ValueError as e:
        sys.exit(str(e))
