"""Keep the design tokens in step across Sonomill.

design-system/tokens/tokens.css is the source. This script:
  1. writes design-system/tokens/tokens.json (light and dark values, grouped, for tools such as Claude Design),
  2. copies tokens.css to sonoweb/static/tokens.css (the listener page cannot read files outside its static folder),
  3. with --check, writes nothing and exits 1 if either copy is stale or the dashboard's tokens.css disagrees.

Run from the repo root:  python design-system/scripts/sync_tokens.py [--check]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "design-system" / "tokens" / "tokens.css"
JSON_OUT = ROOT / "design-system" / "tokens" / "tokens.json"
SONOWEB = ROOT / "sonoweb" / "static" / "tokens.css"
DASHBOARD = ROOT / "dashboard" / "static" / "app" / "css" / "tokens.css"

GROUPS = [
    ("color.backdrop", ("backdrop", "shell")),
    ("color.surface", ("surface", "side", "line", "card-edge", "scrim")),
    ("color.ink", ("ink", "text", "on-ink", "white")),
    ("color.brand", ("brand", "on-brand")),
    ("color.chart", ("chart-",)),
    ("color.status", ("sig-",)),
    ("radius", ("r-",)),
    ("space", ("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "pad", "gap", "shell-margin", "side-w")),
    ("shadow", ("shadow-", "blur")),
    ("type", ("font", "mono", "body-", "fs-", "fw-", "track-")),
    ("motion", ("ease",)),
    ("size", ("hit",)),
]


def block(css, selector):
    i = css.find(selector + " {")
    if i < 0:
        return {}
    j = css.index("}", i)
    return dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+);", css[i:j]))


def group_of(name):
    for g, prefixes in GROUPS:
        for p in prefixes:
            if name == p or name.startswith(p if p.endswith("-") else p + "-") or name == p.rstrip("-"):
                return g
    return "other"


def build_json(css):
    light, dark = block(css, ":root"), block(css, ':root[data-theme="dark"]')
    out = {"$description": "Sonomill design tokens. Source: design-system/tokens/tokens.css. Generated; do not edit by hand.",
           "modes": ["light", "dark"]}
    for name, val in light.items():
        node = out
        for part in group_of(name).split("."):
            node = node.setdefault(part, {})
        entry = {"$value": val.strip(), "css": f"var(--{name})"}
        if name in dark:
            entry["dark"] = dark[name].strip()
        node[name] = entry
    return json.dumps(out, indent=2) + "\n"


def dashboard_drift(css):
    """Tokens the dashboard defines whose light or dark value differs from the design system."""
    dash = DASHBOARD.read_text(encoding="utf-8")
    bad = []
    for sel in (":root", ':root[data-theme="dark"]'):
        ds, db = block(css, sel), block(dash, sel)
        for k, v in db.items():
            if k in ds and ds[k].strip() != v.strip():
                bad.append(f"{sel} --{k}: dashboard {v.strip()!r} vs design system {ds[k].strip()!r}")
            if k not in ds:
                bad.append(f"{sel} --{k}: in the dashboard but not in the design system")
    return bad


def main(argv):
    check = "--check" in argv
    css = SRC.read_text(encoding="utf-8")
    want_json = build_json(css)
    problems = []
    if check:
        if not JSON_OUT.exists() or JSON_OUT.read_text(encoding="utf-8") != want_json:
            problems.append("design-system/tokens/tokens.json is stale")
        if not SONOWEB.exists() or SONOWEB.read_text(encoding="utf-8") != css:
            problems.append("sonoweb/static/tokens.css is not a copy of design-system/tokens/tokens.css")
    else:
        JSON_OUT.write_text(want_json, encoding="utf-8")
        SONOWEB.write_text(css, encoding="utf-8")
        print("wrote", JSON_OUT.relative_to(ROOT), "and", SONOWEB.relative_to(ROOT))
    problems += dashboard_drift(css)
    for p in problems:
        print("DRIFT:", p)
    if check and problems:
        print("Fix: edit design-system/tokens/tokens.css, then run python design-system/scripts/sync_tokens.py")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
