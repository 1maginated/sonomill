r"""sonomill/tags/activity_tags.py, was activity_tags.py - learn admin-made activity tags (Gym, Study, Run...) and write them to the Genre field (9 Dec 2026).

Roadmap item 12 / TODO-05, owner decisions of 9 Dec 2026 (docs/ACTIVITY-TAGS.md):
  * admins make the tags, for the whole server (config.json "activity_tags");
  * a tag learns from examples: a Navidrome playlist, a text file of song ids, or seed songs picked in the Admin tab;
    a classifier on the songs' sound vectors (CLAP + MERT, the same ones Radio uses) finds songs that sound alike;
  * the tag is written into the MP3 Genre field next to the real genres, so every player can filter on it.

A tag row with a source:
  {"name": "Study", "energy": "low", "mix": true,
   "source": {"playlist": "Study", "seeds": ["<song id>", ...], "ids_file": "D:\\Music\\study-ids.txt"},
   "threshold": 0.5, "max_share": 0.25}
Any of playlist / seeds / ids_file may be given; their songs are the examples ("positives") and always get the tag.
With at least MIN_EXAMPLES examples the classifier may add the tag to other songs whose probability is >= threshold,
but never to more than max_share of the library (the threshold is raised until it fits; reported in the log).

Safety:
  * Dry run unless --apply. Only the configured tag values are ever added or removed; every other Genre value is kept.
  * It removes only values it added itself (activity\state.json). A tag someone typed by hand stays.
  * Deleting a tag in config removes the values this tool added for it on the next --apply run.
  * Settings > Schedule > Automations can tag new songs too (tag_songs(), 22 Dec 2026, roadmap 41f). Those songs are kept in
    state.json as "by_rule": they always carry the tag, count as ours for undo, and never teach the tag what to look for.
  * Every change is appended to activity\changes.jsonl (time, song, file, tag, added/removed), the way back.
  * Gym: while genre-tagger.py still manages Gym (no "source" on the Gym row), this tool leaves Gym alone. With a source,
    genre-tagger.py stops touching Gym and this tool takes over (genre-tagger.gym_external()).
  * numpy only; CPU is enough (a few seconds for 3,000 songs).
  * Each run writes activity\last-run.json (after --apply) or activity\preview.json (dry run) for the Admin tab.

Run:  python -m sonomill.tags.activity_tags            (dry run: what would change, per tag)
      python -m sonomill.tags.activity_tags --apply    (write the Genre field; scheduler: nightly, holds genre-tagger.lock)
      python -m sonomill.tags.activity_tags --nightly  (Windows run-digest.ps1: --apply once activity\last-run.json exists, else a dry run)
      python -m sonomill.tags.activity_tags --json     (the plan as JSON; the Admin tab's preview uses plan())
"""
from __future__ import annotations

import sonomill.tags  # noqa: F401,E402  (puts the app folder on the import path)
import argparse
import sys
import json
import os
import re
import time
from pathlib import Path

import numpy as np

MIN_EXAMPLES = 8          # fewer examples: only the examples themselves get the tag
DEFAULT_THRESHOLD = 0.50  # same as the Gym classifier (gym-classify.py, by-ear check 16 Oct 2026)
DEFAULT_MAX_SHARE = 0.25  # a tag on half the library separates nothing (Gym was on 47% on 9 Dec 2026)
FOLDS = 5
L2 = 1e-2
STEPS = 400
LR = 0.5
_NAME_OK = re.compile(r"^[\w&+' .-]{1,40}$", re.U)


# ---------------------------------------------------------------- config
def tag_rows(cfg):
    """Configured tags that have a usable source: [{name, source{playlist,seeds,ids_file}, threshold, max_share}]."""
    out, seen = [], set()
    for row in (cfg or {}).get("activity_tags") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name or not _NAME_OK.match(name) or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        src = row.get("source") if isinstance(row.get("source"), dict) else {}
        source = {"playlist": str(src.get("playlist") or "").strip(),
                  "seeds": [str(s).strip() for s in (src.get("seeds") or []) if str(s).strip()],
                  "ids_file": str(src.get("ids_file") or "").strip()}
        out.append({"name": name, "source": source, "learn": any(source.values()),
                    "threshold": _num(row.get("threshold"), DEFAULT_THRESHOLD, 0.05, 0.99),
                    "max_share": _num(row.get("max_share"), DEFAULT_MAX_SHARE, 0.01, 1.0)})
    return out


def configured_names(cfg):
    return {t["name"].casefold() for t in tag_rows(cfg)}


def tag_names(cfg):
    """The configured tags as they are written, without Gym while genre-tagger.py still manages it."""
    return [t["name"] for t in tag_rows(cfg) if t["name"].casefold() != "gym" or t["learn"]]


def _num(v, default, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def stem(path):
    from sonomill.core import songkey   # 17 Dec 2026 (48a): one key rule for every format
    return songkey.of(path)


# ---------------------------------------------------------------- examples
def read_ids_file(path):
    try:
        return {l.strip() for l in Path(path).read_text(encoding="utf-8-sig").splitlines() if l.strip()}
    except OSError:
        return set()


def playlist_ids(name, con):
    """Song ids (file stems) of every Navidrome playlist with this name or id (any owner: an admin's tag)."""
    rows = con.execute("select m.path from playlist p join playlist_tracks t on t.playlist_id = p.id "
                       "join media_file m on m.id = t.media_file_id where p.name = ? or p.id = ?", (name, name)).fetchall()
    return {stem(r[0]) for r in rows}


def examples(tag, con=None):
    """-> (set of song ids, [notes]). con: a read-only Navidrome connection, needed only for a playlist source."""
    src, ids, notes = tag["source"], set(), []
    if src["seeds"]:
        ids |= set(src["seeds"])
    if src["ids_file"]:
        got = read_ids_file(src["ids_file"])
        notes.append("%d ids in %s" % (len(got), Path(src["ids_file"]).name) if got else "ids file not readable")
        ids |= got
    if src["playlist"]:
        if con is None:
            notes.append("playlist not read (no Navidrome database)")
        else:
            got = playlist_ids(src["playlist"], con)
            notes.append("%d songs in playlist %r" % (len(got), src["playlist"]) if got else
                         "playlist %r not found or empty" % src["playlist"])
            ids |= got
    return ids, notes


# ---------------------------------------------------------------- classifier (numpy logistic regression)
def _fit(X, y, steps=STEPS, lr=LR, l2=L2):
    """L2 logistic regression with balanced class weights, full-batch gradient descent. -> (w, b)."""
    n, d = X.shape
    pos = max(1, int(y.sum()))
    neg = max(1, n - pos)
    sw = np.where(y == 1, n / (2.0 * pos), n / (2.0 * neg)).astype(np.float32)
    w, b = np.zeros(d, dtype=np.float32), 0.0
    for _ in range(steps):
        z = X @ w + b
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = sw * (p - y)
        w -= lr * (X.T @ g / n + l2 * w)
        b -= lr * float(g.mean())
    return w, b


def _predict(X, wb):
    w, b = wb
    return 1.0 / (1.0 + np.exp(-np.clip(X @ w + b, -30, 30)))


def auc(y, p):
    """Rank AUC (ties averaged); None when only one class is present."""
    y = np.asarray(y).astype(bool)
    npos, nneg = int(y.sum()), int((~y).sum())
    if not npos or not nneg:
        return None
    order = np.argsort(p, kind="mergesort")
    ranks = np.empty(len(p))
    sp = np.asarray(p)[order]
    i = 0
    while i < len(sp):
        j = i
        while j + 1 < len(sp) and sp[j + 1] == sp[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    return float((ranks[y].sum() - npos * (npos + 1) / 2.0) / (npos * nneg))


def probabilities(ids, X, positives, seed=0):
    """Out-of-fold probability for every song (a song never scores itself). -> ({id: p}, auc or None)."""
    y = np.array([i in positives for i in ids], dtype=np.float32)
    p = np.zeros(len(ids), dtype=np.float32)
    rng = np.random.default_rng(seed)
    fold = np.empty(len(ids), dtype=int)
    for cls in (0, 1):                                   # stratified folds
        idx = np.where(y == cls)[0]
        rng.shuffle(idx)
        fold[idx] = np.arange(len(idx)) % FOLDS
    for k in range(FOLDS):
        tr, te = fold != k, fold == k
        if not te.any() or y[tr].sum() == 0:
            continue
        p[te] = _predict(X[te], _fit(X[tr], y[tr]))
    return {i: float(v) for i, v in zip(ids, p)}, auc(y, p)


def vectors(models=("clap_general", "mert95m")):
    """-> (ids, X): the songs every model covers, each model centred and normalised, concatenated (similar.py's rule)."""
    from sonomill.discovery import similar
    have = [m for m in models if similar.load_vecs(m)]
    if not have:
        return [], np.zeros((0, 0), dtype=np.float32)
    ids, mats = similar.build(have)
    X = np.concatenate([mats[m] for m in have], axis=1) / np.sqrt(len(have))
    return ids, X.astype(np.float32)


# ---------------------------------------------------------------- decisions
def decide(tag, library, positives, probs):
    """-> (wanted ids, info). library: the song ids in the library; probs: {id: p} (empty = no classifier)."""
    pos = positives & set(library)
    info = {"examples": len(pos), "threshold": tag["threshold"], "expanded": 0, "raised_to": None}
    want = set(pos)
    if len(pos) < MIN_EXAMPLES or not probs:
        info["note"] = ("needs %d example songs to find more (has %d)" % (MIN_EXAMPLES, len(pos))
                        if len(pos) < MIN_EXAMPLES else "no sound vectors: only the examples get the tag")
        return want, info
    cand = sorted(((probs.get(i, 0.0), i) for i in library if i not in pos), reverse=True)
    thr = tag["threshold"]
    extra = [i for p, i in cand if p >= thr]
    room = max(0, int(tag["max_share"] * len(library)) - len(pos))
    if len(extra) > room:
        extra = extra[:room]
        info["raised_to"] = round(cand[room - 1][0], 3) if room else 1.0
    want |= set(extra)
    info["expanded"] = len(extra)
    return want, info


# ---------------------------------------------------------------- the Genre field
def read_genres(path):
    from sonomill.tags import formats   # 17 Dec 2026 (48b): every format's Genre field in one place
    return formats.read_genres(path)


def write_genres(path, genres):
    """Same as genre-tagger.write_genres: one multi-valued TCON frame in an MP3, other frames kept."""
    from sonomill.tags import formats
    formats.write_genres(path, genres)


def with_tag(genres, tag, on):
    """genres with the tag value added (at the end) or removed; every other value untouched, order kept."""
    rest = [g for g in genres if g.casefold() != tag.casefold()]
    return rest + [tag] if on else rest


def apply_changes(files, plan_rows, state, apply, log, legacy_gym=False, change_log=None, may_write=None):
    """Bring the Genre field in line with the plan. files: {id: [paths]}; plan_rows: [(tag, wanted ids)];
    state: {"tags": {name: {"added": [ids]}}}, updated in place when apply. Only values this tool added are ever removed.
    may_write: path -> bool (sonomill.tags.ownership, roadmap 48c); a file it refuses is neither read nor written, and a
    song this tool tagged earlier stays in the state, so its tag can still be taken off once writing is allowed again.
    -> {tag: {"add": n, "remove": n, "deleted": bool}} (counted per file)."""
    st = state.setdefault("tags", {})
    names = {t.casefold() for t, _w in plan_rows}
    jobs = [(t, set(w), False) for t, w in plan_rows]
    jobs += [(n, set(), True) for n in list(st) if n.casefold() not in names]     # deleted tags: undo what we added
    counts = {}
    for tag, want, deleted in jobs:
        if legacy_gym and tag.casefold() == "gym":
            log("Gym: still managed by genre-tagger.py (give the Gym row a source to hand it over); left alone")
            continue
        added = set((st.get(tag) or {}).get("added") or [])
        mine = set(added)
        held = set()
        c = counts.setdefault(tag, {"add": 0, "remove": 0, "deleted": deleted})
        for sid in sorted(want | added):
            on = sid in want
            for path in files.get(sid, ()):
                if may_write is not None and not may_write(path):
                    if sid in added:
                        held.add(sid)
                    continue
                try:
                    have = read_genres(path)
                except Exception as e:
                    log("could not read %s: %s" % (path, e))
                    if sid in added:
                        held.add(sid)
                    continue
                has = any(g.casefold() == tag.casefold() for g in have)
                if not on and not has:
                    mine.discard(sid)                         # gone already (removed by hand): nothing to undo
                if on and not has:
                    action = "added"
                elif not on and has and sid in added:
                    action = "removed"
                else:
                    continue
                c["add" if on else "remove"] += 1
                if not apply:
                    continue
                try:
                    write_genres(path, with_tag(have, tag, on))
                except Exception as e:
                    log("could not write %s: %s" % (path, e))
                    c["add" if on else "remove"] -= 1
                    c["failed"] = c.get("failed", 0) + 1
                    if sid in added:                          # still ours, so the next run can take it off
                        held.add(sid)
                    continue
                if on:
                    mine.add(sid)
                else:
                    mine.discard(sid)
                if change_log is not None:
                    change_log.append({"ts": int(time.time()), "id": sid, "file": str(path), "tag": tag,
                                       "action": action, "before": have})
        if apply:
            if deleted and not held:
                st.pop(tag, None)
            else:
                by_rule = (st.get(tag) or {}).get("by_rule")
                st[tag] = {"added": sorted((mine & want) | (mine & held)), "updated": int(time.time())}
                if by_rule and not deleted:
                    st[tag]["by_rule"] = by_rule
    return counts


# ---------------------------------------------------------------- songs an automation tagged (roadmap 41f)
def by_rule(state, name):
    """The song ids an automation gave this tag."""
    for tag, row in ((state or {}).get("tags") or {}).items():
        if tag.casefold() == name.casefold() and isinstance(row, dict) and row.get("by_rule"):
            return set(row["by_rule"])
    return set()


def with_rule_songs(cfg, rows, state, library):
    """The plan's rows with the songs automations tagged added, also for a tag that learns nothing itself."""
    size = max(1, len(library))
    for name in tag_names(cfg):
        extra = by_rule(state, name) & set(library)
        if not extra:
            continue
        row = next((r for r in rows if r["name"] == name), None)
        if row is None:
            row = {"name": name, "want": set(), "info": {"examples": 0, "expanded": 0, "raised_to": None, "auc": None, "notes": [],
                                                         "note": "only the songs your automations tagged"}}
            rows.append(row)
        row["want"] = set(row["want"]) | extra
        row["info"].update(by_rule=len(extra), tagged=len(row["want"]), share=round(len(row["want"]) / size, 3))
    return rows


class Busy(RuntimeError):
    """Another job is writing tags right now."""


def tag_songs(name, ids, on=True, log=print, cfg=None):
    """Give these songs the tag now, or take it off again (only where this tool added it). Same writer, state and change log as the
    nightly run, and the same switch for songs Sonomill didn't add. -> {"changed": files, "alone": songs it may not write into}"""
    from sonomill.core import durable
    import sonopaths as sp
    from sonomill.tags import ownership
    if cfg is None:
        try:
            cfg = json.loads(Path(sp.CONFIG_FILE).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            cfg = {}
    known = next((n for n in tag_names(cfg) if n.casefold() == name.casefold()), None)
    if known is None and on:
        raise LookupError(name)
    folder, lock = sp.NAV / "activity", sp.NAV / "genre-tagger.lock"
    if not take_lock(lock, wait=0, log=lambda _m: None):
        raise Busy("the tag jobs are running")
    try:
        state_f = folder / "state.json"
        try:
            state = json.loads(state_f.read_text(encoding="utf-8"))
        except FileNotFoundError:
            state = {}
        except ValueError:                                    # never start over: the list of what is ours would be lost
            raise RuntimeError("activity\\state.json can't be read")
        tags = state.setdefault("tags", {})
        tag = next((t for t in tags if t.casefold() == name.casefold()), None) if known is None else known
        if tag is None:
            return {"changed": 0, "alone": 0}
        row, ids = tags.get(tag) or {}, set(ids)
        ours = by_rule(state, tag)
        every = library_files(sp.LIB)
        files = {i: every[i] for i in ids if i in every}
        added = set(row.get("added") or [])
        part, changes = {"tags": {tag: {"added": sorted(added & ids)}}}, []
        may_write = ownership.writable_filter(sp.LIB) if on else None
        counts = apply_changes(files, [(tag, set(files) if on else set())], part, True, log, change_log=changes, may_write=may_write)
        tags[tag] = {"added": sorted((added - set(files)) | set(part["tags"][tag]["added"])), "updated": int(time.time())}
        ours = ours | set(files) if on else ours - ids
        if ours:
            tags[tag]["by_rule"] = sorted(ours)
        folder.mkdir(parents=True, exist_ok=True)
        durable.atomic_write_json(str(state_f), state)
        if changes:
            with open(folder / "changes.jsonl", "a", encoding="utf-8") as f:
                for c in changes:
                    f.write(json.dumps(dict(c, by="automation"), ensure_ascii=False) + "\n")
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
    alone = sum(1 for ps in files.values() if may_write and not any(may_write(p) for p in ps))
    failed = sum(c.get("failed", 0) for c in counts.values())
    return dict({"changed": sum(c["add"] + c["remove"] for c in counts.values()), "alone": alone}, **({"failed": failed} if failed else {}))


# ---------------------------------------------------------------- whole run
def library_files(root):
    """{song id: [paths]} under the library folder (a song id can sit in two folders; both are tagged). Every format
    sonomill/tags/formats.py writes (roadmap 48a, 18 Dec 2026), not only MP3."""
    from sonomill.tags import formats
    out = {}
    for p in formats.audio_files(root):
        out.setdefault(stem(p), []).append(p)
    return out


def plan(cfg, files, con=None, vecs=None, log=print):
    """-> [{name, wanted ids, info}] for every configured tag that learns (has a source)."""
    rows = []
    ids, X = vecs if vecs is not None else ([], None)
    index = {i: k for k, i in enumerate(ids)}
    for tag in tag_rows(cfg):
        if not tag["learn"]:
            continue
        pos, notes = examples(tag, con)
        lib = [i for i in files]
        probs, a = {}, None
        usable = [i for i in lib if i in index]
        if len(pos & set(usable)) >= MIN_EXAMPLES and usable:
            sub = X[[index[i] for i in usable]]
            probs, a = probabilities(usable, sub, pos)
        want, info = decide(tag, lib, pos, probs)
        info.update(notes=notes, auc=None if a is None else round(a, 3), tagged=len(want),
                    share=round(len(want) / max(1, len(lib)), 3))
        rows.append({"name": tag["name"], "want": want, "info": info})
        log("%s: %d examples, %d more found%s, %d songs (%.0f%% of the library)%s" % (
            tag["name"], info["examples"], info["expanded"],
            " (threshold raised to %.2f to stay under %d%%)" % (info["raised_to"], 100 * tag["max_share"]) if info["raised_to"] else "",
            len(want), 100 * info["share"], "; " + "; ".join(notes) if notes else ""))
    return rows


LOCK_MAX_AGE = 20 * 60    # genre-tagger.py's own rule: an older lock is a leftover


def take_lock(path, wait=600, log=print):
    """Share genre-tagger.lock so the two writers never rewrite one file at the same moment. -> True when taken."""
    path = Path(path)
    t0 = time.time()
    while path.exists() and time.time() - path.stat().st_mtime < LOCK_MAX_AGE:
        if time.time() - t0 >= wait:
            log("genre-tagger.lock is held; trying again on the next run")
            return False
        time.sleep(15)
    path.write_text(str(os.getpid()))
    return True


def nightly_apply(folder, what, first_cmd, log=print):
    """--nightly (Windows run-digest.ps1, 15 Dec 2026): write only once the owner has written for real once.
    The first write on a library is a person's choice: until folder\\last-run.json exists the nightly run is a dry run that
    refreshes the preview for the Admin tab and says how to make that first write. -> True when this run may write."""
    if (Path(folder) / "last-run.json").exists():
        return True
    log("%s: dry run only. Nothing is written until the first write is made by hand once: %s (preview: Admin > Library > "
        "Activity tags)" % (what, first_cmd))
    return False


def run(apply=False, as_json=False, log=print, nightly=False):
    import sonopaths as sp
    from sonomill.mixes import plan as mixplan
    if nightly:
        apply = nightly_apply(sp.NAV / "activity", "activity tags", "python -m sonomill.tags.activity_tags --apply", log)
    lock = sp.NAV / "genre-tagger.lock"
    if apply and not take_lock(lock, log=log):
        return 0
    try:
        return _run(sp, mixplan, apply, as_json, log)
    finally:
        if apply:
            try:
                lock.unlink()
            except OSError:
                pass


def _run(sp, mixplan, apply, as_json, log):
    cfg = mixplan.read_config(sp.CONFIG_FILE)
    folder = sp.NAV / "activity"
    state_f, changes_f = folder / "state.json", folder / "changes.jsonl"
    files = library_files(sp.LIB)
    con = None
    if any(t["source"]["playlist"] for t in tag_rows(cfg)):
        try:
            from sonomill.core import ndread
            con = ndread.connect(row_factory=None)
        except Exception as e:
            log("Navidrome database not readable (%s); playlist sources skipped this run" % e)
    try:
        rows = plan(cfg, files, con, vectors(), log)
    finally:
        if con is not None:
            con.close()
    try:
        state = json.loads(state_f.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    legacy = not gym_handed_over(cfg)
    rows = with_rule_songs(cfg, rows, state, files)
    changes = []
    from sonomill.tags import ownership   # roadmap 48c: songs Sonomill didn't add are written only when the switch is on
    may_write = ownership.writable_filter(sp.LIB)
    alone = sum(1 for ps in files.values() for p in ps if not may_write(p))
    counts = apply_changes(files, [(r["name"], r["want"]) for r in rows], state, apply, log, legacy, changes, may_write)
    if alone:
        log(ownership.note(alone))
    if apply:
        folder.mkdir(parents=True, exist_ok=True)
        from sonomill.core import durable
        durable.atomic_write_json(str(state_f), state)
        if changes:
            with open(changes_f, "a", encoding="utf-8") as f:
                for c in changes:
                    f.write(json.dumps(c, ensure_ascii=False) + "\n")
    write_report(folder / ("last-run.json" if apply else "preview.json"), rows, counts, apply, len(files), legacy, log)
    for tag, c in counts.items():
        log("%s: %s %d, remove %d%s%s" % (tag, "added" if apply else "would add", c["add"], c["remove"],
                                         " (tag deleted from config)" if c["deleted"] else "",
                                         "" if apply else " (dry run)"))
    if as_json:
        print(json.dumps([{"name": r["name"], **{k: v for k, v in r["info"].items()}} for r in rows], indent=1))
    return 0


def write_report(path, rows, counts, apply, library_size, legacy_gym, log=print):
    """The Admin tab's view of a run (Library > Activity tags): per tag what it learned and what changed or would change.
    last-run.json after --apply, preview.json after a dry run. Song ids are not listed, only counts."""
    tags = []
    for r in rows:
        c = counts.get(r["name"], {})
        tags.append({"name": r["name"], **{k: v for k, v in r["info"].items()},
                     "add": c.get("add", 0), "remove": c.get("remove", 0)})
    for name, c in counts.items():
        if c.get("deleted"):
            tags.append({"name": name, "deleted": True, "add": 0, "remove": c.get("remove", 0)})
    rep = {"time": int(time.time()), "applied": bool(apply), "library": library_size, "legacy_gym": bool(legacy_gym), "tags": tags}
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        from sonomill.core import durable
        durable.atomic_write_json(str(path), rep)
    except Exception as e:                     # a report is a nice-to-have; the run itself already happened
        log("report not written (%s)" % e)
    return rep


def gym_handed_over(cfg):
    """True when the Gym row has a source, so this tool (not genre-tagger.py) manages the Gym value."""
    return any(t["name"].casefold() == "gym" and t["learn"] for t in tag_rows(cfg))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Learn activity tags and write them to the Genre field.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="write the Genre field (default: dry run)")
    g.add_argument("--nightly", action="store_true",
                   help="write only after one --apply by hand (activity\\last-run.json); a dry run until then")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    return run(a.apply, a.json, nightly=a.nightly)


if __name__ == "__main__":
    sys.exit(main())
