"""Release helper (8 Dec 2026): checks a version is ready to release and prints its CHANGELOG.md section.

Used by .github/workflows/release.yml, and handy by hand:
    python .github/scripts/release_notes.py 0.1.0 > notes.md
    python .github/scripts/release_notes.py --number v0.1.0      # the same check, prints only the number: 0.1.0
It fails (exit 1, reason on stderr) when the version is not semver (1.2.3), does not match
sonomill/__init__.py, has no "## [1.2.3] - YYYY-MM-DD" section with text in CHANGELOG.md, or changelog.d/ still has
fragments that were not folded in (15 Dec 2026). In the workflow the reason also goes to the run's summary page.
"""
import os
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


def number(typed):
    """The number in what someone typed: 'v0.1.0' and ' 0.1.0 ' are 0.1.0. The tag puts its own v in front."""
    return re.sub(r"^[vV]", "", typed.strip())


def check(version, repo=REPO):
    """Returns (notes, None) when ready, else (None, reason)."""
    version = number(version)
    pv = package_version(repo)
    if not SEMVER.match(version):
        return None, "%r is not a version like 1.2.3. The code on this branch is %s" % (version, pv)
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


def refuse(reason):
    """Says why on stderr and, inside GitHub Actions, on the run's summary page, which people see before the log."""
    print("Not ready to release: " + reason, file=sys.stderr)
    page = os.environ.get("GITHUB_STEP_SUMMARY")
    if page:
        with open(page, "a", encoding="utf-8") as f:
            f.write("### Not released\n\n%s.\n\nNothing was published. Fix this, then run the workflow again.\n"
                    % reason.rstrip("."))


def main(argv):
    args = argv[1:]
    only_number = args[:1] == ["--number"]
    if only_number:
        args = args[1:]
    if len(args) != 1:
        print("usage: release_notes.py [--number] <version>", file=sys.stderr)
        return 2
    notes, err = check(args[0])
    if err:
        refuse(err)
        return 1
    print(number(args[0]) if only_number else notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
