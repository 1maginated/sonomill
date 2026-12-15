"""beta_tag.py (15 Dec 2026, Beta channel): the Beta tag and notes for the main commit the tests just passed on.

.github/workflows/beta.yml runs it after every green Tests run on main. It prints the tag to create, like
v0.3.1-beta.4, or nothing when this commit gets no Beta:
  - the commit already has a version tag (a re-run, or the Release workflow tagged it);
  - the commit changes __version__ in sonomill/__init__.py: that is a release PR, and the Release workflow tags it.
A Beta is numbered after the version main says (sonomill/__init__.py, the last release): 0.3.0 -> 0.3.1-beta.N. It
sorts after 0.3.0 and before 0.3.1 or 0.4.0 (updatecheck.vkey), so a Beta server moves to the next release by itself.

    python .github/scripts/beta_tag.py [--notes notes.md] [--repo PATH]
The notes are the changelog.d files waiting for the next release (tools/changelog.py), so they say what the Beta has
that the last release does not.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_VER = re.compile(r'__version__\s*=\s*["\']([^"\']+)["\']')
_PLAIN = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-.+)?$")


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), r.stderr.strip()))
    return r.stdout


def version_at(repo, ref):
    """__version__ in sonomill/__init__.py at a commit, or None."""
    try:
        m = _VER.search(git(repo, "show", "%s:sonomill/__init__.py" % ref))
    except RuntimeError:
        return None
    return m.group(1) if m else None


def next_tag(repo):
    """-> (tag or None, why). Needs the tags fetched (actions/checkout with fetch-depth: 0)."""
    version = version_at(repo, "HEAD")
    m = _PLAIN.match(version or "")
    if not m:
        return None, "sonomill/__init__.py has no plain version"
    if [t for t in git(repo, "tag", "--points-at", "HEAD").split() if re.match(r"^v\d+\.\d+\.\d+", t)]:
        return None, "this commit already has a version tag"
    parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    if parents and version_at(repo, parents[0]) not in (None, version):
        return None, "this commit is a release (__version__ changed); the Release workflow tags it"
    base = "%s.%s.%d" % (m.group(1), m.group(2), int(m.group(3)) + 1)
    pat = re.compile(r"^v%s-beta\.(\d+)$" % re.escape(base))
    used = [int(x.group(1)) for x in map(pat.match, git(repo, "tag", "-l", "v%s-beta.*" % base).split()) if x]
    return "v%s-beta.%d" % (base, max(used, default=0) + 1), "after %s" % version


def notes(repo, tag, sha):
    sys.path.insert(0, str(Path(repo) / "tools"))
    import changelog as CL
    lines = ["A Beta for testing: main at %s, after the tests passed on Ubuntu and Windows. Servers on the Stable "
             "channel never install it; Beta servers with auto-install on take it in their update window." % sha[:12], ""]
    try:
        frags = CL.fragments(Path(repo) / "changelog.d")
    except ValueError:
        frags = []
    if frags:
        lines.append("New since the last release:")
        lines.append("")
        for kind in CL.KINDS:
            body = [t for _p, k, t in frags if k == kind]
            if body:
                lines += ["### %s" % kind.capitalize(), ""] + body + [""]
    else:
        lines.append("No changelog lines yet since the last release (a fix to tests, docs or tooling).")
    return "\n".join(lines).rstrip() + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--notes")
    ap.add_argument("--repo", default=str(REPO))
    a = ap.parse_args(argv)
    tag, why = next_tag(a.repo)
    print(why, file=sys.stderr)
    if tag:
        if a.notes:
            Path(a.notes).write_text(notes(a.repo, tag, git(a.repo, "rev-parse", "HEAD").strip()), encoding="utf-8")
        print(tag)
    return 0


if __name__ == "__main__":
    sys.exit(main())
