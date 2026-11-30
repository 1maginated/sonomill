#!/usr/bin/env python3
r"""sng02-preview.py - SNG-02 dry run: what a real song title (and, where YouTube knows it, a real album) would be for every song in
the owner's library (26 Nov 2026; design docs/designs/song-metadata.md).

READ-ONLY. It reads an ndread snapshot of navidrome.db (the owner's library only), genre-meta.jsonl, mixlist's mix stems and the
talk classifier's verdicts (talkclass.classify_all, read-only), and writes only digest\sng02-preview.md and digest\sng02-plan.tsv.
It never writes a tag, a music file, the database or the network.

Artist is NOT proposed here: artist-tagger.py owns the Artist frames (with its own review and approval). This plan proposes the
Title (TIT2) and, only from YouTube Music's own metadata, the Album (TALB).

Tiers (the writer, when it exists, would take A and B only, after the owner's OK):
  A  YouTube Music metadata (track + artist from the video's own fields), or a '<name> - Topic' channel
  B  'Artist - Title' split whose artist side matches the file's Artist tag
  C  'X - Title' split whose X does not match the file's Artist tag (review: often a collab or a remix credit)
  D  no split: only junk brackets ("(Official Video)", "[Lyrics]") would be removed
  -  unchanged, or skipped (talk, long mix or loop, Discovery Trial)

    python sng02-preview.py            write the preview and the plan
    python sng02-preview.py --uid u2   another user's own library
"""
import argparse, csv, io, json, os, sys, time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import songid                                                      # noqa: E402

META = HERE / "genre-meta.jsonl"
PREVIEW = HERE / "digest" / "sng02-preview.md"
PLAN = HERE / "digest" / "sng02-plan.tsv"
TIERS = ("A", "B", "C", "D", "-")


# ------------------------------------------------------------------------------------------------ pure logic
def tidy(s):
    return " ".join((s or "").split())


_PARTS = songid.re.compile(r"\s*(?:•|·|,|;|&|\+|\bx\b|\bvs\.?|\bfeat\.?|\bft\.?|\bwith\b)\s*", songid.re.I)


def same_artist(side, tag):
    """The split's side names the file's artist: some name in the Artist tag ('Playboi Carti • Travis Scott' is two) appears in
    the side as whole words after folding ('21 Savage x Metro Boomin' names '21 Savage'), or the side and the tag are equal."""
    w = lambda s: " ".join(songid.words(songid.fold(s or "").replace("$", "s")))     # "$werve" is "swerve"
    fs = w(side)
    if not fs:
        return False
    if fs == w(tag):
        return True
    for name in _PARTS.split(tag or ""):
        fn = w(name)
        if fn and (" %s " % fn) in (" %s " % fs):
            return True
    return False


def propose(title, artist, album, meta=None):
    """(tier, new_title, new_album, why) for one song. new_album is None when the album stays as it is."""
    meta = meta or {}
    cur = tidy(title)
    yt_track, yt_artist, yt_album = tidy(meta.get("track")), tidy(meta.get("artist")), tidy(meta.get("album"))
    new_album = yt_album if yt_album and yt_album != tidy(album) else None
    if yt_track and yt_artist:
        t = tidy(yt_track)
        return guard_identity(("A" if (t != cur or new_album) else "-"), cur, t, artist, new_album, "YouTube Music metadata")
    channel = tidy(meta.get("channel"))
    # junk brackets become a space first: songid.TITLE_JUNK removes them with no gap ("Ain't Ready「Flow Edit/AMV」4k" -> "Ready4k")
    s_artist, s_title = songid.split_title(tidy(songid.TITLE_JUNK.sub(" ", cur)), channel)
    s_artist, s_title = tidy(s_artist), tidy(s_title)
    if not s_title:
        return "-", cur, new_album, "nothing left after cleaning"
    if channel.endswith("- Topic"):
        tier, why = "A", "Topic channel"
    elif songid._top_dash(songid.TITLE_JUNK.sub("", cur)) > 0 and songid.fold(s_title) != songid.fold(songid.TITLE_JUNK.sub("", cur)):
        if same_artist(s_artist, artist):
            tier, why = "B", "split, artist side matches the Artist tag"
        elif same_artist(s_title, artist):
            # "draco - playboi carti", "NADA NADA - JMILTON x MC JHEY": the title came first
            # brackets on the artist side ("ATLXS (ULTRA SLOWED + REVERB)") are the version: they follow the title
            keep = " ".join(m.group(0) for m in songid.BRACKET.finditer(s_title))
            tier, why, s_title = "B", "split reversed: the right side is the Artist tag", tidy(s_artist + " " + keep)
        else:
            tier, why = "C", "split, artist side '%s' is not the Artist tag" % s_artist
    else:
        tier, why = "D", "junk brackets only"
    if s_title == cur and not new_album:
        return "-", cur, None, "already clean"
    return guard_identity(tier, cur, s_title, artist, new_album, why)


def guard_identity(tier, cur, new, artist, new_album, why):
    """27 Nov 2026 (owner: "once it doesn't impact the experience"): song identity reads the Title tag (songid.parse via
    load_library), so a new title must keep the same version (tempo, structure, effects) and the same family words. A row that
    would change either goes to tier C for review: "(SPED UP) kentenshi - paranoia" must not lose its "sped up"."""
    if tier in ("A", "B", "D") and new != cur:
        a, b = songid.parse(cur, artist), songid.parse(new, artist)
        if a["key"] != b["key"]:
            return "C", new, new_album, why + "; held: the version would change"
        if songid.family_key(a) != songid.family_key(b):
            return "C", new, new_album, why + "; held: the song family words would change"
    return tier, new, new_album, why


# ------------------------------------------------------------------------------------------------ inputs (read-only)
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
                    out[d["id"]] = d
    except OSError:
        pass
    return out


def read_songs(uid):
    import ndread
    con = ndread.connect()
    try:
        sql, args = ndread.lib_sql("m", uid, con)
        return [dict(r) for r in con.execute("select m.path, m.title, m.artist, m.album from media_file m where" + sql, args)]
    finally:
        con.close()


def skip_sets():
    """(mix stems, talk stems) from the existing tools; a problem in either keeps everything in (it only makes the preview
    longer, and nothing is written)."""
    mix, talk = set(), set()
    try:
        import mixlist
        mix = mixlist.mix_stems()
    except Exception:
        pass
    try:
        import talkclass
        talk = {r["stem"] for r in talkclass.classify_all(dict(talkclass.DEFAULTS)) if r["verdict"] == "talk"}
    except Exception:
        pass
    return mix, talk


# ------------------------------------------------------------------------------------------------ output
def build(songs, meta, mix, talk):
    rows = []
    for s in songs:
        p = s["path"].replace("\\", "/")
        stem = Path(p).stem
        if p.startswith("Discovery Trial/"):
            rows.append(dict(s, stem=stem, tier="-", new_title=s["title"], new_album="", why="skipped: Discovery Trial"))
            continue
        if stem in talk or stem in mix:
            rows.append(dict(s, stem=stem, tier="-", new_title=s["title"], new_album="",
                             why="skipped: " + ("talk" if stem in talk else "long mix or loop")))
            continue
        tier, nt, na, why = propose(s["title"], s["artist"], s["album"], meta.get(stem))
        rows.append(dict(s, stem=stem, tier=tier, new_title=nt, new_album=na or "", why=why))
    return rows


def render(rows, uid, now):
    cnt = {t: 0 for t in TIERS}
    for r in rows:
        cnt[r["tier"]] += 1
    albums = sum(1 for r in rows if r["new_album"])
    skipped = {}
    for r in rows:
        if r["why"].startswith("skipped"):
            skipped[r["why"]] = skipped.get(r["why"], 0) + 1
    L = ["# SNG-02: real song titles, dry run", "",
         "Generated %s by `sng02-preview.py` for %s's own library. Read-only: no tag, file, database or network write. "
         "Artist is left to `artist-tagger.py`. Design: docs/designs/song-metadata.md." % (now, uid), "",
         "| tier | meaning | songs |", "|---|---|---:|",
         "| A | YouTube Music metadata or a Topic channel | %d |" % cnt["A"],
         "| B | 'Artist - Title', artist side matches the Artist tag | %d |" % cnt["B"],
         "| C | 'X - Title', X is not the Artist tag (review) | %d |" % cnt["C"],
         "| D | junk brackets removed only | %d |" % cnt["D"],
         "| - | unchanged or skipped | %d |" % cnt["-"], "",
         "Albums from YouTube Music metadata: %d. Skipped: %s." % (
             albums, ", ".join("%s %d" % (k[9:], v) for k, v in sorted(skipped.items())) or "none"), ""]
    for t in ("A", "B", "C", "D"):
        sel = [r for r in rows if r["tier"] == t]
        L += ["## Tier %s (%d), first 40" % (t, len(sel)), "", "| artist tag | title now | title proposed | album | why |", "|---|---|---|---|---|"]
        for r in sel[:40]:
            cell = lambda x: (x or "").replace("|", "/")[:80]
            L.append("| %s | %s | %s | %s | %s |" % (cell(r["artist"]), cell(r["title"]), cell(r["new_title"]),
                                                    cell(r["new_album"]) or "(unchanged)", cell(r["why"])))
        L.append("")
    L.append("Every row: `digest\\sng02-plan.tsv`.")
    return "\n".join(L) + "\n"


def write_atomic(path, data):
    path = Path(path)
    if path.exists():                                           # repo rule: back up before overwriting
        bak = path.with_name(path.name + ".bak-sng02-" + time.strftime("%Y%m%d-%H%M%S"))
        bak.write_bytes(path.read_bytes())
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data.encode("utf-8"))
    os.replace(tmp, path)


def plan_tsv(rows):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t", lineterminator="\n")
    w.writerow(["stem", "tier", "artist", "title_now", "title_new", "album_now", "album_new", "why"])
    for r in rows:
        w.writerow([r["stem"], r["tier"], r["artist"], r["title"], r["new_title"], r["album"], r["new_album"], r["why"]])
    return buf.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--uid", default=None, help="whose own library (default: the owner)")
    a = ap.parse_args(argv)
    import users
    uid = a.uid or users.OWNER_UID
    rows = build(read_songs(uid), load_meta(), *skip_sets())
    write_atomic(PREVIEW, render(rows, uid, time.strftime("%Y-%m-%d %H:%M")))
    write_atomic(PLAN, plan_tsv(rows))
    c = {t: sum(1 for r in rows if r["tier"] == t) for t in TIERS}
    print("sng02 dry run (%s): %d songs, %s; wrote %s and %s" % (uid, len(rows), c, PREVIEW, PLAN))
    return 0


if __name__ == "__main__":
    sys.exit(main())
