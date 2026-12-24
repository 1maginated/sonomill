r"""Recognise songs by their sound (roadmap item 48e, step 1, 18 Dec 2026). Read-only.

For songs whose tags are missing or only a placeholder ("Track 01", "Unknown", the file name), this listens to the
audio with Chromaprint's fpcalc (the same fingerprint beets and MusicBrainz Picard use), asks AcoustID which MusicBrainz
recording it is, and writes a list of suggestions:

    digest\sound-id.json   {"at", "checked", "suggested", "skipped": {...}, "problem", "items": [
                             {"path", "now": {"title", "artist"}, "found": {"title", "artist", "album", "recording",
                              "score", "also"}, "doubt": why it needs an ear first, or ""}]}

The scan writes nothing into any song. Step 2 (19 Dec 2026): Library > Recognise (dashboard/panels/sound_id.py) shows
the list and writes the tags you accept with apply(): title, artist and album through formats.write_names, only into
songs the 48c switch lets Sonomill write, and only when the file hasn't changed since the scan. Every write is logged in
digest\sound-id-undo.jsonl with the old values, and undo() puts them back. dismiss() keeps a suggestion off the list.

What it needs:
  * fpcalc (Chromaprint), on the PATH or at SONO_FPCALC. Without it the report says so and checks nothing.
  * an AcoustID application key, free from https://acoustid.org/new-application, pasted under Settings > Services &
    keys ("AcoustID key"). Without it the report says so and checks nothing.
  * your own AcoustID user key ("AcoustID user key", free from https://acoustid.org/api-key). AcoustID wants it with every
    lookup from 1 January 2027; until then a lookup without it still works.

What leaves the server: the audio fingerprint and the song's length, sent to AcoustID (api.acoustid.org). No file name,
tag or path is sent. AcoustID allows 3 requests a second; this sends at most one every 0.4 s, and remembers every answer
by file (path, size, time changed), so a song is looked up once.

    python -m sonomill.tags.soundid scan [--limit 200]    check up to N songs that need it, write the report
    python -m sonomill.tags.soundid show                  print the last report
"""
import argparse, json, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder on the import path)
from sonomill.core import songkey  # noqa: E402

API = "https://api.acoustid.org/v2/lookup"
MIN_SCORE = 0.85                 # AcoustID's own match score; below this the fingerprint is too unsure to suggest tags
MAX_LENGTH_GAP = 7               # seconds between the file and the recording MusicBrainz lists
GAP_S = 0.4
NO_HELPER = "fpcalc (Chromaprint) isn't installed, so no song was checked."
NO_USER_KEY = "AcoustID needs your own user key too since 1 January 2027. Add it in Settings > Services and keys (AcoustID user key)."
NO_KEY = "No AcoustID key is set (Settings > Services and keys), so no song was checked."
DEFAULT_LIMIT = 200
CACHE_KEEP = 50000
PLACEHOLDER = re.compile(r"^(track\s*\d*|audio\s*track\s*\d*|unknown(\s+(title|artist))?|untitled|no\s*title|\d{1,3}|"
                         r"new\s*recording\s*\d*)$", re.I)


def _paths():
    import sonopaths
    return Path(sonopaths.LIB), Path(sonopaths.DIGEST)


def fpcalc_path():
    from sonomill.ops import fpcalc
    return fpcalc.path()


def api_key():
    try:
        from sonomill.core import sonokeys
        return (sonokeys.get("acoustid_key") or "").strip()
    except Exception:
        return ""


def user_key():
    try:
        from sonomill.core import sonokeys
        return (sonokeys.get("acoustid_user_key") or "").strip()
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


def _words(s):
    """The words of a title or artist, without accents, brackets' extras or a "feat." part."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode() or str(s or "")
    s = re.sub(r"[\(\[].*?[\)\]]|\b(feat|ft)\b.*", " ", s.lower())
    return set(re.findall(r"\w+", s))


def _agree(a, b):
    """True when one name holds the other ("505" and "505 (Live)", "Artist - Song" and "Song")."""
    a, b = _words(a), _words(b)
    return bool(a and b) and (a <= b or b <= a)


def doubt(path, tags, found):
    """Why a match needs an ear before its tags are written, or "" when nothing speaks against it. AcoustID's score only says
    how well the sound fits a fingerprint someone sent in, not that its title is right: on 22 Dec 2026 it named "505" by
    Arctic Monkeys "Red Right Hand". So what the file already says is held against the match:
    a real artist, a title that is only a number next to a real artist (songs are called "505" and "21" too), a title or
    file name with words in it (not a video id), and other songs AcoustID gives for the same sound."""
    title, artist = (tags.get("title") or "").strip(), (tags.get("artist") or "").strip()
    stem = Path(path).stem.strip()
    if songkey.is_sonomill_id(stem):
        stem = ""
    if title and title.lower() == Path(path).stem.strip().lower():
        title = stem
    real_artist = artist if artist and not PLACEHOLDER.match(artist) else ""
    number = title.isdigit() and not title.startswith("0") and bool(real_artist)      # "01" is a track number
    if title and (number or not PLACEHOLDER.match(title)) and not _agree(title, found.get("title")) \
            and not _agree(title, "%s %s" % (found.get("artist"), found.get("title"))):
        return 'The file is called "%s", and this is another title.' % title
    if real_artist and not _agree(real_artist, found.get("artist")):
        return "The file says %s, and this is another artist." % real_artist
    also = [t for t in found.get("also") or [] if t]
    if also:
        return "AcoustID also knows this sound as %s." % ", ".join('"%s"' % t for t in also[:3])
    return ""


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
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:                 # AcoustID says what is wrong (a refused key, ...) in the error's body
        try:
            d = json.loads(e.read().decode("utf-8"))
        except (OSError, ValueError):
            d = None
        if isinstance(d, dict) and isinstance(d.get("error"), dict):
            return d
        raise


class KeyRefused(Exception):
    pass


def lookup(length, fp, key, post=None, user=None):
    """AcoustID's results for one fingerprint ([] when it knows none). KeyRefused when a key is rejected or missing.
    user: the person's own AcoustID key (None = the saved one); sent when there is one."""
    post = post or _http_post
    form = {"client": key, "duration": int(round(length)), "fingerprint": fp, "meta": "recordings releasegroups compress",
            "format": "json"}
    user = user_key() if user is None else user
    if user:
        form["user"] = user
    d = post(API, form)
    if d.get("status") != "ok":
        err = d.get("error") or {}
        if err.get("code") == 21:                       # user_key_required, from 1 January 2027
            raise KeyRefused(NO_USER_KEY)
        if err.get("code") in (4, 5, 6):                # invalid, missing or blocked application key
            raise KeyRefused(err.get("message") or "the AcoustID key was refused")
        raise RuntimeError(err.get("message") or "AcoustID answered with an error")
    return d.get("results") or []


def best(results, length):
    """The surest recording as {"title", "artist", "album", "recording", "score"}, or None. A result counts only at
    MIN_SCORE or more ("also" lists other titles given for the same sound), and a recording only when MusicBrainz gives it a title and an artist and, when it lists a length,
    that length is within MAX_LENGTH_GAP seconds of the file."""
    pick, pick_rank, names = None, -1, []          # names: every title given for this sound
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
            names.append(title)
            groups = rec.get("releasegroups") or []
            studio = next((g.get("title") for g in groups if g.get("type") == "Album" and not g.get("secondarytypes")), None)
            album = studio or next((g.get("title") for g in groups if g.get("title")), "")
            rank = 2 if studio else 1 if album else 0      # a studio album first, then any release, then none
            cand = {"title": title, "artist": artist, "album": album or "", "recording": rec.get("id") or "",
                    "score": round(score, 3)}
            if pick is None or rank > pick_rank:
                pick, pick_rank = cand, rank
        if pick:
            break
    if pick:
        also = []
        for t in names:
            if not _agree(t, pick["title"]) and not any(_agree(t, x) for x in also):
                also.append(t)
        if also:
            pick["also"] = also[:5]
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
    report = {"at": int(now), "checked": 0, "suggested": 0, "unsure": 0, "skipped": {"tags_fine": 0, "unreadable": 0,
                                                                       "no_fingerprint": 0, "no_match": 0, "waiting": 0,
                                                                       "dismissed": 0},
              "problem": "", "items": []}
    cache_p = digest / "sound-id-cache.json"
    try:
        cache = json.loads(cache_p.read_text(encoding="utf-8"))
        cache = cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        cache = {}
    if not exe:
        report["problem"] = NO_HELPER
    elif not key:
        report["problem"] = NO_KEY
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
                        report["problem"] = str(e) if str(e) == NO_USER_KEY else "AcoustID refused the key: %s" % e
                        break
                    except Exception as e:
                        log("  %s: lookup failed (%s), tried again next run" % (rel, type(e).__name__))
                        report["skipped"]["waiting"] += 1
                        continue
                    hit = {"stamp": stamp, "at": int(now), "found": found} if found else \
                          {"stamp": stamp, "at": int(now), "none": "no_match"}
                cache[rel] = hit
            if hit.get("dismissed"):
                report["skipped"]["dismissed"] += 1
            elif hit.get("found"):
                report["suggested"] += 1
                why = doubt(p, tags, hit["found"])
                report["unsure"] += bool(why)
                report["items"].append({"path": rel, "now": {"title": tags.get("title") or "", "artist": tags.get("artist") or ""},
                                        "found": hit["found"], "doubt": why})
            else:
                report["skipped"][hit.get("none") or "no_match"] += 1
    digest.mkdir(parents=True, exist_ok=True)
    from sonomill.core import durable
    if len(cache) > CACHE_KEEP:
        cache = dict(sorted(cache.items(), key=lambda kv: -int((kv[1] or {}).get("at") or 0))[:CACHE_KEEP])
    if report["checked"]:
        durable.atomic_write_json(str(cache_p), cache)
    report["items"].sort(key=lambda i: (bool(i.get("doubt")), i["path"].lower()))      # the ones to check by ear last
    durable.atomic_write_json(str(digest / "sound-id.json"), report)
    return report


# ---------------------------------------------------------------------------------------------- step 2: write, undo
class Refused(ValueError):
    pass


def _load(path, default):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def report_path(digest):
    return Path(digest) / "sound-id.json"


def undo_path(digest):
    return Path(digest) / "sound-id-undo.jsonl"


def _song(lib, rel):
    """The file for a report path, refusing anything that would leave the library."""
    parts = [x for x in str(rel).replace("\\", "/").split("/") if x not in ("", ".")]
    if not parts or ".." in parts or Path(str(rel)).is_absolute() or re.match(r"^[A-Za-z]:", str(rel)):
        raise Refused("not a song in the library")
    return Path(lib).joinpath(*parts)


def _save_report(digest, rep):
    from sonomill.core import durable
    rep["suggested"] = len(rep.get("items") or [])
    durable.atomic_write_json(str(report_path(digest)), rep)


def apply(lib, digest, paths, writable=None, read=None, write=None, now=None):
    """Write the suggested title, artist and album into each of `paths` (report paths). A song is left as it is when the
    48c switch doesn't let Sonomill write it, or when it changed since the scan. -> {"run", "written": [...],
    "left_alone": [...], "changed": [...], "missing": [...]}."""
    from sonomill.tags import formats, ownership
    read, write = read or formats.read_names, write or formats.write_names
    writable = writable or ownership.writable_filter(lib)
    now = now or time.time()
    lib, digest = Path(lib), Path(digest)
    rep = _load(report_path(digest), {})
    items = {i.get("path"): i for i in rep.get("items") or [] if isinstance(i, dict)}
    cache = _load(digest / "sound-id-cache.json", {})
    run_id = "sid-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    out = {"run": run_id, "written": [], "left_alone": [], "changed": [], "missing": []}
    log = []
    for rel in paths:
        item = items.get(rel)
        try:
            p = _song(lib, rel)
        except Refused:
            out["missing"].append(rel)
            continue
        if not item or not p.is_file():
            out["missing"].append(rel)
            continue
        if not writable(p):
            out["left_alone"].append(rel)
            continue
        if (cache.get(rel) or {}).get("stamp") != _stamp(p):
            out["changed"].append(rel)
            continue
        f = item["found"]
        new = {"title": f.get("title") or "", "artist": f.get("artist") or ""}
        if f.get("album"):
            new["album"] = f["album"]
        old = read(p)
        write(p, new)
        log.append({"run": run_id, "path": rel, "old": {k: old.get(k, "") for k in new}, "new": new, "at": int(now),
                    "recording": f.get("recording") or ""})
        out["written"].append(rel)
        items.pop(rel, None)
    if log:
        undo_path(digest).parent.mkdir(parents=True, exist_ok=True)
        with open(undo_path(digest), "a", encoding="utf-8") as fh:
            for row in log:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        rep["items"] = [i for i in rep.get("items") or [] if i.get("path") in items]
        _save_report(digest, rep)
    return out


def _undo_rows(digest):
    rows = []
    try:
        with open(undo_path(digest), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        pass
    return rows


def recent(digest, n=10):
    """The newest write runs, newest first: [{"run", "at", "songs", "paths", "undone"}]."""
    rows = _undo_rows(digest)
    undone = {r["undo"] for r in rows if r.get("undo")}
    runs = {}
    for r in rows:
        if r.get("run") and r.get("path"):
            e = runs.setdefault(r["run"], {"run": r["run"], "at": r.get("at"), "songs": 0, "paths": [], "undone": r["run"] in undone})
            e["songs"] += 1
            if len(e["paths"]) < 20:
                e["paths"].append(r["path"])
    return sorted(runs.values(), key=lambda e: e.get("at") or 0, reverse=True)[:n]


def undo(lib, digest, run_id, read=None, write=None, now=None):
    """Put back the values one apply() run replaced, in each song that still holds what that run wrote.
    -> {"restored": [...], "changed": [...]}."""
    from sonomill.tags import formats
    read, write = read or formats.read_names, write or formats.write_names
    rows = _undo_rows(digest)
    if any(r.get("undo") == run_id for r in rows):
        raise Refused("That change was already undone.")
    mine = [r for r in rows if r.get("run") == run_id and r.get("path")]
    if not mine:
        raise Refused("That change isn't on record.")
    out = {"restored": [], "changed": []}
    for r in mine:
        try:
            p = _song(lib, r["path"])
        except Refused:
            out["changed"].append(r["path"])
            continue
        if not p.is_file():
            out["changed"].append(r["path"])
            continue
        cur = read(p)
        if any((cur.get(k) or "") != v for k, v in (r.get("new") or {}).items()):
            out["changed"].append(r["path"])        # edited again since: leave it
            continue
        write(p, r.get("old") or {})
        out["restored"].append(r["path"])
    with open(undo_path(digest), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"undo": run_id, "at": int(now or time.time())}) + "\n")
    return out


def dismiss(digest, rel):
    """Keep one suggestion off the list, now and after the next scan. -> True when it was on the list."""
    from sonomill.core import durable
    digest = Path(digest)
    cache = _load(digest / "sound-id-cache.json", {})
    if isinstance(cache.get(rel), dict):
        cache[rel]["dismissed"] = True
        durable.atomic_write_json(str(digest / "sound-id-cache.json"), cache)
    rep = _load(report_path(digest), {})
    items = [i for i in rep.get("items") or [] if isinstance(i, dict)]
    keep = [i for i in items if i.get("path") != rel]
    if len(keep) == len(items):
        return False
    rep["items"] = keep
    sk = rep.setdefault("skipped", {})
    sk["dismissed"] = int(sk.get("dismissed") or 0) + 1
    _save_report(digest, rep)
    return True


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
        print("%s\n    now: %s - %s\n    found: %s - %s (%s), score %.2f%s" % (
            it["path"], it["now"]["artist"] or "?", it["now"]["title"] or "?", f["artist"], f["title"], f["album"] or "no album",
            f["score"], "\n    listen first: " + it["doubt"] if it.get("doubt") else ""))
    print(summary(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
