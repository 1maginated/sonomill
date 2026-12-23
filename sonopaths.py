r"""sonopaths.py (21 Nov 2026, review item 3): the one place that knows where things live on this server.

Import it instead of typing a path or an IP:   from sonopaths import NDB, LIB, LAPTOP_IP

Order of precedence for every value:
  1. an environment variable  SONO_<NAME>   (e.g. SONO_NDB=D:\copy\navidrome.db for a test, SONO_LAPTOP_IP=... after a re-install)
  2. dashboard\config.json    (the file the dashboard Settings page already writes; keys: nav, music, covers, library,
                               nd_data, tailscale_ip, laptop_ip)
  3. the defaults below       (this server as of 21 Nov 2026)
Standard library only, no side effects on import. tests\_fixtures.py can point everything at a temp folder through the env vars.
"""
import json, os
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
# 30 Nov 2026 (release prep): no personal paths or addresses here any more. This server's own values live in
# dashboard\config.json (never exported); a fresh install gets folders next to the project and localhost addresses.
_DEFAULTS = {
    "nav": _HERE,
    "music": os.path.join(_HERE, "music"),
    "nd_data": os.path.join(_HERE, "navidrome-data"),
    "ai": os.path.join(_HERE, "ai"),          # the AI venv, embed cache and scratch folder
    "tailscale_ip": "127.0.0.1",              # the address Navidrome and the receiver listen on (a tailnet IP for remote use)
    "laptop_ip": "127.0.0.1",                 # the GPU machine: LM Studio :1234, ComfyUI :8188, laptop agent LAPTOP_AGENT_PORT (default 8189)
}


# 30 Nov 2026 (packaging): SONO_CONFIG points at another config.json (Docker mounts it from /config); default as before.
CONFIG_FILE = Path(os.environ.get("SONO_CONFIG") or (Path(__file__).resolve().parent / "dashboard" / "config.json"))


def _read_retry(path, tries=10, delay=0.1):
    """BUG-11 (7 Dec 2026): on Windows, opening config.json while another process os.replace()s it can raise PermissionError
    for a moment; retry briefly instead of crashing every script that imports this module. Same as config_lock.read_text_retry,
    kept here so this module stays import-free."""
    import time
    for attempt in range(tries):
        try:
            with open(path, encoding="utf-8-sig") as f:
                return f.read()
        except PermissionError:
            if attempt + 1 >= tries:
                raise
            time.sleep(delay)


def _load():
    d = dict(_DEFAULTS)
    try:
        u = json.loads(_read_retry(CONFIG_FILE))
    except FileNotFoundError:
        u = {}
    except (OSError, ValueError) as e:
        raise ValueError("Invalid Sonomill config %s (%s)" % (CONFIG_FILE, type(e).__name__)) from e
    if not isinstance(u, dict):
        raise ValueError("Invalid Sonomill config %s (expected a JSON object)" % CONFIG_FILE)
    for k, v in u.items():
        if isinstance(v, str) and v.strip():
            d[k] = v.strip()
    for k in list(d) + ["covers", "library", "ndb", "navidrome_url", "ytdlp_cookies", "ai_backend", "ai_host", "ai_url", "ai_model", "scheduler"]:
        v = os.environ.get("SONO_" + k.upper())
        if v:
            d[k] = v
    d.setdefault("covers", os.path.join(d["music"], "covers"))
    d.setdefault("library", os.path.join(d["music"], "library"))
    d.setdefault("ndb", os.path.join(d["nd_data"], "navidrome.db"))
    return d


CFG = _load()
NAV = Path(CFG["nav"])                     # this project
MUSIC = Path(CFG["music"])                 # D:\Music (scripts repo + library + covers)
LIB = Path(CFG["library"])                 # the audio files Navidrome scans (read-only mount in Docker)
COVERS = Path(CFG["covers"])
ND_DATA = Path(CFG["nd_data"])             # Navidrome's /data
NDB = Path(CFG["ndb"])                     # the LIVE navidrome.db: never open it directly, use ndread.snapshot()
ND_BACKUPS = ND_DATA / "backup"
AI = Path(CFG["ai"])                       # the AI folder: venv, embed-cache, tmp, hf
DIGEST = NAV / "digest"
TAILSCALE_IP = CFG["tailscale_ip"]
LAPTOP_IP = CFG["laptop_ip"]
LAPTOP_LMS = "http://%s:1234" % LAPTOP_IP  # laptop LM Studio (OpenAI-style API under /v1)
LAPTOP_COMFY = "http://%s:8188" % LAPTOP_IP
NAVIDROME_URL = os.environ.get("SONO_NAVIDROME_URL") or CFG.get("navidrome_url") or "http://127.0.0.1:4533"   # Docker: http://navidrome:4533


# 10 Dec 2026 (borrowed from navidrome-stat, which has a time zone setting): the zone Sonomill counts days and hours in
# ("today", plays per day, plays by hour, Discovery's trial days). It was UTC-4 (Trinidad) in five files, so an install
# anywhere else got the wrong "today". config.json "timezone" (or SONO_TZ) is an IANA name such as "Europe/London"; empty
# or unknown = this computer's own zone (Docker: the TZ variable in docker-compose.yml). Admin > Settings > Server.
def time_zone(name=None):
    from datetime import datetime
    name = (os.environ.get("SONO_TZ") or CFG.get("timezone") or "") if name is None else name
    name = str(name or "").strip()
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:                      # unknown name, or Windows without the tzdata package
            pass
    return datetime.now().astimezone().tzinfo


TZ = time_zone()


# 9 Dec 2026 (first-install rough edges): the owner's main playlist, folder and list file used to be "FULL PLAYLIST V2" in
# about fifteen files. config.json "main_playlist" (or SONO_MAIN_PLAYLIST) names it; with no setting, an install that already
# has library/FULL PLAYLIST V2 keeps that name, and a new install gets "Main Playlist". It is a folder and a file name, so
# path separators, dot names, reserved folders and very long names fall back to the default.
LEGACY_MAIN_NAME = "FULL PLAYLIST V2"
DEFAULT_MAIN_NAME = "Main Playlist"
_RESERVED_MAIN = {"_store", "_playlists", "_quarantine", "sources", "discovery trial", "covers"}


def main_playlist_name(cfg, lib):
    """The main playlist's name for config dict `cfg` and library folder `lib` (see above)."""
    v = str((cfg or {}).get("main_playlist") or "").strip()
    if v:
        bad = (len(v) > 80 or v in (".", "..") or v.startswith(".") or v.lower() in _RESERVED_MAIN
               or any(ch in v for ch in '/\\:*?"<>|') or any(ord(ch) < 32 for ch in v))
        return DEFAULT_MAIN_NAME if bad else v
    try:
        if (Path(lib) / LEGACY_MAIN_NAME).is_dir():
            return LEGACY_MAIN_NAME
    except OSError:
        pass
    return DEFAULT_MAIN_NAME


MAIN_NAME = main_playlist_name({"main_playlist": os.environ.get("SONO_MAIN_PLAYLIST") or CFG.get("main_playlist")}, LIB)
MAIN_DIR = LIB / MAIN_NAME                 # the owner's songs
MAIN_M3U = LIB / (MAIN_NAME + ".m3u8")     # the owner's main list, in YouTube's order
MAIN_PREFIX = MAIN_NAME + "/"              # library-relative paths of the owner's songs


def local_path(p):
    """30 Nov 2026 (packaging): a path written for the original server (C:\\navidrome, D:\\Music, D:\\NavidromeData) or with
    {nav} / {music} / {nd_data} placeholders, mapped onto this install's folders. Other paths come back unchanged."""
    s = str(p or "")
    for ph, root in (("{nav}", NAV), ("{music}", MUSIC), ("{nd_data}", ND_DATA)):
        if s.startswith(ph):
            return str(root) + s[len(ph):].replace("\\", os.sep).replace("/", os.sep)
    for old, root in (("C:\\navidrome", NAV), ("D:\\NavidromeData", ND_DATA), ("D:\\Music", MUSIC)):
        if s.lower() == old.lower() or s.lower().startswith(old.lower() + "\\"):
            return str(root) + s[len(old):].replace("\\", os.sep)
    return s


# 30 Nov 2026 (packaging, section D): settings that used to be fixed to this Windows server.
# yt-dlp cookies. "firefox" (or "chrome", "edge" ...) reads that browser's cookies like before; a path to a cookies.txt file
# uses that file (the Docker way: there is no browser in a container); "" or "none" uses no cookies.
def _default_cookies(nt=None, env=None):
    """What no setting means: "firefox" on a Windows computer that has a Firefox profile, as before, else none. 23 Dec 2026
    (fresh-install test): a PC that never had Firefox was told its cookies couldn't be read. New installs start with "none"
    in config.json (config.example.json): a browser's cookies are a full login, so the owner turns them on."""
    if not (os.name == "nt" if nt is None else nt):
        return ""
    base = (os.environ if env is None else env).get("APPDATA") or ""
    try:
        return "firefox" if base and any((Path(base) / "Mozilla" / "Firefox" / "Profiles").iterdir()) else ""
    except OSError:
        return ""


YTDLP_COOKIES = CFG.get("ytdlp_cookies") or _default_cookies()


def ytdlp_cookie_args(value=None):
    """yt-dlp arguments for the cookie setting above: [] (none), ["--cookies", file] or ["--cookies-from-browser", name]."""
    v = (YTDLP_COOKIES if value is None else value or "").strip()
    if not v or v.lower() == "none":
        return []
    if v.lower().endswith(".txt") or os.sep in v or "/" in v:
        return ["--cookies", v]
    return ["--cookies-from-browser", v]


# The language model. Every backend speaks the OpenAI-style API under /v1, so callers only need LLM_BASE (and LLM_MODEL when
# they do not pick their own). config.json keys (or SONO_<KEY>):
#   ai_backend  lmstudio (default) | ollama | laptop (LM Studio on laptop_ip) | openai (any compatible server at ai_url) | off
#   ai_host     the machine running LM Studio or Ollama (default 127.0.0.1; Docker sets host.docker.internal or "ollama")
#   ai_url      full /v1 base URL; wins over the backend's default address
#   ai_model    default model id for scripts that do not choose one
AI_PORTS = {"lmstudio": 1234, "ollama": 11434}


def llm_base(backend=None):
    """OpenAI-compatible base URL ending in /v1, or None when the backend is "off"."""
    conf = (CFG.get("ai_backend") or "lmstudio").strip().lower()
    b = (backend or conf).strip().lower()
    if b == "off":
        return None
    # ai_url belongs to the configured backend (or "openai"); asking for another backend by name ignores it
    url = (CFG.get("ai_url") or "").strip().rstrip("/") if b in (conf, "openai") else ""
    if url:
        return url if url.endswith("/v1") else url + "/v1"
    if b == "laptop":
        return LAPTOP_LMS + "/v1"
    host = (CFG.get("ai_host") or "127.0.0.1").strip()
    return "http://%s:%d/v1" % (host, AI_PORTS.get(b, 1234))


# Which scheduler runs the jobs: "builtin" (scheduler.py; the default everywhere except an existing Windows install) or
# "windows" (the Register-*Task.ps1 tasks, as the original server still does until it switches over).
SCHEDULER = (CFG.get("scheduler") or ("windows" if os.name == "nt" else "builtin")).strip().lower()

AI_BACKEND = (CFG.get("ai_backend") or "lmstudio").strip().lower()
LLM_BASE = llm_base()                      # None when ai_backend is "off"
LLM_MODEL = (CFG.get("ai_model") or "").strip()


# 30 Nov 2026 (section C, player switches): on/off switches for the code that only makes sense with AmpSonic, plus the
# Navidrome plugin feed. They live in the "players" block of dashboard\config.json (example: docs/public/config.example.json).
# An env var SONO_PLAYERS_<NAME> wins (1/0, true/false, on/off; a comma list for list switches). The defaults keep this
# server's behaviour as it was before the switches existed. "ampsonic_features": false turns every AmpSonic-only switch off
# at once (a public install whose listeners use other players). player_switch() re-reads the file at most every 30 s, so a
# long-running task (refill, poll, receiver) notices a change without a restart.
PLAYER_DEFAULTS = {
    "ampsonic_features": True,        # master switch for the AmpSonic-only rows below
    "queue_refill": True,             # brain_radio_refill.py tops up AmpSonic's server-synced queue (AmpSonic only)
    "nowplaying_poll": True,          # nowplaying_poll.py + its health check (getNowPlaying poll; the plugin replaces it)
    "gap_recovery": True,             # gapplays.py / gap-notice.py: missed days recovered from AmpSonic stats screenshots
    "plugin_events": True,            # listen_receiver.py accepts Navidrome plugin (Sonomill Bridge) events on /plugin
    "onboarding_player": "ampsonic",  # welcome text settings table: ampsonic, feishin, symfonium or other
    "player_label": "AmpSonic",       # how dashboard and digest text name the phone app
    "autoplay_client": "ampsonic",    # autoplay-endpoints.py: client name prefix to report on
    "stream_start_users": [],         # Navidrome usernames whose stream log lines count as track starts (browser/Feishin
                                      # listeners whose app streams every play; AmpSonic plays from its cache, so not them)
}
AMPSONIC_ONLY = ("queue_refill", "gap_recovery")
_players_cache = {"t": -1e9, "v": None}
PLAYERS_CONFIG = CONFIG_FILE   # tests point this at a temp file


def _as_bool(v, default):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "on", "yes"):
        return True
    if s in ("0", "false", "off", "no"):
        return False
    return default


def players(refresh=False):
    """The player switches: PLAYER_DEFAULTS, then config.json's "players" block, then SONO_PLAYERS_<NAME> env vars."""
    import time
    now = time.monotonic()
    if not refresh and _players_cache["v"] is not None and now - _players_cache["t"] < 30:
        return dict(_players_cache["v"])
    d = dict(PLAYER_DEFAULTS)
    d["stream_start_users"] = list(d["stream_start_users"])
    try:
        with open(PLAYERS_CONFIG, encoding="utf-8") as f:
            blk = json.load(f).get("players") or {}
        if not isinstance(blk, dict):
            blk = {}
    except Exception:
        blk = {}
    src = dict(blk)
    for k in PLAYER_DEFAULTS:
        e = os.environ.get("SONO_PLAYERS_" + k.upper())
        if e is not None and e.strip() != "":
            src[k] = e
    for k, v in src.items():
        if k not in PLAYER_DEFAULTS or k.startswith("_"):
            continue
        dv = PLAYER_DEFAULTS[k]
        if isinstance(dv, bool):
            d[k] = _as_bool(v, dv)
        elif isinstance(dv, list):
            items = v if isinstance(v, list) else str(v).split(",")
            d[k] = [str(x).strip() for x in items if str(x).strip()]
        elif isinstance(v, str) and v.strip():
            d[k] = v.strip()
    if not d["ampsonic_features"]:
        for k in AMPSONIC_ONLY:
            d[k] = False
        if d["onboarding_player"].lower() == "ampsonic":
            d["onboarding_player"] = "other"
        if d["player_label"] == "AmpSonic":
            d["player_label"] = "phone app"
    _players_cache.update(t=now, v=dict(d))
    return d


def player_switch(name):
    """One switch's value (bool for on/off switches). Unknown names raise KeyError so a typo shows up in tests."""
    if name not in PLAYER_DEFAULTS:
        raise KeyError(name)
    return players()[name]


if __name__ == "__main__":
    for k in ("NAV", "MUSIC", "LIB", "COVERS", "ND_DATA", "NDB", "DIGEST", "TAILSCALE_IP", "LAPTOP_IP", "NAVIDROME_URL",
              "YTDLP_COOKIES", "AI_BACKEND", "LLM_BASE", "LLM_MODEL"):
        print("%-13s %s" % (k, globals()[k]))
    for k, v in players(refresh=True).items():
        print("players.%-18s %s" % (k, v))
