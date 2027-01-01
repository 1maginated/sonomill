r"""Switches and limits for onboarding, search and requests (30 Nov 2026).

They live in three blocks of dashboard\config.json (example: docs/public/config.example.json): "listener_web",
"onboarding" and "requests". Every number is an admin setting; the defaults below are the design's proposals.
An env var SONO_REQ_<NAME> / SONO_ONB_<NAME> / SONO_WEB_<NAME> wins over the file (tests and one-off runs).
settings() re-reads the file at most every 30 s, so the running server notices a change without a restart.
"""
import json, os, re, time
from calendar import monthrange
from pathlib import Path
from sonomill.core.config_lock import lock_config, read_text_retry
from sonomill.core.durable import replace_retry

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("SONO_DASH_CONFIG") or os.environ.get("SONO_CONFIG") or HERE.parent / "dashboard" / "config.json")   # tests point this elsewhere

WEB_DEFAULTS = {
    "enabled": True,              # the listener page itself
    # 10 Dec 2026: the route the admin picked in Settings > Connections ("", local, lan, tailscale, funnel, domain). It only
    # steers that page's guidance and checks; the settings below do the work. sonomill/settings/exposure.py edits this whole block.
    "setup": "",
    "host": "127.0.0.1",          # private by default; put it behind HTTPS (Caddy) or Tailscale to reach it from phones
    "port": 4541,
    "public_url": "",             # how listeners reach it (shown in welcome texts); empty = not published
    # 1 Dec 2026 (exposure): the path the page is published under. "/sonomill" fits a reverse proxy or Tailscale route that
    # shares a host name with Navidrome; "/" serves it at the root (its own subdomain). The page also answers at "/" either way.
    "base_path": "/sonomill",
    # Proxies whose X-Forwarded-For / -Proto / -Prefix headers are believed (the login limiter needs the real client address,
    # or everyone behind one proxy shares a single limit). IPs or CIDR ranges, plus the words "loopback", "local" (loopback
    # and the networks this machine is directly on: Docker's own network inside a container; Linux only) and "private"
    # (10/8, 172.16/12, 192.168/16, fc00::/7). Headers from anyone else are ignored.
    "trusted_proxies": ["loopback"],
    "session_hours": 72,
    # 30 Dec 2026 (roadmap 79d): "Keep me signed in on this device" at the sign-in. It lasts until the device wasn't used for this
    # many days (0..90), 180 days at most; 0 = the box isn't offered (sonoweb/staying.py)
    "keep_days": 30,
    # 26 Dec 2026: two-step sign-in asks for a code only somewhere new. A network or browser where a code worked stays familiar
    # until nobody signed in from it for this many days (0..365); 0 = a code at every sign-in (sonoweb/places.py)
    "two_step_days": 30,
    # 29 Dec 2026 (roadmap 79d): Sonomill's own player on this page. Off while it is being tried out; with it on, each listener
    # still chooses for themselves (sonoweb/playweb.py, stationweb.py)
    "player": False,
    "login_fails_per_10min": 8,   # per client address, on top of Navidrome's own limiter
    # 7 Dec 2026 (SEC-02): logins that may never sign in on this page (Navidrome usernames, case-insensitive). The service
    # account the scripts use (nd_admin's service key file) is always refused as well, so its stored password can't open the
    # Admin tab from the internet.
    "blocked_logins": [],
    "direct_page": True,          # 30 Nov 2026: move a visitor from the Funnel address to the direct path (publicpath.py) when
                                  # it is up and answers from their device; Funnel stays the fallback
}

ONB_DEFAULTS = {
    "enabled": True,
    "pool": "shared",             # "shared": genres/artists/Starter Mix from the whole server (the owner's library);
                                  # "own": only the listener's own library (a new listener then starts from online picks)
    "min_genre_songs": 20,        # genres with fewer songs are hidden
    "min_server_songs": 200,      # under this the steps switch to online sources (the "empty server" case)
    "previews": 12,               # keep-or-skip songs (0 turns the step off)
    "preview_seconds": 30,
    "starter_size": 50,
    "per_artist": 3,              # diversity cap in the Starter Mix
    "half_life_days": 14.0,       # onboarding picks fade on their own, so real listening takes over in 2 to 3 weeks
    "w_genre": 0.5, "w_artist": 1.0, "w_keep": 3.0, "w_skip": -0.5,
    "starter_request_allowance": 30,   # one-time extra requests on the first day (outside artists picked in onboarding)
    "starter_requests_per_artist": 3,
    "new_user_days": 14,          # "new listener" window: higher nightly growth budget
    "popular_row": True,          # "Popular on this server" (totals only, never who played what)
}

DASH_DEFAULTS = {                 # 30 Nov 2026 (#17): the listener's own Home tab (sonoweb/mydash.py)
    "enabled": True,
    "self_sources": True,         # listeners may add and remove their own source playlists
    "max_sources": 6,             # most source playlists one listener can have
    "discovery_max_per_week": 20, # the most Discovery songs a week a listener can choose for themselves
    # 10 Dec 2026: listeners change their own Navidrome password under You. Navidrome checks the current password; a change
    # signs out the login's other sessions on this page. Navidrome's EnableUserEditing must stay on (its default).
    "password_change": True,
    "password_min_length": 8,     # 6..64
    "password_tries_per_10min": 5,  # wrong current passwords per login (1..20); each also counts on the address's sign-in limit
    # 14 Dec 2026 (item 27): "Forgot password?" on the sign-in page. An admin approves on Listeners > People, then the
    # listener sets the new password on the same browser (sonoweb/resetweb.py, dashboard/resetapi.py).
    "password_reset": True,
    # 14 Dec 2026 (item 26): "Keep my look on my account" under You > Appearance (sonoweb/lookweb.py). Off hides the switch
    # and refuses uploads; pictures already kept stay until removed. wallpaper_mb caps one account's two pictures together.
    "wallpaper_account": True,
    "wallpaper_mb": 4,            # 1..20
    # 15 Dec 2026 (roadmap 42a): listeners may connect their own Last.fm under You > Music you play elsewhere (taste_sources.py). Off hides
    # the row and stops reading; what was read stays until the listener disconnects or is removed.
    "artist_photos": True,        # 1 Jan 2027 (roadmap 79): photos of artists from Deezer and YouTube (sonoweb/photos.py); off: the cover of a song
    "playlist_files": True,       # 23 Dec 2026 (roadmap 52): listeners may add playlists from a file (Spotify's data download, a CSV)
    "lookback": True,             # 25 Dec 2026 (roadmap 83): each listener's look back at their month and year; off also stops keeping plays for it
    # 25 Dec 2026 (roadmap 83b): the year as a click-through on top of Home, from the first to the last of these days (month-day)
    # story_more: a month, a half year and all time play as a story too, from their card on Home and the look back page
    "story": True, "story_from": "12-01", "story_to": "12-31", "story_more": True,
    "taste_lastfm": True,
    "taste_youtube": True,        # 42b: listeners may upload their YouTube history from a Google Takeout export
    "taste_mal": True,            # 42c: listeners may connect their public MyAnimeList list (needs the mal_client_id key)
    "taste_anilist": True,        # 80b: listeners may connect their public AniList list (no key)
    "taste_spotify": True,
    "taste_listenbrainz": True,   # 42d: listeners may connect their public ListenBrainz profile (loves, listens, weekly lists)        # 42e: listeners may upload their Spotify listening history from Spotify's data download
}

ADMIN_DEFAULTS = {                # 30 Nov 2026 (admin split): the owner's dashboard behind this page's login, admins only
    "enabled": True,              # 1 Dec 2026 (owner): the ONLY admin dashboard of a public install (Navidrome admin login);
                                  # the raw dashboard on :4540 stays on 127.0.0.1 / inside the container
    "dashboard_port": 4540,       # where dashboard\\server.py listens on this PC
    # 7 Dec 2026 (SEC-10): who may open the Admin tab, by how they reach this page.
    #   "any"     - from wherever the page itself is reachable (a reverse proxy with your own domain, LAN, Tailscale, Funnel)
    #   "tailnet" - only through Tailscale: Tailscale Serve (identity headers present, not a Funnel request) or a direct
    #               100.64.0.0/10 address; public Funnel visitors get 403. Tagged devices carry no identity headers: list
    #               their addresses in allow_ranges.
    #   "local"   - only this machine (127.0.0.1 / localhost)
    # allow_ranges: extra client addresses or CIDR ranges that may always open it (for example a LAN "192.168.1.0/24").
    "access": "any",
    "allow_ranges": [],
    "recheck_minutes": 10,        # 7 Dec 2026 (SEC-05): re-ask Navidrome whether a signed-in admin is still an admin
    "require_two_step": False,    # 22 Dec 2026 (roadmap 56): the Admin tab opens only for admins with two-step sign-in on
}

REQ_DEFAULTS = {
    "enabled": True,
    "who": "approval",            # "off" | "approval" (non-admins need an admin's OK) | "trusted" (trusted users skip it)
    "trusted": [],                # Navidrome usernames treated as Trusted
    "banned": [],                 # Navidrome usernames that may not request
    "blocked_terms": [],          # words that block a request (artist or title)
    "per_day": 25, "per_week": 150, "bulk_per_day": 1,     # User quotas; Trusted gets trusted_factor x; admins none
    "trusted_factor": 4,
    "per_hour_server": 60,        # downloads per hour for the whole server (keeps YouTube from blocking the IP)
    "one_at_a_time": True,
    "storage_cap_gb": 50.0,       # total size of requested music; warning at storage_warn
    "storage_warn": 0.8,
    "max_minutes": 15,            # longer results (mixes) are refused unless the user ticks "long mix"
    "searches_per_min": 30,       # online searches per user per minute
    "search_cache_hours": 24,
    "online_results": 10,
    "youtube_music": True,        # "Get it" sources
    "soundcloud": True,
    "albums": True,               # 21 Dec 2026 (roadmap 40b): whole albums from MusicBrainz in Find (approved like songs)
    "grow_enabled": True,         # nightly "growing your library"
    "grow_per_night": 5,
    "grow_per_night_new": 8,      # during the first new_user_days
    "grow_needs_approval": False, # growth picks are the admin's own feature, so they skip approval by default
    # 25 Dec 2026 (roadmap 82): Release Radar, a playlist per listener of new songs by the artists they play (sonoweb/radar.py)
    "radar_enabled": False,       # off until the admin switches it on (Settings > Mixes and Discovery); then each listener can
                                  # still switch their own off
    "radar_songs": 30,            # songs in somebody's list until they pick a number themselves
    "radar_weeks": 4,             # how far back "new" goes, and how long a song stays unless they keep it
    "radar_per_night": 8,         # new songs per person and night
    "radar_per_release": 3,       # songs from one album
    "radar_storage_gb": 3,        # everybody's Release Radar songs together; nothing new is added above it
    "worker_poll_s": 10,
}

_cache = {"t": -1e9, "raw": None}


def _as(v, default):
    if isinstance(default, bool):
        if isinstance(v, bool):
            return v
        s = str(v).strip().lower()
        return True if s in ("1", "true", "on", "yes") else False if s in ("0", "false", "off", "no") else default
    if isinstance(default, int) and not isinstance(default, bool):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default
    if isinstance(default, float):
        try:
            return float(v)
        except (TypeError, ValueError):
            return default
    if isinstance(default, list):
        items = v if isinstance(v, list) else str(v).split(",")
        return [str(x).strip() for x in items if str(x).strip()]
    return str(v) if v is not None else default


def _raw(refresh=False):
    now = time.monotonic()
    if not refresh and _cache["raw"] is not None and now - _cache["t"] < 30:
        return _cache["raw"]
    try:
        raw = json.loads(read_text_retry(CONFIG))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError) as e:
        raise ValueError("Invalid Sonomill config %s (%s)" % (CONFIG, type(e).__name__)) from e
    if not isinstance(raw, dict):
        raise ValueError("Invalid Sonomill config %s (expected a JSON object)" % CONFIG)
    _cache.update(t=now, raw=raw)
    return raw


def _block(name, defaults, env_prefix, refresh=False):
    blk = _raw(refresh).get(name) or {}
    if not isinstance(blk, dict):
        blk = {}
    out = {}
    for k, dv in defaults.items():
        v = blk.get(k, dv)
        e = os.environ.get(env_prefix + k.upper())
        if e is not None and e.strip() != "":
            v = e
        out[k] = _as(v, dv)
    return out


def web(refresh=False):
    d = _block("listener_web", WEB_DEFAULTS, "SONO_WEB_", refresh)
    d["base_path"] = base_path(d["base_path"])
    d["two_step_days"] = min(365, max(0, d["two_step_days"]))
    d["keep_days"] = min(90, max(0, d["keep_days"]))
    return d


def base_path(v):
    """"/sonomill", "sonomill/", " /a/b/ " -> "/sonomill", "/a/b"; "", "/" -> "" (the root). Anything that is not a plain
    path (a full URL, "..", odd characters) falls back to the default, so a typo cannot turn into an open redirect."""
    s = str(v or "").strip().strip("/")
    if not s:
        return ""
    import re
    if not re.fullmatch(r"[A-Za-z0-9._~-]+(/[A-Za-z0-9._~-]+)*", s) or any(p in (".", "..") for p in s.split("/")):
        return WEB_DEFAULTS["base_path"]
    return "/" + s


def onboarding(refresh=False):
    d = _block("onboarding", ONB_DEFAULTS, "SONO_ONB_", refresh)
    if d["pool"] not in ("shared", "own"):
        d["pool"] = "shared"
    return d


def dash(refresh=False):
    d = _block("listener_dashboard", DASH_DEFAULTS, "SONO_DASH_", refresh)
    d["password_min_length"] = min(64, max(6, d["password_min_length"]))
    d["password_tries_per_10min"] = min(20, max(1, d["password_tries_per_10min"]))
    try:
        d["wallpaper_mb"] = min(20, max(1, float(d["wallpaper_mb"])))
    except (TypeError, ValueError):
        d["wallpaper_mb"] = 4
    for k in ("story_from", "story_to"):
        d[k] = month_day(d[k], DASH_DEFAULTS[k])
    return d


def month_day(v, default):
    """'12-01', '12-1' or '02-31' -> '12-01', '02-29'; anything that is no day of the year -> the default."""
    m = re.fullmatch(r"\s*(\d{1,2})-(\d{1,2})\s*", str(v))
    if not m or not 1 <= int(m.group(1)) <= 12 or int(m.group(2)) < 1:
        return default
    month = int(m.group(1))
    return "%02d-%02d" % (month, min(int(m.group(2)), monthrange(2024, month)[1]))


def admin(refresh=False):
    d = _block("admin_web", ADMIN_DEFAULTS, "SONO_ADMIN_", refresh)
    if d["access"] not in ("any", "tailnet", "local"):
        d["access"] = "local"      # a typo fails closed
    return d


def requests(refresh=False):
    d = _block("requests", REQ_DEFAULTS, "SONO_REQ_", refresh)
    if d["who"] not in ("off", "approval", "trusted"):
        d["who"] = "approval"
    for k, lo, hi in (("radar_songs", 5, 100), ("radar_weeks", 1, 12), ("radar_per_night", 0, 30), ("radar_per_release", 1, 30), ("radar_storage_gb", 1, 100)):
        d[k] = min(hi, max(lo, d[k]))
    return d


def reset():
    _cache.update(t=-1e9, raw=None)


# Admin-editable keys (the page's Limits tab). Anything else stays a file edit.
EDITABLE = {
    "requests": ("enabled", "who", "per_day", "per_week", "bulk_per_day", "per_hour_server", "storage_cap_gb",
                 "max_minutes", "youtube_music", "soundcloud", "albums", "grow_enabled", "grow_per_night", "grow_per_night_new", "grow_needs_approval",
                 "trusted", "banned",
                 "blocked_terms"),
    "onboarding": ("enabled", "pool", "previews", "starter_size", "popular_row"),
    "listener_dashboard": ("enabled", "self_sources", "max_sources", "discovery_max_per_week", "password_change",
                           "password_min_length", "password_tries_per_10min", "password_reset",
                           "wallpaper_account", "wallpaper_mb", "taste_lastfm", "taste_youtube", "taste_mal", "taste_anilist",
                           "taste_spotify", "taste_listenbrainz", "artist_photos", "playlist_files", "lookback", "story", "story_more", "story_from", "story_to"),
}
_DEFAULTS_FOR = {"requests": REQ_DEFAULTS, "onboarding": ONB_DEFAULTS, "listener_dashboard": DASH_DEFAULTS}


def save_block(name, changes):
    """Merge admin changes into dashboard\\config.json (timestamped backup first, atomic replace). -> new block."""
    allowed = EDITABLE.get(name)
    if not allowed:
        raise ValueError("not editable: %s" % name)
    defaults = _DEFAULTS_FOR[name]
    with lock_config(CONFIG):
        try:
            raw = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            raw = {}
        blk = dict(raw.get(name) or {})
        for k, v in (changes or {}).items():
            if k in allowed:
                blk[k] = _as(v, defaults[k])
        raw[name] = blk
        if CONFIG.exists():
            bak = CONFIG.with_name(CONFIG.name + ".bak-sonoweb-" + time.strftime("%Y%m%d-%H%M%S"))
            bak.write_bytes(CONFIG.read_bytes())
        tmp = CONFIG.with_name(CONFIG.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, CONFIG)
    reset()
    return {"requests": requests, "onboarding": onboarding, "listener_dashboard": dash}[name](True)
