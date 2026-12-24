r"""updatecheck.py (14 Dec 2026, roadmap item 29): tell the admin when a newer Sonomill release is out.

Once a week the dashboard asks GitHub for the project's releases (https://api.github.com/repos/1maginated/sonomill/releases,
no account, no key). When one is newer than the installed version (sonomill/__init__.py), three things happen:
  - System > Health gets an "Update available" row (dashboard/panels/updates.py), and Settings > Updates shows it;
  - the dashboard shows a popup once per version (static/app/js/updatepopup.js);
  - ntfy / the alert webhook get one message per version (health_alerts.py), when you set them up. A Beta that the
    updater installs by itself is not announced: the updater's own "Sonomill updated to ..." message says it.
Nothing is downloaded or installed here; updater.py installs (roadmap item 30).

Settings, in dashboard/config.json (Admin > Settings > Updates edits them):
    "updates": {"check": true, "channel": "stable", "auto": false, "window": "03:00-05:00", "allow_minor": false}
  check        false = never contact GitHub for this (SONO_UPDATE_CHECK=0 does the same and wins)
  channel      "stable" (releases only) or "beta" (also pre-releases: one is cut after each merge to main once the tests
               pass, .github/workflows/beta.yml; Beta checks GitHub every hour instead of every week)
  auto         install by itself inside the window (updater.py, roadmap item 30); off = only when you press Install now
  window       "HH:MM-HH:MM" in the server's time; may cross midnight
  allow_minor  Stable only: also install 0.x -> 0.y by itself (patch updates only by default)
GitHub sees your server's IP address and that something asked for the release list, nothing else (docs/PRIVACY.md).

The answer is kept in <Sonomill folder>\update-check.json. A failed check says why, and tries again after an hour (Beta) or
6 hours (Stable), or when GitHub says its limit is over.
The release page link is built from the tag, never taken from the reply.

    python updatecheck.py status | check [--force]
Standard library only. check() and status() never raise.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import json, os, re, subprocess, threading, time, urllib.error, urllib.request

REPO = "1maginated/sonomill"
API = "https://api.github.com/repos/%s/releases?per_page=30" % REPO
LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
PAGE = "https://github.com/%s/releases/tag/%%s" % REPO
WEEK_S = 7 * 24 * 3600
BETA_S = 3600                           # Beta gets a pre-release after each merge, so it looks every hour
RETRY_S = 6 * 3600                      # after a failed check on Stable; Beta tries again after an hour
FAILING_S = 2 * 24 * 3600               # checks that keep failing this long get a row on System > Health
MAX_BYTES = 8_000_000
LOOP_S = 3600
CHANNELS = ("stable", "beta")
DEFAULTS = {"check": True, "channel": "stable", "auto": False, "window": "03:00-05:00", "allow_minor": False}
_WINDOW = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
_TAG = re.compile(r"^v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})(?:-([0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?$")
_HERE = _P(__file__).resolve().parent

try:
    import sonopaths as _sp
    STATE = str(_sp.NAV / "update-check.json")
    CONFIG = str(_sp.CONFIG_FILE)
except Exception:                       # fresh checkout with no config yet
    STATE = str(_HERE / "update-check.json")
    CONFIG = str(_HERE / "dashboard" / "config.json")

_lock = threading.RLock()
_loop = [None]


# ---- versions --------------------------------------------------------------------------------------------------------
def vkey(v):
    """Sort key for "1.2.3" / "v1.2.3-beta.2", or None when it is not a plain version. A release sorts after its betas."""
    m = _TAG.match(str(v or "").strip())
    if not m:
        return None
    nums = tuple(int(x) for x in m.group(1, 2, 3))
    pre = m.group(4)
    if not pre:
        return nums + (1, ())
    return nums + (0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")))


def norm(v):
    return str(v or "").strip().lstrip("v")


def newer(a, b):
    """True when version a is newer than version b."""
    ka, kb = vkey(a), vkey(b)
    return bool(ka and kb and ka > kb)


def installed(root=None):
    """The installed version, read without importing the package: sonomill/__init__.py in a git checkout, else the
    version the last install wrote into .sonomill-manifest.json (15 Dec 2026, roadmap 45: a pipx or Docker home folder
    never gets the sonomill/ folder, so it used to report 0.0.0 and every new install was told it was out of date)."""
    root = _P(root) if root else _HERE
    try:
        text = (root / "sonomill" / "__init__.py").read_text(encoding="utf-8")
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', text)
        if m:
            # 15 Dec 2026 (Beta channel): a Beta is only a tag (v0.3.1-beta.2) on a main commit whose __version__
            # still says the last release, so a checkout sitting on that tag counts as the Beta. Without this the
            # updater would install the same Beta again every night.
            return max([m.group(1)] + [t for t in head_tags(root) if vkey(t)], key=lambda v: vkey(v) or ())
    except OSError:
        pass
    try:
        v = str(json.loads((root / ".sonomill-manifest.json").read_text(encoding="utf-8-sig")).get("version") or "")
    except (OSError, ValueError, AttributeError):
        v = ""
    return v if vkey(v) else "0.0.0"


_tags_cache = {}


def head_tags(root=None, ttl=60):
    """Version tags on the commit a git checkout is on, like ["0.3.1-beta.2"]; [] outside a checkout or when git
    is missing. Kept for a minute, because the dashboard asks on every Updates panel load."""
    root = _P(root) if root else _HERE
    if not (root / ".git").exists():
        return []
    key, now = str(root), time.time()
    hit = _tags_cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    tags = []
    try:
        r = subprocess.run(["git", "-C", str(root), "tag", "--points-at", "HEAD"], capture_output=True, text=True,
                           timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            tags = [norm(t) for t in r.stdout.split() if vkey(t)]
    except (OSError, subprocess.SubprocessError, ValueError):
        tags = []
    _tags_cache[key] = (now, tags)
    return tags


def pick(releases, channel):
    """The newest usable release for the channel: {version, tag, url, name, published, prerelease}, or None."""
    best = None
    if not isinstance(releases, list):
        return None
    for r in releases:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        tag = str(r.get("tag_name") or "")
        k = vkey(tag)
        if not k or (r.get("prerelease") and channel != "beta"):
            continue
        if best is None or k > best[0]:
            best = (k, {"version": norm(tag), "tag": tag, "url": PAGE % tag, "prerelease": bool(r.get("prerelease")),
                        "name": str(r.get("name") or "")[:120], "published": str(r.get("published_at") or "")[:10]})
    return best[1] if best else None


def usable(releases, channel, keep=15):
    """The newest `keep` releases for the channel, newest first: [{version, tag, prerelease}]."""
    out = []
    for r in releases if isinstance(releases, list) else []:
        if isinstance(r, dict) and not r.get("draft") and vkey(r.get("tag_name")) and (channel == "beta" or not r.get("prerelease")):
            out.append({"version": norm(r["tag_name"]), "tag": str(r["tag_name"]), "prerelease": bool(r.get("prerelease"))})
    out.sort(key=lambda x: vkey(x["version"]), reverse=True)
    return out[:keep]


def best_allowed(st, have, channel, allow_minor=False):
    """The newest release in the saved check that the updater may install by itself, or None."""
    if st.get("channel") != channel:
        return None
    for r in st.get("releases") or []:
        if isinstance(r, dict) and allowed(have, r.get("version"), channel, allow_minor)[0]:
            return r
    return None


# ---- settings --------------------------------------------------------------------------------------------------------
def _read_config():
    try:
        d = json.loads(_P(CONFIG).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def settings():
    blk = _read_config().get("updates")
    blk = blk if isinstance(blk, dict) else {}
    on = blk.get("check", DEFAULTS["check"]) is not False
    env = os.environ.get("SONO_UPDATE_CHECK", "").strip().lower()
    if env:
        on = env in ("1", "true", "yes", "on")
    ch = blk.get("channel") if blk.get("channel") in CHANNELS else DEFAULTS["channel"]
    win = blk.get("window") if isinstance(blk.get("window"), str) and _WINDOW.match(blk["window"]) else DEFAULTS["window"]
    return {"check": on, "channel": ch, "auto": blk.get("auto") is True, "window": win, "allow_minor": blk.get("allow_minor") is True}


def validate(changes):
    """-> (clean dict, error text or None)."""
    if not isinstance(changes, dict) or not changes:
        return {}, "nothing to change"
    clean = {}
    for k, v in changes.items():
        if k in ("check", "auto", "allow_minor") and isinstance(v, bool):
            clean[k] = v
        elif k == "window" and isinstance(v, str) and _WINDOW.match(v.replace(" ", "")):
            clean[k] = v.replace(" ", "")
        elif k == "channel" and v in CHANNELS:
            clean[k] = v
        else:
            return {}, "bad setting %s" % str(k)[:40]
    return clean, None


def save(changes):
    """Write the "updates" block of config.json. -> (settings in force, error text or None)."""
    clean, err = validate(changes)
    if err:
        return settings(), err
    path = _P(CONFIG)
    try:
        from sonomill.core.config_lock import lock_config
    except Exception:
        lock_config = None
    import contextlib
    with (lock_config(path) if lock_config else contextlib.nullcontext()):
        raw = _read_config()
        blk = dict(raw.get("updates")) if isinstance(raw.get("updates"), dict) else {}
        blk.update(clean)
        raw["updates"] = blk
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return settings(), None


# ---- state -----------------------------------------------------------------------------------------------------------
def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    tmp = STATE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, STATE)
    except OSError:
        pass


# ---- network and alerts (replaced in tests) --------------------------------------------------------------------------
def _fetch():
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                                "User-Agent": "Sonomill/%s update-check" % installed()})
    return _read(req)


def _fetch_latest():
    """[the newest release that is no Beta], asked only when 30 Betas or more have pushed it off the list above."""
    req = urllib.request.Request(LATEST, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "Sonomill/%s update-check" % installed()})
    try:
        return [_read(req)]
    except urllib.error.HTTPError as e:
        if e.code == 404:               # the project has no such release
            return []
        raise


def _read(req):
    """22 Dec 2026: this used to read 1,000,000 bytes and no more. The notes of 30 Betas grew past that, the cut-off answer
    was no JSON, and every server said "could not reach GitHub"."""
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("the release list is over %d bytes" % MAX_BYTES)
    return json.loads(raw.decode("utf-8"))


def why_failed(e, now):
    """(what went wrong, in words for the page; when GitHub says to try again, or None)."""
    if isinstance(e, urllib.error.HTTPError):
        h = e.headers or {}
        again = None
        try:
            if h.get("Retry-After"):
                again = now + int(h["Retry-After"])
            elif h.get("X-RateLimit-Remaining") == "0" and h.get("X-RateLimit-Reset"):
                again = float(h["X-RateLimit-Reset"])
        except (TypeError, ValueError):
            pass
        if again is not None and e.code in (403, 429):
            return "GitHub's hourly limit for this internet address is used up", min(max(again, now + 60), now + 24 * 3600)
        return "GitHub answered with an error (HTTP %d)" % e.code, None
    if isinstance(e, ValueError):       # bad JSON, a cut-off answer, wrong text encoding
        return "GitHub answered, but Sonomill couldn't read its list of releases", None
    if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
        return "GitHub didn't answer in time", None
    return "This server couldn't connect to GitHub", None


def _targets():
    try:
        from sonomill.ops import health_alerts
        return {k: v for k, v in health_alerts.targets().items() if v and k != "heartbeat"}
    except Exception:
        return {}


def _send(title, text):
    from sonomill.ops import health_alerts
    return health_alerts.send(health_alerts.targets(), title, text, "info")


# ---- the check -------------------------------------------------------------------------------------------------------
def status(now=None, st=None, cfg=None):
    """What the dashboard shows. Never touches the network."""
    now = time.time() if now is None else now
    st = load() if st is None else st
    cfg = settings() if cfg is None else cfg
    have = installed()
    latest = st.get("latest") if isinstance(st.get("latest"), dict) and st.get("channel") == cfg["channel"] else None
    is_newer = bool(cfg["check"] and latest and newer(latest.get("version"), have))
    k = vkey(have)
    # 15 Dec 2026 (item 30): a server moved from Beta back to Stable stays on its Beta until a newer release comes out;
    # the page says which release that is (0.3.1-beta.4 waits for 0.3.1)
    beta = bool(k and k[3] == 0)
    return {"installed_beta": beta, "stable_from": "%d.%d.%d" % k[:3] if beta else None,
            "enabled": cfg["check"], "channel": cfg["channel"], "installed": have, "latest": latest, "newer": is_newer,
            # the updater will install it by itself in the window (Settings > Updates > auto)
            "auto": bool(is_newer and cfg.get("auto") and allowed(have, latest.get("version"), cfg["channel"],
                                                                   cfg.get("allow_minor"))[0]),
            "checked_at": st.get("checked_at"), "error": st.get("error"),
            "retry_at": st.get("retry_at") if st.get("error") else None,
            "failing": bool(st.get("error") and now - (st.get("error_since") or now) >= FAILING_S), "notified": st.get("notified")}


def _due(st, cfg, now, retry_s=None):
    if st.get("channel") != cfg["channel"]:
        return True
    last_ok, last_try = st.get("checked_at") or 0, st.get("tried_at") or 0
    if st.get("error"):
        if now >= (st.get("retry_at") or 0):       # none: the failure was written by a version before 22 Dec 2026
            return True
        return bool(retry_s and not st.get("limited") and now - last_try >= retry_s)
    return now - last_ok >= (BETA_S if cfg["channel"] == "beta" else WEEK_S)


def check(now=None, force=False, log=None, retry_s=None):
    """Ask GitHub when a check is due (or force), announce a newer version once, and return status(). retry_s: try a failed
    check again after this long already (the updater, inside its install window), unless GitHub named a time itself."""
    now = time.time() if now is None else now
    with _lock:
        cfg = settings()
        st = load()
        if not cfg["check"]:
            return status(now, st, cfg)
        if force or _due(st, cfg, now, retry_s):
            st["tried_at"] = now
            try:
                rels = _fetch()
                if cfg["channel"] == "stable" and isinstance(rels, list) and rels and not pick(rels, "stable"):
                    rels = rels + _fetch_latest()
                st.update(latest=pick(rels, cfg["channel"]), releases=usable(rels, cfg["channel"]), channel=cfg["channel"],
                          checked_at=now, error=None, error_since=None, retry_at=None, limited=False)
            except Exception as e:
                why, again = why_failed(e, now)
                st.update(error=why, error_since=st.get("error_since") or now, limited=again is not None,
                          retry_at=again or now + (BETA_S if cfg["channel"] == "beta" else RETRY_S))
                if log:
                    log("update check failed: %s (%s)" % (why, type(e).__name__))
                if st.get("channel") != cfg["channel"]:
                    st.update(channel=cfg["channel"], latest=None)
            _save(st)
        s = status(now, st, cfg)
        if s["newer"] and st.get("notified") != s["latest"]["version"]:
            v = s["latest"]["version"]
            told = True
            if s["auto"] and s["latest"].get("prerelease"):
                pass        # a Beta the updater installs by itself: its "Sonomill updated to ..." message is the news
            elif _targets():
                try:
                    told = _send("Sonomill %s is out" % v,
                                 "Sonomill %s is out (you have %s). What's new: %s\nAdmin > Settings > System > Updates."
                                 % (v, s["installed"], s["latest"]["url"])) > 0
                except Exception:
                    told = False
            if told:
                st["notified"] = v
                _save(st)
                s["notified"] = v
                if log:
                    log("update available: %s" % v)
        return s


def start(log=None, every=LOOP_S, first=90):
    """Run check() in a daemon thread: first after `first` seconds, then every hour (GitHub is asked at most weekly)."""
    if _loop[0] and _loop[0].is_alive():
        return _loop[0]

    def loop():
        time.sleep(first)
        while True:
            try:
                check(log=log)
            except Exception:
                pass
            time.sleep(every)
    t = threading.Thread(target=loop, name="update-check", daemon=True)
    t.start()
    _loop[0] = t
    return t


if __name__ == "__main__":
    args = _sys.argv[1:]
    if args[:1] == ["check"]:
        print(json.dumps(check(force="--force" in args, log=print), indent=1))
    else:
        print(json.dumps(status(), indent=1))


def in_window(window, now=None):
    """True when the local time is inside "HH:MM-HH:MM" (which may cross midnight)."""
    m = _WINDOW.match(str(window or ""))
    if not m:
        return False
    t = time.localtime(time.time() if now is None else now)
    cur = t.tm_hour * 60 + t.tm_min
    a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
    return a <= cur < b if a <= b else (cur >= a or cur < b)


def allowed(have, target, channel, allow_minor=False, manual=False):
    """May the updater move from `have` to `target` by itself (manual=False) or on Install now (manual=True)?
    -> (ok, reason). A new major version is never installed from the dashboard: it can need steps from you."""
    kh, kt = vkey(have), vkey(target)
    if not kh or not kt:
        return False, "not a version"
    if not kt > kh:
        return False, "not newer"
    if kt[0] != kh[0]:
        return False, "a new major version: read its notes and update by hand (docs/UPDATING.md)"
    if kt[3] == 0 and channel != "beta":
        return False, "a Beta version and this server is on Stable"
    if kt[1] != kh[1] and channel == "stable" and not allow_minor and not manual:
        return False, "a minor update and only patch updates install by themselves on Stable"
    return True, ""
