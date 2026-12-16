"""image_tags.py (16 Dec 2026, GHCR images): the image tags to push for one release tag.

.github/workflows/images.yml runs it after the Release and Beta workflows publish a release (or by hand, to build one
again). It prints one image tag per line for ghcr.io/1maginated/sonomill:
  - the version itself, without the v: 0.3.1 or 0.3.1-beta.6 (never moves);
  - latest, for a stable release that is the newest stable release (what a "stable" server would install);
  - beta, for the newest release of either kind (what a "beta" server would install: updatecheck.pick).
Building an older tag again only refreshes its own version tag, so latest and beta never go backwards.

    python .github/scripts/image_tags.py v0.3.1 [--repo PATH]
A tag that isn't vX.Y.Z or vX.Y.Z-beta.N is refused (exit 2), so nothing else reaches the docker commands.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TAG = re.compile(r"^v(\d+\.\d+\.\d+)(-beta\.\d+)?$")


def _vkey():
    sys.path.insert(0, str(REPO))
    from updatecheck import vkey
    return vkey


def image_tags(tag, all_tags, vkey=None):
    """-> [image tags] for this release tag, given every tag in the repository. Raises ValueError for a bad tag."""
    m = TAG.match(tag or "")
    if not m:
        raise ValueError("not a release tag: %r (expected vX.Y.Z or vX.Y.Z-beta.N)" % (tag,))
    vkey = vkey or _vkey()
    releases = [t for t in set(all_tags) | {tag} if TAG.match(t)]
    stable = [t for t in releases if not TAG.match(t).group(2)]
    out = [tag[1:]]
    if not m.group(2) and max(stable, key=vkey) == tag:
        out.append("latest")
    if max(releases, key=vkey) == tag:
        out.append("beta")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("tag")
    ap.add_argument("--repo", default=str(REPO))
    a = ap.parse_args(argv)
    tags = subprocess.run(["git", "-C", a.repo, "tag", "--list", "v*"], capture_output=True, text=True, check=True).stdout
    try:
        print("\n".join(image_tags(a.tag, tags.split())))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
