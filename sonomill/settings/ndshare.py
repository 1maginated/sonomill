r"""sonomill/settings/ndshare.py - Navidrome's share links: who shared what, until when, and an end to one (25 Dec 2026, roadmap 78k).

Settings > People shows them while sharing is on in Navidrome (EnableSharing). Our Docker file keeps it off, and nothing here switches it on. People make the links in their music app; each one plays without an account until its last day. With "Hide listeners'
song titles from admins" on, a link somebody else made shows only what kind of thing it opens.
"""
from datetime import datetime, timedelta, timezone

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
from sonomill.settings.ndlibrary import Refused, _api, _when

KIND = {"album": "An album", "artist": "An artist", "playlist": "A playlist", "media_file": "Songs"}
MAX_NOTE = 200
LONGEST = timedelta(days=3660)


def _hidden(user_id):
    """Whether an admin shouldn't see what this person shared."""
    import json
    from pathlib import Path
    from sonomill.core import users as U
    try:
        raw = json.loads(Path(U.CONFIG).read_text(encoding="utf-8-sig"))
        return raw.get("hide_listener_titles") is True and U.by_nd_id(user_id) != U.OWNER_UID
    except (OSError, ValueError, AttributeError):
        return False                                                  # no people set up yet: only the owner's own


def _at(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _rows(api):
    """Navidrome's list, or None while sharing is off (then the address doesn't exist)."""
    try:
        rows = api.shares()
    except RuntimeError as e:
        if str(e).endswith("HTTP 404"):
            return None
        raise
    return [r for r in rows if isinstance(r, dict) and r.get("id")] if isinstance(rows, list) else []


def links(api, now=None):
    """None while sharing is off, else the links, the newest first."""
    rows = _rows(api)
    if rows is None:
        return None
    now, out = now or datetime.now(timezone.utc), []
    for r in sorted(rows, key=lambda r: str(r.get("createdAt") or ""), reverse=True):
        hide, until = _hidden(r.get("userId")), _when(r.get("expiresAt"))
        kind = KIND.get(r.get("resourceType"), "Music")
        end = _at(until) if until else None
        out.append({"id": "" if hide else str(r["id"]), "ref": _ref(r), "by": str(r.get("username") or ""), "kind": kind, "hidden": hide,
                    "what": "" if hide else str(r.get("contents") or ""), "note": "" if hide else str(r.get("description") or ""),
                    "until": until, "over": bool(end and end < now), "download": bool(r.get("downloadable")),
                    "visits": int(r.get("visitCount") or 0), "seen": _when(r.get("lastVisitedAt"))})
    return out


def _ref(r):
    """What the page calls a link. Its own id opens it, so a hidden one goes by a fingerprint."""
    import hashlib
    return hashlib.sha256(("share:" + str(r["id"])).encode()).hexdigest()[:16]


def _one(api, ref):
    rows = _rows(api)
    if rows is None:
        raise Refused("Sharing is off in Navidrome.")
    cur = next((r for r in rows if _ref(r) == ref), None)
    if not cur:
        raise Refused("That link is gone already. Reload the page.")
    return cur


def change(ref, note=None, until=None, download=None, api=None):
    """-> True when something was different. Navidrome can move a link's last day, but not take it away."""
    api = api or _api()
    cur = _one(api, ref)
    new = {"description": str(cur.get("description") or ""), "downloadable": bool(cur.get("downloadable"))}    # Navidrome writes these two every time
    was = dict(new)
    if note is not None and not _hidden(cur.get("userId")):
        note = " ".join(str(note).split())
        if len(note) > MAX_NOTE or not note.isprintable():
            raise Refused("Keep the note under %d characters." % MAX_NOTE)
        new["description"] = note
    if isinstance(download, bool):
        new["downloadable"] = download
    if until:
        end, now = _at(until), datetime.now(timezone.utc)
        if not end or not end.tzinfo:
            raise Refused("Pick a day.")
        if end <= now:
            raise Refused("Pick a day that isn't over yet. To stop a link now, remove it.")
        if end - now > LONGEST:
            raise Refused("Ten years is the longest.")
        if end != _at(cur.get("expiresAt") or ""):
            new["expiresAt"] = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if new == was:
        return False
    api.save_share(cur["id"], new)
    return True


def remove(ref, api=None):
    """-> (who made it, a function that removes it)"""
    api = api or _api()
    cur = _one(api, ref)
    return str(cur.get("username") or "somebody"), lambda: api.forget_share(cur["id"])


def base():
    """The address in front of /share/<id> when Navidrome has one of its own (ShareURL), else ""."""
    from sonomill.settings import ndserver
    cfg = (ndserver._read() or {}).get("cfg") or {}
    return str(next((v for k, v in cfg.items() if k.lower() == "shareurl"), "") or "").rstrip("/")
