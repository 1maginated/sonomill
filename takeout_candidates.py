#!/usr/bin/env python3
r"""takeout_candidates.py - Google Takeout watch history -> digest\yt-takeout-candidates.tsv (discovery candidates).

Songs you replayed on YouTube / YouTube Music that are NOT in the library: music-ish videos (Topic or VEVO channel, or a video id
in your music playlists / music library), played 3+ times or on 2+ days, last played in the past 12 months. Library = file stems in
D:\Music\library (named by YouTube id). Read-only on everything except the output file. Same columns as ytlistens.py's TSV.

  python takeout_candidates.py [--takeout DIR] [--days 365] [--no-write]
Source files: <DIR>\YouTube and YouTube Music\history\watch-history.html, playlists\*.csv, music (library and uploads)\*.csv
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, csv, glob, html, os, re, sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import songid  # noqa: E402  (split_title: the one artist/title splitter, 23 Nov 2026)
OUT = HERE / "digest" / "yt-takeout-candidates.tsv"
LIB = str(_sp.LIB)
MUSIC_LISTS = ("FULL PLAYLIST", "Gym", "Good vibes", "Sweaty", "peak jpop", "Songs to edit")
SKIP_TITLE = re.compile(r"\b(amv|edit|gameplay|tutorial|reaction|trailer|shorts?|podcast|interview|episode|full album|1 hour|playlist)\b", re.I)
ENTRY = re.compile(r'content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1">(.*?)</div>', re.S)
ROW = re.compile(r'^(?:Watched|Viewed)?\s*(?:&nbsp;|\s)*<a href="([^"]+)">(.*?)</a>(?:<br><a href="[^"]+">(.*?)</a>)?<br>(.*?)$', re.S)


def pdate(s):
    s = html.unescape(s).replace("<br>", "").replace("\u202f", " ").strip()
    s = re.sub(r"\s+[A-Z]{3,4}$", "", s)
    try:
        return datetime.strptime(s, "%b %d, %Y, %I:%M:%S %p")
    except ValueError:
        return None


def run(takeout, days, write=True):
    base = Path(takeout) / "YouTube and YouTube Music"
    lib = {Path(f).stem for f in glob.glob(LIB + r"\**\*.mp3", recursive=True)}
    music = set()
    for f in glob.glob(str(base / "playlists" / "*-videos.csv")):
        if any(k in os.path.basename(f) for k in MUSIC_LISTS):
            music |= {r["Video ID"] for r in csv.DictReader(open(f, encoding="utf-8", errors="replace"))}
    for f in glob.glob(str(base / "music (library and uploads)" / "*.csv")):
        music |= {r["Video ID"] for r in csv.DictReader(open(f, encoding="utf-8", errors="replace"))}
    raw = open(base / "history" / "watch-history.html", encoding="utf-8").read()
    g = defaultdict(lambda: {"n": 0, "days": set(), "first": None, "last": None})
    cut = datetime.now() - timedelta(days=days)
    for cell in ENTRY.findall(raw):
        m = ROW.match(cell.strip())
        if not m:
            continue
        url, title, chan, date = m.groups()
        v = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", html.unescape(url))
        dt = pdate(date)
        title, chan = html.unescape(title), html.unescape(chan or "")
        if not v or not dt or title.startswith("http") or v.group(1) in lib:
            continue
        if not (v.group(1) in music or chan.endswith("- Topic") or "vevo" in chan.lower()):
            continue
        e = g[v.group(1)]
        e["n"] += 1
        e["days"].add(dt.date())
        e["first"] = min(e["first"] or dt, dt)
        e["last"] = max(e["last"] or dt, dt)
        e["title"], e["chan"] = title, chan
    rows = []
    for vid, e in g.items():
        if e["last"] < cut or not (e["n"] >= 3 or len(e["days"]) >= 2) or SKIP_TITLE.search(e["title"]):
            continue
        artist, title = songid.split_title(e["title"], e["chan"])   # 23 Nov 2026: shared, bracket-aware (was split_artist)
        if artist and title:
            rows.append((e["n"], len(e["days"]), e, artist, title, vid))
    rows.sort(key=lambda r: (-r[1], -r[0]))
    if write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        lines = ["artist\ttitle\tplays\tdays\tfirst\tlast\turl"] + [
            "%s\t%s\t%d\t%d\t%s\t%s\thttps://www.youtube.com/watch?v=%s" % (
                a.replace("\t", " "), t.replace("\t", " "), n, d, e["first"].date(), e["last"].date(), v)
            for n, d, e, a, t, v in rows]
        OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows, len(lib), len(music)


def _owner_only():
    """The Takeout export is the owner's alone (multi-user plan 7 q1): any other user's run stops here."""
    import users
    if not users.has(users.current(), "takeout"):
        print("takeout_candidates: owner-only feature; nothing to do for %s" % users.current())
        sys.exit(0)


if __name__ == "__main__":
    _owner_only()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--takeout", default=str(HERE / "research" / "takeout-20261115" / "Takeout"))
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    rows, nlib, nmus = run(a.takeout, a.days, not a.no_write)
    print("takeout_candidates: %d library files, %d curated music ids, %d candidates%s" % (
        nlib, nmus, len(rows), "" if a.no_write else " -> " + str(OUT)))
    for n, d, e, art, tit, v in rows[:25]:
        print("%3d plays %3d days | %s - %s" % (n, d, art, tit))
