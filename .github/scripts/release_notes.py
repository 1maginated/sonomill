"""Release helper (8 Dec 2026): checks a version is ready to release and prints its CHANGELOG.md section.

Used by .github/workflows/release.yml, and handy by hand:
    python .github/scripts/release_notes.py 0.1.0 > notes.md
It fails (exit 1, reason on stderr) when the version is not semver (1.2.3), does not match
sonomill/__init__.py, has no "## [1.2.3] - YYYY-MM-DD" section with text in CHANGELOG.md, or changelog.d/ still has
fragments that were not folded in (15 Dec 2026).
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
REPO_URL = "https://github.com/1maginated/sonomill"
# A Markdown link whose target is a path in the repo: not a URL (scheme:), not an anchor (#), not site-absolute (/).
RELATIVE_LINK = re.compile(r"\]\((?![a-zA-Z][a-zA-Z0-9+.-]*:|#|/)([^)\s]+)\)")


def package_version(repo=REPO):
    text = (repo / "sonomill" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.M)
    return m.group(1) if m else None


def section(changelog_text, version):
    """The body under '## [version] - date', up to the next '## ' heading, stripped. None when missing."""
    head = re.compile(r"^## \[" + re.escape(version) + r"\] - \d{4}-\d{2}-\d{2}\s*$", re.M)
    m = head.search(changelog_text)
    if not m:
        return None
    rest = changelog_text[m.end():]
    nxt = re.search(r"^## ", rest, re.M)
    body = rest[: nxt.start()] if nxt else rest
    # Drop the link references at the bottom of the file if this is the last section.
    body = re.sub(r"^\[[^\]]+\]: \S+\s*$", "", body, flags=re.M)
    return body.strip() or None


def absolute_links(text, version):
    """Points relative links at the file in the tagged tree. On the Release page a link like (INSTALL.md) would
    otherwise resolve under /releases/tag/ and 404."""
    base = "%s/blob/v%s/" % (REPO_URL, version)
    return RELATIVE_LINK.sub(lambda m: "](%s%s)" % (base, m.group(1)), text)


def check(version, repo=REPO):
    """Returns (notes, None) when ready, else (None, reason)."""
    version = version.strip().lstrip("v")
    if not SEMVER.match(version):
        return None, "%r is not a version like 1.2.3" % version
    pv = package_version(repo)
    if pv != version:
        return None, "sonomill/__init__.py says %s, not %s: bump __version__ first" % (pv, version)
    left = sorted(p.name for p in (repo / "changelog.d").glob("*.md") if p.name != "README.md") \
        if (repo / "changelog.d").is_dir() else []
    if left:
        return None, "changelog.d/ still has %s: run python tools/changelog.py --collect first" % ", ".join(left)
    notes = section((repo / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if not notes:
        return None, "CHANGELOG.md has no '## [%s] - YYYY-MM-DD' section with notes" % version
    return absolute_links(notes, version), None


def main(argv):
    if len(argv) != 2:
        print("usage: release_notes.py <version>", file=sys.stderr)
        return 2
    notes, err = check(argv[1])
    if err:
        print("Not ready to release: " + err, file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
