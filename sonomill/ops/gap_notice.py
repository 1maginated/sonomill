#!/usr/bin/env python3
r"""gap-notice.py - tells you when the server was off long enough that phone plays may be missing (15 Nov 2026).

Why: when the server is down, the phone plays offline and Navidrome may never hear about those plays (see
research\ideas-plans-20261115.md, plan 1). This looks for holes in digest\metrics-history.jsonl (one sample a minute while the
server runs) and, for any hole of GAP_HOURS or more that you have not dealt with yet, writes a notice that says what to do.
Since 23 Nov 2026 it also counts the time Navidrome did not answer those samples while the PC ran (nav_ms null), which is
how the 20 Nov outage (Docker Desktop down 00:28 to 14:55) went unreported. Each gap says which kind it was.

READ-ONLY apart from its own outputs:  digest\gap-notice.json  and  digest\gap-notice.md
Nothing is changed in Navidrome, music files or the other digest files. Safe to run every night.

  python -m sonomill.ops.gap_notice                 look for gaps, write the notice files
  python -m sonomill.ops.gap_notice --hours 6       change the threshold (default 4)
  python -m sonomill.ops.gap_notice --handled 2026-11-20T00:00 2026-11-22T00:00 "screenshot matched"
                                       record a gap as dealt with so it stops being reported

Gaps already handled: 3 to 14 Nov 2026 (listening-gap-ampsonic-2026-11.json, gapplays.py). They are pre-seeded below.
"""
import argparse, json, sys
from datetime import datetime, timezone
from pathlib import Path

import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths

HERE = Path(str(sonopaths.NAV))
HIST = HERE / "digest" / "metrics-history.jsonl"
OUT_JSON = HERE / "digest" / "gap-notice.json"
OUT_MD = HERE / "digest" / "gap-notice.md"
HANDLED = HERE / "digest" / "gap-notice-handled.json"
SEED = [{"from": "2026-11-01T00:00", "to": "2026-11-14T23:59", "note": "AmpSonic top-10 screenshot matched (gapplays.py); the outage began late on 1 Nov"}]
LOCAL_OFFSET = -4 * 3600  # Trinidad is UTC-4 all year


def local(t):
    return datetime.fromtimestamp(t + LOCAL_OFFSET, tz=timezone.utc).replace(tzinfo=None)


def parse_local(s):
    return datetime.fromisoformat(s)


def load_samples():
    """[(t, navidrome_answered)], oldest first. nav_ms is the dashboard's Navidrome probe in milliseconds; it is null in
    metrics-history.jsonl when Navidrome did not answer while the PC itself was running."""
    out = []
    with open(HIST, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
                v = r.get("nav_ms")
                out.append((int(r["t"]), isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0))
            except Exception:
                continue
    out.sort()
    return out


KIND_TEXT = {"pc": "the PC or the dashboard was off",
             "navidrome": "Navidrome did not answer while the PC ran",
             "navidrome+pc": "the PC was off and Navidrome did not answer"}


def find_gaps(samples, limit):
    """[(start, end, kinds)] of windows `limit` seconds or longer in which phone plays could not reach Navidrome.
    "pc": no samples at all (the PC or the dashboard was off). "navidrome" (23 Nov 2026, LST-01): samples kept coming but
    Navidrome did not answer them; on 20 Nov Docker Desktop failed to start and Navidrome was down 00:28 to 14:55 with
    the PC up, which the old samples-only check never reported. Overlapping windows merge into one (a PC-off hole of
    10 min or more inside a Navidrome outage marks it "navidrome+pc"); only the merged windows must reach `limit`."""
    raw = [[x, y, {"pc"}] for (x, _a), (y, _b) in zip(samples, samples[1:]) if y - x >= min(limit, 600)]
    start = None
    for t, ok in samples:
        if not ok and start is None:
            start = t
        elif ok and start is not None:
            raw.append([start, t, {"navidrome"}]); start = None
    if start is not None:
        raw.append([start, samples[-1][0], {"navidrome"}])        # still not answering at the newest sample
    merged = []
    for g in sorted(raw, key=lambda g: g[0]):
        if merged and g[0] < merged[-1][1]:        # strict: two PC-off holes one sample apart stay two (as before)
            merged[-1][1] = max(merged[-1][1], g[1]); merged[-1][2] |= g[2]
        else:
            merged.append(g)
    return [(a, b, k) for a, b, k in merged if b - a >= limit]


def load_handled():
    if HANDLED.exists():
        try:
            return json.loads(HANDLED.read_text(encoding="utf-8"))
        except Exception:
            pass
    return list(SEED)


def overlaps_handled(a, b, handled):
    for h in handled:
        try:
            if a >= parse_local(h["from"]) and b <= parse_local(h["to"]):
                return True
        except Exception:
            continue
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--handled", nargs=3, metavar=("FROM", "TO", "NOTE"))
    a = ap.parse_args()
    handled = load_handled()
    if a.handled:
        handled.append({"from": a.handled[0], "to": a.handled[1], "note": a.handled[2]})
        HANDLED.write_text(json.dumps(handled, indent=1), encoding="utf-8")
        print("recorded as handled:", a.handled)
        return 0
    if not HANDLED.exists():
        HANDLED.write_text(json.dumps(handled, indent=1), encoding="utf-8")
    if not HIST.exists():
        print("no metrics history file; nothing to compare")
        return 0
    samples = load_samples()
    ts = [t for t, _ok in samples]
    if len(ts) < 2:
        print("metrics history too short")
        return 0
    gaps = []
    for x, y, kinds in find_gaps(samples, a.hours * 3600):
        s, e = local(x), local(y)
        gaps.append({"from": s.isoformat(timespec="minutes"), "to": e.isoformat(timespec="minutes"),
                     "hours": round((y - x) / 3600.0, 1), "kind": "+".join(sorted(kinds)),
                     "handled": overlaps_handled(s, e, handled)})
    new = [g for g in gaps if not g["handled"]]
    res = {"checked": datetime.now().isoformat(timespec="minutes"), "threshold_hours": a.hours,
           "samples": len(ts), "history_from": local(ts[0]).isoformat(timespec="minutes"),
           "gaps_total": len(gaps), "gaps_to_deal_with": new, "gaps_handled": [g for g in gaps if g["handled"]]}
    OUT_JSON.write_text(json.dumps(res, indent=1), encoding="utf-8")
    lines = ["# Listening gap notice", "", "Checked %s. Looks for server downtime of %g hours or more: the PC off (no minute-by-minute "
             "health samples) or Navidrome not answering them." % (res["checked"], a.hours), ""]
    if new:
        total = sum(g["hours"] for g in new)
        lines += ["**%d gap(s) not dealt with yet (%.1f h in total).** Plays made on the phone in these windows may be missing from Navidrome:" % (len(new), total), ""]
        for g in new:
            lines.append("- %s to %s (%.1f h; %s)" % (g["from"].replace("T", " "), g["to"].replace("T", " "), g["hours"],
                                                      KIND_TEXT.get(g["kind"], g["kind"])))
        try:   # 30 Nov 2026 (section C): the screenshot recovery is AmpSonic-only and has a player switch
            from sonomill.listening import gapplays
            recover = gapplays.switch_on()
        except Exception:
            recover = True
        lines += ["", "What to do: open AmpSonic's statistics screen and screenshot it, then ask for the gap match (listening-gap-match.py and gapplays.py)."
                  if recover else "What to do: plays made offline in these windows are lost unless the player app uploads them later; nothing to run.",
                  "When done: python -m sonomill.ops.gap_notice --handled FROM TO \"note\""]
    else:
        lines.append("No new gaps. Nothing to do.")
    if res["gaps_handled"]:
        lines += ["", "Already dealt with: " + "; ".join("%s to %s" % (g["from"][:10], g["to"][:10]) for g in res["gaps_handled"])]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("samples %d since %s; gaps >= %g h: %d (%d not dealt with)" % (len(ts), res["history_from"], a.hours, len(gaps), len(new)))
    for g in gaps:
        print("  %s -> %s  %.1f h  %s  (%s)" % (g["from"], g["to"], g["hours"], "handled" if g["handled"] else "NEW", g["kind"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
