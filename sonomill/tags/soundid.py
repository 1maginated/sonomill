r"""Recognise songs by their sound (roadmap item 48e, step 1, 18 Dec 2026). Read-only.

For songs whose tags are missing or only a placeholder ("Track 01", "Unknown", the file name), this listens to the
audio with Chromaprint's fpcalc (the same fingerprint beets and MusicBrainz Picard use), asks AcoustID which MusicBrainz
recording it is, and writes a list of suggestions:

    digest\sound-id.json   {"at", "checked", "suggested", "skipped": {...}, "problem", "items": [
                             {"path", "now": {"title", "artist"}, "found": {"title", "artist", "album", "recording",
                              "score"}}]}

Nothing is written into any song. Step 2 is a Library page that shows the list and writes the tags you accept, with an
undo (docs/designs/existing-libraries-48.md, 48e).

What it needs:
  * fpcalc (Chromaprint), on the PATH or at SONO_FPCALC. Without it the report says so and checks nothing.
  * an AcoustID application key, free from https://acoustid.org/new-application, pasted under Settings > Services &
    keys ("AcoustID key"). Without it the report says so and checks nothing.

What leaves the server: the audio fingerprint and the song's length, sent to AcoustID (api.acoustid.org). No file name,
tag or path is sent. AcoustID allows 3 requests a second; this sends at most one every 0.4 s, and remembers every answer
by file (path, size, time changed), so a song is looked up once.

    python -m sonomill.tags.soundid scan [--limit 200]    check up to N songs that need it, write the report
    python -m sonomill.tags.soundid show                  print the last report
"""
import argparse, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

API = "https://api.acoustid.org/v2/lookup"
MIN_SCORE = 0.85                 # AcoustID's own match score; below this the fingerprint is too unsure to suggest tags
MAX_LENGTH_GAP = 7               # seconds between the file and the recording MusicBrainz lists
GAP_S = 0.4
DEFAULT_LIMIT = 200
CACHE_KEEP = 50000
PLACEHOLDER = re.compile(r"^(track\s*\d*|audio\s*track\s*\d*|unknown(\s+(title|artist))?|untitled|no\s*title|\d{1,3}|"
                         r"new\s*recording\s*\d*)$", re.I)


def _paths():
    import sonopaths
    return Path(sonopaths.LIB), Path(sonopaths.DIGEST)


def fpcalc_path():
    return os.environ.get("SONO_FPCALC") or shutil.which("fpcalc")


def api_key():
    try:
        import sonokeys
        return (sonokeys.get("acoustid_key") or "").strip()
    except Exception:
        return ""


def needs_id(path, tags):
    """True when a song's title or artist is empty or only a placeholder, or the title is just the file's own name."""
    title, artist = (tags.get("title") or "").strip(), (tags.get("artist") or "").strip()
    if not title or not artist:
        return True
    if PLACEHOLDER.match(title) or PLACEHOLDER.match(artist):
        return True
    return title.lower() == Path(path).stem.strip().lower()


def fingerprint(path, exe, run=subprocess.run):
    """(length in seconds, fingerprint) from fpcalc, or None."""
    try:
        r = run([exe, "-json", "-length", "120", str(path)], capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if not d.get("fingerprint") or not d.get("duration"):
        return None
    return float(d["duration"]), str(d["fingerprint"])


def _http_post(url, form):                              # replaced in tests
    data = urllib.parse.urlencode(form).encode("ascii")
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Sonomill sound-id (+https://github.com/1maginated/sonomill)",
                                                          "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


class KeyRefused(Exception):
    pass


def lookup(length, fp, key, post=None):
    """AcoustID's results for one fingerprint ([] when it knows none). KeyRefused when the key is rejected."""
    post = post or _http_post
    d = post(API, {"client": key, "duration": int(round(length)), "fingerprint": fp,
                   "meta": "recordings releasegroups compress", "format": "json"})
    if d.get("status") != "ok":
        err = d.get("error") or {}
        if err.get("code") in (4, 5, 6):                # invalid, missing or blocked application key
            raise KeyRefused(err.get("message") or "the AcoustID key was refused")
        raise RuntimeError(err.get("message") or "AcoustID answered with an error")
    return d.get("results") or []


def best(results, length):
    """The surest recording as {"title", "artist", "album", "recording", "score"}, or None. A result counts only at
    MIN_SCORE or more, and a recording only when MusicBrainz gives it a title and an artist and, when it lists a length,
    that length is within MAX_LENGTH_GAP seconds of the file."""
    pick, pick_rank = None, -1
    for res in sorted(results, key=lambda r: -float(r.get("score") or 0)):
        score = float(res.get("score") or 0)
        if score < MIN_SCORE:
            break
        for rec in res.get("recordings") or []:
            title = (rec.get("title") or "").strip()
            artist = "".join((a.get("name") or "") + (a.get("joinphrase") or "") for a in rec.get("artists") or []).strip()
            if not title or not artist:
                continue
            if rec.get("duration") and length and abs(float(rec["duration"]) - length) > MAX_LENGTH_GAP:
                continue
            groups = rec.get("releasegroups") or []
            studio = next((g.get("title") for g in groups if g.get("type") == "Album" and not g.get("secondarytypes")), None)
            album = studio or next((g.get("title") for g in groups if g.get("title")), "")
            rank = 2 if studio else 1 if album else 0      # a studio album first, then any release, then none
            cand = {"title": title, "artist": artist, "album": album or "", "recording": rec.get("id") or "",
                    "score": round(score, 3)}
            if pick is None or rank > pick_rank:
                pick, pick_rank = cand, rank
        if pick:
            return pick
    return pick


def _stamp(p):
    st = p.stat()
    return "%d:%d" % (st.st_size, int(st.st_mtime))


def scan(lib, digest, limit=DEFAULT_LIMIT, exe=None, key=None, files=None, read=None, run=subprocess.run, post=None,
         sleep=time.sleep, now=None, log=print):
    """Check up to `limit` songs that need it and write digest/sound-id.json. -> the report."""
    from sonomill.tags import formats
    lib, digest = Path(lib), Path(digest)
    exe = exe if exe is not None else fpcalc_path()
    key = key if key is not None else api_key()
    read = read or formats.read
    now = now or time.time()
    report = {"at": int(now), "checked": 0, "suggested": 0, "skipped": {"tags_fine": 0, "unreadable": 0,
                                                                       "no_fingerprint": 0, "no_match": 0, "waiting": 0},
              "problem": "", "items": []}
    cache_p = digest / "sound-id-cache.json"
    try:
        cache = json.loads(cache_p.read_text(encoding="utf-8"))
        cache = cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        cache = {}
    if not exe:
        report["problem"] = "fpcalc (Chromaprint) isn't installed, so no song was checked."
    elif not key:
        report["problem"] = "No AcoustID key is set (Settings > Services & keys), so no song was checked."
    if not report["problem"]:
        last = 0.0
        for p in (files if files is not None else formats.audio_files(lib)):
            p = Path(p)
            try:
                tags = read(p)
                stamp = _stamp(p)
            except Exception:
                report["skipped"]["unreadable"] += 1
                continue
            if not needs_id(p, tags):
                report["skipped"]["tags_fine"] += 1
                continue
            rel = p.relative_to(lib).as_posix() if p.is_absolute() and lib in p.parents else p.as_posix()
            hit = cache.get(rel)
            if not hit or hit.get("stamp") != stamp:
                if report["checked"] >= limit:
                    report["skipped"]["waiting"] += 1
                    continue
                report["checked"] += 1
                fp = fingerprint(p, exe, run=run)
                if not fp:
                    hit = {"stamp": stamp, "at": int(now), "none": "no_fingerprint"}
                else:
                    sleep(max(0.0, last + GAP_S - time.monotonic()))
                    last = time.monotonic()
                    try:
                        found = best(lookup(fp[0], fp[1], key, post=post), fp[0])
                    except KeyRefused as e:
                        report["problem"] = "AcoustID refused the key: %s" % e
                        break
                    except Exception as e:
                        log("  %s: lookup failed (%s), tried again next run" % (rel, type(e).__name__))
                        report["skipped"]["waiting"] += 1
                        continue
                    hit = {"stamp": stamp, "at": int(now), "found": found} if found else \
                          {"stamp": stamp, "at": int(now), "none": "no_match"}
                cache[rel] = hit
            if hit.get("found"):
                report["suggested"] += 1
                report["items"].append({"path": rel, "now": {"title": tags.get("title") or "", "artist": tags.get("artist") or ""},
                                        "found": hit["found"]})
            else:
                report["skipped"][hit.get("none") or "no_match"] += 1
    digest.mkdir(parents=True, exist_ok=True)
    import durable
    if len(cache) > CACHE_KEEP:
        cache = dict(sorted(cache.items(), key=lambda kv: -int((kv[1] or {}).get("at") or 0))[:CACHE_KEEP])
    if report["checked"]:
        durable.atomic_write_json(str(cache_p), cache)
    report["items"].sort(key=lambda i: i["path"].lower())
    durable.atomic_write_json(str(digest / "sound-id.json"), report)
    return report


def summary(report):
    if report.get("problem"):
        return report["problem"]
    s = report.get("skipped") or {}
    line = "%d songs checked, %d with suggested tags." % (report.get("checked", 0), report.get("suggested", 0))
    if s.get("waiting"):
        line += " %d more wait for the next run." % s["waiting"]
    return line


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan")
    sc.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    sub.add_parser("show")
    a = ap.parse_args(argv)
    lib, digest = _paths()
    if a.cmd == "scan":
        rep = scan(lib, digest, limit=max(0, a.limit))
    else:
        try:
            rep = json.loads((digest / "sound-id.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print("No report yet. Run: python -m sonomill.tags.soundid scan")
            return 1
    for it in rep.get("items") or []:
        f = it["found"]
        print("%s\n    now: %s - %s\n    found: %s - %s (%s), score %.2f" % (
            it["path"], it["now"]["artist"] or "?", it["now"]["title"] or "?", f["artist"], f["title"], f["album"] or "no album",
            f["score"]))
    print(summary(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
