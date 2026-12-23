r"""users (21 Nov 2026, multi-user slice 1, docs/MULTI_USER_PLAN.md 5.1): the one place that knows Sonomill's listeners.

Every pipeline asks this module which users exist and what they have. Nothing else may name a user or hard-code one.

    from sonomill.core import users
    for u in users.all("discovery"):       # enabled users with that feature on, owner first
        state_dir = users.dir(u["uid"])    # digest\users\<uid> (path only, never created here)
    o = users.owner()                      # the owner's record (uid "u1")
    users.get("u1"), users.has("u1", "brain"), users.by_nd_id(nd_id), users.by_nd_name(name)
    users.source_url("u1", "main")         # from users.secrets.json; None when absent (callers keep today's value)
    users.receiver_tokens()                # {token: uid} for listen_receiver.py (slice 4); never print it

Files (both next to this module; env SONO_USERS / SONO_USERS_SECRETS point them elsewhere for a sandbox):
  users.json          git-tracked, no secrets and no personal links: ids, display names, source ids, features, budgets.
  users.secrets.json  git-ignored (.gitignore and git-autosync.ps1's blocked list): playlist URLs, receiver token refs.

The switch: while multi-user is off (the default), all() returns ONLY the owner, whatever else users.json holds. It is on
when env SONO_MULTIUSER=1, or when users.json says "multiuser": true and SONO_MULTIUSER is not 0. A missing or unreadable
users.json gives the built-in owner record, so every caller keeps today's behaviour; load_error() says what went wrong.

all() and dir() shadow the builtins inside this module on purpose (the plan's API names); code here uses builtins.all.
Standard library only (plus ndread, imported lazily, for user-name lookups). No side effects on import. Returns copies, so a
caller cannot change the registry by accident. `python users.py` prints a summary with no URL, token or Navidrome id.
"""
import sonomill.core  # noqa: F401  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import builtins, copy, json, os, re
from pathlib import Path

import sonopaths

HERE = sonomill.core.app_folder()              # users.json and users.secrets.json live there, not in the package
CONFIG = Path(os.environ.get("SONO_USERS") or HERE / "users.json")
SECRETS = Path(os.environ.get("SONO_USERS_SECRETS") or HERE / "users.secrets.json")
USERS_DIR = Path(os.environ.get("SONO_USERS_DIR") or sonopaths.DIGEST / "users")

# Per-user state, relative to state_dir() (plan 5.2). users-migrate.py copies exactly these for the owner. Feeds that carry a
# user field (nowplaying*.jsonl, streams.jsonl, youtube-listens.jsonl) and shared caches (similar-artists.json, genre, artist,
# embeddings, mix-exclude) stay in digest\ for everyone. Globs are allowed.
PER_USER_STATE = [
    "discovery/state.json", "discovery/plan-*.tsv", "discovery/trial-mix.tsv", "discovery/trial-mix.m3u",
    "discovery/discovery-report.md", "discovery/run.log",
    "brain-scores.json", "brain-slate.json", "brain-slate.md", "brain-slate-history/*.json", "brain-playlists.json",
    "brain-naming-last.txt", "curator-apply.log", "curator-rebuild.log",
    "recommendation-dry-run.json", "recommendation-dry-run.md", "playlist-snapshots/*.json",
    "digest.json", "digest-report.md", "history/*.json",
    "yt-discovery-candidates.tsv",
]
# Owner state that lives outside digest\ today: {rel under state_dir(): legacy path}
PER_USER_LEGACY = {"daily-mixes-state.json": str(_sp.MUSIC / r"daily-mixes-state.json")}
OWNER_UID = "u1"
UID_RE = re.compile(r"^[a-z][a-z0-9]{0,15}$")

FEATURES = ("mixes", "brain", "discovery", "recommend", "radio", "digest", "receiver",
            "brain_radio", "dashboard")   # 14 Dec 2026: "immich" (item 35), "anime" and "takeout" removed (owner's decision)
# Plan 7 q1 (owner-approved default, 21 Nov 2026): what a new listener gets. The rest stays the owner's.
NEW_USER_FEATURES = {f: f in ("mixes", "brain", "discovery", "recommend", "radio", "digest", "receiver") for f in FEATURES}
# Today's values (21 Nov 2026): brainreg.CAP 30, Discovery 20 a week for 14 days, sync.ps1 $GymCap 6. None = no per-user cap.
OWNER_BUDGETS = {"playlist_cap": 30, "trial_per_week": 20, "trial_days": 14, "gym_per_run": 6,
                 "downloads_per_run": None, "max_songs": None}
NEW_USER_BUDGETS = {"playlist_cap": 30, "trial_per_week": 10, "trial_days": 14, "gym_per_run": 0,
                    "downloads_per_run": 10, "max_songs": 3000}   # 21 Nov 2026: owner raised the cap from 1,500 (plan q9); 27 Nov: 10 a run (MU-05 item 13 B)

_OWNER = {
    "uid": OWNER_UID, "display": "Owner", "role": "owner", "enabled": True,
    "nd_user_id": None,                       # None: resolved as the only admin in a snapshot (see nd_user_id())
    "sources": [
        {"platform": "youtube", "id": "main", "role": "main", "cookies": True},
        {"platform": "youtube", "id": "gym", "role": "gym", "cookies": True},
    ],
    "features": {f: True for f in FEATURES},
    "budgets": dict(OWNER_BUDGETS),
}

_cache = {"key": None, "cfg": None, "err": None}
_scache = {"key": None, "data": None}


def _mtime(p):
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return None


def _normalise(rec, owner):
    """Fill defaults so every caller can index the same fields."""
    r = copy.deepcopy(_OWNER) if owner else {"role": "user", "enabled": True, "nd_user_id": None, "sources": [],
                                              "features": dict(NEW_USER_FEATURES), "budgets": dict(NEW_USER_BUDGETS)}
    for k, v in rec.items():
        if k in ("features", "budgets") and isinstance(v, dict):
            r[k] = dict(r[k], **v)
        else:
            r[k] = copy.deepcopy(v)
    r.setdefault("display", r.get("uid", "?"))
    r["features"] = {f: bool(r["features"].get(f, False)) for f in FEATURES}
    return r


def _load():
    key = (str(CONFIG), _mtime(CONFIG))
    if _cache["key"] == key:
        return _cache["cfg"], _cache["err"]
    cfg, err = {"multiuser": False, "users": [copy.deepcopy(_OWNER)]}, None
    if key[1] is not None:
        try:
            raw = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
            recs = raw.get("users") or []
            users_ = [_normalise(u, u.get("uid") == OWNER_UID) for u in recs if isinstance(u, dict)]
            problems = _problems(users_)
            if problems:
                raise ValueError("; ".join(problems))
            cfg = {"multiuser": bool(raw.get("multiuser", False)), "users": users_}
        except Exception as e:                 # fail safe: today's behaviour (owner only)
            err = "%s: %s" % (CONFIG.name, e)
    _cache.update(key=key, cfg=cfg, err=err)
    return cfg, err


def _problems(recs):
    out, seen, nd = [], set(), set()
    owners = [r for r in recs if r.get("uid") == OWNER_UID]
    if len(owners) != 1:
        out.append("exactly one record with uid %s (the owner) is required" % OWNER_UID)
    for r in recs:
        uid = r.get("uid")
        if not isinstance(uid, str) or not UID_RE.match(uid):
            out.append("bad uid %r (lowercase letter, then up to 15 letters or digits)" % (uid,)); continue
        if uid in seen:
            out.append("duplicate uid %s" % uid)
        seen.add(uid)
        if (r.get("role") == "owner") != (uid == OWNER_UID):
            out.append("%s: only %s has role owner" % (uid, OWNER_UID))
        n = r.get("nd_user_id")
        if n:
            if n in nd:
                out.append("%s: Navidrome user id used twice" % uid)
            nd.add(n)
        elif uid != OWNER_UID:
            out.append("%s: nd_user_id is required for users other than the owner" % uid)
        sids = [s.get("id") for s in r.get("sources", []) if isinstance(s, dict)]
        if len(sids) != len(set(sids)) or not builtins.all(isinstance(s, str) and UID_RE.match(s) for s in sids):
            out.append("%s: source ids must be unique, lowercase letters or digits" % uid)
    return out


def load_error():
    """Why users.json was ignored (None when it loaded or does not exist)."""
    return _load()[1]


def multiuser():
    env = os.environ.get("SONO_MULTIUSER", "").strip()
    if env in ("0", "false", "no", "off"):
        return False
    if env in ("1", "true", "yes", "on"):
        return True
    cfg, err = _load()
    return bool(cfg["multiuser"]) and err is None


def _records():
    return _load()[0]["users"]


def all(feature=None):
    """Enabled users, owner first. Only the owner while multi-user is off. feature: keep only users with it on."""
    recs = [r for r in _records() if r.get("enabled", True)]
    if not multiuser():
        recs = [r for r in recs if r["uid"] == OWNER_UID] or [copy.deepcopy(_OWNER)]
    recs.sort(key=lambda r: (r["uid"] != OWNER_UID, r["uid"]))
    if feature is not None:
        if feature not in FEATURES:
            raise KeyError("unknown feature %r" % feature)
        recs = [r for r in recs if r["features"].get(feature)]
    return copy.deepcopy(recs)


def get(uid):
    for r in _records():
        if r["uid"] == uid:
            return copy.deepcopy(r)
    raise KeyError("no user %r in %s" % (uid, CONFIG.name))


def owner():
    return get(OWNER_UID)


def has(uid, feature):
    if feature not in FEATURES:
        raise KeyError("unknown feature %r" % feature)
    return bool(get(uid)["features"].get(feature))


def dir(uid):
    """Per-user data folder digest\\users\\<uid> (plan 5.2). Only a path; never created here."""
    if not UID_RE.match(uid or ""):
        raise ValueError("bad uid %r" % (uid,))
    return USERS_DIR / uid


# ------------------------------------------------------------------ whose run is this (multi-user slice 3, plan 5.2/5.6)
# One process serves one user. The scheduled wrappers start an engine once per user with env SONO_UID=<uid>; without it
# the run is the owner's, exactly as before. Every uid=None default in ndread/users/skipdata/... resolves through current().
def current():
    """uid this process works for: env SONO_UID, else the owner. Fails closed: an unknown or disabled uid, or any uid
    other than the owner while multi-user is off, raises instead of quietly using the owner's data."""
    uid = os.environ.get("SONO_UID", "").strip() or OWNER_UID
    if uid == OWNER_UID:
        return uid
    if not multiuser():
        raise RuntimeError("SONO_UID=%s but multi-user is off" % uid)
    r = get(uid)                               # KeyError for an unknown uid
    if not r.get("enabled", True):
        raise RuntimeError("SONO_UID=%s is disabled in %s" % (uid, CONFIG.name))
    return uid


def setting(name, default=None):
    """A top-level users.json setting ("owner_state", "owner_pool_rule", ...); default when absent or unreadable."""
    try:
        raw = json.loads(CONFIG.read_text(encoding="utf-8-sig")) if CONFIG.exists() else {}
    except Exception:
        return default
    return raw.get(name, default)


OWNER_FOLDERS = (_sp.MAIN_PREFIX, "Discovery Trial/", "Sources/")    # library folders that hold only the owner's songs
# 30 Nov 2026: "Sources/" holds the owner's SoundCloud and Bandcamp songs (extsources.py promote), so they count as the owner's.


def store_dir(uid=None):
    """Where a user's downloads and Discovery keeps live (plan 5.3, revised in slice 7). The owner: library\\FULL PLAYLIST V2,
    as today. Anyone else: library\\_store (one file per video id, shared by every other user). A song that both the owner
    and someone else hold sits in FULL PLAYLIST V2; when the owner adds a _store song, sync.ps1 moves it there, and
    Navidrome keeps its id, plays and stars (verified on 0.64.2, 21 Nov 2026). So the owner's songs are exactly the files
    under OWNER_FOLDERS, as before multi-user."""
    uid = uid or current()
    return sonopaths.LIB / (sonopaths.MAIN_NAME if uid == OWNER_UID else "_store")


def owner_pool_rule():
    """The smart-list clause that keeps other listeners' songs out of the owner's .nsp lists: the file lives under one of
    OWNER_FOLDERS (path-based, so Gym-only songs and Discovery keeps stay in; verified on Navidrome 0.64.2). None while
    users.json "owner_pool_rule" is not true (then the lists stay exactly as today)."""
    if setting("owner_pool_rule") is not True:
        return None
    return {"any": [{"startsWith": {"filepath": f}} for f in OWNER_FOLDERS]}


def _owner_moved():
    """True once the owner's state lives in digest\\users\\u1 (users.json "owner_state": "users"; default "legacy")."""
    try:
        raw = json.loads(CONFIG.read_text(encoding="utf-8-sig")) if CONFIG.exists() else {}
    except Exception:
        return False
    return raw.get("owner_state") == "users"


def state_dir(uid=None):
    """Root of a user's per-user state, laid out like digest\\ itself (discovery\\state.json, brain-slate.json, ...).
    The owner: digest\\ (today's files, untouched) until "owner_state": "users"; anyone else: digest\\users\\<uid>."""
    uid = uid or current()
    if uid == OWNER_UID and not _owner_moved():
        return sonopaths.DIGEST
    return dir(uid)


def state_path(rel, uid=None, legacy=None):
    """A per-user state file. rel is relative to state_dir(); legacy is the owner's current path when it is not under
    digest\\ (e.g. D:\\Music\\daily-mixes-state.json). The owner keeps `legacy` until the move; others get state_dir()/rel."""
    uid = uid or current()
    if uid == OWNER_UID and legacy is not None and not _owner_moved():
        return Path(legacy)
    return state_dir(uid) / rel


def trial_dir(uid=None):
    """Where a user's Discovery trial songs live (plan 5.7, option A). The owner: library\\Discovery Trial, as today;
    anyone else: library\\_trials\\<uid>, outside the owner's folder so the owner's smart lists can tell them apart."""
    uid = uid or current()
    if uid == OWNER_UID:
        return sonopaths.LIB / "Discovery Trial"
    return sonopaths.LIB / "_trials" / dir(uid).name


def nd_user_id(uid, con=None):
    """Navidrome user id, from users.json only.
    27 Nov 2026 (MU-05 item 7, owner OK): no fallback. It used to pick "the single admin" for an owner without an id, but since
    MU-02 that admin is the service account, so an unreadable users.json would have run the owner's jobs as the wrong account.
    Now it fails closed: the run stops and says what to fix. `con` is kept for callers that pass it."""
    r = get(uid)
    if r.get("nd_user_id"):
        return r["nd_user_id"]
    raise KeyError("%s has no nd_user_id in users.json (NO_ND_USER_ID); set it, or check that users.json is readable" % uid)


_names = {"t": 0.0, "map": None}
NAMES_TTL = 3600                               # login names rarely change; dashboard panels call this often


def _nd_names(con=None):
    """{Navidrome user id: login name}. Without `con`, a snapshot read cached for NAMES_TTL seconds."""
    import time
    if con is not None:
        return {row[0]: row[1] for row in con.execute("select id, user_name from user")}
    if _names["map"] is None or time.time() - _names["t"] > NAMES_TTL:
        from sonomill.core import ndread
        c = ndread.connect(row_factory=None)
        try:
            _names["map"] = {row[0]: row[1] for row in c.execute("select id, user_name from user")}
        finally:
            c.close()
        _names["t"] = time.time()
    return dict(_names["map"])


def feed_filter(uid=None, field="user", by="nd_name", con=None):
    """Predicate for rows of the digest feeds (nowplaying*.jsonl, streams.jsonl: `user` is the Navidrome login;
    youtube-listens.jsonl from slice 4: `user` is the uid, by="uid"). A row with no user belongs to the owner, which
    is what every row written before multi-user means. uid None = the owner. (slice 2, plan 5.5)"""
    uid = uid or current()
    want = uid if by == "uid" else nd_user_name(uid, con)
    is_owner = uid == OWNER_UID

    def keep(row):
        v = row.get(field) if isinstance(row, dict) else None
        return (v == want) if v else is_owner
    return keep


def nd_user_name(uid, con=None):
    """Navidrome login name (read from a snapshot, not stored here). Do not print it in shared output."""
    return _nd_names(con).get(nd_user_id(uid, con))


def by_nd_id(nd_id, con=None):
    """uid for a Navidrome user id, or None. Searches every record, even while multi-user is off."""
    for r in _records():
        if r.get("nd_user_id") == nd_id:
            return r["uid"]
    try:
        return OWNER_UID if nd_user_id(OWNER_UID, con) == nd_id else None
    except Exception:
        return None


def by_nd_name(name, con=None):
    """uid for a Navidrome login name (e.g. the "user" field of nowplaying rows), or None."""
    for nd_id, n in _nd_names(con).items():
        if n == name:
            return by_nd_id(nd_id, con)
    return None


# ------------------------------------------------------------------------------------------------ secrets (never printed)
def _secrets():
    key = (str(SECRETS), _mtime(SECRETS))
    if _scache["key"] != key:
        data = {}
        if key[1] is not None:
            try:
                data = json.loads(SECRETS.read_text(encoding="utf-8-sig"))
            except Exception:
                data = {}
        _scache.update(key=key, data=data if isinstance(data, dict) else {})
    return _scache["data"]


def secret(uid, name, default=None):
    v = (_secrets().get(uid) or {}).get(name, default)
    return copy.deepcopy(v)


def source_url(uid, source_id):
    """The source's URL from users.secrets.json, or None (callers then keep their own current value)."""
    return (secret(uid, "sources") or {}).get(source_id)


def receiver_tokens():
    """{token: uid} for every user with the receiver feature. A user's entry is a literal "receiver_token" or a
    "receiver_token_file" (relative to this folder), so the owner's existing listen-receiver.token is used, not copied."""
    out = {}
    on = multiuser()
    for r in _records():
        if not r["features"].get("receiver"):
            continue
        if r["uid"] != OWNER_UID and not (on and r.get("enabled", True)):
            continue                          # other users' tokens work only while multi-user is on
        tok = secret(r["uid"], "receiver_token")
        f = secret(r["uid"], "receiver_token_file")
        if not tok and f:
            try:
                tok = (HERE / f).read_text(encoding="ascii").strip()
            except OSError:
                tok = None
        if tok:
            out[tok] = r["uid"]
    return out


def listen_token(uid):
    """One account's own browser-listens token, or None while the receiver would refuse it. The owner's is the file the
    receiver makes on its first start (listen-receiver.token). Show it only to that person; never log it."""
    for tok, who in receiver_tokens().items():
        if who == uid:
            return tok
    if uid == OWNER_UID:
        try:
            return (HERE / "listen-receiver.token").read_text(encoding="ascii").strip() or None
        except (OSError, ValueError):
            return None
    return None


def _summary():
    cfg, err = _load()
    print("users.json     %s%s" % (CONFIG, "" if CONFIG.exists() else " (absent: built-in owner record)"))
    print("secrets file   users.secrets.json %s" % ("present" if SECRETS.exists() else "absent"))      # not its path: code scanning
    print("multi-user     %s" % ("ON" if multiuser() else "off (all() returns the owner only)"))
    if err:
        print("LOAD ERROR     %s -> using the built-in owner record" % err)
    print("active         %s" % ", ".join(u["uid"] for u in all()))
    for r in cfg["users"]:
        on = [f for f in FEATURES if r["features"].get(f)]
        srcs = ["%s/%s%s" % (s.get("platform"), s.get("id"), "" if source_url(r["uid"], s.get("id")) else " (no url)")
                for s in r.get("sources", [])]
        print("  %-4s %-8s %-6s %s | nd id %s | sources %s | features %s" % (
            r["uid"], r["role"], "on" if r.get("enabled", True) else "OFF", r.get("display"),
            "set" if r.get("nd_user_id") else "from snapshot", ", ".join(srcs) or "-", ", ".join(on)))
    print("receiver tokens %d" % len(receiver_tokens()))


if __name__ == "__main__":
    import sys as _sys
    if len(_sys.argv) >= 2 and _sys.argv[1] == "others":
        # For the PowerShell wrappers (multi-user slice 6): uids other than the owner with a feature on, one per line.
        # Prints nothing while multi-user is off, so every wrapper loop is empty and the owner's run is unchanged.
        feat = _sys.argv[2] if len(_sys.argv) > 2 else None
        try:
            for u in all(feat):
                if u["uid"] != OWNER_UID:
                    print(u["uid"])
        except Exception:
            pass
    else:
        _summary()
