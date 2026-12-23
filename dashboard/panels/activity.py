r"""Activity tags (9 Dec 2026, roadmap item 12): data and actions for Library > Activity tags (static/app/js/pages/activitytags.js).

Owner decisions (docs/ACTIVITY-TAGS.md): admins make the tags for the whole server; a tag learns from a Navidrome playlist
or about 10 seed songs (sonomill/tags/activity_tags.py, nightly, holds genre-tagger.lock); the tag goes into the Genre field.
This panel only edits config.json "activity_tags" and starts a dry run. It never writes a music file itself.

Who: the owner and Navidrome admins through the listener page. The one owner-only part of a row, "ids_file" (a path on this
PC), is never sent to a proxied admin and is kept as it is when an admin saves the row.

Actions (the dashboard gate runs in server.py first):
  list    {}                                  -> {tags, library, last_run, preview, preview_running, playlists, limits}
  save    {original, name, energy, mix, playlist, seeds, threshold, max_share}  -> {tag}   add or change one tag
  delete  {name, confirmed}                   -> {removed}   the raw row comes back so the page can offer Undo
  restore {row}                               -> {tag}       Undo: put a deleted row back where it was
  search  {q}                                 -> {songs}     songs in Navidrome by title or artist, for picking seeds
  preview {}                                  -> {}          start a dry run in the background (activity\preview.json)

Slowed and sped-up versions (roadmap item 15, 9 Dec 2026; tempo_tags.py, config.json "tempo_tags"):
  tempo         {}                            -> {settings, counts, library, last_run, preview, running, can_undo, defaults}
  tempo_save    {enabled, names, mixes, fewer_share, own_mix, title_only, tiers}   -> {settings}
  tempo_preview {}                            -> {}          dry run in the background (tempo\preview.json)
  tempo_undo    {confirmed}                   -> {}          switch off, then put back what the runs changed (tempo\changes.jsonl)
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import common as c
from sonomill.core.config_lock import lock_config
from sonomill.core.durable import replace_retry

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

ID = "activity"
TITLE = "Activity tags"
ORDER = 62
TTL = 60
PAGE, TAB, SLOT, ICON = "library", "tags", "main", "activity"

MAX_TAGS = 20
MAX_SEEDS = 50
PREVIEW_MAX_AGE = 15 * 60       # a preview marker older than this is a leftover (the dry run takes seconds to a few minutes)
_NAME_OK = re.compile(r"^[\w&+' .-]{1,40}$", re.U)
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class _Bad(Exception):
    pass


def _at():
    import importlib
    from sonomill.tags import activity_tags
    return activity_tags if hasattr(activity_tags, "tag_rows") else importlib.reload(activity_tags)


def _cfg_path():
    import sonopaths
    return sonopaths.CONFIG_FILE


def _folder():
    return c.NAV / "activity"


def _read_cfg():
    try:
        return json.loads(_cfg_path().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except ValueError:
        raise _Bad("dashboard\\config.json cannot be read; nothing changed.")


def _write_cfg(cfg):
    f = _cfg_path()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp-activity")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    replace_retry(tmp, f)


def _raw_rows(cfg):
    rows = cfg.get("activity_tags")
    return [r if isinstance(r, dict) else {"name": str(r)} for r in rows] if isinstance(rows, list) else []


# ---- what the page shows ---------------------------------------------------------------------------------------------
def _library_genres():
    """{song id: [Genre values]} from daily-mixes-cache.json (the Genre field as the last Daily mixes run read it)."""
    from sonomill.mixes import calibrate
    import sonopaths
    return calibrate.library_genres(sonopaths.MUSIC / "daily-mixes-cache.json")


def _library_counts(names):
    """{tag lower: songs carrying it now} and the library size, from daily-mixes-cache.json (the Genre field as last read)."""
    genres = _library_genres()
    want = {n.casefold() for n in names}
    counts = dict.fromkeys(want, 0)
    for gs in genres.values():
        for g in {str(x).casefold() for x in gs} & want:
            counts[g] += 1
    return counts, len(genres)


def _report(name):
    r = c.read_json(_folder() / name, None)
    return r if isinstance(r, dict) else None


def _preview_running():
    m = _folder() / "preview.running"
    try:
        age = time.time() - m.stat().st_mtime
    except OSError:
        return False
    if age > PREVIEW_MAX_AGE:
        return False
    p = _report("preview.json")
    return not (p and p.get("time", 0) >= m.stat().st_mtime - 1)


def _playlists():
    """Every Navidrome playlist name (any owner) with its song count, for the "learn from a playlist" picker."""
    try:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
    except Exception:
        return None
    try:
        rows = con.execute("select p.name, count(t.media_file_id) from playlist p left join playlist_tracks t on t.playlist_id = p.id "
                           "group by p.id order by lower(p.name)").fetchall()
    except Exception:
        return None
    finally:
        con.close()
    seen, out = set(), []
    for name, n in rows:
        if name and name not in seen:
            seen.add(name)
            out.append({"name": name, "songs": int(n or 0)})
    return out


def _songs_by_id(ids):
    """{song id (file stem): {title, artist}} for the seed chips."""
    ids = [i for i in ids if i][:MAX_SEEDS]
    if not ids:
        return {}
    try:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
    except Exception:
        return {}
    out = {}
    try:
        for i in ids:
            r = con.execute("select title, artist from media_file where path like ? limit 1", ("%" + i + ".mp3",)).fetchone()
            if r:
                out[i] = {"title": r[0] or i, "artist": r[1] or ""}
    except Exception:
        pass
    finally:
        con.close()
    return out


def _view(raw, info, owner):
    at = _at()
    mp = _mixplan()
    base = (mp.activity_tags({"activity_tags": [raw]}) or [{}])[0]
    learn = (at.tag_rows({"activity_tags": [raw]}) or [{}])[0]
    src = learn.get("source") or {"playlist": "", "seeds": [], "ids_file": ""}
    row = {"name": base.get("name") or str(raw.get("name") or ""), "energy": base.get("energy", "any"), "mix": base.get("mix", False),
           "playlist": src["playlist"], "seeds": src["seeds"], "has_ids_file": bool(src["ids_file"]),
           "learns": bool(learn.get("learn")), "threshold": learn.get("threshold", at.DEFAULT_THRESHOLD),
           "max_share": learn.get("max_share", at.DEFAULT_MAX_SHARE)}
    if owner:
        row["ids_file"] = src["ids_file"]
    row.update(info)
    return row


def _mixplan():
    import importlib
    from sonomill.mixes import plan as mixplan
    return mixplan if hasattr(mixplan, "activity_tags") else importlib.reload(mixplan)


def _list(owner):
    from sonomill.core import sounddata
    at = _at()
    cfg = _read_cfg()
    raws = [r for r in _raw_rows(cfg) if str(r.get("name") or "").strip()]
    names = [str(r["name"]).strip() for r in raws]
    try:
        counts, size = _library_counts(names)
    except Exception:
        counts, size = {}, 0
    last, prev = _report("last-run.json"), _report("preview.json")
    by_last = {t["name"].casefold(): t for t in (last or {}).get("tags", []) if isinstance(t, dict) and t.get("name")}
    by_prev = {t["name"].casefold(): t for t in (prev or {}).get("tags", []) if isinstance(t, dict) and t.get("name")}
    seeds = set()
    for r in raws:
        s = r.get("source") if isinstance(r.get("source"), dict) else {}
        seeds |= {str(x) for x in (s.get("seeds") or [])}
    songs = _songs_by_id(sorted(seeds))
    tags = []
    for r in raws:
        k = str(r["name"]).strip().casefold()
        v = _view(r, {"songs": counts.get(k), "last": by_last.get(k), "preview": by_prev.get(k)}, owner)
        v["seed_songs"] = [dict(id=i, **songs.get(i, {"title": i, "artist": ""})) for i in v["seeds"]]
        v["gym_builtin"] = k == "gym" and not v["learns"]
        tags.append(v)
    return {"tags": tags, "library": size, "last_run": last and {k: last.get(k) for k in ("time", "applied", "library")},
            "preview": prev, "preview_running": _preview_running(), "playlists": _playlists(), "owner": owner,
            "sound_note": sounddata.why(),
            "limits": {"min_examples": at.MIN_EXAMPLES, "threshold": at.DEFAULT_THRESHOLD, "max_share": at.DEFAULT_MAX_SHARE,
                       "max_tags": MAX_TAGS, "max_seeds": MAX_SEEDS}}


def get():
    cfg = c.read_json(_cfg_path(), {}) or {}
    raws = [r for r in _raw_rows(cfg) if str(r.get("name") or "").strip()]
    learning = sum(1 for r in raws if isinstance(r.get("source"), dict) and any(r["source"].values()))
    last = _report("last-run.json")
    when = (" Last run %s." % c.ago(time.time() - last["time"])) if last and last.get("time") else ""
    return {"status": "ok" if raws else "info",
            "summary": ("%d activity tag%s, %d learning from examples.%s" % (len(raws), "" if len(raws) == 1 else "s", learning, when))
            if raws else "No activity tags yet.",
            "blocks": [], "alerts": [], "data": {"tags": len(raws), "learning": learning}}


# ---- changes ----------------------------------------------------------------------------------------------------------
def _clean_name(v):
    name = re.sub(r"\s+", " ", str(v or "")).strip()
    if not name or not _NAME_OK.match(name):
        raise _Bad("Use 1 to 40 letters, numbers, spaces or & + ' . - for the tag name.")
    return name


def _clean_seeds(v):
    if isinstance(v, str):
        v = re.split(r"[\s,]+", v)
    out = []
    for s in v or []:
        s = str(s).strip()
        if not s:
            continue
        if len(s) > 200 or _CTRL.search(s) or "/" in s or "\\" in s:
            raise _Bad("A seed song id looks wrong: %s" % s[:60])
        if s not in out:
            out.append(s)
    if len(out) > MAX_SEEDS:
        raise _Bad("Pick at most %d seed songs." % MAX_SEEDS)
    return out


def _clean_num(v, lo, hi, what):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise _Bad("%s must be a number." % what)
    if not lo <= f <= hi:
        raise _Bad("%s must be between %g and %g." % (what, lo, hi))
    return round(f, 3)


def _find(raws, name):
    k = name.casefold()
    for i, r in enumerate(raws):
        if str(r.get("name") or "").strip().casefold() == k:
            return i
    return -1


def _save(body, ctx):
    name = _clean_name(body.get("name"))
    original = str(body.get("original") or "").strip()
    energy = str(body.get("energy") or "any").lower()
    if energy not in ("any", "high", "low"):
        raise _Bad("Energy is any, high or low.")
    playlist = str(body.get("playlist") or "").strip()
    if len(playlist) > 200 or _CTRL.search(playlist):
        raise _Bad("That playlist name looks wrong.")
    seeds = _clean_seeds(body.get("seeds"))
    thr = _clean_num(body.get("threshold"), 0.05, 0.99, "Match strictness")
    share = _clean_num(body.get("max_share"), 0.01, 1.0, "Largest share of the library")
    f = _cfg_path()
    with lock_config(f):
        cfg = _read_cfg()
        raws = _raw_rows(cfg)
        at = _find(raws, original) if original else -1
        if original and at < 0:
            raise _Bad("%s is no longer in the list (someone else may have changed it). Reload and try again." % original)
        clash = _find(raws, name)
        if clash >= 0 and clash != at:
            raise _Bad("There is already a tag called %s." % raws[clash].get("name"))
        if at < 0 and len(raws) >= MAX_TAGS:
            raise _Bad("Sonomill keeps at most %d activity tags." % MAX_TAGS)
        row = dict(raws[at]) if at >= 0 else {}
        src = dict(row.get("source")) if isinstance(row.get("source"), dict) else {}
        src["playlist"], src["seeds"] = playlist, seeds
        src = {k: v for k, v in src.items() if v}            # an empty source = hand-tagged only (Gym: the built-in classifier)
        row.update(name=name, energy=energy, mix=bool(body.get("mix")))
        if src:
            row["source"] = src
        else:
            row.pop("source", None)
        defaults = _at()
        for k, v in (("threshold", thr), ("max_share", share)):
            if v is None or v == round(getattr(defaults, "DEFAULT_" + k.upper()), 3):     # the default is not pinned in config
                row.pop(k, None)
            else:
                row[k] = v
        if at >= 0:
            raws[at] = row
        else:
            raws.append(row)
        cfg["activity_tags"] = raws
        _write_cfg(cfg)
    ctx.log("activity tags: %s %s" % ("changed" if original else "added", name))
    note = " It learns in tonight's run; use Preview to see what it would tag now." if src else ""
    if name.casefold() == "gym" and not src:
        note = " Gym stays with the built-in Gym classifier until it has a playlist or seed songs."
    return 200, {"ok": True, "message": "%s %s.%s" % (name, "saved" if original else "added", note), "tag": row}


def _delete(body, ctx):
    name = _clean_name(body.get("name"))
    ctx.need_confirm(body, "Delete the %s tag? Tonight's run takes %s off the songs it tagged itself; tags typed by hand stay." % (name, name))
    f = _cfg_path()
    with lock_config(f):
        cfg = _read_cfg()
        raws = _raw_rows(cfg)
        i = _find(raws, name)
        if i < 0:
            raise _Bad("%s is not in the list." % name)
        removed = raws.pop(i)
        cfg["activity_tags"] = raws
        _write_cfg(cfg)
    ctx.log("activity tags: deleted %s" % name)
    if ctx.proxied and isinstance(removed.get("source"), dict) and "ids_file" in removed["source"]:
        removed = dict(removed, source={k: v for k, v in removed["source"].items() if k != "ids_file"})   # a path on this PC
    return 200, {"ok": True, "message": "%s deleted." % name, "removed": removed, "index": i}


def _restore(body, ctx):
    row = body.get("row")
    if not isinstance(row, dict):
        raise _Bad("Nothing to put back.")
    name = _clean_name(row.get("name"))
    if len(json.dumps(row)) > 20000:
        raise _Bad("That row is too large.")
    f = _cfg_path()
    with lock_config(f):
        cfg = _read_cfg()
        raws = _raw_rows(cfg)
        if _find(raws, name) >= 0:
            raise _Bad("%s is already back in the list." % name)
        if ctx.proxied:                                       # an admin never sets a path on the server PC
            src = row.get("source") if isinstance(row.get("source"), dict) else None
            if src and "ids_file" in src:
                raise _Bad("Only the server's owner can put back a tag that reads a file on the server.")
        try:
            i = max(0, min(len(raws), int(body.get("index", len(raws)))))
        except (TypeError, ValueError):
            i = len(raws)
        raws.insert(i, row)
        cfg["activity_tags"] = raws
        _write_cfg(cfg)
    ctx.log("activity tags: restored %s" % name)
    return 200, {"ok": True, "message": "%s is back." % name, "tag": row}


def _search(body):
    q = re.sub(r"\s+", " ", str(body.get("q") or "")).strip()
    if len(q) < 2:
        return 200, {"songs": []}
    if len(q) > 100:
        raise _Bad("Search for at most 100 characters.")
    try:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
    except Exception as e:
        raise _Bad("The Navidrome database cannot be read right now (%s)." % type(e).__name__)
    like = "%" + q.replace("%", "").replace("_", " ") + "%"
    try:
        rows = con.execute("select path, title, artist from media_file where title like ? or artist like ? "
                           "order by (title like ?) desc, artist, title limit 15", (like, like, like)).fetchall()
    finally:
        con.close()
    at = _at()
    return 200, {"songs": [{"id": at.stem(p), "title": t or at.stem(p), "artist": a or ""} for p, t, a in rows]}


def _preview(ctx):
    if _preview_running():
        return 200, {"ok": True, "message": "A preview is already running."}
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "preview.running").write_text(str(int(time.time())), encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with open(folder / "preview.log", "w", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, "-m", "sonomill.tags.activity_tags"], cwd=str(c.NAV), stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=flags)
    ctx.log("activity tags: preview started")
    return 200, {"ok": True, "message": "Preview started. It changes no files; results show here in a minute or two."}


# ---- slowed and sped-up versions (tempo_tags.py) ---------------------------------------------------------------------
def _tt():
    import importlib
    from sonomill.audio import tempo_tags
    return tempo_tags if hasattr(tempo_tags, "settings") else importlib.reload(tempo_tags)


def _tempo_folder():
    return c.NAV / "tempo"


def _tempo_running():
    m = _tempo_folder() / "run.running"
    try:
        return time.time() - m.stat().st_mtime < PREVIEW_MAX_AGE and m.read_text(encoding="utf-8").strip() != "done"
    except OSError:
        return False


def _start_tempo(*args):
    folder = _tempo_folder()
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / "run.running"
    marker.write_text(str(int(time.time())), encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    code = ("import subprocess, sys, pathlib; subprocess.run([sys.executable, '-m', 'sonomill.audio.tempo_tags'] + %r); pathlib.Path(%r).write_text('done')"
            % (list(args), str(marker)))
    with open(folder / "run.log", "w", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, "-c", code], cwd=str(c.NAV), stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=flags)


def _tempo_counts(st, vals, genres):
    """({tag name: songs tagged now}, library size). Every spelling of a family counts under its name, so a song still
    carrying "Slowed + Reverb" (which the next write renames) shows under Slowed, as tempo_tags.plan counts it."""
    counts = {fam: 0 for fam in st["names"]}
    for gs in genres.values():
        fam = next((vals[g] for g in (str(x).casefold() for x in gs or ()) if g in vals), None)
        if fam in counts:
            counts[fam] += 1
    return {st["names"][fam]: n for fam, n in counts.items()}, len(genres)


def _tempo_view():
    tt = _tt()
    st = tt.settings(_read_cfg())
    names = list(st["names"].values())
    try:
        counts, size = _tempo_counts(st, tt.tempo_values(st), _library_genres())
    except Exception:
        counts, size = {n: None for n in names}, 0
    f = _tempo_folder()
    rep = lambda n: (lambda r: r if isinstance(r, dict) else None)(c.read_json(f / n, None))
    return {"settings": st, "counts": counts, "library": size,
            "last_run": rep("last-run.json"), "preview": rep("preview.json"), "running": _tempo_running(),
            "can_undo": (f / "changes.jsonl").exists(), "defaults": tt.DEFAULTS}


def _tempo_save(body, ctx):
    tt = _tt()
    f = _cfg_path()
    with lock_config(f):
        cfg = _read_cfg()
        cur = tt.settings(cfg)
        raw = dict(cfg.get("tempo_tags")) if isinstance(cfg.get("tempo_tags"), dict) else {}
        if "enabled" in body:
            raw["enabled"] = bool(body["enabled"])
        if "mixes" in body:
            m = str(body.get("mixes") or "").lower()
            if m not in tt.MIX_MODES:
                raise _Bad("In mixes is mixed in, fewer or none.")
            raw["mixes"] = m
        if "fewer_share" in body:
            v = _clean_num(body.get("fewer_share"), 0.05, 0.9, "The share for Fewer")
            if v is not None:
                raw["fewer_share"] = v
        if "own_mix" in body:
            raw["own_mix"] = bool(body["own_mix"])
        if "title_only" in body:
            raw["title_only"] = bool(body["title_only"])
        if "tiers" in body:
            raw["tiers"] = bool(body["tiers"])
        if "names" in body:
            names = dict(cur["names"])
            got = body.get("names") if isinstance(body.get("names"), dict) else {}
            for fam in tt.FAMILIES:
                if fam in got:
                    names[fam] = _clean_name(got[fam])
            if len({n.casefold() for n in names.values()}) < 3:
                raise _Bad("The three tag names must be different.")
            taken = {str(r.get("name") or "").strip().casefold() for r in _raw_rows(cfg)}
            clash = [n for n in names.values() if n.casefold() in taken]
            if clash:
                raise _Bad("%s is already an activity tag. Pick another name." % clash[0])
            raw["names"] = names
        cfg["tempo_tags"] = raw
        _write_cfg(cfg)
    ctx.log("tempo tags: settings saved")
    st = tt.settings(cfg)
    msg = "Saved." if st["enabled"] else "Saved. Tonight's run leaves the Genre field alone while this is off."
    return 200, {"ok": True, "message": msg, "settings": st}


def _tempo_undo(body, ctx):
    if not (_tempo_folder() / "changes.jsonl").exists():
        raise _Bad("Nothing to put back.")
    ctx.need_confirm(body, "Put back the Genre values the slowed and sped-up tagging changed? This also turns the tagging off, "
                           "so tonight's run does not tag the songs again. Files changed by hand since are left alone.")
    f = _cfg_path()
    with lock_config(f):
        cfg = _read_cfg()
        raw = dict(cfg.get("tempo_tags")) if isinstance(cfg.get("tempo_tags"), dict) else {}
        raw["enabled"] = False
        cfg["tempo_tags"] = raw
        _write_cfg(cfg)
    _start_tempo("--undo")
    ctx.log("tempo tags: switched off, undo started")
    return 200, {"ok": True, "message": "Tagging is off. Putting the old values back now; it takes a minute."}


def act(action, body, ctx):
    owner = not ctx.proxied
    try:
        if action == "list":
            return 200, _list(owner)
        if action == "save":
            return _save(body, ctx)
        if action == "delete":
            return _delete(body, ctx)
        if action == "restore":
            return _restore(body, ctx)
        if action == "search":
            return _search(body)
        if action == "preview":
            return _preview(ctx)
        if action == "tempo":
            return 200, _tempo_view()
        if action == "tempo_save":
            return _tempo_save(body, ctx)
        if action == "tempo_preview":
            if _tempo_running():
                return 200, {"ok": True, "message": "A run is already going."}
            _start_tempo()
            ctx.log("tempo tags: preview started")
            return 200, {"ok": True, "message": "Preview started. It changes no files; results show here in a minute."}
        if action == "tempo_undo":
            return _tempo_undo(body, ctx)
        return 404, {"error": "unknown action"}
    except _Bad as e:
        return 400, {"error": str(e)}
