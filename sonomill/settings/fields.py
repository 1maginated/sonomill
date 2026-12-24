r"""sonomill/settings/fields.py - plain settings of config.json, for the Settings pages (24 Dec 2026, roadmap 78f).

A page lists its settings as Field rows and gets the same rules for all of them: what is in force (an environment variable, then
the file, then the default), which ones a variable locks, checked changes, the change in words, and one careful save. Reading is
fresh every time, so the page shows a change made in the file too.
"""
import os
from dataclasses import dataclass

import sonopaths


@dataclass(frozen=True)
class Field:
    key: str                    # "block.name", or just "name" at the top level of config.json
    name: str                   # in the question before a save, and in the log
    kind: object                # "switch", "number", "text" or {value: words}
    default: object = None
    env: str = ""               # the environment variable that wins over the file
    lo: int = 0
    hi: int = 0
    longest: int = 200          # for text
    check: object = None        # for text: a function that returns the value to keep, or raises ValueError with the reason


def _put(raw, key, v):
    block, _, name = key.rpartition(".")
    if block:
        if not isinstance(raw.get(block), dict):
            raw[block] = {}
        raw = raw[block]
    raw[name] = v


class Fields:
    def __init__(self, *fields):
        self.all = {f.key: f for f in fields}

    def _env(self, f):
        return (os.environ.get(f.env) or "").strip() if f.env else ""

    def locked(self):
        """{setting: environment variable} for every setting one decides."""
        return {k: f.env for k, f in self.all.items() if self._env(f)}

    def _in_force(self, f, raw):
        block, _, name = f.key.rpartition(".")
        src = raw.get(block) if block else raw
        v = self._env(f) or (src.get(name) if isinstance(src, dict) else None)
        if f.kind == "switch":
            return sonopaths._as_bool(v, f.default)
        if f.kind == "number":
            try:
                return max(f.lo, min(f.hi, int(float(v))))
            except (TypeError, ValueError, OverflowError):
                return f.default
        if f.kind == "text":
            return v.strip() if isinstance(v, str) and v.strip() else f.default
        return v if isinstance(v, str) and v in f.kind else f.default

    def values(self):
        from sonomill.settings import storage
        raw = storage._read(sonopaths.CONFIG_FILE)
        return {k: self._in_force(f, raw) for k, f in self.all.items()}

    def choices(self):
        return {k: list(f.kind.items()) for k, f in self.all.items() if isinstance(f.kind, dict)}

    def _checked(self, f, v):
        if f.kind == "switch":
            if not isinstance(v, bool):
                raise ValueError("A switch is on or off.")
            return v
        if f.kind == "number":
            try:
                n = float(v) if not isinstance(v, bool) else None
                if n is None or n != int(n) or not f.lo <= n <= f.hi:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                raise ValueError("%s: a whole number from %d to %d." % (f.name[:1].upper() + f.name[1:], f.lo, f.hi)) from None
            return int(n)
        if f.kind == "text":
            if not isinstance(v, str) or len(v.strip()) > f.longest or any(ord(c) < 32 or c in "<>" for c in v.strip()):
                raise ValueError("%s: at most %d ordinary characters." % (f.name[:1].upper() + f.name[1:], f.longest))
            return f.check(v.strip()) if f.check else v.strip()
        if not isinstance(v, str) or v not in f.kind:
            raise ValueError("Pick one of the choices for %s." % f.name)
        return v

    def clean(self, changes):
        """The changes that differ from what is in force, checked. ValueError says what is wrong in plain words."""
        now, fixed, out = self.values(), self.locked(), {}
        for k, v in (changes or {}).items():
            f = self.all.get(k)
            if f is None:
                raise ValueError("Unknown setting.")
            v = self._checked(f, v)
            if v == now[k] or (f.kind == "text" and not v and now[k] == f.default):
                continue
            if k in fixed:
                raise ValueError("%s sets %s. Change it there." % (fixed[k], f.name))
            out[k] = v
        return out

    def describe(self, new):
        """The changes in words, for the question and the log."""
        def say(f, v):
            return ("on" if v else "off") if f.kind == "switch" else f.kind[v] if isinstance(f.kind, dict) else v if v != "" else "none"
        return "; ".join("%s: %s" % (self.all[k].name, say(self.all[k], v)) for k, v in new.items())

    def save(self, new, tag):
        from sonomill.settings import storage
        return storage._write(sonopaths.CONFIG_FILE, lambda raw: [_put(raw, k, v) for k, v in new.items()], tag)
