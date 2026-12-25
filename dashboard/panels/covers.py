import os
from collections import Counter
from datetime import datetime
import common as c

ID = "covers"
TITLE = "Square covers (outpainting)"
ORDER = 10
TTL = 15
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "covers", None, "main", "image"   # UI-01 (20 Nov 2026): the hand-built Covers page mounts this card
SEGMENT = "Outpaint run"


def _stems(folder, ext=".png"):
    try:
        return {os.path.splitext(f)[0] for f in os.listdir(folder) if f.lower().endswith(ext)}
    except OSError:
        return set()


ASSUMED_SECS = {"laptop": 47.0, "server": 1800.0}   # used until a machine has finished a cover of this run: laptop 36 to 61 s measured, server ~30 min estimated


def _dur(sec):
    sec = max(0, int(round(sec)))
    if sec < 90:
        return f"{sec} s"
    m = round(sec / 60)
    return f"{m} min" if m < 90 else f"{m // 60} h {m % 60:02d} min"


def _clock(t, now):
    d = (t.date() - now.date()).days
    return t.strftime("%H:%M") + (" tomorrow" if d == 1 else f" (+{d} days)" if d > 1 else "")


def _next_allowed(t, specs, lead):
    """first moment at or after t when the server may START a cover: not inside a quiet window and not in the `lead` minutes before one"""
    from datetime import timedelta
    for _ in range(4):
        moved = False
        for s in specs or []:
            try:
                a, b = s.split("-"); a = int(a[:2]) * 60 + int(a[3:5]); b = int(b[:2]) * 60 + int(b[3:5])
            except Exception:
                continue
            start_blk = (a - lead) % 1440; length = (b - a) % 1440 + lead
            m = t.hour * 60 + t.minute; off = (m - start_blk) % 1440
            if off < length:
                t = t.replace(second=0, microsecond=0) + timedelta(minutes=length - off); moved = True
        if not moved:
            break
    return t


def _since(st, log, who):
    """when the cover now running on `who` started: the runner's own record, else the last event that precedes a start on that machine"""
    ts = (st.get("since") or {}).get(who)
    if not ts:
        ev = [e.get("ts") for e in log if e.get("who") == who and e.get("event") in ("done", "gate_open", "requeued", "failed")]
        ts = ev[-1] if ev else None
    try:
        return datetime.fromisoformat(ts) if ts else None
    except Exception:
        return None


def _simulate(now, n, free, means, specs, lead):
    """finish time of n more covers when the machines in `free` ({who: when it is free}) take them one by one; the server never starts one
    inside quiet hours or in the lead window before them. Returns (finish, {who: covers taken}, server_was_delayed)."""
    from datetime import timedelta
    avail = dict(free); counts = {w: 0 for w in free}; last = max(free.values(), default=now); delayed = False
    for _ in range(max(0, n)):
        starts = {w: (_next_allowed(t, specs, lead) if w == "server" else t) for w, t in avail.items()}
        w = min(starts, key=lambda k: (starts[k], k != "laptop"))
        if w == "server" and starts[w] > avail[w]:
            delayed = True
        end = starts[w] + timedelta(seconds=means[w]); counts[w] += 1; avail[w] = end; last = max(last, end)
    return last, counts, delayed


def _estimate(st, log, gates, nowrun, n, live=True):
    """Predicted times. Per cover in flight: elapsed against the machine's mean; total: the n covers still waiting taken by the machines that
    are working (gate open or a cover in flight; the server also counts while only closed for quiet hours). Means are measured from this
    log (last 20 finished covers of the machine) or assumed until the machine has finished one."""
    from datetime import timedelta
    now = datetime.now()
    cfg = c.read_json(c.NAV / "covers-gate.json", {}) or {}
    srv = cfg.get("server") or {}; specs = srv.get("quiet_hours"); lead = srv.get("no_new_cover_min_before_quiet") or 0
    means, src = {}, {}
    for w in ("laptop", "server"):
        s = [e.get("secs") for e in log if e.get("event") == "done" and e.get("secs") and e.get("who") == w][-20:]
        means[w] = sum(s) / len(s) if s else ASSUMED_SECS[w]; src[w] = "measured" if s else "assumed"
    rows, free, notes = [], {}, []
    for w in ("laptop", "server"):
        g = gates.get(w) or {}; cid = nowrun.get(w)
        quiet_only = (not g.get("open")) and all(str(x).startswith("outside quiet hours") for x in (g.get("why_not") or ["x"]))
        if not (g.get("open") or cid or (w == "server" and quiet_only)):
            if g:
                notes.append(f"{w} not counted (gate closed)")
            continue
        free[w] = now
        if cid:
            t0 = _since(st, log, w)
            if t0 is None:
                free[w] = now + timedelta(seconds=means[w] / 2)
                rows.append([w.capitalize(), cid, "?", "?", f"~{_dur(means[w])} ({src[w]})", "?", "?"])
                continue
            el = (now - t0).total_seconds()
            if el < means[w]:
                left = means[w] - el; over = ""
            else:
                left = max(60.0, 0.1 * means[w]); over = " (past the usual time)"
            free[w] = now + timedelta(seconds=left)
            rows.append([w.capitalize(), cid, t0.strftime("%H:%M"), _dur(el), f"~{_dur(means[w])} ({src[w]})",
                         ("~" + _dur(left)) if not over else "unknown, soon?", _clock(free[w], now) + over])
    out = {"rows": rows, "notes": notes, "means": means, "src": src, "n": n, "finish": None, "counts": {}, "delayed": False}
    if not free:
        out["short"] = "no machine is working"; return out
    last, counts, delayed = _simulate(now, n, free, means, specs, lead)
    out.update(finish=last, counts=counts, delayed=delayed, quiet=specs, lead=lead, now=now)
    out["short"] = ("~" + _dur((last - now).total_seconds()) + " to go") if n else "last covers finishing"
    out["label"] = _clock(last, now) + " (" + _dur((last - now).total_seconds()) + " from now)"
    pace = ", ".join(f"{w} {_dur(means[w])} per cover ({src[w]})" for w in free)
    extra = []
    if delayed and specs:
        extra.append("the server pauses for quiet hours " + ", ".join(specs) + (f" and takes nothing new in the {lead} min before" if lead else ""))
    out["sub"] = "; ".join([pace] + extra + notes)
    return out


def get():
    st = c.read_json(c.COVERS / "run-status.json", {}) or {}
    log = c.read_jsonl(c.COVERS / "run-log.jsonl")
    manifest = c.read_jsonl(c.COVERS / "covers-manifest.jsonl")
    leave = set(c.read_lines(c.NAV / "covers-leave-as-is.txt"))
    made = _stems(c.COVERS / "out")
    superseded = _stems(c.COVERS / "out-superseded")

    blocks, alerts = [], []
    status = "ok"

    # ---- current run
    total = st.get("total") or 0
    done = st.get("done") or {}
    nd = sum((v or 0) for v in done.values())
    waiting = st.get("waiting") or 0
    failed = st.get("failed") or []
    gates = st.get("gate") or {}
    nowrun = st.get("now") or {}
    est = None   # set below once the age of the status file is known (a dead runner gets no prediction)

    age = None
    try:
        age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
    except Exception:
        pass
    final = bool(st.get("final"))
    stalled = False
    live = bool(st) and not final and age is not None and age <= 300
    if live:
        try:
            est = _estimate(st, log, gates, nowrun, waiting)
        except Exception as e:   # a prediction must never take the panel down
            est = None
            alerts.append({"level": "warn", "text": f"Time estimate failed: {type(e).__name__}: {e}"})

    if st:
        eta = est["short"] if est else None
        blocks.append({"type": "stats", "items": [
            c.stat("This run", f"{nd} / {total}", "covers made" + (f" ({eta})" if eta else "")),
            c.stat("Estimated finish", est["label"] if (est and est.get("label")) else "-", (est.get("sub") if est else "no live runner") or None),
            c.stat("Waiting", waiting, None),
            c.stat("Failed", len(failed), ", ".join(map(str, failed[:3])) or None, "bad" if failed else None),
            c.stat("Status file", c.ago(age) if age is not None else "?", "final" if final else "runner live"),
        ]})
        if total:
            blocks.append({"type": "bars", "items": [{"label": "Run progress", "value": nd, "max": total,
                                                      "text": f"{nd} of {total}"}]})
        who = st.get("now") or {}
        blocks.append({"type": "kv", "items": [
            ["Laptop now", who.get("laptop") or "idle"],
            ["Server now", who.get("server") or "idle"],
            ["Done (laptop / server)", f"{done.get('laptop', 0)} / {done.get('server', 0)}"],
        ]})
        if est and est["rows"]:
            blocks.append({"type": "table", "title": "Covers in progress (predicted time)",
                           "cols": ["Machine", "Cover", "Started", "Elapsed", "Usual time", "Left", "Done about"], "rows": est["rows"]})
        if failed:
            status = "bad"
            alerts.append({"level": "bad", "text": f"Cover run: {len(failed)} cover(s) failed"})
        if not final and age is not None and age > 300:
            status = "warn"
            alerts.append({"level": "warn", "text": f"Cover run status not updated for {c.ago(age)}: runner may have stopped"})
        gate = gates.get("laptop") or {}
        sgate = gates.get("server") or {}
        server_working = bool(sgate.get("open") or nowrun.get("server"))
        if sgate:
            if sgate.get("open"):
                blocks.append({"type": "text", "tone": "ok", "text": "Server gate open" + (": generating " + str(nowrun["server"]) if nowrun.get("server") else ".")})
            else:
                blocks.append({"type": "text", "tone": "warn", "text": "Server gate closed: " + ("; ".join(sgate.get("why_not") or []) or "closed")})
        if gate and not gate.get("open"):
            why = "; ".join(gate.get("why_not") or []) or "closed"
            if server_working or nowrun.get("laptop"):
                # the job is not stalled: the server is carrying it, so the laptop being busy is information, not a warning
                blocks.append({"type": "text", "text": "Laptop gate closed (the server is carrying the run): " + why})
            else:
                if status == "ok":
                    status = "warn"
                stalled = True
                blocks.append({"type": "text", "tone": "warn", "text": "Laptop gate closed: " + why})
                if not final:
                    alerts.append({"level": "warn", "text": "Cover run waiting: laptop closed (" + why + ") and the server gate is closed too"})
        elif gate:
            blocks.append({"type": "text", "tone": "ok", "text": "Laptop gate open."})
    else:
        blocks.append({"type": "text", "text": "No covers have been painted here yet."})

    # ---- whole-library coverage
    cls = Counter(r.get("cls") or "no thumbnail" for r in manifest)
    cand = {r["id"] for r in manifest if r.get("cls") in ("wide", "other") and r.get("id")}
    cand -= leave
    left = len(cand - made)
    trimmed = sum(1 for r in manifest if any((r.get("bars") or {}).values()))
    est_lib = None
    if live:
        try:
            est_lib = _estimate(st, log, gates, nowrun, max(0, left - sum(1 for v in nowrun.values() if v)))
        except Exception:
            est_lib = None
    lib_sub = None
    if est_lib and est_lib.get("label"):
        lib_sub = "if the working machines keep going; the runner queues 300 covers per start, so this needs more starts. " + (est_lib.get("sub") or "")
    blocks.append({"type": "stats", "title": "Library", "items": [
        c.stat("Covers made", len(made), "not written into the songs yet"),
        c.stat("Still to outpaint", left, "every cover that isn't square, without the ones you leave as they are"),
        c.stat("Whole library finished about", est_lib["label"] if (est_lib and est_lib.get("label")) else "-", lib_sub or "no live runner"),
        c.stat("Already square", cls.get("square", 0), "kept as they are"),
        c.stat("Left as they are", len(leave), "your choice, never painted"),
    ]})
    if cand or made:
        denom = len(cand | made)
        blocks.append({"type": "bars", "items": [{"label": "Outpainting coverage", "value": len(made & (cand | made)),
                                                  "max": denom or 1, "text": f"{len(made)} of {denom}"}]})
    blocks.append({"type": "bars", "title": "Thumbnail shapes, black bars cut off", "items": [
        {"label": k, "value": v, "max": len(manifest) or 1, "text": str(v)} for k, v in cls.most_common()]})
    blocks.append({"type": "kv", "items": [["Thumbnails with black bars cut off", trimmed],
                                           ["Covers replaced by a newer one", len(superseded)],
                                           ["Songs looked at", len(manifest)]]})

    # ---- recent events
    rows = []
    for e in log[-8:][::-1]:
        detail = e.get("id") or e.get("why") or ""
        if e.get("event") == "done" and e.get("secs"):
            detail = f"{detail} ({e['secs']:.0f}s)"
        rows.append([str(e.get("ts", ""))[11:19], e.get("who", ""), e.get("event", ""), str(detail)[:90]])
    if rows:
        blocks.append({"type": "table", "title": "Recent runner events", "cols": ["Time", "Who", "Event", "Detail"], "rows": rows})

    summary = f"{len(made)} made, {left} to go" + (" - run waiting" if st and not final and stalled else "")
    # "data" (UI-01, 20 Nov 2026): the figures above, structured for the Covers page's flow strip (this panel stays their owner)
    data = {"made": len(made), "to_outpaint": left, "square": cls.get("square", 0), "leave_as_is": len(leave)}
    return {"status": status, "summary": summary, "blocks": blocks, "alerts": alerts, "data": data}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import re, feedkit as fk
    res = fk.sync("covers.get", get, 10)
    out = {"alerts": fk.alerts_from(ID, res, "#/covers"), "tasks": []}
    st = c.read_json(c.COVERS / "run-status.json", {}) or {}
    if st:
        try:
            age = (datetime.now() - datetime.fromisoformat(st["ts"])).total_seconds()
        except Exception:
            age = None
        done, nowrun, gates = st.get("done") or {}, st.get("now") or {}, st.get("gate") or {}
        nd, total, waiting = sum((v or 0) for v in done.values()), st.get("total") or 0, st.get("waiting") or 0
        working = any(nowrun.values()) or any((g or {}).get("open") for g in gates.values())
        state = fk.run_state(bool(st.get("final")), age, working, waiting)
        if state:
            sub = (fk.find_stat(res, "This run") or {}).get("sub") or ""
            m = re.search(r"\((~[^)]*?) to go\)", sub)
            detail = "laptop: %s, server: %s" % ("working" if nowrun.get("laptop") else "idle", "working" if nowrun.get("server") else "idle") if state != "done" else "finished"
            out["tasks"].append(fk.task("covers-run", "Cover run (outpaint)", "navidrome", state, nd, total, m.group(1) if m else None,
                                        detail, "#/covers", age))
    return out
