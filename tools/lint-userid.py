r"""lint-userid.py (21 Nov 2026, multi-user slice 2, docs/MULTI_USER_PLAN.md 5.5): static check that every read of
Navidrome's per-user tables names a user.

    python tools/lint-userid.py            list offenders in the live scripts; exit 1 if any
    python tools/lint-userid.py --all      also scan one-off and backtest scripts (report only)

A statement passes when `user_id` (or ndread.plays / ndread.annotations) appears within its next few lines, or when the
line or one of the two lines above carries the marker `all-users` with a reason (song identity, server-state probes).
Read-only; it never imports the scripts it checks.
"""
import re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sonopaths  # noqa: E402

TABLES = re.compile(r"\b(from|join)\s+(scrobbles|annotation|playqueue)\b", re.I)
# 21 Nov 2026 (listener isolation): every read of the song table names the user's own library (ndread.lib_sql), or is a
# join from that user's scrobbles, or carries the marker `all-libraries` with a reason.
MEDIA = re.compile(r"\b(from|join)\s+media_file\b(?!_)", re.I)
WINDOW = 4                       # lines after the match that may hold the user filter
SKIP_PARTS = {"retired", "agent-backups", "audit", "_dev", "__pycache__", "tests", "_archive"}
# Not pipelines: one-off studies, backtests and probes. Scanned with --all only.
ONE_OFF = re.compile(r"(backtest|_check\.py$|-probe|probe_|patch-|_eval\.py$|lint-userid\.py$)")


def files(include_one_off):
    roots = [(sonopaths.NAV, "*.py"), (sonopaths.NAV / "sonomill", "**/*.py"), (sonopaths.NAV / "sonoweb", "*.py"), (sonopaths.NAV / "dashboard", "*.py"), (sonopaths.NAV / "dashboard" / "panels", "*.py"),
             (sonopaths.MUSIC, "*.py")]
    for root, pat in roots:
        for p in sorted(root.glob(pat)):
            if ".bak" in p.name or SKIP_PARTS & set(p.parts):
                continue
            if ONE_OFF.search(p.name) and not include_one_off:
                continue
            yield p


def check(path):
    out = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        ahead = "\n".join(lines[i:i + 1 + WINDOW])
        before = "\n".join(lines[max(0, i - 2):i + 1])
        if TABLES.search(line) and not ("user_id" in ahead or "all-users" in before):
            out.append((i + 1, line.strip()[:110]))
        elif MEDIA.search(line) and not TABLES.search(line):
            near = "\n".join(lines[max(0, i - 2):i + 1 + WINDOW])
            if not ("lib_sql" in near or "library_id" in near or "user_id" in ahead or "all-libraries" in before):
                out.append((i + 1, "[library] " + line.strip()[:100]))
    return out


def main(argv):
    allf = "--all" in argv
    bad = 0
    for p in files(allf):
        for n, text in check(p):
            bad += 1
            print("%s:%d  %s" % (p, n, text))
    print("%d unscoped read(s) of scrobbles/annotation/playqueue or of media_file without a library%s" % (bad, " (incl. one-off scripts)" if allf else ""))
    return 1 if bad and not allf else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
