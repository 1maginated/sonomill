"""Changelog fragments (15 Dec 2026): each PR adds its own small file in changelog.d/ instead of editing CHANGELOG.md.

Two open PRs that both added a line under Unreleased used to conflict as soon as one merged. A fragment is a new file
with its own name, so PRs never touch the same lines. When a release is prepared, the fragments are folded into
CHANGELOG.md in one go (docs/RELEASING.md).

    python tools/changelog.py             # check the fragments and show what Unreleased will say
    python tools/changelog.py --collect   # move every fragment into CHANGELOG.md under Unreleased, delete the files

A fragment is changelog.d/<topic>.<kind>.md, where kind is one of added, changed, deprecated, removed, fixed or
security (the Keep a Changelog headings). Its text is one or more "- " lines, written for installers and listeners.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
KINDS = ("added", "changed", "deprecated", "removed", "fixed", "security")      # Keep a Changelog's order
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*\.(%s)\.md$" % "|".join(KINDS))
SKIP = {"README.md", ".gitkeep"}


def fragments(folder):
    """[(path, kind, text)] sorted by file name. Raises ValueError naming every bad fragment."""
    out, bad = [], []
    for p in sorted(Path(folder).iterdir()) if Path(folder).is_dir() else []:
        if p.name in SKIP or p.is_dir():
            continue
        m = NAME.match(p.name)
        text = p.read_text(encoding="utf-8").strip() if p.is_file() else ""
        if not m:
            bad.append("%s: name it <topic>.<kind>.md, kind one of %s" % (p.name, ", ".join(KINDS)))
        elif not text.startswith("- "):
            bad.append("%s: write it as one or more lines starting with \"- \"" % p.name)
        elif re.search(r"^#", text, re.M):
            bad.append("%s: no headings; the file name gives the section" % p.name)
        else:
            out.append((p, m.group(1), text))
    if bad:
        raise ValueError("\n".join(bad))
    return out


def _unreleased(text):
    """(start, end) of the body under '## [Unreleased]', up to the next '## ' heading."""
    m = re.search(r"^## \[Unreleased\][^\n]*\n", text, re.M)
    if not m:
        raise ValueError("CHANGELOG.md has no '## [Unreleased]' heading")
    nxt = re.search(r"^## ", text[m.end():], re.M)
    return m.end(), (m.end() + nxt.start()) if nxt else len(text)


def merge(changelog, frags):
    """CHANGELOG.md text with the fragments added at the end of their '### Kind' sections under Unreleased."""
    start, end = _unreleased(changelog)
    body = changelog[start:end]
    # split the Unreleased body into its ### sections, keeping any text before the first one
    parts = re.split(r"^### (.+)\n", body, flags=re.M)
    lead, sections = parts[0], {}
    order = []
    for i in range(1, len(parts), 2):
        name = parts[i].strip()
        order.append(name)
        sections[name] = parts[i + 1].strip("\n")
    for _p, kind, text in sorted(frags, key=lambda f: KINDS.index(f[1])):
        title = kind.capitalize()
        if title not in sections:              # a new section goes after the ones already there
            sections[title] = ""
            order.append(title)
        sections[title] = (sections[title] + "\n" + text).strip("\n")
    new = (lead.strip("\n") + "\n\n" if lead.strip() else "\n") + "".join(
        "### %s\n\n%s\n\n" % (k, sections[k]) for k in order if sections[k].strip())
    return changelog[:start] + new + changelog[end:].lstrip("\n")


def main(argv, repo=REPO):
    folder, path = repo / "changelog.d", repo / "CHANGELOG.md"
    try:
        frags = fragments(folder)
        text = merge(path.read_text(encoding="utf-8"), frags)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 1
    if "--collect" in argv:
        path.write_text(text, encoding="utf-8")
        for p, _k, _t in frags:
            p.unlink()
        print("Moved %d fragment(s) into CHANGELOG.md." % len(frags))
        return 0
    start, end = _unreleased(text)
    print("## [Unreleased]\n" + text[start:end].rstrip() + "\n")
    print("(%d fragment(s) in changelog.d/, all fine)" % len(frags), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
