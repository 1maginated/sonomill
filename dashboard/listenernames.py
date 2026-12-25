"""Names instead of ids in what the dashboard's pages show (25 Dec 2026, roadmap 86f).

The health checks write "u2: no browser listens" on purpose: their lines go to the owner's phone through a push service, into
digest\\events.jsonl and into the Ask box's facts, which a cloud service may answer, and no listener's name belongs in any of
those. The admin's own pages are the one place that may say who u2 is, so server.py swaps the ids here, on the way out of
/api/feed and /api/events. Nothing is stored and what the checks wrote stays as it was."""
import re

_WORD = re.compile(r"\b[a-z][a-z0-9]{0,15}\b")


def names():
    """{uid: name} for every listener whose id has a digit in it ("u2"); an id that is a plain word could be that word."""
    try:
        from sonomill.core import users
        return {u["uid"]: str(u["display"]).strip() for u in users.all()
                if str(u.get("display") or "").strip() and any(ch.isdigit() for ch in u["uid"])}
    except Exception:
        return {}


def say(text, who):
    return _WORD.sub(lambda m: who.get(m.group(), m.group()), text) if who and isinstance(text, str) else text


def rows(items, who):
    """Copies of alert, journal or safety rows with the names in "text" and "name"."""
    return [dict(r, **{k: say(r[k], who) for k in ("text", "name") if k in r}) if isinstance(r, dict) else r for r in items or []]


def feed(snap):
    who = names()
    if not who:
        return snap
    out = dict(snap, **{k: rows(snap[k], who) for k in ("events", "journal") if k in snap})
    m = (snap.get("metrics") or {}).get("safety_checks")
    if isinstance(m, dict) and isinstance(m.get("value"), list):
        out["metrics"] = dict(snap["metrics"], safety_checks=dict(m, value=rows(m["value"], who)))
    return out


def events(res):
    return dict(res, rows=rows(res.get("rows"), names()))
