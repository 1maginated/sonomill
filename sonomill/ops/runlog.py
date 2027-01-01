r"""sonomill/ops/runlog.py, was runlog.py (21 Nov 2026, review item 6): one standard record per script run, so health checks read one file instead of 30 logs.

Python:
    from sonomill.ops import runlog
    with runlog.run("discovery") as r:      # writes start + end rows to digest\runs.jsonl; an exception is recorded, then re-raised
        ...
        r.count("downloaded", 12)            # any numbers worth seeing later
        r.note("YouTube said 7 videos unavailable")
PowerShell (end of a task script):
    python -m sonomill.ops.runlog record --name "Cloud Backup" --exit $LASTEXITCODE --msg "snapshot 1a2b3c"
Read:
    python -m sonomill.ops.runlog last              latest end row per name
Rows: {"name","event":"start"|"end","t","ok","exit","secs","counts","notes","error"}. digest\ is not in git (personal data).
"""
import argparse, json, os, sys, time, traceback
from contextlib import contextmanager
from pathlib import Path

try:
    from sonopaths import DIGEST
except Exception:
    DIGEST = Path.cwd() / "digest"
LOG = DIGEST / "runs.jsonl"


def _append(row):
    DIGEST.mkdir(parents=True, exist_ok=True)
    line = json.dumps(row, ensure_ascii=False)
    try:
        from sonomill.core import durable
        durable.append_line(str(LOG), line)
    except Exception:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


class _Run:
    def __init__(self, name):
        self.name, self.counts, self.notes, self.t0 = name, {}, [], time.time()

    def count(self, key, n=1):
        self.counts[key] = self.counts.get(key, 0) + n

    def note(self, text):
        self.notes.append(str(text)[:300])


@contextmanager
def run(name):
    r = _Run(name)
    _append({"name": name, "event": "start", "t": time.strftime("%Y-%m-%dT%H:%M:%S"), "pid": os.getpid()})
    try:
        yield r
    except BaseException as e:
        ok = isinstance(e, SystemExit) and e.code in (0, None)
        _append({"name": name, "event": "end", "t": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": ok,
                 "exit": getattr(e, "code", 1) if isinstance(e, SystemExit) else 1, "secs": round(time.time() - r.t0, 1),
                 "counts": r.counts, "notes": r.notes,
                 "error": None if ok else "".join(traceback.format_exception_only(type(e), e)).strip()[:500]})
        raise
    _append({"name": name, "event": "end", "t": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": True, "exit": 0,
             "secs": round(time.time() - r.t0, 1), "counts": r.counts, "notes": r.notes, "error": None})


def last():
    """{name: latest end row}"""
    out = {}
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            for line in f:
                try: row = json.loads(line)
                except ValueError: continue
                if row.get("event") == "end": out[row["name"]] = row
    except OSError:
        pass
    return out


def ends():
    """{name: [every end row, oldest first]}"""
    out = {}
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and row.get("event") == "end" and row.get("name"):
                    out.setdefault(row["name"], []).append(row)
    except OSError:
        pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record"); rec.add_argument("--name", required=True); rec.add_argument("--exit", type=int, default=0)
    rec.add_argument("--msg", default="")
    sub.add_parser("last")
    a = ap.parse_args(argv)
    try:   # 25 Nov 2026: `last` crashed on a song title the console code page cannot show
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    if a.cmd == "record":
        _append({"name": a.name, "event": "end", "t": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": a.exit == 0, "exit": a.exit,
                 "secs": None, "counts": {}, "notes": [a.msg] if a.msg else [], "error": None if a.exit == 0 else a.msg[:500]})
    else:
        for n, r in sorted(last().items()):
            print("%-4s %-28s %s exit %s %s" % ("ok" if r.get("ok") else "FAIL", n, r.get("t"), r.get("exit"), "; ".join(r.get("notes") or [])[:80]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
