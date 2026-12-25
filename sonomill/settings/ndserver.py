r"""sonomill/settings/ndserver.py - Navidrome on the Settings page: its address, links into it and its server settings (24 Dec 2026, roadmap 78g).

docs/designs/settings-menu-78.md, sections 3 and 4.

  place()     the address people's browsers use for Navidrome. Sonomill's own way there (navidrome_url) can be one that only works
              inside Docker, so config.json "navidrome_address" holds the other one. Empty = worked out from what is known.
  LINKS       the pages of Navidrome that a few things still need
  server()    Navidrome's own settings, read from its admin interface (/api/config): in groups, each with the line that changes it,
              and a warning for each one that stops something in Sonomill. Read only: they are kept in navidrome.toml or in
              environment variables, and Navidrome reads those once, when it starts. ndchange.py changes some of them.

A key, password or token is only ever "Set" or "Not set".
"""
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
import sonopaths
from sonomill.settings.fields import Field, Fields

KEY = "navidrome_address"
DEFAULT_PORT = 4533


# ---- the address ---------------------------------------------------------------------------------------------------------
def clean_address(v):
    v = str(v or "").strip()
    if not v:
        return ""
    if "://" not in v:
        v = "http://" + v
    try:
        u = urlsplit(v)
        ok = u.scheme in ("http", "https") and u.hostname and not (u.username or u.password or u.query)
        u.port                                                        # raises on a bad port
    except ValueError:
        ok = False
    # people copy it from the address bar, so what comes after /app is cut off
    if not ok or not re.fullmatch(r"[A-Za-z0-9.:\[\]_-]+", u.netloc) or not re.fullmatch(r"[A-Za-z0-9/._~-]*", u.path):
        raise ValueError("That isn't a web address. It looks like https://music.example.com or http://192.168.1.20:4533.")
    return "%s://%s%s" % (u.scheme, u.netloc, re.sub(r"/app(/.*)?$", "", u.path).rstrip("/"))


SETTINGS = Fields(Field(KEY, "Navidrome's address", "text", "", "SONO_NAVIDROME_ADDRESS", check=clean_address))


def _port(inside):
    """The port people reach Navidrome on. Docker's own network uses 4533 whatever port is published (SONO_ND_PORT)."""
    out = os.environ.get("SONO_ND_PORT") or ""
    if out.isdigit() and 0 < int(out) < 65536:
        return int(out)
    return inside.port or (443 if inside.scheme == "https" else DEFAULT_PORT if _only_here(inside.hostname) else 80)


def _only_here(host):
    """A host name another device can't use: this computer itself, or a name that only Docker knows."""
    host = str(host or "").strip("[]").lower()
    return not host or host == "localhost" or host.startswith("127.") or host in ("::1", "0.0.0.0", "::") or not re.search(r"[.:]", host)


def _published(path):
    """Navidrome's address from the listener page's public one, when both share a host name."""
    from sonomill.settings import exposure
    s = exposure.load()
    pub, base = s["listener_web.public_url"], s["listener_web.base_path"]
    if not pub or base == "/":
        return ""                                                     # a host name of its own says nothing about Navidrome's
    u = urlsplit(pub)
    if u.port == s["listener_web.port"]:                              # the page's own port, so no proxy joins the two
        host = "[%s]" % u.hostname if ":" in u.hostname else u.hostname
        return "%s://%s:%d%s" % (u.scheme, host, _port(urlsplit(sonopaths.NAVIDROME_URL)), path)
    return "%s://%s%s" % (u.scheme, u.netloc, path)


def _funnel(path):
    from sonomill.ops import funnelstat
    url = funnelstat.status().get("url")
    return url.rstrip("/") + path if url else ""


def place():
    """{"own": what was typed, "guess": what is used without it, "port", "path", "locked"}. An empty guess means the page takes the
    computer it is open from, with this port and path, because only the browser knows that name."""
    inside = urlsplit(sonopaths.NAVIDROME_URL)
    path, guess = inside.path.rstrip("/"), ""
    for find in (_published, _funnel):
        try:
            guess = find(path)
        except Exception:
            guess = ""                                                # no Tailscale, or a file that can't be read
        if guess:
            break
    if not guess and not _only_here(inside.hostname):
        guess = sonopaths.NAVIDROME_URL.rstrip("/")
    return {"own": SETTINGS.values()[KEY], "guess": guess, "port": _port(inside), "path": path, "locked": SETTINGS.locked().get(KEY, "")}


# ---- the pages of Navidrome ----------------------------------------------------------------------------------------------
# (address, name, what it is for, the setting that has to be on for the page to exist)
LINKS = (
    ("/app/#/user", "Accounts", "Names, e-mail, who is an admin, and which plays an account doesn't count.", ""),
    ("/app/#/library", "Libraries", "Scan now, how songs and albums are told apart, and removing a library.", ""),
    ("/app/#/player", "Apps and devices", "A lower bitrate for one phone, to save mobile data.", ""),
    ("/app/#/missing", "Missing files", "Songs Navidrome knew that are gone from the folder.", ""),
    ("/app/#/radio", "Radio stations", "Internet radio, shown in every app that has a radio list.", ""),
    ("/app/#/share", "Share links", "Links to a song or an album that work without an account.", "EnableSharing"),
    ("/app/#/plugin", "Plugins", "Navidrome's other plugins and their own forms.", "Plugins.Enabled"),
    ("/app/#/transcoding", "Transcoding formats", "Each format is a command that runs on the server, so it stays in Navidrome.", "EnableTranscodingConfig"),
)


# ---- the server settings -------------------------------------------------------------------------------------------------
# title -> {setting: what it does}. In the order people look for them, not Navidrome's.
GROUPS = (
    ("Finding new songs", {
        "Scanner.Enabled": "Navidrome looks for new songs by itself", "Scanner.Schedule": "How often it looks through the whole folder",
        "Scanner.ScanOnStartup": "Look when Navidrome starts", "Scanner.WatcherWait": "Wait after a file changes before reading it",
        "Scanner.PurgeMissing": "Forget songs that are gone", "AutoImportPlaylists": "Playlist files become playlists",
        "PlaylistsPath": "Only read playlist files in these folders", "DefaultPlaylistPublicVisibility": "Everyone sees playlists that come from files",
        "SmartPlaylistRefreshDelay": "How long a smart playlist keeps its songs"}),
    ("What people can do", {
        "EnableUserEditing": "People may change their own name and password", "EnableDownloads": "Downloads in apps",
        "EnableSharing": "Share links", "DefaultShareExpiration": "How long a share link works", "DefaultDownloadableShare": "Share links allow downloads",
        "EnableNowPlaying": "Show what is playing now", "EnableScrobbleHistory": "Keep each play with its time"}),
    ("Address and sign-in", {
        "Address": "The network address it answers on", "Port": "Port", "BaseURL": "Address or path behind a proxy", "BasePath": "Path behind a proxy",
        "BaseHost": "Host name behind a proxy", "BaseScheme": "http or https behind a proxy", "ShareURL": "Address used in share links", "TLSCert": "Certificate file", "TLSKey": "File with the certificate's key",
        "SessionTimeout": "How long people stay signed in", "AuthRequestLimit": "Sign-in tries before a pause", "AuthWindowLength": "Length of that pause",
        "ExtAuth.TrustedSources": "Proxies that may sign people in", "ExtAuth.UserHeader": "Header with the person's name", "ExtAuth.LogoutURL": "Where signing out leads",
        "ClientIPHeader": "Header with the visitor's address", "AutoCreateUsers": "Make accounts for people a proxy signs in", "HTTPHeaders.FrameOptions": "Whether other sites may show it in a frame"}),
    ("Outside services", {
        "Agents": "Where artist details and Instant Mix come from, in order", "EnableExternalServices": "Use outside services at all",
        "LastFM.Enabled": "Last.fm", "LastFM.ApiKey": "Last.fm key", "LastFM.Secret": "Last.fm secret", "LastFM.Language": "Language of Last.fm texts",
        "LastFM.ScrobbleFirstArtistOnly": "Send only the first artist to Last.fm", "LastFM.MinScrobbleDuration": "Shortest song sent to Last.fm", "ListenBrainz.Enabled": "ListenBrainz", "ListenBrainz.BaseURL": "ListenBrainz address",
        "ListenBrainz.ArtistAlgorithm": "How ListenBrainz picks artists", "ListenBrainz.TrackAlgorithm": "How ListenBrainz picks songs", "Deezer.Enabled": "Deezer", "Deezer.Language": "Language of Deezer texts",
        "Jellyfin.Enabled": "Let Jellyfin apps connect", "Jellyfin.QuickConnect": "Jellyfin apps sign in with a code", "Jellyfin.ServerName": "Name Jellyfin apps show",
        "Jellyfin.ExposedPublicUsers": "Accounts Jellyfin apps list", "Jellyfin.AutoDiscovery": "Jellyfin apps find it on the home network",
        "EnableInsightsCollector": "Send anonymous usage numbers to Navidrome's makers"}),
    ("Pictures and lyrics", {
        "CoverArtPriority": "Which cover wins", "ArtistArtPriority": "Which artist picture wins", "ArtistImageFolder": "Folder with artist pictures", "DiscArtPriority": "Which disc picture wins",
        "LyricsPriority": "Which lyrics win", "EnableMediaFileCoverArt": "Songs show their own cover", "EnableM3UExternalAlbumArt": "Playlist files may name a picture on the web",
        "EnableArtworkUpload": "Uploading pictures"}),
    ("Streaming", {
        "EnableTranscodingConfig": "Editing transcoding formats in Navidrome", "Transcoding.MaxConcurrent": "Most conversions at once", "Transcoding.MaxConcurrentPerUser": "Most conversions at once per person",
        "Transcoding.EnableCancellation": "Stop a conversion nobody listens to", "AutoTranscodeDownload": "Convert downloads too", "DefaultDownsamplingFormat": "Format for lower bitrates", "EnableReplayGain": "Even out loudness"}),
    ("How apps list music", {
        "RecentlyAddedBy": "What counts as recently added", "AlbumPlayCountMode": "How album plays are counted", "PreferSortTags": "Sort by the sort names in the files", "EnableNaturalSorting": "Sort 2 before 10",
        "IgnoredArticles": "Words skipped when sorting", "IndexGroups": "Letters in the artist list", "Search.Backend": "How search works", "Search.FullString": "Search inside words"}),
    ("How files are read", {
        "Scanner.ArtistJoiner": "Text between several artists", "Scanner.ArtistSplitExceptions": "Artist names never split", "Scanner.FollowSymlinks": "Follow links to other folders",
        "Scanner.IgnoreDotFolders": "Skip folders whose name starts with a dot", "Scanner.RespectNoMedia": "Skip folders with a .nomedia file", "PID.Track": "How songs are told apart", "PID.Album": "How albums are told apart", "Tags": "Your own tags"}),
    ("Folders and backups", {
        "MusicFolder": "Music folder", "DataFolder": "Data folder", "CacheFolder": "Cache folder", "Backup.Path": "Backup folder", "Backup.Schedule": "When Navidrome backs itself up", "Backup.Count": "Backups kept",
        "TranscodingCacheSize": "Room for converted songs", "ImageCacheSize": "Room for pictures"}),
    ("App quirks", {
        "Subsonic.AppendSubtitle": "Add the subtitle to song names", "Subsonic.AppendAlbumVersion": "Add the version to album names", "Subsonic.ArtistParticipations": "List albums an artist only appears on",
        "Subsonic.DefaultReportRealPath": "New apps see real file paths", "Subsonic.EnableAverageRating": "Show the average rating", "Subsonic.LegacyClients": "Apps that need the old answers", "Subsonic.MinimalClients": "Apps that get short answers",
        "EnableReportRealPaths": "Apps may see real file paths", "Jukebox.Enabled": "Play through the server's own speakers", "Jukebox.Devices": "Its speakers", "Jukebox.Default": "Speaker used first", "Jukebox.AdminOnly": "Only admins use its speakers"}),
    ("Troubleshooting", {
        "Plugins.Enabled": "Plugins", "Plugins.Folder": "Plugins folder", "Plugins.LogLevel": "How much plugins write in the log", "Plugins.AutoReload": "Load a changed plugin by itself",
        "LogLevel": "How much goes in the log. Debug writes sign-in tokens there too", "LogFile": "Log file", "EnableLogRedacting": "Hide passwords and tokens in the log", "Prometheus.Enabled": "Numbers for Prometheus"}),
)
NEW = "New in this Navidrome"
# never listed: only the look of Navidrome's own website, insides with a good default, names it is dropping, and Dev... switches
LEFT_OUT = {k.lower() for k in """
UILoginBackgroundURL UIWelcomeMessage HidePasswordLogin MaxSidebarPlaylists DefaultTheme DefaultLanguage DefaultUIVolume UISearchDebounceMs UICoverArtSize
UIAppendRemixers UIPlaybackReportInterval EnableCoverAnimation EnableGravatar EnableFavourites EnableStarRating GATrackingID PasswordEncryptionKey ConfigFile
UnixSocketPerm EnforceNonRootUser DbPath EnableScheduledDBAnalyze EnableArtworkPrecache Matcher.PreferStarred Matcher.FuzzyThreshold FFmpegPath MPVPath MPVCmdTemplate
CoverArtQuality EnableWebPEncoding MaxImageUploadSize MaxImageSize Plugins.CacheSize Plugins.MaxTaskDuration Prometheus.MetricsPath Prometheus.Password Scanner.Extractor
Inspect.Enabled Inspect.MaxRequests Inspect.BacklogLimit Inspect.BacklogTimeout Jellyfin.MaxConcurrentStreams Scanner.GenreSeparators Scanner.GroupAlbumReleases""".split()}
WHOLE = {"tags"}                                                      # a table people fill themselves: counted, not taken apart
TIMES = {"sessiontimeout", "authwindowlength", "smartplaylistrefreshdelay", "scanner.watcherwait", "defaultshareexpiration", "lastfm.minscrobbleduration"}
_SECRET = re.compile(r"key$|secret|password|token|credential", re.I)
_NOT_SECRET = {"tlskey"}                                              # the name of a file


def flat(cfg, before=""):
    """{"Scanner.Schedule": value} from Navidrome's answer: a tree of settings, or a list of {"key", "value"}."""
    if isinstance(cfg, list):
        return {str(r["key"]): r.get("value") for r in cfg if isinstance(r, dict) and r.get("key")}
    out = {}
    for k, v in (cfg if isinstance(cfg, dict) else {}).items():
        name = before + str(k)
        if isinstance(v, dict) and name.lower() not in WHOLE:
            out.update(flat(v, name + "."))
        else:
            out[name] = v
    return out


def _time(v):
    """Navidrome sends a length of time in billionths of a second; its file wants "48h"."""
    s = v / 1e9
    for n, unit in ((3600, "h"), (60, "m"), (1, "s")):
        if s >= n and s % n == 0:
            return "%d%s" % (s // n, unit)
    return "%dms" % round(s * 1000) if s else "0s"


def _secret(key):
    return key.lower() not in _NOT_SECRET and bool(_SECRET.search(key.rpartition(".")[2]))


def _said(key, v):
    if _secret(key):
        return "Set" if v else "Not set"
    if isinstance(v, bool):
        return "On" if v else "Off"
    if v is None or v == "" or v == [] or v == {}:
        return "Empty"
    if key.lower() in TIMES and isinstance(v, (int, float)):
        return _time(v)
    if isinstance(v, dict):
        return "%d set" % len(v)
    if isinstance(v, list):
        return ", ".join(map(str, v))[:200]
    return str(v)[:200]


def lines(key, v):
    """What to write to change a setting: {"file": a line of navidrome.toml, "env": a line for Docker}. A secret's value is left out."""
    if isinstance(v, dict):
        return None
    if _secret(key):
        v = ""
    elif key.lower() in TIMES and isinstance(v, (int, float)) and not isinstance(v, bool):
        v = _time(v)
    text = json.dumps("" if v is None else v, ensure_ascii=False)
    plain = ",".join(map(str, v)) if isinstance(v, list) else ("true" if v else "false") if isinstance(v, bool) else "" if v is None else str(v)
    return {"file": "%s = %s" % (key, text), "env": "%s: %s" % (env_name(key), json.dumps(plain, ensure_ascii=False))}


def env_name(key):
    return "ND_" + key.upper().replace(".", "_")


# ---- what stops working --------------------------------------------------------------------------------------------------
def _reaches(patterns, folder):
    """Whether PlaylistsPath lets Navidrome read playlist files in this folder of the library ("" = the top)."""
    for p in re.split(r"[;:]", patterns):
        p = p.strip().replace("\\", "/").strip("/")
        if p.startswith("./"):
            p = p[2:]
        if p in ("", "."):
            hit = folder == ""
        else:
            rx = re.escape(p).replace(r"\*\*/", "(?:.*/)?").replace(r"/\*\*", "(?:/.*)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
            hit = re.fullmatch(rx, folder) is not None
        if hit:
            return True
    return False


def warnings(cfg):
    """[{"key", "title", "text", "line"}] for every setting that stops something in Sonomill. `cfg` is flat()."""
    low = {k.lower(): v for k, v in cfg.items()}
    out = []

    def say(key, title, text, want):
        out.append({"key": key, "title": title, "text": text, "lines": lines(key, want)})

    def off(key):
        return low.get(key.lower()) is False                          # a setting this version doesn't have is no problem

    if off("Scanner.Enabled"):
        say("Scanner.Enabled", "Navidrome doesn't look for new songs", "Songs that Sonomill adds never show up in anyone's app.", True)
    if off("AutoImportPlaylists"):
        say("AutoImportPlaylists", "Navidrome ignores playlist files", "The playlists and mixes Sonomill writes never appear.", True)
    else:
        only = low.get("playlistspath")
        if isinstance(only, str) and only.strip() and not (_reaches(only, "") and _reaches(only, "_playlists/somebody")):
            say("PlaylistsPath", "Navidrome reads playlist files in some folders only", "Some playlists and mixes that Sonomill writes never appear. Leave it empty to read them all.", "")
    if off("Plugins.Enabled"):
        say("Plugins.Enabled", "Plugins are off in Navidrome", "The Sonomill plugin can't run, so skips and Sonomill's Instant Mix are missing.", True)
    if off("EnableUserEditing") and _on("password"):
        say("EnableUserEditing", "People can't change their password", "The listener page offers it, but Navidrome refuses.", True)
    if off("EnableNowPlaying") and _on("nowplaying"):
        say("EnableNowPlaying", "Navidrome doesn't say what is playing", "Plays are missed from apps that only report the song they are on.", True)
    return out


def _on(what):
    try:
        if what == "password":
            from sonoweb import settings as W
            return bool(W.dash()["password_change"])
        return bool(sonopaths.player_switch("nowplaying_poll"))
    except Exception:
        return True


# ---- reading them --------------------------------------------------------------------------------------------------------
HIDDEN = {"key": "DevUIShowConfig", "file": "DevUIShowConfig = true", "env": 'ND_DEVUISHOWCONFIG: "true"'}
_CACHE = {"t": -1e9, "v": None}
_LOCK = threading.Lock()
KEEP_S = 300


def _connect():
    from sonomill.accounts import navidrome as nd_admin
    return nd_admin.connect(sonopaths.NAVIDROME_URL)


def _fetch(api):
    if api is None:
        try:
            api = _connect()
        except Exception:
            return {"state": "no_login", "sentence": "Sonomill can't sign in to Navidrome as an admin, so it can't read these. Finish \"This is me\" in Get started, or check that Navidrome is running."}
    try:
        r = api.config()
    except RuntimeError as e:
        if str(e).endswith("HTTP 404"):
            return {"state": "hidden", "sentence": "Navidrome is set to keep its settings to itself. This line changes that.", "lines": {"file": HIDDEN["file"], "env": HIDDEN["env"]}}
        return {"state": "unreachable", "sentence": "Navidrome didn't hand over its settings (%s)." % e}
    except Exception as e:
        return {"state": "unreachable", "sentence": "Navidrome didn't answer (%s). Try again in a minute." % type(e).__name__}
    cfg = flat((r if isinstance(r, dict) else {}).get("config"))
    if not cfg:
        return {"state": "unreachable", "sentence": "Navidrome answered, but without its settings."}
    return {"state": "ok", "sentence": "", "file": str(r.get("configFile") or ""), "cfg": cfg}


def _read(api=None, fresh=False):
    if api is not None:
        return _fetch(api)
    with _LOCK:
        if fresh or _CACHE["v"] is None or time.monotonic() - _CACHE["t"] > (KEEP_S if _CACHE["v"]["state"] == "ok" else 30):
            _CACHE.update(v=_fetch(None), t=time.monotonic())
        return _CACHE["v"]


def forget():
    """The next look asks Navidrome again (its settings were just changed)."""
    with _LOCK:
        _CACHE.update(v=None, t=-1e9)


def _in_docker(cfg):
    """Whether Navidrome runs in Docker, also when Sonomill doesn't: its image keeps everything in /data."""
    from sonomill.ops import bridge
    return bridge.in_docker() or str(cfg.get("DataFolder") or "").rstrip("/") == "/data"


def _row(key, v, what):
    return {"key": key, "what": what, "value": _said(key, v), "lines": lines(key, v)}


def server(api=None, fresh=False):
    """{"state", "sentence", "file", "docker", "groups": [{"title", "rows"}], "warnings"}"""
    r = _read(api, fresh)
    out = {k: r.get(k) for k in ("state", "sentence", "file", "lines")}
    out.update(docker=_in_docker(r.get("cfg") or {}), groups=[], warnings=[], pages={})
    if r["state"] != "ok":
        out["docker"] = out["docker"] or None                         # Navidrome could still be in Docker, so the page shows both lines
        return out
    cfg = r["cfg"]
    have = {k.lower(): k for k in cfg}
    known = set(LEFT_OUT)
    for title, rows in GROUPS:
        known |= {k.lower() for k in rows}
        got = [_row(have[k.lower()], cfg[have[k.lower()]], what) for k, what in rows.items() if k.lower() in have]
        if got:
            out["groups"].append({"title": title, "rows": got})
    rest = [_row(k, cfg[k], "") for k in sorted(cfg) if k.lower() not in known and not k.lower().startswith("dev")]
    if rest:
        out["groups"].append({"title": NEW, "rows": rest})
    out["warnings"] = warnings(cfg)
    out["pages"] = {need: cfg[have[need.lower()]] for _a, _n, _w, need in LINKS if need and need.lower() in have}
    return out


def links(pages):
    """The links to show. One whose page Navidrome has switched off says so instead of opening nothing."""
    return [{"to": to, "name": name, "what": what, "off": need if need and pages.get(need) is False else ""} for to, name, what, need in LINKS]
