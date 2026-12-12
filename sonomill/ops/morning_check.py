#!/usr/bin/env python3
r"""sonomill/ops/morning_check.py, was morning-check.py - did last night's runs do what the 20 Nov changes intended? (written 20 Nov 2026; read-only)

Checks, each as ok / CHECK with the evidence:
  1. curator (3:30 AM): today's lines in digest\curator-apply.log; the two legacy lists retired; at most 6 changes
  2. Rediscover: song count in Navidrome (the 21-day window should fill it)
  3. Daily mixes (4 AM): no track from digest\mix-exclude.json (mixes, loops, AMV edits) in any "Daily - " playlist
  4. Boot Check: the last result line in digest\boot-check.log and the 7-day stability counts
  5. Second lyrics source: lines in lyrics-second.tsv written since yesterday
  6. Now Playing poll: starts recorded in the last 24 h
  7. Doc Maintenance: today's report in digest\doc-maint\ (added 21 Nov 2026)
  8. Feeds from feedhealth.py: listen receiver up, Now Playing poll running, Navidrome DB backup under 26 h (21 Nov 2026),
     and (multi-user) one "listener <uid>" line per other listener plus "public link" (Funnel, failed logins)
Writes nothing except its own report digest\morning-check.md.
  python -m sonomill.ops.morning_check     (or: sonomill script morning-check.py)
"""
import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(str(_sp.NAV))
OUT = HERE / "digest" / "morning-check.md"


def main(argv=None):
    # 22 Nov 2026 (DX review): --help prints this header; before, any argument ran every check and rewrote the report
    import argparse
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.path.insert(0, str(HERE))
    import dbsnap
    res = []
    today = time.strftime("%Y-%m-%d")
    # 1 curator
    lines = [l for l in (HERE / "digest" / "curator-apply.log").read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith(today)]
    retired = [l for l in lines if "retired" in l]
    legacy = [l for l in retired if "Hidden in your library" in l or "Try the edge" in l]
    res.append(("curator ran today", bool(lines), "%d log lines, %d retired (%d legacy)" % (len(lines), len(retired), len(legacy))))
    # 2-3 Navidrome playlists
    import ndread   # 26 Nov 2026 (OPS-08): ndread's shared snapshot instead of an own copy
    con = ndread.connect(row_factory=None)
    try:
        pl = {n: (pid, c) for pid, n, c in con.execute("select id, name, song_count from playlist")}
        red = pl.get("Rediscover", (None, 0))[1]
        res.append(("Rediscover has songs", red > 0, "%d songs" % red))
        res.append(("legacy lists gone", "Hidden in your library" not in pl and "Try the edge" not in pl, "%d playlists in all" % len(pl)))
        try:
            ex = set(json.loads((HERE / "digest" / "mix-exclude.json").read_text(encoding="utf-8")).get("stems") or [])
        except Exception:
            ex = set()
        bad = []
        for name, (pid, _c) in pl.items():
            if name.startswith("Daily - "):
                # all-libraries: the tracks of one of this user's own playlists (pid), whatever library they sit in
                for (path,) in con.execute("select m.path from playlist_tracks t join media_file m on m.id = t.media_file_id where t.playlist_id = ?", (pid,)):
                    stem = str(path).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
                    if stem in ex:
                        bad.append("%s: %s" % (name, stem))
        res.append(("no mixes or AMV edits in Daily mixes", not bad, "; ".join(bad[:5]) or "%d excluded tracks checked" % len(ex)))
    finally:
        con.close()
    # 4 boot check (Windows task; 30 Nov 2026: an install on the built-in scheduler has none, containers restart themselves)
    bc = HERE / "digest" / "boot-check.log"
    if bc.exists():
        bl = bc.read_text(encoding="utf-8", errors="replace").splitlines()
        last = bl[-1] if bl else ""
        try:
            st = json.loads((HERE / "digest" / "boot-check.json").read_text(encoding="utf-8-sig")).get("stability")
        except Exception:
            st = None
        res.append(("last Boot Check ok", "ok=True" in last, last[:160] + ("  stability %s" % st if st else "")))
    # 5 lyrics
    lt = HERE / "lyrics-second.tsv"
    n_new = 0
    if lt.exists():
        cut = time.time() - 86400
        for l in lt.read_text(encoding="utf-8").splitlines()[1:]:
            p = l.split("\t")
            if len(p) >= 3 and p[1] == "hit" and float(p[2]) >= cut:
                n_new += 1
    res.append(("second lyrics source saved lyrics", n_new > 0, "%d new .txt in 24 h" % n_new))
    # 6 poller
    npf = HERE / "digest" / "nowplaying-api.jsonl"
    n_np = 0
    if npf.exists():
        cut = time.time() - 86400
        n_np = sum(1 for l in npf.read_text(encoding="utf-8").splitlines() if l.strip() and json.loads(l).get("t", 0) >= cut)
    res.append(("Now Playing poll recorded starts", n_np > 0, "%d starts in 24 h (0 is fine if nothing was played)" % n_np))
    # 7 Doc Maintenance (first run 21 Nov 5:40 AM): today's report in digest\doc-maint\
    dm = sorted((HERE / "digest" / "doc-maint").glob("%s-*.md" % today.replace("-", ""))) if (HERE / "digest" / "doc-maint").exists() else []
    if (HERE / "digest" / "doc-maint").exists() or _sp.SCHEDULER == "windows":   # 30 Nov 2026: an owner-only task
        res.append(("Doc Maintenance wrote today's report", bool(dm), dm[-1].name if dm else "no digest\\doc-maint\\%s-*.md" % today.replace("-", "")))
    # 8 feeds (21 Nov 2026): listen receiver, Now Playing poll, Navidrome DB backup; same rules as the Server health card
    try:
        import feedhealth
        for a in feedhealth.check():
            res.append(("feed: " + a["name"], a["level"] in ("ok", "info"), a["text"]))
    except Exception as e:
        res.append(("feed checks ran", False, "feedhealth failed: %s" % e))
    L = ["# Morning check, %s" % time.strftime("%Y-%m-%d %H:%M"), "", "| check | result | evidence |", "|---|---|---|"]
    L += ["| %s | %s | %s |" % (n, "ok" if ok else "CHECK", ev.replace("|", "/")) for n, ok, ev in res]
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    for n, ok, ev in res:
        print("%-42s %-6s %s" % (n, "ok" if ok else "CHECK", ev[:110]))
    print("written", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
