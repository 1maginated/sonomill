r"""sonomill/settings/menu.py - the Settings menu: 15 rows in five groups, each with its value in force (24 Dec 2026, roadmap 78b and 78c).

docs/designs/settings-menu-78.md, section 1. A row lists the settings that belong to it, and each one opens the screen that holds
it. dashboard/panels/settings_menu.py serves it, pages/settingsmenu.js draws it.

GROUPS is the order; ROW_OF says which row a setting belongs to, first by its key, then by the screen it is on today.
tests/test_settings_menu.py fails when a setting has no row.
"""
import time

from sonomill.settings import catalogue as C

GROUPS = [
    ("Get listening", [("sources", "Music sources", "disc-3"), ("people", "People", "users"), ("connections", "Connections", "network")]),
    ("Your music", [("library", "Library", "folder"), ("covers", "Covers", "image"), ("lyrics", "Lyrics", "music"),
                    ("mixes", "Mixes and Discovery", "sparkles")]),
    ("Every day", [("notifications", "Notifications", "bell"), ("appearance", "Appearance", "sliders"), ("security", "Sign-in and security", "lock")]),
    ("This server", [("storage", "Storage and backups", "hard-drive"), ("ai", "AI and Worker", "cpu"), ("system", "System", "server")]),
    ("Connected", [("navidrome", "Navidrome", "puzzle"), ("services", "Services and keys", "layers")]),
]
ROWS = [r[0] for _t, rows in GROUPS for r in rows]

# a key, or the start of one ending in "." -> row
ROW_OF = {
    "cookies.": "sources", "keys.ntfy_url": "notifications", "keys.alert_webhook_url": "notifications", "keys.heartbeat_url": "notifications",
    "keys.backup_repository": "storage", "keys.backup_password": "storage", "config.tag_others": "library",
    "sources.soundcloud_discovery": "mixes", "sources.bandcamp_discovery": "mixes", "sources.discovery_youtube_mix": "mixes",
    "sources.": "sources", "config.clean_tags": "sources", "discovery.": "mixes", "mixes.": "mixes", "video_mixes.": "mixes", "taste.": "mixes",
    "players.": "mixes", "playlistbox.": "mixes",
    **{"playlistbox." + k: "ai" for k in ("model", "model_url", "big_model", "big_model_url")},
    "requests.radar_": "mixes", "requests.": "people", "config.health_services": "notifications", "assistant.": "ai",
    "config.cover_vision_model": "ai", "config.comfyui_url": "covers",
}
SCREEN_ROW = {
    "settings/covers": "covers", "settings/lyrics": "lyrics", "settings/worker": "ai", "settings/schedule": "system", "settings/storage": "storage",
    "settings/connect": "connections", "settings/alerts": "notifications", "settings/keys": "services", "settings/updates": "system",
    "settings/startup": "system", "settings/server": "system", "settings/navidrome": "navidrome", "settings/models": "ai", "settings/config": "appearance",
    "settings/setup": "system", "settings/library": "library", "settings/sources": "sources", "settings/mixes": "mixes", "settings/listeningtest": "mixes", "settings/people": "people", "settings/security": "security", "listeners/people": "people", "listeners/add": "people",
    "listeners/collections": "people", "library/tagging": "mixes", "library/names": "library",
    "library/follow": "sources", "library/tags": "mixes", "library/playlist": "mixes", "system/machines": "system", "system/backups": "storage",
    "system/ask": "ai", "settings/access": "system", "settings/modules": "system", "library/health": "library",
}
NAME_ROW = {"Laptop on or off": "ai"}
# the heading a setting stands under on its row's page: by key, by name, else by the screen it is on today
PART_OF = {"cookies.": "Sign-ins", "sources.soundcloud_discovery": "Discovery", "sources.bandcamp_discovery": "Discovery",
           "sources.discovery_youtube_mix": "Discovery", "discovery.": "Discovery", "sources.soundcloud": "SoundCloud", "sources.bandcamp": "Bandcamp",
           "sources.bandcamp_": "Bandcamp", "sources.soundcloud_": "SoundCloud", "sources.": "New songs", "config.clean_tags": "YouTube",
           "requests.radar_": "Release Radar", "requests.": "Song requests", "onboarding.": "New people", "listener_dashboard.": "What people can do", "users.new_listener_ramp": "New people", "users.": "Everyone",
           "mixes.": "Daily mixes", "video_mixes.": "Daily mixes", "taste.": "Taste", "players.": "Plays and skips", "playlistbox.": "Playlist box", **{"playlistbox." + k: "Models" for k in ("model", "model_url", "big_model", "big_model_url")},
           "tempo_tags.": "Slowed and sped-up", "guard.": "Free space", "backup.": "Backups", "keys.backup_": "Backups",
           "covers.ai_": "AI covers", "config.comfyui_url": "AI covers", "covers.hold_ai_for_review": "AI covers", "admin_web.require_two_step": "Two-step sign-in",
           "config.health_services": "What to watch", "keys.ntfy_url": "Where alerts go", "keys.alert_webhook_url": "Where alerts go",
           "keys.heartbeat_url": "Where alerts go", "assistant.": "Ask box", "config.model_preset": "Models", "config.cover_vision_model": "Models",
           "config.timezone": "Time zone", "updates.": "Updates"}
NAME_PART = {"Radio stations": "Radio stations", "Share links": "Share links", "Turn off two-step for a lost phone": "Two-step sign-in", "Folders": "Folders", "Where backups go": "Backups",
             "Restart Sonomill": "Restart", "Configuration file": "Configuration file"}
SCREEN_PART = {"settings/covers": "New covers", "settings/lyrics": "Lyrics", "settings/worker": "Worker", "settings/schedule": "Schedule",
               "settings/connect": "Getting in", "settings/alerts": "Alerts", "settings/keys": "Services", "settings/updates": "Updates",
               "settings/startup": "Start-up", "settings/navidrome": "Navidrome", "settings/models": "Models", "settings/config": "Look",
               "settings/setup": "Setup guide", "listeners/people": "People", "listeners/add": "People", "listeners/collections": "Shared collections",
               "settings/security": "Who gets in", "library/names": "Your own files", "library/tagging": "Your own files", "library/follow": "Following and Lidarr",
               "library/tags": "Activity tags", "system/machines": "Worker", "system/backups": "Backups", "system/ask": "Ask box",
               "settings/access": "About", "settings/modules": "Data sources", "library/health": "Your own files", "settings/library": "Navidrome's libraries"}

# rarely used: folded away at the end of a row's page. A key, or the start of one ending in "."
ADVANCED = (
    "look.glass", "look.refract", "look.glassLens", "look.glassReflection", "look.signal", "covers.ai_edge", "covers.ai_live_action", "config.comfyui_url",
    "lyrics.engine", "lyrics.device", "lyrics.separate_vocals", "lyrics.min_seconds", "lyrics.max_seconds", "lyrics.budget_s", "lyrics.retry_days",
    "lyrics.avoid_window", "lyrics.qwen_model", "lyrics.whisper_model", "lyrics.weight", "lyrics.embed_model",
    "listener_web.base_path", "listener_web.host", "listener_web.port", "listener_web.direct_page", "fast_path.", "listener_web.trusted_proxies",
    "admin_web.allow_ranges", "sources.soundcloud_allow_streams", "sources.bandcamp_allow_streams", "sources.youtube_fallback",
    "sources.musicbrainz_match", "sources.auto_promote", "sources.quarantine", "sources.promote_to", "sources.bandcampsync", "config.clean_tags",
    "players.", "playlistbox.model", "playlistbox.big_model", "tempo_tags.names", "tempo_tags.fewer_share",
    "tempo_tags.title_only", "tempo_tags.tiers", "worker.wait_sec", "worker.unload_idle_min", "worker.blocked_programs", "worker.cpu_max_pct",
    "worker.gpu_", "worker.ram_", "worker.vram_", "assistant.wake", "assistant.model", "config.cover_vision_model",
    "listener_dashboard.password_", "listener_dashboard.wallpaper_mb", "requests.per_hour_server", "requests.grow_", "requests.radar_per_", "onboarding.previews",
    "onboarding.starter_size", "backup.check_day")


def _starts(key, table):
    return next((k for k in sorted(table, key=len, reverse=True) if key == k or (k.endswith((".", "_")) and key.startswith(k))), None)


def row_of(e):
    """The row of one catalogue entry."""
    hit = e["key"] and _starts(e["key"], ROW_OF)
    return ROW_OF[hit] if hit else NAME_ROW.get(e["name"]) or SCREEN_ROW.get("%s/%s" % (e["page"], e["tab"]), "")


def part(e):
    hit = e["key"] and _starts(e["key"], PART_OF)
    return PART_OF[hit] if hit else NAME_PART.get(e["name"]) or SCREEN_PART.get("%s/%s" % (e["page"], e["tab"]), "")


def advanced(e):
    k = e["key"]
    return e["name"] in ("Configuration file", "Data sources") or bool(k and any(k == a or k.startswith(a) for a in ADVANCED))


# ---- the sentence on each row --------------------------------------------------------------------------------------------
def _n(n, one, many=None):
    return "%s %s" % (format(n, ","), one if n == 1 else many or one + "s")


def _on(v):
    return "on" if v else "off"


def _sources(s):
    from sonomill.core import users as U
    n = sum(len([x for x in u["sources"] if x.get("enabled", True)]) for u in U.all())
    return "%s, YouTube %s" % (_n(n, "playlist"), "signed in" if s.get("cookies.ytdlp_cookies") not in ("", "none", None) else "not signed in")


def _people(s):
    from sonomill.core import users as U
    n = len(U.all())
    who = {"off": "requests off", "approval": "requests need your OK", "trusted": "trusted people skip your OK"}
    return "%s, %s" % (_n(n, "person", "people"), who.get(s["requests.who"], "") if s["requests.enabled"] else "requests off")


def _connections(s):
    return {"": "Route not chosen yet", "local": "Only this computer", "lan": "Home network", "tailscale": "Tailscale", "funnel": "Tailscale Funnel, public link",
            "domain": "Your own domain"}[s["listener_web.setup"]]


def _library(s):
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    try:
        n = con.execute("select count(*) from media_file where missing = 0").fetchone()[0]
    finally:
        con.close()
    return _n(n, "song")


def _covers(s):
    if not s["covers.enabled"]:
        return "Off"
    return "%s, AI %s" % (C.STYLE.get(s["covers.preset"], ""), "off" if s["covers.ai_where"] == "off" else "on")


def _lyrics(s):
    return "AI lyrics %s" % _on(s["lyrics.transcribe_on"])


def _mixes(s):
    day = next((j["value"] for j in C._jobs() if "discovery-weekly" in j["find"][0]), "")
    return "%s, Discovery %s" % (_n(int(s["mixes.auto_genre_mixes"]), "genre mix", "genre mixes"), day[:1].lower() + day[1:] if day == "Off" else day)


def _notifications(s):
    if not s["alerts.enabled"]:
        return "Off"
    return "Phone alerts on" if s.get("keys.ntfy_url") or s.get("keys.alert_webhook_url") else "On, no phone set up yet"


def _security(s):
    return "Two-step required for admins" if s["admin_web.require_two_step"] else "Two-step optional"


def _storage(s):
    import shutil

    import sonopaths
    from sonomill.ops import backup
    free = "%d GB free" % (shutil.disk_usage(sonopaths.MUSIC).free / 1e9)
    if not s["backup.enabled"]:
        return free + ", backups off"
    ts = str((backup.read_status() or {}).get("ts") or "")
    day = ts[:10]
    if not day:
        return free + ", no backup yet"
    return "%s, backed up %s" % (free, ts[11:16] if day == time.strftime("%Y-%m-%d") else day)


def _ai(s):
    from sonomill.worker import switch
    w = "no Worker" if not switch.configured() else "Worker paused" if s["worker.paused_until"] else "Worker on"
    return "%s models, %s" % ({"standard": "Standard", "light": "Light"}.get(s["config.model_preset"], "Own"), w)


def _system(s):
    import updatecheck
    u = updatecheck.status()
    return "%s, %s" % (u["installed"], "%s is out" % u["latest"]["version"] if u["newer"] else "updates off" if not u["enabled"] else "up to date" if u["checked_at"] else "not checked yet")


def _navidrome(s):
    from sonomill.ops import bridge
    from sonomill.settings import ndserver
    n = len(ndserver.server()["warnings"])
    return {"on": "Plugin connected"}.get(bridge.status()["state"], "Plugin not connected") + (", %s to look at" % _n(n, "setting") if n else "")


def _services(s):
    from sonomill.core import sonokeys
    rows = [r for r in sonokeys.status(include_local=False) if r["set"]]
    bad = sum(1 for r in rows if (r.get("test") or {}).get("ok") is False)
    return "%d set%s" % (len(rows), ", %d not working" % bad if bad else "")


VALUE = {"sources": _sources, "people": _people, "connections": _connections, "library": _library, "covers": _covers, "lyrics": _lyrics,
         "mixes": _mixes, "notifications": _notifications, "security": _security, "storage": _storage, "ai": _ai, "system": _system,
         "navidrome": _navidrome, "services": _services}      # Appearance is kept in the browser: the page says it


def _value(row, s):
    try:
        return VALUE[row](s) if row in VALUE else ""
    except Exception:
        return ""                                               # a row without a value still opens


def menu():
    """{"groups": [{"title", "rows": [{"id", "title", "icon", "value", "items"}]}], "setup_left"}"""
    s, by = C.stored(), {r: [] for r in ROWS}
    for e in C.entries():
        by[row_of(e)].append(dict(e, part=part(e), advanced=advanced(e)))
    try:
        from sonomill.settings import admin_setup
        sm = admin_setup.status()["summary"]
        left = 0 if sm["done"] else sm["required_total"] - sm["required_done"]
    except Exception:
        left = 0
    return {"setup_left": left, "groups": [{"title": t, "rows": [{"id": i, "title": n, "icon": ic, "value": _value(i, s), "items": by[i]}
                                                                for i, n, ic in rows]} for t, rows in GROUPS]}
