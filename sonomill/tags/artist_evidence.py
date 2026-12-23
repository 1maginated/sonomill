#!/usr/bin/env python
"""artist-evidence.py - phase 1 of the "real artist tags" plan.

Reads the library, the genre-tagger caches and the lyrics results and writes an evidence table that says,
for every song, who the real artist probably is and how sure that is. It NEVER writes to the music files.
Run by artist-new.py when new songs arrive; artist-tagger.py turns the evidence into tags.

Outputs (all in the Sonomill folder, rewritten on every run):
  artist-evidence.jsonl          one record per song: candidates with sources, tier, proposed artists
  artist-evidence-summary.txt    counts by tier and source, biggest channels, names that contain a separator
  artist-evidence-sample.tsv     about 100 songs across the tiers for checking by eye (opens in Excel)
  channel-roles.tsv              one row per channel with 2+ songs and a guessed role (artist / re-uploader / mixed)
  artist-names.tsv               starter list of names that must not be split (created only if missing; add your own)

Sources of a candidate artist
  yt        YouTube's own music metadata (artist field) from the genre-meta cache
  topic     the uploader is an auto-generated "<Artist> - Topic" channel
  lyrics-ai LRCLIB's artist for a song whose model-guess lyrics passed review (lyrics-ai-review.tsv, verdict OK)
  lyrics    the song has a saved lyrics file from the normal lyrics path (lyrics-sync.py), which only accepts a result when
            the artist it used (the left part of the title, or the uploader) agrees with LRCLIB's
  qwen      the artist the local model recognised (genre-results.jsonl), counted only when 'recognised'
  title     the left part of "Artist - Title", or the name after "by"
  uploader  the YouTube channel, counted only as support for another source

Tiers
  verified  YouTube music metadata, a Topic channel, OK lyrics, or accepted lyrics that agree with the model or the uploader
  likely2   two sources agree (model+title, model+uploader, title+uploader)
  likely1   one source only (accepted lyrics, the model at confidence 90+, a clean title)
  weak      only the model below confidence 90
  conflict  the model and the title disagree and nothing breaks the tie
  unknown   nothing beyond the uploader
Any input file that does not exist yet (a fresh install) counts as empty.
"""
import collections
import csv
import json
import os
import pathlib
import random
import re
import sys
import unicodedata

from mutagen.id3 import ID3
from mutagen.mp3 import MP3

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths
from sonomill.tags import tagclean  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

LIB = pathlib.Path(sonopaths.LIB)
HERE = pathlib.Path(sonopaths.NAV)
META = HERE / "genre-meta.jsonl"
RESULTS = HERE / "genre-results.jsonl"
AI_REVIEW = HERE / "lyrics-ai-review.tsv"
AI_MATCH = HERE / "lyrics-ai-matches.tsv"
NAMES = HERE / "artist-names.tsv"
OUTDIR = pathlib.Path(os.environ.get("ARTIST_EVIDENCE_OUTDIR") or str(HERE))   # only for tests
OUT = OUTDIR / "artist-evidence.jsonl"
SUMMARY = OUTDIR / "artist-evidence-summary.txt"
SAMPLE = OUTDIR / "artist-evidence-sample.tsv"
CHANNELS = OUTDIR / "channel-roles.tsv"

# Well-known names with a comma, "&", "+" or "x" in them, so they are never split into two artists. Add your own in artist-names.tsv.
STARTER_PROTECTED = ["MYTH & ROID", "Lil Nas X", "Tyler, The Creator", "Earth, Wind & Fire", "Simon & Garfunkel", "Crosby, Stills & Nash",
                     "Hall & Oates", "Florence + The Machine", "Mumford & Sons", "Of Mice & Men", "AC/DC", "Guns N' Roses",
                     "Kool & The Gang", "Years & Years", "Panic! At The Disco", "twenty one pilots", "Marina and the Diamonds",
                     "Belle & Sebastian", "Chase & Status", "Above & Beyond"]


# --------------------------------------------------------------------------- text helpers
def nfkc(s):
    return unicodedata.normalize("NFKC", s or "")


BRACKETS = re.compile(r"[\(\[\{【〔「『《].*?[\)\]\}】〕」』》]")


def clean_key(s):
    s = nfkc(s).lower()
    s = BRACKETS.sub(" ", s)
    s = re.sub(r"\b(official|topic|vevo)\b", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    s = " ".join(s.split())
    return s[4:] if s.startswith("the ") else s


def same(a, b):
    ka, kb = clean_key(a), clean_key(b)
    if not ka or not kb:
        return False
    ca, cb = ka.replace(" ", ""), kb.replace(" ", "")
    if ca == cb:
        return True
    short, long_ = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
    if len(short) >= 5 and short in long_ and len(short) / len(long_) >= 0.6:
        return True
    small, big = (set(ka.split()), set(kb.split())) if len(ca) <= len(cb) else (set(kb.split()), set(ka.split()))
    return min(len(ca), len(cb)) >= 5 and small <= big


def load_protected():
    if not NAMES.exists():
        with open(NAMES, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(["kind", "name", "note"])
            for n in STARTER_PROTECTED:
                w.writerow(["protected", n, "never split on , & x"])
    prot = list(STARTER_PROTECTED)
    with open(NAMES, encoding="utf-8-sig") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) >= 2 and row[0] == "protected" and row[1] not in prot:
                prot.append(row[1])
    return prot


SEP = re.compile(r"\s*(?:,|&|;|\bfeat\.?|\bft\.?|\bfeaturing\b|×|·)\s*|\s+x\s+|\s+/\s+", re.I)


def split_names(raw, protected):
    raw = nfkc(raw).strip()
    holder = {}
    for i, p in enumerate(sorted(protected, key=len, reverse=True)):
        if re.search(re.escape(p), raw, re.I):
            tok = "\x01%d\x01" % i
            raw = re.sub(re.escape(p), tok, raw, flags=re.I)
            holder[tok] = p
    out = []
    for part in SEP.split(raw):
        part = part.strip(" -–—")
        if not part:
            continue
        for tok, name in holder.items():
            part = part.replace(tok, name)
        out.append(part)
    return out


def agree(a, b, protected):
    if not a or not b:
        return False
    if same(a, b):
        return True
    na, nb = split_names(a, protected), split_names(b, protected)
    return any(same(x, y) for x in na for y in nb)


# --------------------------------------------------------------------------- title parsing
NOISE = re.compile(r"official|lyrics?|music video|\baudio\b|slowed|sped|speed up|nightcore|reverb|\bamv\b|"
                   r"\bedit\b|remix|\bcover\b|tiktok|\bversion\b|visuali[sz]er|\bfull\b|\bost\b|opening|ending|"
                   r"freestyle|playlist|compilation|mix\b|\bmontagem\b", re.I)
LEADING_TAGS = re.compile(r"^(?:[\[\(【〔][^\]\)】〕]*[\]\)】〕]\s*)+")


def artist_like(s):
    return (bool(s) and 2 <= len(s) <= 45 and len(s.split()) <= 8 and s[0] not in "\"'“‘"
            and not NOISE.search(s) and not re.fullmatch(r"[\W\d_]+", s) and not s.endswith(":"))


def parse_title(title):
    """-> (left, segments). The title is cut at ' - ', '~' and '|' after bracketed parts are removed; segments are
    the pieces that could be an artist name, in order. left is the first piece when the title has 2+ pieces and
    that first piece looks like an artist (the "Artist - Title" reading)."""
    t = BRACKETS.sub(" ", LEADING_TAGS.sub("", nfkc(title).strip()))
    pieces = [x.strip() for x in re.split(r"\s+[-–—~]\s*|\s*[-–—~]\s+|\s*[|｜]\s*", t) if x.strip()]
    segs = [x for x in pieces if artist_like(x)]
    left = pieces[0] if len(pieces) >= 2 and artist_like(pieces[0]) else ""
    if not left and len(pieces) >= 2 and re.match(r"montagem\b", pieces[0], re.I):
        left = next((x for x in pieces[1:] if artist_like(x)), "")
    return left, segs


def title_by(title):
    m = re.search(r"\bby\s+(.+?)(?:\s*[\(\[|｜]|\s+(?:ft|feat)\.?\s|\s*$)", nfkc(title), re.I)
    return m.group(1).strip() if m and 2 <= len(m.group(1).strip()) <= 45 else ""


def featured_from_title(title, protected):
    out = []
    for m in re.finditer(r"(?:\b(?:ft|feat|featuring)\.?|\bw\.)\s+([^\(\)\[\]|｜]+?)(?=\s+[-–—~]\s|\s*[\(\)\[\]|｜]|$)",
                         nfkc(title), re.I):
        out += [n for n in split_names(m.group(1), protected) if len(n) <= 45]
    return out


KINDS = [("cover", r"\bcover(ed)?\b"), ("remix", r"\bremix\b|\brmx\b|\bbootleg\b|\bflip\b"),
         ("sped up", r"sped[\s-]*up|speed[\s-]*up|\bspedup\b|nightcore"), ("slowed", r"slowed|\breverb\b"),
         ("amv/edit", r"\bamv\b|\bedit\b|\bgmv\b"), ("instrumental", r"instrumental"), ("live", r"\blive\b")]
EDIT_KINDS = {"cover", "remix", "sped up", "slowed", "amv/edit"}


def kinds_of(title):
    t = nfkc(title).lower()
    return [k for k, pat in KINDS if re.search(pat, t)]


PLACEHOLDER = re.compile(r"recognis|none|unknown|n/?a|^-+$|^\W*$|\bmontagem\b", re.I)


# --------------------------------------------------------------------------- loading
def read_jsonl(path):
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    r = json.loads(line)
                    out[r["id"]] = r
                except (ValueError, KeyError, TypeError):
                    pass
    return out


def read_tsv(path):
    """Rows of a tab-separated file with a header; [] when it does not exist yet."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    if {"-h", "--help"} & set(sys.argv[1:]):    # asking what it does must not do it
        print("usage: artist-evidence.py\n\n" + __doc__)
        return 0
    protected = load_protected()
    meta, results = read_jsonl(META), read_jsonl(RESULTS)
    ai_ok, ai_ids = {}, set()
    for row in read_tsv(AI_REVIEW):
        if row.get("id"):
            ai_ids.add(row["id"])
            if row.get("verdict") == "OK" and row.get("lrclib_artist"):
                ai_ok[row["id"]] = row["lrclib_artist"]
    for row in read_tsv(AI_MATCH):
        fn = row.get("file") or ""
        if fn:
            ai_ids.add(os.path.splitext(fn)[0])

    songs = {}
    for p in LIB.rglob("*.mp3"):
        sid = p.stem
        try:
            t = ID3(str(p))
            # once artist-tagger.py has written the real artist into TPE1, the original YouTube uploader lives in the UPLOADER frame
            # 9 Dec 2026: tagclean.py keeps the channel and the full video title in SONOMILL_UPLOADER / SONOMILL_ORIGINAL_TITLE
            # when it splits a new download's tags, so the evidence still sees what YouTube showed
            up, ti = tagclean.evidence_fields(t)
            yr = str(t["TDRC"].text[0]) if "TDRC" in t and t["TDRC"].text else ""
        except Exception:
            up = ti = yr = ""
        try:
            dur = round(MP3(str(p)).info.length, 1)
        except Exception:
            dur = 0
        has_lyrics = any(p.with_suffix(ext).exists() for ext in (".lrc", ".txt"))
        songs[sid] = dict(path=p, uploader=up, title_tag=ti, year=yr, dur=dur, lyrics=has_lyrics)
    print("files read:", len(songs))

    ch_stat = collections.defaultdict(lambda: [0, 0])
    for sid0, s0 in songs.items():
        m0 = meta.get(sid0, {})
        up0 = re.sub(r'\s-\sTopic$', '', (s0['uploader'] or m0.get('channel') or ''), flags=re.I).strip()
        lf0, _ = parse_title(m0.get('title') or s0['title_tag'])
        if lf0:
            ch_stat[up0][0] += 1
            ch_stat[up0][1] += 1 if same(lf0, up0) else 0
    label_ch = {c for c, (n0, k0) in ch_stat.items() if n0 >= 3 and k0 / n0 <= 0.2}
    changed_by_label = []
    records = []
    for sid, s in songs.items():
        m = meta.get(sid, {})
        title = m.get("title") or s["title_tag"]
        uploader = m.get("channel") or s["uploader"]
        up_raw = s["uploader"] or uploader
        topic = bool(re.search(r"\s-\sTopic$", up_raw or "", re.I))
        up_name = re.sub(r"\s-\sTopic$", "", up_raw or "", flags=re.I).strip()
        left, segs = parse_title(title)
        by = title_by(title)
        llm = (results.get(sid) or {}).get("llm") or {}
        qwen = ""
        qconf = int(llm.get("confidence") or 0)
        if llm.get("recognised") and llm.get("artist") and not PLACEHOLDER.search(llm["artist"]):
            qwen = llm["artist"].strip()
        yt_raw = (m.get("artist") or "").strip()
        yt_list = [x.strip() for x in yt_raw.split(",") if x.strip()] if yt_raw else []
        title_cand = left or by
        rem_by_up = False
        if up_name and not topic:
            toks = [t for t in re.findall(r'\w+', nfkc(up_name).lower()) if len(t) >= 4 and t not in ('prod', 'music', 'official', 'edits', 'editz')]
            for b in BRACKETS.findall(nfkc(title)):
                bl = b.lower()
                if re.search(r'remix|\bedit\b|flip|bootleg|rmx', bl) and any(t in bl for t in toks):
                    rem_by_up = True
        title_support = list(segs) + ([by] if by else [])
        lrf = ""
        if s["lyrics"] and sid not in ai_ids:
            lrf = title_cand or (up_name if not topic else "")
        cands = []
        for src, name in (("yt", yt_raw), ("topic", up_name if topic else ""), ("lyrics-ai", ai_ok.get(sid, "")),
                          ("lyrics", lrf), ("qwen", qwen), ("title", title_cand),
                          ("title-other", "; ".join(x for x in segs if x != title_cand)), ("uploader", up_name)):
            if name:
                cands.append({"src": src, "name": name, **({"conf": qconf} if src == "qwen" else {})})

        tier, source, raw, names = "unknown", "", "", []
        if yt_list:
            tier, source, names = "verified", "youtube-music", yt_list
        elif topic:
            tier, source, names = "verified", "topic channel", [up_name]
        elif sid in ai_ok:
            tier, source, raw = "verified", "lyrics-ai", ai_ok[sid]
        elif (rem_by_up and left and not same(left, up_name)
              and not (qwen and any(agree(qwen, x, protected) for x in segs if not same(x, left)))):
            tier, source, raw = "likely2", "title + remix credit names the uploader", left
        elif lrf and (agree(lrf, qwen, protected) or agree(lrf, up_name, protected)):
            tier, source = "verified", "lyrics + " + ("qwen" if agree(lrf, qwen, protected) else "uploader")
            raw = qwen if agree(lrf, qwen, protected) else lrf
        elif qwen and any(agree(qwen, x, protected) for x in title_support):
            hit = next(x for x in title_support if agree(qwen, x, protected))
            tier, source, raw = "likely2", "qwen + title", (hit if len(split_names(hit, protected)) > 1 else qwen)
        elif qwen and agree(qwen, up_name, protected) and left and lrf and up_name in label_ch and not same(left, up_name):
            tier, source, raw = "likely2", "title (label / re-uploader channel)", left
            changed_by_label.append((sid, up_name, left, qwen))
        elif qwen and agree(qwen, up_name, protected):
            tier, raw = ("likely1", qwen) if title_support else ("likely2", qwen)
            source = "qwen + uploader" + (" (title names someone else)" if title_support else "")
        elif up_name and not topic and any(agree(up_name, x, protected) for x in title_support):
            tier, source = "likely2", "title + uploader"
            raw = next(x for x in title_support if agree(up_name, x, protected))
        elif lrf and left:
            tier, source, raw = "likely2", "title + lyrics", lrf
        elif lrf:
            tier, source, raw = "likely1", "lyrics (uploader)", lrf
        elif qwen and not title_support and qconf >= 90:
            tier, source, raw = "likely1", "qwen", qwen
        elif qwen and not title_support:
            tier, source, raw = "weak", "qwen (confidence %d)" % qconf, qwen
        elif qwen:
            tier, source, raw = "conflict", "qwen vs title", qwen
        elif title_cand:
            tier, source, raw = "weak", "title only (which side is the artist?)", title_cand
        elif "~" in nfkc(title) and segs:
            tier, source, raw = "weak", "title after ~ (nothing before it)", segs[-1]
        if not names and raw:
            names = split_names(raw, protected)
        if tier == "conflict":
            names = split_names(qwen, protected)
        featured_extra = [f for f in featured_from_title(title, protected) if not any(same(f, n) for n in names)]
        primary = names[0] if names else ""
        featured = names[1:] + featured_extra if names else []
        ks = kinds_of(title)
        edit_like = bool(set(ks) & EDIT_KINDS)
        editor = up_name if (edit_like and primary and not same(up_name, primary) and not topic) else ""
        records.append(dict(id=sid, uploader=up_raw, title=title, year_tag=s["year"], duration=s["dur"],
                            tier=tier, source=source, primary=primary, featured=featured, editor=editor,
                            versions=ks, candidates=cands))
    _tmp = str(OUT) + ".tmp"          # atomic: another script may read the file at any moment
    with open(_tmp, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    replace_retry(_tmp, str(OUT))
    if not records:
        print("no songs in the library yet; evidence file is empty")
        return 0

    # ------------------------------------------------------------------ summary
    n = len(records)
    tiers = collections.Counter(r["tier"] for r in records)
    lines = ["artist-evidence summary (%d songs)" % n, ""]
    for t in ("verified", "likely2", "likely1", "weak", "conflict", "unknown"):
        lines.append("  %-9s %5d  (%.1f%%)" % (t, tiers[t], 100.0 * tiers[t] / n))
    lines += ["", "by source:"]
    for k, v in collections.Counter((r["tier"], r["source"]) for r in records).most_common():
        lines.append("  %-9s %-28s %5d" % (k[0], k[1], v))
    proposed = [r for r in records if r["primary"]]
    prim_keys = collections.Counter(clean_key(r["primary"]).replace(" ", "") for r in proposed)
    same_up = sum(1 for r in proposed if same(r["primary"], r["uploader"]))
    lines += ["", "songs with a proposed artist: %d | distinct proposed primary artists: %d (uploaders today: %d)" % (
        len(proposed), len(prim_keys), len(set(r["uploader"] for r in records))),
        "proposed primary equals the uploader: %d songs (%.1f%% of those with a proposal)" % (
            same_up, 100.0 * same_up / max(1, len(proposed))),
        "songs with featured artists: %d | with an editor (edit/remix/cover by someone else): %d" % (
            sum(1 for r in records if r["featured"]), sum(1 for r in records if r["editor"]))]
    kc = collections.Counter(k for r in records for k in r["versions"])
    lines.append("version words in titles: " + ", ".join("%s %d" % kv for kv in kc.most_common()))
    lines += ["", "top proposed artists (songs): " + ", ".join("%s %d" % (a, c) for a, c in collections.Counter(
        r["primary"] for r in proposed).most_common(15))]
    multi = collections.Counter(r["primary"] + " | " + ", ".join(r["featured"]) for r in proposed if r["featured"])
    lines += ["", "split results to eyeball (primary | featured), most frequent first:"]
    for k, c in multi.most_common(40):
        lines.append("  %3d  %s" % (c, k))
    SUMMARY.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------ sample for checking by eye
    rng = random.Random(7)
    want = {"verified": 20, "likely2": 30, "likely1": 25, "weak": 5, "conflict": 12, "unknown": 8}
    pick = []
    for t, k in want.items():
        pool = [r for r in records if r["tier"] == t]
        pick += rng.sample(pool, min(k, len(pool)))
    rng.shuffle(pick)
    with open(SAMPLE, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["tier", "source", "id", "youtube_title", "uploader", "proposed_artist", "featured", "editor",
                    "all_candidates", "correct? (y / n / correct name)"])
        for r in pick:
            w.writerow([r["tier"], r["source"], r["id"], r["title"], r["uploader"], r["primary"],
                        "; ".join(r["featured"]), r["editor"],
                        " | ".join("%s=%s" % (c["src"], c["name"]) for c in r["candidates"]), ""])

    # ------------------------------------------------------------------ channel roles draft
    by_ch = collections.defaultdict(list)
    for r in records:
        by_ch[r["uploader"]].append(r)
    rows = []
    for ch, rs in by_ch.items():
        if len(rs) < 2:
            continue
        prop = [r for r in rs if r["primary"] and r["tier"] in ("verified", "likely2", "likely1")]
        share = (sum(1 for r in prop if same(r["primary"], ch)) / len(prop)) if prop else 0.0
        if re.search(r"\s-\sTopic$", ch, re.I):
            role = "artist"
        elif prop and share >= 0.6:
            role = "artist"
        elif prop and share <= 0.2 and len(prop) >= 3:
            role = "re-uploader"
        else:
            role = "mixed"
        rows.append((len(rs), ch, len(prop), round(share, 2), role, " || ".join(r["title"][:50] for r in rs[:2])))
    rows.sort(reverse=True)
    with open(CHANNELS, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["channel", "songs", "songs_with_proposal", "uploader_is_artist_share", "guessed_role",
                    "role (edit me: artist / re-uploader / editor / label / mixed)", "examples"])
        for cnt, ch, np_, share, role, ex in rows:
            w.writerow([ch, cnt, np_, share, role, role, ex])
    print("\n".join(lines[:30]))
    print("channels with 2+ songs:", len(rows))
    print("label/re-uploader channels (>=3 X - Y titles, <=20%% with the channel as X): %d; songs switched by that rule: %d" % (
        len(label_ch), len(changed_by_label)))
    for c, k in collections.Counter(u for _, u, _, _ in changed_by_label).most_common(15):
        print("   %-30s %3d songs  e.g. %s" % (c, k, next(l for _, u, l, _ in changed_by_label if u == c)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
