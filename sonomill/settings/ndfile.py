r"""sonomill/settings/ndfile.py - changing single values in navidrome.toml (25 Dec 2026, roadmap 78m).

Navidrome doesn't start with a file it can't read, so a change is made in the text (comments and order stay) and then proved: the
file is read before and after, and the only difference may be the values that were asked for. Anything else raises Unclear and the file
stays as it is. Setting names count without capitals, as Navidrome reads them.
"""
import json
import tomllib


class Unclear(ValueError):
    """The file is written in a way Sonomill doesn't change; the message says what is in the way."""


def parse(text):
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        where = str(e).rpartition("(at ")[2].rstrip(")") if "(at " in str(e) else "somewhere"
        raise Unclear("The file has a mistake in it (%s), so Navidrome won't start with it. Put that right first." % where) from None


def flat(tree, before=""):
    """{"scanner.schedule": value}. Two names that differ only in capitals are one setting to Navidrome, and one of them gets lost."""
    out, seen = {}, set()
    for k, v in tree.items():
        name = before + k.lower()
        if name in seen:
            raise Unclear("The file has %s twice, with different capitals. Take one out first." % k)
        seen.add(name)
        if isinstance(v, dict):
            out.update(flat(v, name + "."))
        else:
            out[name] = v
    return out


def value(v):
    """A switch, a number or a text as TOML writes it."""
    if isinstance(v, bool):
        return "true" if v else "false"
    return json.dumps(v, ensure_ascii=False)


def _statements(text):
    """[(text, what it says)]: the file cut into headers, settings, comments and empty lines. One that spans lines stays whole."""
    out, part = [], ""
    for line in text.splitlines(keepends=True):
        part += line
        try:
            out.append((part, tomllib.loads(part)))
        except tomllib.TOMLDecodeError:
            continue
        part = ""
    if part:
        raise Unclear("The file is written in a way Sonomill can't change safely.")
    return out


def _path(tree):
    """The names in a header like [a.b], as they are written."""
    out = []
    while isinstance(tree, dict) and len(tree) == 1:
        (k, tree), = tree.items()
        out.append(k)
    return out


def _comment(part, says):
    """What stands behind the value: "  # why", or ""."""
    for i, c in enumerate(part):
        if c == "#":
            try:
                if tomllib.loads(part[:i]) == says:
                    start = len(part[:i].rstrip())
                    return part[start:].rstrip("\r\n")
            except tomllib.TOMLDecodeError:
                pass
    return ""


def _put(text, key, v, end):
    names, want = key.split("."), key.lower()
    table, head, first, spelled = [], None, None, None
    parts = _statements(text)
    for i, (part, says) in enumerate(parts):
        if part.lstrip().startswith("["):
            first = i if first is None else first
            table = _path(says)
            if len(names) > 1 and [t.lower() for t in table] == [n.lower() for n in names[:-1]]:
                head = i
            continue
        if not says:
            continue
        here = ".".join(t.lower() for t in table)
        got = flat(says, here + "." if here else "")
        if want in got:
            new = "%s= %s%s" % (part.partition("=")[0], value(v), _comment(part, says))
            parts[i] = (new + (end if part.endswith(("\n", "\r")) else ""), None)
            return "".join(p for p, _ in parts)
        if not table and len(names) > 1:
            spelled = next((k for k in says if k.lower() == names[0].lower()), spelled)
    if head is not None:                                               # its table is there: a line of its own under the header
        at, line = head + 1, "%s = %s" % (names[-1], value(v))
    else:
        at, line = len(parts) if first is None else first, "%s = %s" % (".".join([spelled or names[0]] + names[1:]), value(v))
    if at and not parts[at - 1][0].endswith(("\n", "\r")):
        parts[at - 1] = (parts[at - 1][0] + end, None)
    parts.insert(at, (line + end, None))
    return "".join(p for p, _ in parts)


def change(text, changes):
    """The file with {"Scanner.Schedule": "@every 1h", ...} in it, and nothing else different. Raises Unclear."""
    was = flat(parse(text))
    old = [k for k in was if k.startswith("nd_") and k[3:].replace("_", ".") in {c.lower() for c in changes}]
    if old:
        raise Unclear("The file has %s in it, the name for Docker. Navidrome stops when both names are there, so take that line out first." % old[0].upper())
    end = "\r\n" if "\r\n" in text else "\n"
    new = text
    for k, v in changes.items():
        new = _put(new, k, v, end)
    want = dict(was, **{k.lower(): v for k, v in changes.items()})
    try:
        ok = flat(parse(new)) == want
    except Unclear:
        ok = False
    if not ok:
        raise Unclear("The file is written in a way Sonomill can't change safely.")
    return new
