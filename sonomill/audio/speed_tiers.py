#!/usr/bin/env python3
r"""speed-tiers.py - measure every slowed / sped-up / nightcore song in the library against its original and propose tempo
tiers from the measurements (LST-04, 20 Nov 2026).

Why: tempo tiers should come from how much a version is really slowed or sped up, not from the uploader's words
("super slowed" by one uploader can be "slowed" by another). speed-match.py measures one pair; this runs it over the library.

READ-ONLY. It reads a dbsnap copy of navidrome.db and the audio files (ffmpeg only decodes). It writes only:
  digest/speed-tiers.jsonl   one measured pair per line (resumable: pairs already measured are skipped on the next run);
                             songid.py prefers these measured speeds over length estimates
  digest/speed-tiers.tsv     every pair: the edit, its original, the uploader's words, the length ratio, the measured speed
  digest/speed-tiers.md      the summary: speed by uploader label, and the proposed tier boundaries
No tag, file or database is changed. The tier bands themselves live in songid.py (TIER_BANDS) and change only by hand.

How a pair is found: songid.parse() reads the tempo word (slowed / sped / nightcore) and the structure tags of each library
title. An edit is a song with a tempo word; its original is a library song with NO tempo word, the SAME structure tags
(a slowed remix pairs with the remix, not with the plain song) and a songid word-match score of at least --min-score (0.80).
Several candidates: the most played, then the oldest file, like songid.pick(). If songid.py is not importable, a plain
word-overlap fallback is used.

Measuring: speed_match.measure() on the first --seconds seconds (default 240) of both files. The length ratio from the
database (original length / edit length) is recorded too: for a full-length resample it equals the speed, so a large
difference means a cut, a loop or an extended edit.

Tiers: the measured speeds of confident matches are split where the gaps between neighbouring values are widest (at least
--min-gap apart, each tier at least --min-size songs): at most 3 tiers on each side of 1.0. The summary also shows, per
uploader label ("slowed", "super slowed", ...), the median measured speed.

  python speed-tiers.py --pairs-only          list the pairs (seconds; no audio decoded)
  python speed-tiers.py --limit 20            measure 20 more pairs (about 15 s each)
  python speed-tiers.py --budget 1200         measure for at most 20 minutes (the weekly job)
  python speed-tiers.py                       measure everything not measured yet (can take an hour; safe to stop and resume)
  python speed-tiers.py --report-only         rebuild the TSV and summary from what is measured
  python speed-tiers.py --previews --budget 1200   the weekly job: library pairs first, then songs whose original is not
                                              in the library, against a 30-second preview clip of the original

Previews (11 Dec 2026): only the title words are searched on Deezer, then iTunes (songid.external_original); the clip is
downloaded to a temporary folder, measured and deleted. Nothing is kept but the measurement.
"""
import argparse, csv, importlib.util, json, os, re, sqlite3, sys, tempfile, time
from collections import defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.audio  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.audio.app_folder()
import sonopaths  # noqa: E402

NDB = str(sonopaths.NDB)
LIB = str(sonopaths.LIB)
OUT = HERE / "digest"
LABEL = re.compile(r"\b(ultra|super|extra|very|slightly|lil|little|hyper|mega|perfectly)\s*(?:slowed|slow|sped(?:\s*up)?|speed\s*up|nightcore)\b", re.I)


def load_module(name, file):
    path = Path(__file__).with_name(file) if Path(__file__).with_name(file).exists() else HERE / file
    spec = importlib.util.spec_from_file_location(name, str(path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def library_rows(db):
    """[(id, title, artist, stem, plays, order, duration)] from a dbsnap copy."""
    import dbsnap
    import ndread   # 21 Nov 2026 (listener isolation): this user's own library and plays only
    tmp = Path(tempfile.mkdtemp(prefix="speed-tiers-")) / "n.db"
    dbsnap.snapshot(db, tmp)
    con = sqlite3.connect(Path(tmp).resolve().as_uri() + "?mode=ro", uri=True)
    lib, lib_args = ndread.lib_sql("m", None, con)
    rows = con.execute("select m.id, m.title, m.artist, m.path, coalesce(a.plays, 0), m.created_at, m.duration from media_file m "
                       "left join (select item_id, sum(play_count) as plays from annotation where item_type = 'media_file' "
                       "and user_id = ? group by item_id) a on a.item_id = m.id where m.missing = 0 and" + lib,
                       [ndread.user_id(None, con)] + lib_args).fetchall()
    con.close()
    try:
        os.unlink(tmp)
        os.rmdir(tmp.parent)
    except OSError:
        pass
    stem = lambda p: str(p).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    rows.sort(key=lambda r: (r[5] or "", r[3]))
    return [(sid, t or "", a or "", stem(p), n, i, float(d or 0)) for i, (sid, t, a, p, n, _c, d) in enumerate(rows)]


def find_pairs(rows, min_score=0.80):
    """[(edit row, original row, score)] using songid when it is available."""
    by_id = {r[0]: r for r in rows}
    try:
        sid = load_module("songid_for_tiers", "songid.py")
        lib = sid.Library([r[:6] for r in rows])
        pairs = []
        for q in lib.items:
            if q["tempo"] == "none":
                continue
            best = None
            for s, p in lib.candidates(q, near=min_score):
                if p["tempo"] != "none" or p["struct"] != q["struct"] or p["id"] == q["id"] or s < min_score:
                    continue
                key = (-round(s, 3), -p["plays"], p["order"])
                if best is None or key < best[0]:
                    best = (key, p, s)
            if best:
                pairs.append((by_id[q["id"]], by_id[best[1]["id"]], round(best[2], 3)))
        return pairs, "songid.py"
    except Exception as e:                      # fallback: same core words, one side has a tempo word
        tempo = re.compile(r"\b(slow(?:ed)?|sped|speed\s*up|nightcore|daycore)\b", re.I)
        stop = {"reverb", "ultra", "super", "official", "audio", "video", "lyrics", "and", "the"}
        norm = lambda s: " ".join(w for w in re.findall(r"[a-z0-9]+", tempo.sub(" ", re.sub(r"[\(\[].*?[\)\]]", " ", s.lower())))
                                  if w not in stop)
        plain = defaultdict(list)
        for r in rows:
            if not tempo.search(r[1]):
                plain[norm(r[1])].append(r)
        pairs = []
        for r in rows:
            if tempo.search(r[1]) and plain.get(norm(r[1])):
                o = sorted(plain[norm(r[1])], key=lambda x: (-x[4], x[5]))[0]
                if o[0] != r[0]:
                    pairs.append((r, o, 1.0))
        return pairs, "fallback (songid.py did not load: %s)" % str(e)[:80]


PREVIEW_RETRY_DAYS = 30
PREVIEW_MAX_BYTES = 3 * 1024 * 1024
_SID = None


def fetch_preview(url, dest):
    """Download one preview clip (Deezer's or Apple's media host only, at most 3 MB). True when it is on disk."""
    import urllib.request
    global _SID
    if _SID is None:
        _SID = load_module("songid_for_previews", "songid.py")
    sid = _SID
    if not sid.preview_ok(url):
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (library tool)"})
        with urllib.request.urlopen(req, timeout=20) as r, open(dest, "wb") as f:
            if not sid.preview_ok(r.geturl()):          # a redirect must stay on the same kind of host
                return False
            got = 0
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                got += len(chunk)
                if got > PREVIEW_MAX_BYTES:
                    return False
                f.write(chunk)
        return got > 0
    except Exception:
        return False


def measure_previews(rows, paired_ids, done, files, sm, sid, budget_s, seconds, jl, fetch=fetch_preview):
    """Measure slowed / sped-up / nightcore songs whose original is NOT in the library against the original's 30-second
    preview clip from Deezer or iTunes (11 Dec 2026). Only title words are searched (songid.external_original), the clip
    goes to a temporary folder and is deleted right after measuring. A result is appended to speed-tiers.jsonl with
    orig_id "preview:<service>:<track id>" and is used like any other audio measurement. No clip found means
    "preview:none", tried again after PREVIEW_RETRY_DAYS. Returns how many songs were looked at."""
    lib = sid.Library(rows)
    now = time.time()
    tried = set()
    for (eid, oid), r in done.items():
        if str(oid).startswith("preview:") and (r.get("factor") or now - float(r.get("ts") or 0) < PREVIEW_RETRY_DAYS * 86400):
            tried.add(eid)
    todo = [p for p in lib.items if p["tempo"] != "none" and not (p["struct"] & sid.LENGTH_TAGS) and p["dur"] > 30
            and p["id"] not in paired_ids and p["id"] not in tried]
    try:
        cache = json.loads(sid.TIER_LFM_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    clock, t0, n = {"last": 0.0}, time.time(), 0
    tmpdir = Path(tempfile.mkdtemp(prefix="speed-previews-"))
    try:
        for p in todo:
            if time.time() - t0 >= budget_s:
                print("Previews: time budget reached after %d of %d songs; the rest wait for the next run." % (n, len(todo)))
                break
            n += 1
            rec = {"edit_id": p["id"], "orig_id": "preview:none", "edit": p.get("raw") or "", "edit_artist": p.get("rawartist") or "",
                   "orig": "", "orig_artist": "", "pair_score": None, "label": label_of(p.get("raw")), "length_ratio": None,
                   "src": "preview", "ts": int(time.time())}
            found = sid.external_original(lib, p, cache, clock, preview=True)
            fe = files.get(p["stem"])
            if not found:
                rec["error"] = "no preview of the original found"
            else:
                rec.update(orig=found["title"], orig_artist=found["artist"],
                           length_ratio=round(found["dur"] / p["dur"], 4) if p["dur"] else None)
                clip = tmpdir / ("clip-%d.%s" % (n, "m4a" if found["src"] == "itunes" else "mp3"))
                if not fe:
                    rec["error"] = "file not found"
                elif not fetch(found["preview"], str(clip)):
                    rec["error"] = "preview clip could not be downloaded"
                else:
                    rec["orig_id"] = "preview:%s:%s" % (found["src"], found["ref"])
                    try:
                        m = sm.measure(fe, str(clip), max_seconds=seconds, min_overlap=12.0)
                        rec.update(factor=m["factor"], mode=m["mode"], score=m["score"], margin=m["margin"],
                                   match=bool(m["score"] >= 0.45 and (m["margin"] or 0) >= 0.10))
                    except Exception as ex:
                        rec["error"] = str(ex)[:160]
                try:
                    clip.unlink()
                except OSError:
                    pass
            with open(jl, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done[(rec["edit_id"], rec["orig_id"])] = rec
            print("[preview %d/%d] %-44s %s" % (n, len(todo), rec["edit"][:44], rec.get("error") or "%.3f %s %s" % (
                rec["factor"], rec["mode"], "ok" if rec["match"] else "unsure")), flush=True)
    finally:
        sid.TIER_LFM_CACHE.parent.mkdir(parents=True, exist_ok=True)
        sid.TIER_LFM_CACHE.write_text(json.dumps(cache), encoding="utf-8")
        try:
            for f in tmpdir.iterdir():
                f.unlink()
            tmpdir.rmdir()
        except OSError:
            pass
    return n


def label_of(title):
    m = LABEL.search(title or "")
    if m:
        return (m.group(1).lower() + " " + re.sub(r"\s+", " ", m.group(0).split(None, 1)[1].lower())).replace("speed up", "sped up")
    t = (title or "").lower()
    return "nightcore" if "nightcore" in t else "sped up" if re.search(r"sped|speed\s*up", t) else "slowed" if "slow" in t else "?"


def tiers(values, min_gap, min_size):
    """Split sorted values at the widest gaps (at most 2 cuts -> 3 tiers). Returns the cut points."""
    v = sorted(values)
    if len(v) < 2 * min_size:
        return []
    gaps = sorted(((v[i + 1] - v[i], i) for i in range(len(v) - 1)), reverse=True)
    cuts = []
    for g, i in gaps:
        if g < min_gap or len(cuts) == 2:
            break
        cand = sorted(cuts + [i])
        sizes = [cand[0] + 1] + [cand[k] - cand[k - 1] for k in range(1, len(cand))] + [len(v) - 1 - cand[-1]]
        if min(sizes) >= min_size:
            cuts = cand
    return [round((v[i] + v[i + 1]) / 2, 3) for i in cuts]


def summary(recs, a):
    good = [r for r in recs if r.get("match") and r.get("mode") in ("resample", "tempo")]
    slow = [r["factor"] for r in good if r["factor"] < 0.985]
    fast = [r["factor"] for r in good if r["factor"] > 1.015]
    cs, cf = tiers(slow, a.min_gap, a.min_size), tiers(fast, a.min_gap, a.min_size)
    by_label = defaultdict(list)
    for r in good:
        by_label[r["label"]].append(r["factor"])
    med = lambda v: sorted(v)[len(v) // 2]
    md = ["# Speed tiers (measured), %s" % time.strftime("%Y-%m-%d %H:%M"), "",
          "Pairs measured: %d; confident (score >= 0.45, margin >= 0.10, resample or tempo): %d; slower than the original: %d; "
          "faster: %d." % (len(recs), len(good), len(slow), len(fast)), "",
          "## What the uploaders' words mean in practice", "", "| label | songs | median speed | range |", "|---|---:|---:|---|"]
    for lab, v in sorted(by_label.items(), key=lambda kv: med(kv[1])):
        md.append("| %s | %d | %.3f | %.3f to %.3f |" % (lab, len(v), med(v), min(v), max(v)))

    def tier_lines(vals, cuts, side):
        if not vals:
            return ["- %s: no confident measurements yet." % side]
        if not cuts:
            return ["- %s: no clear gap (at least %.2f wide, tiers of %d or more songs); one tier, %.3f to %.3f."
                    % (side, a.min_gap, a.min_size, min(vals), max(vals))]
        edges = [min(vals)] + cuts + [max(vals)]
        out = []
        for i in range(len(edges) - 1):
            n = sum(1 for x in vals if edges[i] <= x <= edges[i + 1])
            out.append("- %s tier %d: %.3f to %.3f (%d song%s)" % (side, i + 1, edges[i], edges[i + 1], n, "" if n == 1 else "s"))
        return out
    md += ["", "## Proposed tiers (cut at the widest gaps)", ""] + tier_lines(slow, cs, "slowed") + tier_lines(fast, cf, "sped up") + [
        "", "Proposal only: songid.py's tier bands change only by hand. Full list: digest/speed-tiers.tsv."]
    return good, md


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=NDB)
    ap.add_argument("--lib", default=LIB)
    ap.add_argument("--pairs-only", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--budget", type=int, default=0, help="stop measuring after this many seconds (0 = no limit)")
    ap.add_argument("--seconds", type=float, default=240)
    ap.add_argument("--previews", action="store_true",
                    help="also measure songs with no original in the library against a preview clip (Deezer, iTunes)")
    ap.add_argument("--min-score", type=float, default=0.80)
    ap.add_argument("--min-gap", type=float, default=0.03)
    ap.add_argument("--min-size", type=int, default=5)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jl = out / "speed-tiers.jsonl"

    done = {}
    if jl.exists():
        for line in jl.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                done[(r["edit_id"], r["orig_id"])] = r
            except (ValueError, KeyError):
                pass

    rows = []
    if a.report_only:
        pairs, how = [], "report only"
    else:
        if not Path(a.db).exists():
            print("speed-tiers: no Navidrome database at %s yet; nothing to measure." % a.db)
            return 0
        rows = library_rows(a.db)
        pairs, how = find_pairs(rows, a.min_score)
        print("Pairs found: %d (pairing: %s); already measured: %d" % (len(pairs), how, sum(1 for e, o, s in pairs if (e[0], o[0]) in done)))
    if a.pairs_only:
        for e, o, s in pairs[:40]:
            print("  %-50s <- %-40s %.2f" % (e[1][:50], o[1][:40], s))
        return 0
    if not a.report_only:
        todo = [(e, o, s) for e, o, s in pairs if (e[0], o[0]) not in done]
        if a.limit:
            todo = todo[:a.limit]
        sm = load_module("speed_match_for_tiers", "speed_match.py") if todo or a.previews else None
        files = {}
        if todo or a.previews:
            for dp, _, fs in os.walk(a.lib):
                for f in fs:
                    if f.lower().endswith((".mp3", ".m4a", ".opus", ".flac")):
                        files[os.path.splitext(f)[0]] = os.path.join(dp, f)
        t0 = time.time()
        n = 0
        for n, (e, o, s) in enumerate(todo, 1):
            if a.budget and time.time() - t0 >= a.budget:
                print("Time budget of %d s reached after %d of %d pairs; the rest wait for the next run." % (a.budget, n - 1, len(todo)))
                n -= 1
                break
            fe, fo = files.get(e[3]), files.get(o[3])
            rec = {"edit_id": e[0], "orig_id": o[0], "edit": e[1], "edit_artist": e[2], "orig": o[1], "orig_artist": o[2],
                   "pair_score": s, "label": label_of(e[1]), "length_ratio": round(o[6] / e[6], 4) if e[6] else None,
                   "ts": int(time.time())}
            if not fe or not fo:
                rec["error"] = "file not found"
            else:
                try:
                    m = sm.measure(fe, fo, max_seconds=a.seconds)
                    rec.update(factor=m["factor"], mode=m["mode"], score=m["score"], margin=m["margin"],
                               match=bool(m["score"] >= 0.45 and (m["margin"] or 0) >= 0.10))
                except Exception as ex:
                    rec["error"] = str(ex)[:160]
            with open(jl, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done[(e[0], o[0])] = rec
            print("[%d/%d] %-44s %s" % (n, len(todo), e[1][:44], rec.get("error") or "%.3f %s %s" % (
                rec["factor"], rec["mode"], "ok" if rec["match"] else "unsure")), flush=True)
        if n:
            print("Measured %d pairs in %d s." % (n, time.time() - t0))
        if a.previews:
            left = (a.budget - (time.time() - t0)) if a.budget else 10 ** 9
            # a library pair counts unless its measurement came out unsure (then the "original" may be the wrong song)
            paired = {e[0] for e, o, s in pairs if (done.get((e[0], o[0])) or {}).get("match", True)}
            if left > 0:
                k = measure_previews(rows, paired, done, files, sm, load_module("songid_for_tiers", "songid.py"),
                                     left, max(a.seconds, 600), jl)   # the whole edit: the clip can be from late in the song
                print("Previews: looked at %d songs." % k)

    recs = list(done.values())
    good, md = summary(recs, a)
    with open(out / "speed-tiers.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["edit", "edit_artist", "original", "orig_artist", "label", "length_ratio", "factor", "mode", "score", "margin",
                    "confident", "error"])
        for r in sorted(recs, key=lambda r: r.get("factor") or 9):
            w.writerow([r["edit"], r["edit_artist"], r["orig"], r["orig_artist"], r["label"], r.get("length_ratio"), r.get("factor"),
                        r.get("mode"), r.get("score"), r.get("margin"), "yes" if r in good else "no", r.get("error", "")])
    (out / "speed-tiers.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
