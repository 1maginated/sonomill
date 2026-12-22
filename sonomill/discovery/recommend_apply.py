#!/usr/bin/env python3
r"""recommend_apply.py (31 Oct 2026): writes the recommend.py lanes into Navidrome as three generated playlists.
Safety model (as promised in recommend.py's report):
  * DRY RUN by default: prints exactly what it would do. Nothing is written without --apply.
  * Only playlists whose name starts with the prefix "[Brain] " are ever created, replaced or deleted. Other playlists are never touched.
  * Before any change a snapshot of every playlist (name, id, songs) is saved to C:\navidrome\digest\playlist-snapshots\.
  * Replaces the songs of an existing [Brain] playlist in place (same id), so players keep it; --remove deletes the [Brain] playlists again.
  * Writes no music file, tag or Navidrome database row directly: it only calls Navidrome's own playlist API (createPlaylist / deletePlaylist).
  * The login is read from the ND_USER / ND_PASS environment variables (or --nd-user/--nd-pass); the password is never printed or saved.
  * Refuses a recommendation file older than 36 h (run recommend.py first).
Usage:  python -m sonomill.discovery.recommend_apply            (dry run)
        python -m sonomill.discovery.recommend_apply --apply    (write the three playlists)
        python -m sonomill.discovery.recommend_apply --remove   (delete the [Brain] playlists; with --apply semantics: dry run unless --apply)"""
import sonomill.discovery  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, hashlib, json, os, secrets, sys, time, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

from sonomill.listening import digest

PREFIX = "[Brain] "
from sonomill.core import users as _users   # multi-user slice 3: per-user state; the owner's paths are unchanged (users.state_dir)
DATA = _users.state_dir() / "recommendation-dry-run.json"
SNAPS = _users.state_dir() / "playlist-snapshots"
KEYFILE = Path(str(_sp.NAV / r"navidrome-login.key"))   # created by set-nd-login.py; *.key is git-ignored
LANES = {"for_you_now": "For you now", "hidden_in_your_library": "Hidden in your library", "try_the_edge": "Try the edge"}


class ND:
    def __init__(self, url, user, pw):
        self.url, self.user, self.pw = url.rstrip("/"), user, pw

    def call(self, ep, **params):
        salt = secrets.token_hex(6)
        q = [("u", self.user), ("t", hashlib.md5((self.pw + salt).encode()).hexdigest()), ("s", salt), ("v", "1.16.1"), ("c", "brain"), ("f", "json")]
        for k, v in params.items():
            for x in (v if isinstance(v, list) else [v]): q.append((k, str(x)))
        with urllib.request.urlopen("%s/rest/%s?%s" % (self.url, ep, urllib.parse.urlencode(q)), timeout=60) as r:
            j = json.load(r)["subsonic-response"]
        if j.get("status") != "ok": raise RuntimeError("%s failed: %s" % (ep, j.get("error", {}).get("message", "unknown")))
        return j

    def playlists(self):
        return self.call("getPlaylists").get("playlists", {}).get("playlist", [])

    def songs(self, pid):
        return [e["id"] for e in self.call("getPlaylist", id=pid).get("playlist", {}).get("entry", [])]


def plan_lanes(data):
    """lane name -> (playlist name, [navidrome media ids], [titles that could not be mapped])."""
    db = digest.load_db(); _songs, nd2vid = digest.build_songs(db)
    vid2nd = {}
    for nid, vid in nd2vid.items(): vid2nd.setdefault(vid, nid)
    out = {}
    for lane, label in LANES.items():
        ids, miss = [], []
        for r in data["recommendations"].get(lane, []):
            n = vid2nd.get(r["id"])
            if n: ids.append(n)
            else: miss.append(r["title"])
        out[lane] = (PREFIX + label, list(dict.fromkeys(ids)), miss)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="really write to Navidrome (default is a dry run)")
    ap.add_argument("--remove", action="store_true", help="delete the [Brain] playlists")
    ap.add_argument("--nd-url", default=__import__("sonopaths").NAVIDROME_URL); ap.add_argument("--nd-user"); ap.add_argument("--nd-pass")
    ap.add_argument("--max-age-hours", type=float, default=36)
    ap.add_argument("--if-login", action="store_true", help="nightly mode: exit quietly (code 0) when no login is available")
    a = ap.parse_args()
    data = json.load(open(DATA, encoding="utf-8"))
    g = data.get("generated")
    age = (time.time() - float(g)) / 3600 if isinstance(g, (int, float)) or str(g).replace(".", "").isdigit() else \
        (datetime.now() - datetime.fromisoformat(str(g).split("+")[0].replace("Z", "")[:19])).total_seconds() / 3600 if g else 0
    if not a.remove and age > a.max_age_hours:
        sys.exit("Refused: the recommendations are %.0f h old (limit %.0f h). Run: python -m sonomill.discovery.recommend" % (age, a.max_age_hours))
    lanes = {} if a.remove else plan_lanes(data)
    print("MODE:", "APPLY" if a.apply else "DRY RUN (nothing will be written)", "|", "remove" if a.remove else "write", "[Brain] playlists")
    for lane, (name, ids, miss) in lanes.items():
        print("  %-34s %2d songs%s" % (name, len(ids), ("  (%d not found in Navidrome: %s)" % (len(miss), "; ".join(m[:40] for m in miss[:3]))) if miss else ""))
    if not a.apply: print("\nDry run only. Add --apply to write (needs ND_USER and ND_PASS)."); return
    from sonomill.core import users as _users
    from sonomill.accounts import navidrome as nd_admin
    if _users.current() != _users.OWNER_UID:   # 21 Nov 2026: owner-only tool; listeners' lists come from curator_apply.py
        sys.exit("recommend_apply.py writes only the owner's [Brain] lists; nothing was written for %s." % _users.current())
    user, pw = a.nd_user or os.environ.get("ND_USER"), a.nd_pass or os.environ.get("ND_PASS")
    if not (user and pw):   # the service admin (MU-02) if set up, else the owner's key file
        user, pw = nd_admin.admin_login() or (None, None)
    if not user or not pw:
        if a.if_login:
            print("skipped: no Navidrome login yet (run python -m sonomill.accounts.set_login once to enable the nightly refresh). Nothing was written."); return
        sys.exit("No Navidrome login: set ND_USER and ND_PASS (or use --nd-user/--nd-pass). Nothing was written.")
    nd = ND(a.nd_url, user, pw); nd.call("ping")
    existing = nd.playlists()
    SNAPS.mkdir(parents=True, exist_ok=True)
    snap = SNAPS / ("%s.json" % time.strftime("%Y%m%d-%H%M%S"))
    json.dump([{"id": p["id"], "name": p["name"], "owner": p.get("owner"), "songs": nd.songs(p["id"])} for p in existing], open(snap, "w", encoding="utf-8"))
    print("snapshot of %d playlists saved: %s" % (len(existing), snap))
    for old in sorted(SNAPS.glob("*.json"))[:-14]:   # keep the newest 14 snapshots so nightly runs do not pile up
        try: old.unlink()
        except OSError: pass
    owner_name = _users.nd_user_name(_users.OWNER_UID)   # an admin sees every listener's lists: only the owner's count
    mine = {p["name"]: p["id"] for p in existing if p["name"].startswith(PREFIX) and p.get("owner") in (owner_name, user)}
    if a.remove:
        for n, pid in mine.items(): nd.call("deletePlaylist", id=pid); print("deleted", n)
        return
    for lane, (name, ids, _m) in lanes.items():
        if not ids: print("skipped (no songs):", name); continue
        if name in mine: nd.call("createPlaylist", playlistId=mine[name], songId=ids); pid = mine[name]
        else:
            nd.call("createPlaylist", name=name, songId=ids)
            pid = next(p["id"] for p in nd.playlists() if p["name"] == name)
        if nd_admin.service_in_use():   # MU-02: the service admin created it; the owner's own account gets it
            try:
                api = nd_admin.connect()
                if api.playlist(pid).get("ownerId") != _users.nd_user_id(_users.OWNER_UID):
                    api.set_owner(pid, _users.nd_user_id(_users.OWNER_UID), public=False)
            except Exception as e:
                print("  could not hand %s to the owner yet (%s)" % (name, type(e).__name__))
        got = nd.songs(pid)
        print("%s: %s (%d/%d songs verified)" % ("replaced" if name in mine else "created", name, len(got), len(ids)))
        if len(got) != len(ids): print("  WARNING: song count differs from what was sent")


if __name__ == "__main__":
    main()
