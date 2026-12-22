#!/usr/bin/env python3
r"""talkclass.py - talk-vs-music classifier (docs/designs/talk-vs-music.md T4, backlog PL-03). 26 Nov 2026; --build 1 Dec 2026.

Decides, for every file in the owner's and listeners' libraries (FULL PLAYLIST V2 and _store), whether it is talk (a podcast,
an essay video) or a song, from signals that already exist. It never writes a tag, a music file, a .m3u8 or a .nsp, and it
never writes to Navidrome. It writes only digest\talk-preview.md (--dry-run) and digest\talk.json (--build).

  talkclass.py --prompts   run with D:\navidrome-ai\venv\Scripts\python.exe. Loads CLAP once (text side only), writes the fixed
                           prompt embeddings to D:\navidrome-ai\embed-cache\talk-prompts.npz. Exits quietly (code 3) while a
                           pipeline run or embed-songs.py is active or memory is tight, like embed-songs.py.
  talkclass.py --dry-run   system Python, numpy only, loads no model. Reads full-clap_general.npz, talk-prompts.npz, the user
                           libraries (read-only snapshot), genre-meta.jsonl, mix-candidates.tsv, users.json sources and
                           talk-overrides.json; writes digest\talk-preview.md.
  talkclass.py --build     the nightly step (run-digest.ps1, after mixlist). Same inputs and verdicts as --dry-run, but writes
                           digest\talk.json, the record the Library > Talk tab and mixlist.stems() read. Atomic (temp file, then
                           rename) under a lock file, so there is one writer. The record holds the classifier's own verdicts:
                           the owner's corrections stay in talk-overrides.json and are applied by the readers, so an Undo in the
                           tab never waits for the next night. With digest\talk-off.flag present it writes "enabled": false and
                           no items. If the library, the vectors or the prompts file cannot be read, it keeps the last good
                           talk.json and exits 1.

Speech score: the file's clap_general vector (middle 45 s of the file) against the prompt vectors. Both sides are normalised, the
cosine similarities are scaled by LOGIT_SCALE and put through a softmax over all prompts; the score is the share of that softmax
that falls on the talk prompts (0 = music, 1 = talk).

THRESHOLDS ARE PROVISIONAL. The owner sets them from the score distribution in the preview (--talk, --lean, --strong).
"""
import argparse, json, os, re, sys, time
from pathlib import Path

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sonomill.audio  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.audio.app_folder()
from sonomill.tags import songid                                                     # noqa: E402  (pure; is_talk_title lives there)

import sonopaths                                                  # noqa: E402
CACHE = sonopaths.AI / "embed-cache"
VECTORS = CACHE / "full-clap_general.npz"
PROMPTS = CACHE / "talk-prompts.npz"
CLAP_ID = "laion/clap-htsat-unfused"
PREVIEW = HERE / "digest" / "talk-preview.md"
META = HERE / "genre-meta.jsonl"
MIX_CANDIDATES = HERE / "digest" / "mix-candidates.tsv"
OVERRIDES = HERE / "digest" / "talk-overrides.json"
TALK_JSON = HERE / "digest" / "talk.json"
OFF_FLAG = HERE / "digest" / "talk-off.flag"
LOCK_STALE_S = 900             # a lock file older than this is left over from a killed run (the nightly step stops at 300 s)

TALK_PROMPTS = ("a person talking", "a podcast conversation", "a lecture")
MUSIC_PROMPTS = ("music", "a song with vocals", "instrumental music", "slowed reverb song")
LOGIT_SCALE = 100.0            # CLAP's own similarity scale; fixed here so the score never depends on a model load

# PROVISIONAL defaults, only so the preview runs. The owner picks the real values from the preview (design Next Steps step 2).
DEFAULTS = {"talk": 0.80, "lean": 0.50, "strong": 0.95}
LONG_MIN = 8.0                 # 8 min or more raises talk weight (design signal table)
SHORT_MIN = 3.0                # under 3 min needs a very strong speech score

# Supporting signals. People & Blogs is NOT listed: 578 of the library's files carry it and nearly all are music uploads.
TALK_CATEGORIES = {"Education", "News & Politics", "Howto & Style", "Science & Technology", "Nonprofits & Activism"}
VERSION_WORDS = re.compile(r"\b(?:slowed|reverb|nightcore|remix|playlist|mix|ost)\b", re.I)
SOURCE_HINT = re.compile(r"\b(?:podcasts?|talks?|essays?|lectures?|interviews?|longer videos?|audiobooks?)\b", re.I)


# ------------------------------------------------------------------------------------------------ pure logic
def speech_score(vec, prompt_vecs, is_talk):
    """Share of the softmax over all prompts that lands on the talk prompts, 0..1. None when vec or prompts are missing."""
    if vec is None or prompt_vecs is None or len(prompt_vecs) == 0:
        return None
    v = np.asarray(vec, dtype=np.float64)
    n = np.linalg.norm(v)
    if not np.isfinite(n) or n == 0:
        return None
    p = np.asarray(prompt_vecs, dtype=np.float64)
    p = p / np.maximum(np.linalg.norm(p, axis=1, keepdims=True), 1e-12)
    z = LOGIT_SCALE * (p @ (v / n))
    z = z - z.max()
    e = np.exp(z)
    return float(e[np.asarray(is_talk, dtype=bool)].sum() / e.sum())


def speech_margin(vec, prompt_vecs, is_talk):
    """Raw view of the same comparison: best talk cosine minus best music cosine (about -0.3..0.3). The softmax score saturates
    near 0 and 1; this shows how far apart the files really sit. None when vec or prompts are missing."""
    if vec is None or prompt_vecs is None or len(prompt_vecs) == 0:
        return None
    v = np.asarray(vec, dtype=np.float64)
    n = np.linalg.norm(v)
    if not np.isfinite(n) or n == 0:
        return None
    p = np.asarray(prompt_vecs, dtype=np.float64)
    c = (p / np.maximum(np.linalg.norm(p, axis=1, keepdims=True), 1e-12)) @ (v / n)
    t = np.asarray(is_talk, dtype=bool)
    return float(c[t].max() - c[~t].max())


def decide(score, minutes, *, marked_sole=False, marked_shared=False, hint=False, title_talk=False, cat_talk=False,
           guard=None, thr=None, override=None):
    """The verdict table. Returns (verdict, decided_by, reasons).
    verdict: talk | song | unsure (unsure is treated as song). decided_by: override | name | auto | provisional.
    guard: None, or the music guard that fired ("category Music", "version word", "mix-detect mix", ...). The neutral
    mix-detect classes (likely_mix, long_song) are never passed in as a guard."""
    t = dict(DEFAULTS, **(thr or {}))
    reasons = []
    if override in ("talk", "song"):
        return override, "override", ["override"]
    if marked_sole:
        return "talk", "name", ["marked talk source, only this user holds it"]
    if score is None:                                        # no vector, or no prompts file: nothing but names to go on
        reasons.append("no CLAP score")
        if marked_shared:
            reasons.append("marked talk source but shared with another user, needs CLAP")
        return "song", "provisional", reasons
    reasons.append("clap %.3f" % score)
    if marked_shared or hint:
        reasons.append("marked talk source, shared file" if marked_shared else "source name hint")
        if score >= t["lean"]:
            return "talk", "name", reasons + ["clap >= lean %.2f" % t["lean"]]
        reasons.append("clap < lean %.2f" % t["lean"])
        return "song", "auto", reasons
    # First dry run, 26 Nov 2026: CLAP alone called 30 files talk, and nearly all were anime/phonk edits with spoken quotes over
    # a beat (the middle 45 s is often the dialogue). The softmax saturates (25 files at 0.95-1.00), so no threshold separates
    # them. Two rules follow: a music guard blocks CLAP outright, and CLAP alone (no supporting signal) is at most "unsure".
    if guard:
        return "song", "auto", reasons + ["music guard: " + guard + " (clap cannot make it talk)"]
    support = []
    if title_talk:
        support.append("talk word")
    if cat_talk:
        support.append("talk category")
    if minutes is not None and minutes >= LONG_MIN:
        support.append("%.0f min or more" % LONG_MIN)
    if not support:
        if score >= t["lean"]:
            return "unsure", "auto", reasons + ["clap alone, no supporting signal (talk word, talk category, %.0f min+)" % LONG_MIN]
        return "song", "auto", reasons
    need = t["lean"]
    if minutes is not None and minutes < SHORT_MIN:
        need = max(t["talk"], t["strong"])
        reasons.append("under %.0f min needs strong %.2f" % (SHORT_MIN, need))
    reasons.append("support: " + ", ".join(support))
    if score >= need:
        return "talk", "auto", reasons + ["clap >= %.2f" % need]
    if score >= t["lean"]:
        return "unsure", "auto", reasons + ["clap below %.2f" % need]
    return "song", "auto", reasons


def music_guard(title_text, categories, mix_class=None, mix_reasons=""):
    """The first music guard that fires, else None. mix-detect: only class mix (with mix words) or loop counts;
    likely_mix and long_song are neutral."""
    if "Music" in (categories or ()):
        return "category Music"
    m = VERSION_WORDS.search(songid.fold(title_text or ""))
    if m:
        return "version word '%s'" % m.group(0)
    if mix_class == "loop":
        return "mix-detect loop"
    if mix_class == "mix" and "mix words" in (mix_reasons or ""):
        return "mix-detect mix"
    return None


# ------------------------------------------------------------------------------------------------ inputs
def load_vectors(path=VECTORS):
    try:
        z = np.load(path, allow_pickle=False)
        return dict(zip(z["ids"].tolist(), list(z["vecs"])))
    except Exception:
        return {}


def load_prompts(path=PROMPTS):
    """(vectors, is_talk) or (None, None) when the prompts file is missing or unreadable."""
    try:
        z = np.load(path, allow_pickle=False)
        return np.asarray(z["vecs"], dtype=np.float32), np.asarray(z["is_talk"], dtype=bool)
    except Exception:
        return None, None


def load_meta(path=META):
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("id"):
                    out[d["id"]] = {"title": d.get("title") or "", "channel": d.get("channel") or "",
                                    "categories": d.get("categories") or []}
    except OSError:
        pass
    return out


def load_mix_classes(path=MIX_CANDIDATES):
    """{Navidrome media_file id: (class, reasons)} from mix-detect.py's last run (the owner's library only)."""
    out = {}
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    head = lines[0].split("\t") if lines else []
    for line in lines[1:]:
        p = line.split("\t")
        if len(p) == len(head):
            r = dict(zip(head, p))
            out[r["id"]] = (r["class"], r.get("reasons", ""))
    return out


def load_overrides(path=OVERRIDES):
    """{stem: 'talk'|'song'}, read like mixlist._overrides(). Missing or unreadable: none."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = raw.get("items", raw) if isinstance(raw, dict) else raw
    if isinstance(rows, dict):
        rows = [dict(v, stem=k) if isinstance(v, dict) else {"stem": k, "verdict": v} for k, v in rows.items()]
    out = {}
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get("stem"):
            if r.get("verdict") in ("talk", "song"):
                out[str(r["stem"])] = r["verdict"]
            else:
                out.pop(str(r["stem"]), None)
    return out


def read_files():
    """{stem: {id, title, artist, album, minutes, uids}} over every enabled user's own library (one read per user, merged by
    stem), plus any mp3 in the two stores the database does not know. Read-only."""
    import ndread, users
    from sonomill.fetch import sources
    files = {}
    con = ndread.connect()
    try:
        for u in users.all():
            sql, args = ndread.lib_sql("m", u["uid"], con)
            for mid, path, title, artist, album, dur in con.execute(
                    "select m.id, m.path, m.title, m.artist, m.album, m.duration from media_file m where" + sql, args):
                stem = Path(path.replace("\\", "/")).stem
                f = files.setdefault(stem, {"id": mid, "title": title or "", "artist": artist or "", "album": album or "",
                                            "minutes": (dur or 0) / 60.0, "uids": set()})
                f["uids"].add(u["uid"])
    finally:
        con.close()
    for store in sources.STORES:
        for stem in sources._mp3_ids(store):
            files.setdefault(stem, {"id": None, "title": "", "artist": "", "album": "", "minutes": None, "uids": set(),
                                    "not_in_db": True})
    return files


def source_signals():
    """(marked_sole {stem: 'u1:p2'}, marked_shared {stem: 'u1:p2'}, hints {stem: 'u3:p9'}, holders {stem: set(uid)}),
    all from sources.py so the nightly classifier and mixlist.stems() agree (design "Holdings")."""
    import users
    from sonomill.fetch import sources
    hold = sources.holdings()
    sole = {}
    for uid, stems in sources.talk_held().items():
        for s in stems:
            sole[s] = uid
    marked_sole, marked_shared, hints = {}, {}, {}
    for uid, src in sources.talk_sources():
        for v in sources.membership(uid, src["id"]):
            tag = "%s:%s" % (uid, src["id"])
            if v in sole and sole[v] == uid and hold.get(v, set()) <= {uid}:
                marked_sole[v] = tag
            else:
                marked_shared[v] = tag
    for u in users._records():
        for src in u.get("sources", []):
            if not sources.is_talk(src) and SOURCE_HINT.search(src.get("name") or ""):
                for v in sources.membership(u["uid"], src["id"]):
                    hints.setdefault(v, "%s:%s" % (u["uid"], src["id"]))
    return marked_sole, marked_shared, hints, hold


# ------------------------------------------------------------------------------------------------ dry run
def classify_all(thr, files=None, vecs=None, prompts=None, meta=None, mix=None, over=None, signals=None):
    """One row per file. Every input can be passed in (tests); by default they are read from the live state, read-only."""
    files = read_files() if files is None else files
    vecs = load_vectors() if vecs is None else vecs
    pv, pt = prompts if prompts is not None else load_prompts()
    meta = load_meta() if meta is None else meta
    mix = load_mix_classes() if mix is None else mix
    over = load_overrides() if over is None else over
    sole, shared, hints, hold = signals if signals is not None else source_signals()
    rows = []
    for stem in sorted(files):
        f = files[stem]
        m = meta.get(stem, {})
        title = f["title"] or m.get("title", "")
        text = " ".join(x for x in (title, f["artist"], f["album"]) if x)
        cats = m.get("categories", [])
        mc, mr = mix.get(f.get("id"), (None, ""))
        score = speech_score(vecs.get(stem), pv, pt)
        margin = speech_margin(vecs.get(stem), pv, pt)
        flags = dict(title_talk=songid.is_talk_title(text), cat_talk=bool(TALK_CATEGORIES & set(cats)),
                     guard=music_guard(text, cats, mc, mr), thr=thr, override=over.get(stem))
        src = dict(marked_sole=stem in sole, marked_shared=stem in shared, hint=stem in hints)
        v, by, why = decide(score, f["minutes"], **src, **flags)
        mv, mby, mwhy = decide(score, f["minutes"], **flags)          # the same file with the source signal masked
        label = ("marked sole " + sole[stem]) if stem in sole else ("marked shared " + shared[stem]) if stem in shared \
            else ("hint " + hints[stem]) if stem in hints else ""
        rows.append({"stem": stem, "title": title or "(no title)", "channel": m.get("channel") or f["artist"] or "",
                     "minutes": f["minutes"], "score": score,
                     "margin": margin, "verdict": v, "by": by, "reasons": why, "source": label, "masked": mv, "masked_by": mby,
                     "holders": sorted(hold.get(stem, set()) | f["uids"]), "mix": mc or "", "guard": flags["guard"]})
    return rows


def _cell(s, n=70):
    s = (s or "").replace("|", "/").replace("\n", " ").strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def histogram(scores, bins=20, width=50):
    counts = [0] * bins
    for s in scores:
        counts[min(bins - 1, int(s * bins))] += 1
    top = max(counts) or 1
    out = []
    for i, c in enumerate(counts):
        out.append("%.2f-%.2f %5d %s" % (i / bins, (i + 1) / bins, c, "#" * int(round(width * c / top))))
    return out


def render(rows, thr, have_prompts, have_vectors, now=None):
    now = now or time.strftime("%Y-%m-%d %H:%M")
    scored = [r for r in rows if r["score"] is not None]
    novec = [r for r in rows if r["score"] is None]
    L = ["# Talk vs music: dry-run preview", "",
         "Generated %s by `talkclass.py --dry-run`. Read-only: nothing in the library, no tag, no playlist and no `talk.json` was written." % now, "",
         "**THRESHOLDS ARE PROVISIONAL** (talk %.2f, lean %.2f, strong %.2f): only so this preview runs. Pick the real ones from the "
         "distribution below, then re-run with `--talk`, `--lean`, `--strong`." % (thr["talk"], thr["lean"], thr["strong"]), "",
         "Score = share of a softmax (cosine x %g) over the 7 CLAP prompts that falls on the talk prompts (%s). 0 = music, 1 = talk." % (
             LOGIT_SCALE, "; ".join(TALK_PROMPTS)),
         "Prompts file: %s. Audio vectors: %s (%d files). Files: %d, with a score: %d, without: %d." % (
             "present" if have_prompts else "MISSING (every file is provisional: run `--prompts` first)",
             "present" if have_vectors else "MISSING", len(scored), len(rows), len(scored), len(novec)), ""]
    cnt = {}
    for r in rows:
        cnt[r["verdict"]] = cnt.get(r["verdict"], 0) + 1
    mcnt = {}
    for r in rows:
        mcnt[r["masked"]] = mcnt.get(r["masked"], 0) + 1
    L += ["## Verdict counts at these thresholds", "", "| | talk | unsure | song |", "|---|---|---|---|",
          "| with the source signal | %d | %d | %d |" % (cnt.get("talk", 0), cnt.get("unsure", 0), cnt.get("song", 0)),
          "| source signal masked | %d | %d | %d |" % (mcnt.get("talk", 0), mcnt.get("unsure", 0), mcnt.get("song", 0)), ""]
    L += ["## Score distribution (all files with a score)", "", "```"] + histogram([r["score"] for r in scored]) + ["```", ""]
    qs = np.quantile([r["score"] for r in scored], [0.5, 0.9, 0.95, 0.99, 1.0]) if scored else []
    if len(qs):
        L += ["Quantiles: median %.3f, 90%% %.3f, 95%% %.3f, 99%% %.3f, max %.3f." % tuple(qs), ""]
    if scored:
        ms = [r["margin"] for r in scored]
        lo, hi = min(ms), max(ms)
        step = (hi - lo) / 20 or 1.0
        counts = [0] * 20
        for m in ms:
            counts[min(19, int((m - lo) / step))] += 1
        top = max(counts) or 1
        L += ["## Raw margin (best talk cosine minus best music cosine)", "",
              "The softmax score above saturates; this is the same comparison before the softmax. Positive = closer to a talk prompt.", "", "```"]
        for i, c in enumerate(counts):
            L.append("%+.3f..%+.3f %5d %s" % (lo + i * step, lo + (i + 1) * step, c, "#" * int(round(50 * c / top))))
        L += ["```", ""]
    longs = sorted((r for r in rows if r["minutes"] is not None and r["minutes"] >= 10), key=lambda r: -(r["score"] if r["score"] is not None else -1))
    L += ["## Long items (10 min or more): %d" % len(longs), "",
          "The Cyberpunk 2077 settings guide should look like talk and the other long items should not (owner's reading, 25 Nov).", "",
          "| score | margin | min | title | mix-detect | verdict | source |", "|---|---|---|---|---|---|---|"]
    for r in longs:
        star = " **<- CYBERPUNK**" if "cyberpunk" in r["title"].lower() else ""
        L.append("| %s | %s | %.1f | %s%s | %s | %s | %s |" % ("-" if r["score"] is None else "%.3f" % r["score"],
                                                          "-" if r["margin"] is None else "%+.3f" % r["margin"], r["minutes"],
                                                          _cell(r["title"]), star, r["mix"], r["verdict"], r["source"]))
    L.append("")
    border = [r for r in scored if thr["lean"] <= r["score"] < thr["talk"]]
    border.sort(key=lambda r: -r["score"])
    L += ["## Borderline (lean <= score < talk): %d" % len(border), "", "| score | min | title | verdict | reasons |", "|---|---|---|---|---|"]
    for r in border[:60]:
        L.append("| %.3f | %s | %s | %s | %s |" % (r["score"], "-" if r["minutes"] is None else "%.1f" % r["minutes"],
                                                  _cell(r["title"]), r["verdict"], _cell("; ".join(r["reasons"]), 110)))
    L.append("")
    diff = [r for r in rows if r["verdict"] != r["masked"]]
    L += ["## Where the source signal changes the verdict: %d" % len(diff), "", "| score | title | with source | masked | source |", "|---|---|---|---|---|"]
    for r in diff:
        L.append("| %s | %s | %s | %s | %s |" % ("-" if r["score"] is None else "%.3f" % r["score"], _cell(r["title"]), r["verdict"], r["masked"], r["source"]))
    L.append("")
    L += ["## Items without a vector (%d)" % len(novec), "",
          "A file the name signal does not decide stays a song (provisional) until `embed-songs.py` gives it a vector.", ""]
    for r in novec:
        L.append("- `%s` %s (%s)%s" % (r["stem"], _cell(r["title"]), "-" if r["minutes"] is None else "%.1f min" % r["minutes"],
                                       " [%s]" % r["source"] if r["source"] else ""))
    L.append("")
    L += ["## Every file with a score (highest first)", "",
          "| stem | title | score | margin | min | verdict | by | reasons | source | masked |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(scored, key=lambda r: -r["score"]):
        L.append("| %s | %s | %.3f | %+.3f | %s | %s | %s | %s | %s | %s |" % (
            r["stem"], _cell(r["title"], 50), r["score"], r["margin"], "-" if r["minutes"] is None else "%.1f" % r["minutes"], r["verdict"], r["by"],
            _cell("; ".join(r["reasons"]), 100), r["source"] or "-", r["masked"]))
    return "\n".join(L) + "\n"


def write_preview(text, path=PREVIEW):
    """The only file --dry-run writes. A newer copy of an old preview is backed up first (repo rule)."""
    path = Path(path)
    if path.exists():
        bak = path.with_name(path.name + ".bak-talk-" + time.strftime("%Y%m%d-%H%M%S"))
        bak.write_bytes(path.read_bytes())
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))                     # bytes: no CRLF conversion on this PC
    os.replace(tmp, path)


def dry_run(args):
    thr = {"talk": args.talk, "lean": args.lean, "strong": args.strong}
    vecs = load_vectors()
    pv, pt = load_prompts()
    rows = classify_all(thr, vecs=vecs, prompts=(pv, pt))
    text = render(rows, thr, pv is not None, bool(vecs))
    write_preview(text)
    c = {}
    for r in rows:
        c[r["verdict"]] = c.get(r["verdict"], 0) + 1
    print("talkclass dry run: %d files, %s; preview written to %s" % (len(rows), c, PREVIEW))
    return 0


# ------------------------------------------------------------------------------------------------ --build (talk.json)
def read_record(path=TALK_JSON):
    """The previous talk.json as a dict, or None when it is missing or unreadable."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) and isinstance(raw.get("items") or {}, dict) else None


def build_record(rows, thr, prev=None, now=None, enabled=True):
    """talk.json as a dict (design "Record and off switch"). Only talk and unsure items are listed (the Talk tab shows those two
    lists and mixlist reads only "talk"); songs are a count. "added" is when an item first got its current verdict, kept from
    the previous record, so the tab can list the newest talk first. "changes" compares with the previous record; it is all
    zeros on the first run, so the first night does not report every item as a change."""
    now = time.time() if now is None else float(now)
    old = (prev or {}).get("items") or {}
    old = {str(k): v for k, v in old.items() if isinstance(v, dict)} if isinstance(old, dict) else {}
    items, counts = {}, {"talk": 0, "unsure": 0, "song": 0, "no_score": 0}
    for r in rows if enabled else ():
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        if r["score"] is None:
            counts["no_score"] += 1
        if r["verdict"] not in ("talk", "unsure"):
            continue
        was = old.get(r["stem"]) or {}
        added = was.get("added") if was.get("verdict") == r["verdict"] and isinstance(was.get("added"), (int, float)) else now
        items[r["stem"]] = {
            "verdict": r["verdict"], "decided_by": r["by"], "reasons": list(r["reasons"]),
            "score": None if r["score"] is None else round(float(r["score"]), 4),
            "title": r["title"], "channel": r.get("channel") or "",
            "minutes": None if r["minutes"] is None else round(float(r["minutes"]), 2),
            "holders": list(r["holders"]), "added": added}
    changes = {"to_talk": 0, "to_song": 0, "unsure": 0}
    if prev is not None and enabled and prev.get("enabled", True) is not False:
        for stem, it in items.items():
            before = (old.get(stem) or {}).get("verdict")
            if it["verdict"] == "talk" and before != "talk":
                changes["to_talk"] += 1
            elif it["verdict"] == "unsure" and before != "unsure":
                changes["unsure"] += 1
        changes["to_song"] = sum(1 for s, it in old.items() if it.get("verdict") == "talk" and s not in items)
    return {"version": 1, "built": now, "enabled": bool(enabled), "thresholds": dict(thr), "counts": counts,
            "changes": changes, "items": items}


class _Locked(Exception):
    pass


def _lock(path):
    """An exclusive lock file next to talk.json; one left by a killed run is taken over after LOCK_STALE_S."""
    lock = Path(str(path) + ".lock")
    for _ in range(2):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return lock
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE_S:
                    lock.unlink()
                    continue
            except OSError:
                continue
            raise _Locked("another talkclass --build is running (%s)" % lock)
    raise _Locked("could not take %s" % lock)


def write_record(rec, path=TALK_JSON):
    """Replace talk.json atomically. Windows refuses os.replace while a reader has the file open, so retry briefly."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(json.dumps(rec, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8"))
    for i in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 19:
                raise
            time.sleep(0.1)


def build(args, path=None, off_flag=None, classify=None):
    """The nightly step. classify(thr) -> (rows, have_prompts, have_vectors) can be passed in (tests)."""
    path = Path(path or args.out or TALK_JSON)
    off_flag = Path(off_flag or OFF_FLAG)
    thr = {"talk": args.talk, "lean": args.lean, "strong": args.strong}
    try:
        lock = _lock(path)
    except _Locked as e:
        print("talkclass build: skipped, %s" % e)
        return 1
    try:
        prev = read_record(path)
        if off_flag.exists():
            write_record(build_record([], thr, prev, enabled=False), path)
            print("talkclass build: talk sorting is off (%s), wrote enabled=false to %s" % (off_flag.name, path))
            return 0
        if classify is None:
            def classify(t):
                vecs = load_vectors()
                pv, pt = load_prompts()
                # over={}: talk.json keeps the classifier's verdicts; readers apply talk-overrides.json on top (module docstring)
                return classify_all(t, vecs=vecs, prompts=(pv, pt), over={}), pv is not None, bool(vecs)
        try:
            rows, have_prompts, have_vectors = classify(thr)
        except Exception as e:                                # database copy locked, users.json broken, ...
            print("talkclass build: could not read the library (%s: %s); kept the last talk.json" % (type(e).__name__, e))
            return 1
        missing = [n for n, ok in (("talk-prompts.npz", have_prompts), ("audio vectors", have_vectors), ("library files", bool(rows))) if not ok]
        if missing:
            print("talkclass build: missing %s; kept the last talk.json" % ", ".join(missing))
            return 1
        rec = build_record(rows, thr, prev)
        write_record(rec, path)
        c, ch = rec["counts"], rec["changes"]
        print("talkclass build: %d files: %d talk, %d unsure, %d song (%d without a score); changes: +%d talk, -%d talk, +%d unsure"
              % (len(rows), c["talk"], c["unsure"], c["song"], c["no_score"], ch["to_talk"], ch["to_song"], ch["unsure"]))
        return 0
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------ --prompts
def prompts_main(args):
    """Venv Python only. Same guards as embed-songs.py: no model while a pipeline run or embed-songs.py is active or memory is tight."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("embed_songs", str(HERE / "embed-songs.py"))
    es = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(es)
    if not args.force:
        free, commit = es.mem_gib()
        if es.pipeline_busy():
            print("PROMPTS_SKIP pipeline run active")
            return 3
        if es.lock_is_live():
            print("PROMPTS_SKIP embed-songs.py is running")
            return 3
        if free < args.min_free_gb or commit < args.min_commit_gb:
            print("PROMPTS_SKIP memory short: free RAM %.1f GiB, commit headroom %.1f GiB" % (free, commit))
            return 3
    es.lower_priority()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")                # the model is already in D:\navidrome-ai\hf
    import torch
    from transformers import ClapModel, ClapProcessor
    torch.set_num_threads(2)
    model = ClapModel.from_pretrained(CLAP_ID).eval()
    proc = ClapProcessor.from_pretrained(CLAP_ID)
    texts = list(TALK_PROMPTS) + list(MUSIC_PROMPTS)
    inp = proc(text=texts, return_tensors="pt", padding=True)
    with torch.no_grad():
        out = model.get_text_features(**inp)
    if not torch.is_tensor(out):
        out = out.pooler_output
    vecs = out.numpy().astype(np.float32)
    vecs = vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-12)
    tmp = PROMPTS.with_name("talk-prompts.tmp.npz")
    np.savez(tmp, texts=np.array(texts), is_talk=np.array([True] * len(TALK_PROMPTS) + [False] * len(MUSIC_PROMPTS)), vecs=vecs)
    os.replace(tmp, PROMPTS)
    print("wrote %s: %d prompts, dim %d" % (PROMPTS, len(texts), vecs.shape[1]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompts", action="store_true", help="write the CLAP prompt embeddings (venv Python)")
    ap.add_argument("--dry-run", action="store_true", help="classify every file and write digest\\talk-preview.md only")
    ap.add_argument("--build", action="store_true", help="classify every file and write digest\\talk.json (the nightly step)")
    ap.add_argument("--out", default=None, help="--build: write here instead of digest\\talk.json (testing)")
    ap.add_argument("--talk", type=float, default=DEFAULTS["talk"], help="PROVISIONAL talk threshold")
    ap.add_argument("--lean", type=float, default=DEFAULTS["lean"], help="PROVISIONAL lean threshold")
    ap.add_argument("--strong", type=float, default=DEFAULTS["strong"], help="PROVISIONAL threshold for items under 3 min")
    ap.add_argument("--force", action="store_true", help="--prompts: ignore the pipeline and memory checks (testing only)")
    ap.add_argument("--min-free-gb", type=float, default=5.0)
    ap.add_argument("--min-commit-gb", type=float, default=6.0)
    a = ap.parse_args(argv)
    if a.prompts:
        return prompts_main(a)
    if a.dry_run:
        return dry_run(a)
    if a.build:
        return build(a)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
