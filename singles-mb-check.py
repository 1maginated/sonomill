#!/usr/bin/env python3
r"""singles-mb-check.py - step 1 of singles-multi-rename: check the Last.fm album suggestions against MusicBrainz (20 Nov 2026).

Input:  digest\singles-multi-candidates.tsv  (artist, yt_title, suggested_album; written by _probe_singles4.py, 159 rows on 19 Nov)
Output: digest\singles-mb-check.tsv           one row per candidate with verdict pass / fail / unsure and the evidence
READ-ONLY: it changes no music file, tag or database. It only sends artist, title and album text to the public MusicBrainz search
API, one request per second as MusicBrainz asks, with a generic User-Agent.

A suggestion PASSES only when MusicBrainz has a recording whose title matches the song, credited to the same artist, on a release
whose title matches the suggested album. "unsure" = the song and artist were found but on other albums (the list is shown);
"fail" = nothing matching. Only "pass" rows go to the writer (albums-apply.py style, with backup and rollback) after the owner's OK.

  python singles-mb-check.py                 check every candidate (about 3 minutes for 159)
  python singles-mb-check.py --limit 10      first 10 only
  python singles-mb-check.py --one "Radiohead" "Creep" "Pablo Honey"   check one triple and print the evidence
"""
import argparse, csv, json, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

HERE = Path(__file__).resolve().parent
IN_TSV = HERE / "digest" / "singles-multi-candidates.tsv"
OUT_TSV = HERE / "digest" / "singles-mb-check.tsv"
API = "https://musicbrainz.org/ws/2/recording/"
try:
    import sonokeys                                          # 2 Dec 2026: this install's own contact (Settings > Services and keys)
    UA = sonokeys.user_agent("singles-check")
except Exception:
    UA = "Sonomill-singles-check/0.1 ( https://github.com/1maginated/sonomill )"
NOISE = re.compile(r"\((?:official|lyric|lyrics|audio|visuali[sz]er|music video|video|hd|hq|4k)[^)]*\)|\[(?:official|lyric|lyrics|audio|visuali[sz]er|music video|video|hd|hq|4k)[^\]]*\]", re.I)
_last = [0.0]


def fold(s):
    s = unicodedata.normalize("NFKD", s or "")              # also turns 'math bold' letters into plain ones
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ")
    return " ".join(re.findall(r"[a-z0-9]+", s))


def clean_title(yt_title, artist):
    t = NOISE.sub(" ", yt_title or "")
    t = re.sub(r"\s+(?:ft\.?|feat\.?|featuring)\s.*$", "", t, flags=re.I)
    parts = [p.strip() for p in re.split(r"\s+[-–—|]\s+", t) if p.strip()]
    if len(parts) >= 2 and fold(artist) and fold(artist) in fold(parts[0]):
        parts = parts[1:]                                    # "Artist - Title" -> "Title"
    return parts[0] if parts else t.strip()


def same(a, b):
    fa, fb = fold(a), fold(b)
    if not fa or not fb: return False
    if fa == fb: return True
    sa, sb = set(fa.split()), set(fb.split())
    return len(sa & sb) / max(len(sa), len(sb)) >= 0.8


def search(title, artist):
    q = 'recording:"%s" AND artist:"%s"' % (title.replace('"', ""), artist.replace('"', ""))
    url = API + "?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": 25})
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0: time.sleep(wait)
    for attempt in range(3):
        try:
            _last[0] = time.time()
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r).get("recordings", [])
        except Exception as e:
            if attempt == 2: raise
            time.sleep(3 * (attempt + 1))


def check(artist, yt_title, album):
    title = clean_title(yt_title, artist)
    recs = search(title, artist)
    hits, other_albums = [], set()
    for r in recs:
        credit = " ".join(c.get("name", "") + c.get("joinphrase", "") for c in r.get("artist-credit", []))
        if not same(r.get("title", ""), title): continue
        if fold(artist) not in fold(credit) and not same(credit, artist): continue
        for rel in r.get("releases", []):
            if same(rel.get("title", ""), album): hits.append("%s [%s]" % (rel.get("title"), rel.get("id", "")[:8]))
            else: other_albums.add(rel.get("title", ""))
    if hits: return "pass", title, "; ".join(sorted(set(hits))[:3]), ""
    if other_albums: return "unsure", title, "", "; ".join(sorted(other_albums)[:5])
    return "fail", title, "", ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--one", nargs=3, metavar=("ARTIST", "TITLE", "ALBUM"))
    a = ap.parse_args(argv)
    if a.one:
        print(check(*a.one)); return 0
    if not IN_TSV.exists():
        print("Missing %s (run on the server, or rebuild it with _probe_singles4.py)." % IN_TSV); return 2
    rows = list(csv.DictReader(open(IN_TSV, encoding="utf-8"), delimiter="\t"))
    if a.limit: rows = rows[:a.limit]
    out, counts = [], {"pass": 0, "unsure": 0, "fail": 0, "error": 0}
    for n, r in enumerate(rows, 1):
        try: verdict, title, hit, other = check(r["artist"], r["yt_title"], r["suggested_album"])
        except Exception as e: verdict, title, hit, other = "error", "", "", str(e)[:80]
        counts[verdict] += 1
        out.append([r["artist"], r["yt_title"], title, r["suggested_album"], verdict, hit, other])
        if n % 20 == 0 or n == len(rows): print("[%d/%d] %s" % (n, len(rows), counts), flush=True)
    with open(OUT_TSV, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["artist", "yt_title", "searched_title", "suggested_album", "verdict", "musicbrainz_release", "other_albums_found"])
        w.writerows(out)
    print("Wrote %s: %s. Nothing was written to any music file." % (OUT_TSV, counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
