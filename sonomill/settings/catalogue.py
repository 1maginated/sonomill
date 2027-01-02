r"""sonomill/settings/catalogue.py - one list of every setting in the Admin dashboard (24 Dec 2026, roadmap 78a).

The command bar (Ctrl K) finds single settings through it: by name, by the other words people use for the same thing ("wifi",
"thumbnail", "2fa"), and it shows the value in force and lands on the control. dashboard/panels/settings_list.py serves it
and dashboard/static/app/js/settingsearch.js does the matching and the landing.

An entry says
  key    the stored setting, "block.name" (BLOCKS below reads the value), or "" for a screen without one stored value
  name   what the screen calls it
  at     page/tab where it is today
  find   how to land on it, best first: "#id" or "[attribute]" is the control, anything else is the words beside it
  words  other names for it, never shown
  show   how to say the value: a dict of words, a unit such as "GB", or None

tests/test_settings_catalogue.py fails when a stored setting has no entry here and isn't in NO_SCREEN, so a new setting
can't be forgotten. Secrets are only ever "Set" or "Not set".
"""
import json

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)

# Stored settings that have no entry on purpose -> why
_TUNING = "a tuning value; it stays in the configuration file"
_FOLDER = "a folder or address written at install; a wrong value breaks the server"
NO_SCREEN = {
    "covers.ai_unheld_since": "Sonomill writes it when New AI covers is set to \"Use automatically\"",
    **{"config." + k: _FOLDER for k in ("nav", "music", "nd_data", "ai", "tailscale_ip", "laptop_ip", "main_playlist")},
    **{"taste." + k: _TUNING for k in ("short_half_life_days", "long_half_life_days", "short_weight", "cluster_similarity",
                                       "new_track_similarity")},
    **{"onboarding." + k: _TUNING for k in ("half_life_days", "min_genre_songs", "min_server_songs", "new_user_days", "per_artist",
                                            "preview_seconds", "starter_request_allowance", "starter_requests_per_artist",
                                            "w_artist", "w_genre", "w_keep", "w_skip")},
    **{"requests." + k: _TUNING for k in ("one_at_a_time", "online_results", "search_cache_hours", "searches_per_min", "storage_warn",
                                          "trusted_factor", "worker_poll_s")},
    **{"local_models." + k: "an exact model id; Settings > AI and Worker picks it" for k in ("big", "small", "tagger", "artist", "laptop_big")},
    "config.watch_tasks": "names of a server's own Windows tasks, for the one kind of install that has them; it stays in the configuration file",
    "config.lm_link_device": "only for LM Studio's own link between two computers",
    "listener_web.enabled": "off would close the page the Admin tab is opened from",
    "admin_web.enabled": "off would close this dashboard for everyone away from the server",
    "admin_web.dashboard_port": _FOLDER,
    "admin_web.recheck_minutes": _TUNING,
    "worker.server_task": "names a kind of job inside the program", "worker.cloud_task": "names a kind of job inside the program",
    "worker.running_ram_free_min_gb": _TUNING, "worker.running_gpu_temp_max_c": _TUNING,
    "automations.rules": "a list of rules; the Automations entry opens it",
    "covers.shapes": "the Custom style's own table, reached through Style",
    "players.onboarding_player": "written by the welcome steps", "players.stream_start_users": _TUNING,
    "players.autoplay_client": _TUNING,
    **{"players." + k: "for AmpSonic scripts and screenshots of one server; it stays in the configuration file" for k in ("ampsonic_features", "queue_refill", "gap_recovery")},
    "taste.radio_weight": "saved together with taste.recommend_weight, as one choice",
    "playlistbox.per_artist": _TUNING, "playlistbox.pool_factor": _TUNING, "playlistbox.rerank": _TUNING,
    "playlistbox.model_timeout": _TUNING, "playlistbox.audiomuse_url": _FOLDER,
    "backup.timeout_s": _TUNING,
}

CONFIG_FILE = ("settings/server", ("#server-config-json",))      # what stays in the configuration file on purpose: folders and a program
STYLE = {"light": "Light", "balanced": "Balanced", "best": "Best", "custom": "Custom"}
PLACES = {"off": "Off", "local": "This computer", "remote": "Another computer", "cloud": "Cloud", "server": "This computer"}

_ENTRIES = []


def _at(at, *rows):
    for r in rows:
        key, name, find, words = r[:4]
        _ENTRIES.append({"key": key, "name": name, "at": at, "find": [find] if isinstance(find, str) else list(find),
                         "words": words, "show": r[4] if len(r) > 4 else None})


def _file(*rows):
    _at(CONFIG_FILE[0], *[(key, name, CONFIG_FILE[1], words + " configuration file config.json", *show) for key, name, words, *show in rows])


# The order counts: when two names fit equally well, the one higher up comes first, so what people reach for first stands on top.
_at("listeners/people",
    ("", "Reset somebody's password", ("[data-do=\"reset_approve\"], [data-do=\"password\"]", ".lx-person"), "new password forgot login listener person user"),
    ("", "What a person gets", ("[data-feat]", ".lx-person"), "daily mixes brain discovery radio digest features listener user"),
    ("", "A person's limits", ("[data-bud]", ".lx-person"), "budget song cap downloads per run trial listener user"),
    ("", "Pause or remove a person", ("[data-do=\"remove\"]", ".lx-person"), "delete listener user account active display name"),
    ("", "A person's YouTube playlists", ("[data-do=\"srcadd\"]", ".lx-person"), "add source link listener user"),
    ("", "Sound quality for one phone or app", ("[data-pa-set=\"bitrate\"]", ".lx-person"), "bitrate kbps limit mobile data saver player device format transcoding streaming"),
    ("", "Make somebody an admin", ("[data-pa-admin]", ".lx-person"), "administrator rights role permission user account demote"),
    ("", "A person's name and email", ("[data-pa-name]", ".lx-person"), "rename mail address user account navidrome"))
_at("listeners/add", ("", "Add someone", ("#lx-login", "Add someone"), "new user listener account invite friend family person"))
_at("settings/covers",
    ("covers.enabled", "Process covers for new songs", "#cs-enabled", "thumbnail artwork album art picture image square crop"),
    ("covers.preset", "Cover style", ("[aria-label=\"Cover style\"]", "Style"), "thumbnail artwork crop light balanced best custom preset", STYLE),
    ("covers.fill", "Fill for crops that would cut something", "#cs-fill", "thumbnail blur mirror bars edges", {"blur": "Blur", "mirror": "Mirror"}),
    ("covers.official_art", "Official album art", "#cs-official", "cover art archive thumbnail real artwork",
     {"off": "Off", "official_uploads": "Official uploads", "all_matches": "Every match"}),
    ("covers.ai_where", "Where AI outpaint runs", "[aria-label=\"Where AI outpaint runs\"]", "ai covers thumbnail comfyui paint extend gpu cloud", PLACES),
    ("covers.ai_model", "AI cover model", ("#cs-model", "AI outpaint"), "flux sdxl outpaint", {"flux2_klein_4b": "FLUX.2 klein", "sdxl_controlnet": "SDXL"}),
    ("covers.ai_edge", "Where the art meets the new edges", ("#cs-edge", "AI outpaint"), "seam line blend repaint ai covers",
     {"repaint": "Repaint", "keep_original": "Keep the original", "blend": "Blend"}),
    ("config.comfyui_url", "ComfyUI address", ("#cs-comfy", "AI outpaint"), "ai covers outpaint url another computer laptop", "empty"),
    ("covers.ai_live_action", "AI covers for live action", ("#cs-live", "AI outpaint"), "people faces real photo"),
    ("covers.ai_per_night", "Most AI covers a night", ("#cs-night", "AI outpaint"), "limit cap outpaint how many"),
    ("covers.ai_cloud_per_day", "Most cloud covers a day", ("#cs-cloudday", "AI outpaint"), "cloudflare limit cap free allowance"),
    ("covers.ai_cloud_fallback", "Use the cloud when ComfyUI is down", ("#cs-cloudfb", "AI outpaint"), "cloudflare backup fallback ai covers"),
    ("covers.ai_quiet_hours", "Quiet hours for AI covers", ("#cs-hours", "AI outpaint"), "night time window when outpaint runs"),
    ("covers.ai_quiet_hours_only", "AI covers only in quiet hours", ("#cs-quiet", "AI outpaint"), "night daytime outpaint"),
    ("covers.hold_ai_for_review", "New AI covers: ask me first or use automatically", ("[aria-label=\"New AI covers\"]", "AI outpaint"),
     "approve all auto approve approval automatic hold for review check before use outpaint apply by themselves undo", {True: "Ask me first", False: "Use automatically"}),
    ("covers.ai_also", "More computers painting AI covers", ("[data-also]", "AI outpaint"), "several computers together laptop share outpaint"),
    ("covers.ai_hours", "Hours for each computer's AI covers", ("[data-hours]", "AI outpaint"), "time window laptop outpaint"),
    ("covers.ai_local_busy", "Wait while this computer is busy", ("#cs-busy", "AI outpaint"), "cpu gaming slow outpaint"))
_at("settings/lyrics",
    ("lyrics.transcribe_on", "Transcribe lyrics", "#ly-t-on", "ai lyrics words karaoke synced lrc whisper speech"),
    ("lyrics.engine", "Lyrics engine", "[aria-label=\"Transcription engine\"]", "whisper qwen transcription", {"qwen": "Qwen3-ASR", "whisper": "Whisper"}),
    ("lyrics.device", "Where lyrics transcription runs", "[aria-label=\"Where transcription runs\"]", "gpu cpu cuda nvidia graphics card",
     {"auto": "Automatic", "cpu": "Processor", "cuda": "Graphics card"}),
    ("lyrics.visible_note", "Show \"transcribed by AI\"", "#ly-note", "lyrics note label first line"),
    ("lyrics.separate_vocals", "Separate the voice first", "#ly-sep", "lyrics demucs vocals stems"),
    ("lyrics.min_seconds", "Shortest song to transcribe", "#ly-min_seconds", "lyrics length minimum", "seconds"),
    ("lyrics.max_seconds", "Longest song to transcribe", "#ly-max_seconds", "lyrics length maximum", "seconds"),
    ("lyrics.budget_s", "Lyrics time per night", "#ly-budget_s", "how long limit transcribe", "seconds"),
    ("lyrics.retry_days", "Try a rejected lyric again after", "#ly-retry_days", "retry days transcribe", "days"),
    ("lyrics.avoid_window", "Lyrics: hours to leave the Worker alone", "#ly-window", "never between time night transcribe"),
    ("lyrics.qwen_model", "Qwen3-ASR model", "#ly-qwen", "lyrics transcription model"),
    ("lyrics.whisper_model", "Whisper model", "#ly-whisper", "lyrics transcription model"),
    ("lyrics.similarity_on", "Lyrics in recommendations", "#ly-s-on", "similar songs meaning words"),
    ("lyrics.weight", "Lyrics share of song similarity", ("#ly-weight", "#ly-s-on"), "recommendations how much weight"),
    ("lyrics.embed_model", "Lyrics text model", ("#ly-embed", "#ly-s-on"), "embedding recommendations"))
_at("settings/worker",
    ("worker.paused_until", "Pause the Worker", ("[aria-label=\"Pause the Worker\"]", "#wk-resume"), "laptop helper stop gaming busy second computer", "pause"),
    ("worker.profile", "What kind of computer the Worker is", "[aria-label=\"Worker profile\"]", "laptop desktop helper second computer",
     {"laptop": "Laptop", "desktop": "Desktop"}),
    ("worker.fallback", "When the Worker is busy", "#wk-fallback", "helper laptop server cloud instead"),
    ("worker.wait_sec", "How long to wait for the Worker", ("#wk-wait", "#wk-fallback"), "helper laptop busy timeout", "seconds"),
    ("worker.active_hours", "Hours the Worker may be used", "#wk-hours", "helper laptop night time window when", "any"),
    ("worker.require_ac", "Worker only on mains power", "#wk-ac", "laptop battery plugged charger"),
    ("worker.block_fullscreen", "Not while a game is fullscreen", "#wk-fs", "worker laptop gaming presentation movie"),
    ("worker.unload_idle_min", "Free the Worker's memory", "#wk-unload", "laptop vram ram unload models idle", "minutes"),
    ("worker.blocked_programs", "Programs that mean the Worker is busy", "#wk-progs", "laptop obs resolve game apps"),
    ("worker.cpu_max_pct", "Worker: busiest processor", "#wk-cpu_max_pct", "laptop cpu limit", "%"),
    ("worker.gpu_util_max_pct", "Worker: busiest graphics card", "#wk-gpu_util_max_pct", "laptop gpu limit", "%"),
    ("worker.ram_free_min_gb", "Worker: free memory needed", "#wk-ram_free_min_gb", "laptop ram limit", "GB"),
    ("worker.vram_free_min_gb", "Worker: free graphics memory needed", "#wk-vram_free_min_gb", "laptop vram gpu limit", "GB"),
    ("worker.gpu_temp_max_c", "Worker: hottest graphics card", "#wk-gpu_temp_max_c", "laptop temperature heat gpu limit", "°C"),
    ("", "Pair a Worker", ("#wk-pair", "[aria-label=\"Pairing code\"]", "#wk-pair-cancel"), "add connect laptop helper second computer code"))
_at("settings/schedule",
    ("", "Automations", "Automations", "rules when then if new songs trigger workflow"))
_at("settings/storage",
    ("", "Folders", "Music", "where music is kept path directory drive library folder"),
    ("guard.enabled", "Watch free space", "#st-guard-on", "disk full storage guard drive space"),
    ("guard.library.warn", "Music drive: warn below", "#st-library-warn", "disk full free space storage", "GB"),
    ("guard.library.stop", "Music drive: stop jobs below", "#st-library-stop", "disk full free space storage", "GB"),
    ("guard.library.resume", "Music drive: start again above", "#st-library-resume", "disk full free space storage", "GB"),
    ("guard.data.warn", "Data drive: warn below", "#st-data-warn", "disk full free space storage", "GB"),
    ("guard.data.stop", "Data drive: stop jobs below", "#st-data-stop", "disk full free space storage", "GB"),
    ("guard.data.resume", "Data drive: start again above", "#st-data-resume", "disk full free space storage", "GB"),
    ("", "Where backups go", ("#st-bk-drive", "#st-bk-folder", "Where backups go"), "backup folder drive usb destination location"),
    ("backup.enabled", "Back up every night", "#st-bk-on", "backup restore copy restic"),
    ("backup.covers", "Include covers in the backup", "#st-bk-covers", "backup artwork"),
    ("backup.music", "Include the music files in the backup", "#st-bk-music", "backup songs"),
    ("backup.keep.daily", "Daily backups to keep", "#st-keep-daily", "how many old backups history"),
    ("backup.keep.weekly", "Weekly backups to keep", "#st-keep-weekly", "how many old backups history"),
    ("backup.keep.monthly", "Monthly backups to keep", "#st-keep-monthly", "how many old backups history"),
    ("backup.check_day", "Day backups are checked", "#st-check", "readable verify test weekly",
     dict(zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun", "off"),
              ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Never")))))
_at("settings/connect",
    ("listener_web.setup", "How people reach this server", "[name=\"cx-route\"]", "wifi home network lan remote access outside away tailscale funnel domain internet",
     {"": "Not chosen yet", "local": "Only this computer", "lan": "Home network", "tailscale": "Tailscale", "funnel": "Tailscale Funnel", "domain": "Your own domain"}),
    ("listener_web.public_url", "Public address", "#cx-listener-web-public-url", "url link domain outside internet https", "empty"),
    ("listener_web.base_path", "Path of the listener page", "#cx-listener-web-base-path", "url subfolder reverse proxy"),
    ("listener_web.host", "Listen on", "#cx-listener-web-host", "ip bind address network interface 0.0.0.0"),
    ("listener_web.port", "The listener page's own port", "#cx-listener-web-port", "4541 number listener page firewall"),
    ("fast_path.enabled", "Fast song path", "#cx-fast-path-enabled", "caddy speed streaming slow direct funnel"),
    ("listener_web.player", "Play music on the listener page", "#cx-listener-web-player", "web player browser station queue listen orbit stream"),
    ("listener_web.direct_page", "Move visitors to the fast song path", "#cx-listener-web-direct-page", "redirect direct speed funnel"),
    ("fast_path.host", "Public host name of the fast song path", "#cx-fast-path-host", "duckdns dynamic dns domain", "empty"),
    ("fast_path.caddy_dir", "Caddy folder", "#cx-fast-path-caddy-dir", "fast song path certificates", "empty"),
    ("fast_path.local_port", "Caddy's port", "#cx-fast-path-local-port", "fast song path router mapping number"),
    ("", "Outside port of the fast song path", ("#lx-port", "#cx-fast-path-enabled"), "router forward 443 port mapping"))
_at("settings/alerts",
    ("alerts.enabled", "Phone alerts", "[data-f=\"enabled\"]", "notifications ntfy push messages notify quiet stop"),
    ("alerts.min_level", "Which problems alert you", "#al-min", "notifications level usual serious warnings notify",
     {"warn": "Every problem", "bad": "Only serious ones"}),
    ("alerts.repeat_hours", "Remind me every", "#al-rep", "notifications alerts repeat again nag", "hours"),
    ("alerts.checks", "Alerts for one check", (".al-name", "#al-min"), "notifications mute silence stop one backup disk discovery youtube plugin off"),
    ("config.health_services", "Other services to watch", "#al-w-name", "health check port monitor uptime lidarr add", "count"),
    ("", "Send a test alert", ("Send a test", "Phone alerts (ntfy)"), "notifications ntfy try phone"))
_at("settings/keys",
    ("keys.lidarr_url", "Lidarr address", "#kx-lidarr_url", "lidarr url albums download arr"),
    ("keys.lidarr_api_key", "Lidarr API key", "#kx-lidarr_api_key", "lidarr token albums arr"),
    ("keys.musicbrainz_contact", "MusicBrainz contact", "#kx-musicbrainz_contact", "email tags metadata", "secret"),
    ("keys.lastfm_api_key", "Last.fm API key", "#kx-lastfm_api_key", "lastfm last fm scrobble token"),
    ("keys.mal_client_id", "MyAnimeList Client ID", "#kx-mal_client_id", "mal anime openings token key"),
    ("keys.acoustid_key", "AcoustID key", "#kx-acoustid_key", "fingerprint recognise identify song shazam token"),
    ("keys.acoustid_user_key", "AcoustID user key", "#kx-acoustid_user_key", "fingerprint submit share token"),
    ("keys.ai_api_key", "Hosted AI key", "#kx-ai_api_key", "openai gemini openrouter api token model"),
    ("keys.freellm_key", "FreeLLMAPI key", "#kx-freellm_key", "free ai api token model"),
    ("keys.cloudflare_account_id", "Cloudflare account ID", "#kx-cloudflare_account_id", "cloud covers workers ai"),
    ("keys.cloudflare_ai_token", "Cloudflare Workers AI token", "#kx-cloudflare_ai_token", "cloud covers api key"),
    ("keys.backup_repository", "Backup location", "#kx-backup_repository", "off site cloud restic s3 backblaze destination"),
    ("keys.backup_password", "Backup password", "#kx-backup_password", "restic encryption restore"),
    ("keys.ntfy_url", "Phone alerts (ntfy) address", "#kx-ntfy_url", "notifications topic push"),
    ("keys.alert_webhook_url", "Alert webhook", "#kx-alert_webhook_url", "notifications discord slack url"),
    ("keys.heartbeat_url", "Check-in address", "#kx-heartbeat_url", "healthchecks uptime dead man heartbeat ping"))
_at("settings/sources",
    ("cookies.ytdlp_cookies", "YouTube sign-in", "#kc-ytdlp_cookies", "cookies private playlist age restricted login browser", "secret"),
    ("config.clean_tags", "Tidy the artist and title", "#ms-clean_tags", "clean tags youtube names official video"),
    ("sources.soundcloud", "SoundCloud", "#ms-soundcloud", "downloads source on off"),
    ("sources.soundcloud_allow_streams", "SoundCloud: take the stream", "#ms-soundcloud_allow_streams", "allow low quality streams download"),
    ("cookies.soundcloud_cookies", "SoundCloud sign-in", "#kc-soundcloud_cookies", "cookies login private go+", "secret"),
    ("sources.bandcamp", "Bandcamp", "#ms-bandcamp", "downloads source on off"),
    ("sources.bandcamp_allow_streams", "Bandcamp: take the stream", "#ms-bandcamp_allow_streams", "allow low quality streams 128"),
    ("sources.bandcamp_purchases", "Albums you bought on Bandcamp", "#ms-bandcamp_purchases", "purchases bought collection source"),
    ("sources.bandcamp_format", "Format of bought albums", "#ms-bandcamp_format", "bandcamp flac mp3 quality audio"),
    ("cookies.bandcamp_cookies", "Bandcamp sign-in", "#kc-bandcamp_cookies", "cookies login purchases bought", "secret"),
    ("sources.audio_format", "Audio format from SoundCloud and Bandcamp", "#ms-audio_format", "mp3 quality bitrate sound keep original", {"mp3": "MP3", "keep": "As the site has it"}),
    ("sources.auto_promote", "Add new songs to the library", "#ms-auto_promote", "promote automatic soundcloud bandcamp quarantine", {"off": "By hand", "matched": "Sure matches", "all": "Every song"}),
    ("sources.auto_promote_hours", "Hours a new song waits first", "#ms-auto_promote_hours", "promote quarantine soundcloud bandcamp", "hours"),
    ("sources.youtube_fallback", "Use YouTube when a song can't be played", "#ms-youtube_fallback", "fallback soundcloud bandcamp"),
    ("sources.musicbrainz_match", "Look songs up on MusicBrainz", "#ms-musicbrainz_match", "tags metadata album match"))
_at("settings/mixes",
    ("mixes.auto_genre_mixes", "Genre mixes for each person", "#mx-mixes-auto_genre_mixes", "daily mixes how many number playlists"),
    ("video_mixes.default", "Long YouTube mixes", "#mx-video_mixes-default", "one video many songs dj set", {"never": "Nowhere", "list": "YouTube mixes list", "mixed": "List and Daily mixes"}),
    ("taste.enabled", "Learn from what people play", "#mx-taste-enabled", "taste layer recommendations lately"),
    ("taste.rotation_playlist", "New in your rotation", "#mx-taste-rotation_playlist", "taste recent playlist"),
    ("taste.recommend_weight", "How close the picks stay", "#mx-taste-closeness", "familiar balanced adventurous taste weight recommendations radio variety", "taste"),
    ("sources.soundcloud_discovery", "Discovery looks on SoundCloud", "#mx-sources-soundcloud_discovery", "new songs recommendations related"),
    ("sources.bandcamp_discovery", "Discovery looks on Bandcamp", "#mx-sources-bandcamp_discovery", "new songs recommendations releases"),
    ("sources.discovery_youtube_mix", "Discovery looks on YouTube for SoundCloud and Bandcamp songs", "#mx-sources-discovery_youtube_mix", "new songs recommendations mix"),
    ("discovery.similar_artists", "Discovery asks for similar artists", "#mx-discovery-similar_artists", "new songs recommendations deezer"),
    ("discovery.listening_test", "Blind listening test", "#mx-discovery-listening_test", "youtube mix compare new songs experiment"),
    ("players.plugin_events", "Listen to the Navidrome plugin", "#mx-players-plugin_events", "count plays scrobble bridge skips"),
    ("players.nowplaying_poll", "Ask Navidrome what is playing", "#mx-players-nowplaying_poll", "count plays now playing scrobble phone app player"),
    ("players.player_label", "Name of the phone app", "#mx-players-player_label", "player label"))
_at("settings/updates",
    ("updates.check", "Check for updates", "#up-on", "new version upgrade github"),
    ("updates.channel", "Update channel", "[aria-label=\"Update channel\"]", "beta stable version early", {"stable": "Stable", "beta": "Beta"}),
    ("updates.auto", "Install updates by themselves", "#up-auto", "automatic upgrade version"),
    ("updates.window", "When updates install", "#up-window", "time hours night automatic upgrade"),
    ("updates.allow_minor", "Also minor updates", "#up-minor", "automatic upgrade version"),
    ("", "Check for an update now", "#up-check", "new version upgrade latest"))
_at("settings/startup",
    ("", "Start with this computer", ("#st-on", ".card"), "boot autostart sign in restart windows service"),
    ("", "Desktop and Start menu icon", ("#st-short", ".card"), "shortcut windows"))
_at("settings/server",
    ("config.timezone", "Time zone", "#tz-pick", "timezone clock hours day midnight region", "zone"),
    ("", "Configuration file", "#server-config-json", "config.json advanced json raw paths edit"))
_at("settings/navidrome",
    ("", "Navidrome plugin", ("#br-connect", "#sx-br"), "sonomill bridge connect instant mix plays skips"),
    ("", "Navidrome's other plugins", "#sx-op", "plugin add on extension ndp enable disable who for error permissions"),
    ("", "Open Navidrome", "#sx-nv-links", "website dashboard link accounts libraries players radio share transcoding missing files"),
    ("config.navidrome_address", "Navidrome's address", "#nv-address", "url link browser open wrong port", "empty"),
    ("", "Change Navidrome's settings", "#sx-nc", "jellyfin apps restart navidrome"),
    ("", "Downloads in apps", ("#nc-EnableDownloads", "#sx-nc"), "download offline save songs phone"),
    ("", "Share links on or off", ("#nc-EnableSharing", "#sx-nc"), "sharing public link without account expire days"),
    ("", "How often Navidrome looks for new songs", ("#nc-Scanner-Schedule", "#sx-nc"), "scan schedule folder rescan minutes hourly"),
    ("", "Forget songs whose file is gone", ("#nc-Scanner-PurgeMissing", "#sx-nc"), "purge missing deleted files plays likes"),
    ("", "Last.fm for sending plays", ("#nc-LastFM-ApiKey", "#sx-nc"), "scrobble api key secret lastfm listenbrainz"),
    ("", "Jellyfin apps", ("#nc-Jellyfin-Enabled", "#sx-nc"), "tv finamp quick connect code"),
    ("", "Anonymous usage numbers", ("#nc-EnableInsightsCollector", "#sx-nc"), "privacy telemetry insights tracking"),
    ("", "Navidrome's server settings", ("#nv-q", "#sx-nv-server"), "navidrome.toml configuration environment variables scan schedule"))
_at("settings/models",
    ("config.model_preset", "AI model preset", ("#sx-md-set", "Model preset"), "standard light models memory ram vram small", {"standard": "Standard", "light": "Light"}),
    ("", "AI services", "#sx-md-ai", "lm studio ollama hosted gemini openai openrouter freellm add key"),
    ("", "Which AI service goes first", "#sx-md-order", "order priority fallback hosted local per job"),
    ("sound_data.on", "Listen to my songs", ("#md-sound-on", "#sx-md-sound"), "sound data analyse similar songs clap embedding sounds alike"),
    ("assistant.enabled", "Ask box answers questions", "#mo-assistant-enabled", "ai question chat assistant switch"),
    ("assistant.wake", "Start the Ask box's model when needed", "#mo-assistant-wake", "ai question assistant lm studio open load"),
    ("assistant.model", "Ask box model", "#mo-assistant-model", "ai question chat assistant", "empty"),
    ("assistant.wake_idle_min", "Unload the Ask box's model after", "#mo-assistant-wake_idle_min", "ai assistant idle memory", "minutes"),
    ("config.cover_vision_model", "Cover review model", "#mo-cover_vision_model", "vision ai covers look check", "empty"),
    ("playlistbox.model", "Playlist box model", "#mo-playlist_box-model", "ai lm studio ollama"),
    ("playlistbox.model_url", "Playlist box model address", "#mo-playlist_box-model_url", "ai url lm studio ollama"),
    ("playlistbox.big_model", "Playlist box, bigger model", "#mo-playlist_box-big_model", "ai lm studio ollama worker laptop"),
    ("playlistbox.big_model_url", "Playlist box, address of the bigger model", "#mo-playlist_box-big_model_url", "ai url lm studio ollama worker laptop"))
# Appearance is saved in the browser (store.js prefs), so the page reads the value: "look.<name>"
_at("settings/config",
    ("look.theme", "Theme", "#ui-theme", "dark mode light mode night colour color look", {"system": "System", "light": "Light", "dark": "Dark"}),
    ("look.backdrop", "Wallpaper", "#bd", "background picture image video look", "set"),
    ("look.wallpaperPalette", "Match wallpaper colours", "#wallpaper-palette", "accent colors background tint"),
    ("look.textSize", "Text size", "#ui-text-size", "font bigger larger letters readable", {"normal": "Normal", "large": "Large"}),
    ("look.density", "Density", "#ui-density", "compact spacing tighter layout", {"comfortable": "Comfortable", "compact": "Compact"}),
    ("look.home", "Start page", "#ui-home", "home first page open landing",
     {"overview": "Home", "listening": "Listening", "library": "Library", "system": "System"}),
    ("look.overview", "Today sections", "Today sections", "home hide show cards needs you safety"),
    ("look.signal", "Status colour", "[data-sig]", "color green amber red monochrome", {"hue": "Colour", "mono": "Monochrome"}),
    ("look.glass", "Liquid glass", "#glass", "transparent blur frosted panels opacity"),
    ("look.refract", "Edge refraction", "[data-rf]", "glass lens bend slow"),
    ("look.glassLens", "Lens strength", "#glass-lens", "glass refraction bend"),
    ("look.glassReflection", "Reflection", "#glass-reflection", "glass highlight shine rim"))
_at("settings/setup",
    ("", "Get started", "#sg-title", "setup guide first run steps welcome wizard"))
_at("settings/access", ("", "About this dashboard", ".card", "version which device viewing from"))
_at("settings/modules", ("", "Data sources", "#mt", "panels modules load errors status fresh"))
_REQ = "song requests listeners"
_at("settings/people",
    ("requests.enabled", "Song requests", "#rq-requests-enabled", "ask for songs listeners switch"),
    ("requests.who", "Who can request songs", "#rq-requests-who", "approval approve admin trusted listeners",
     {"off": "Admins only", "approval": "Everyone, admin approves", "trusted": "Trusted skip approval"}),
    ("requests.per_day", "Requests a day per person", "#rq-requests-per_day", _REQ + " limit how many"),
    ("requests.per_week", "Requests a week per person", "#rq-requests-per_week", _REQ + " limit how many"),
    ("requests.bulk_per_day", "Album or top 10 requests a day", "#rq-requests-bulk_per_day", _REQ + " limit how many"),
    ("requests.per_hour_server", "Request downloads an hour", "#rq-requests-per_hour_server", _REQ + " limit whole server speed"),
    ("requests.storage_cap_gb", "Storage cap for requests", "#rq-requests-storage_cap_gb", _REQ + " space disk limit", "GB"),
    ("requests.max_minutes", "Longest song people can request", "#rq-requests-max_minutes", _REQ + " length limit", "minutes"),
    ("requests.youtube_music", "YouTube Music results in requests", "#rq-requests-youtube_music", _REQ + " search source"),
    ("requests.soundcloud", "SoundCloud results in requests", "#rq-requests-soundcloud", _REQ + " search source"),
    ("requests.albums", "Whole albums in requests", "#rq-requests-albums", _REQ + " musicbrainz"),
    ("requests.grow_enabled", "Nightly new songs", "#rq-requests-grow_enabled", _REQ + " grow library automatic"),
    ("requests.grow_per_night", "Nightly new songs per person", "#rq-requests-grow_per_night", _REQ + " grow library how many"),
    ("requests.grow_per_night_new", "Nightly new songs in somebody's first days", "#rq-requests-grow_per_night_new", _REQ + " grow new person how many"),
    ("requests.grow_needs_approval", "Nightly new songs wait for your OK", "#rq-requests-grow_needs_approval", _REQ + " grow approve approval"),
    ("requests.radar_enabled", "Release Radar", "#mx-requests-radar_enabled", "new songs releases artists playlist weekly automatic"),
    ("requests.radar_songs", "Songs in Release Radar", "#mx-requests-radar_songs", "release radar playlist length how many"),
    ("requests.radar_weeks", "Weeks a song stays in Release Radar", "#mx-requests-radar_weeks", "release radar how long new", "weeks"),
    ("requests.radar_per_night", "New Release Radar songs a night per person", "#mx-requests-radar_per_night", "release radar how many"),
    ("requests.radar_per_release", "Release Radar songs from one album", "#mx-requests-radar_per_release", "release radar album how many"),
    ("requests.radar_storage_gb", "Storage for Release Radar", "#mx-requests-radar_storage_gb", "release radar space disk limit", "GB"),
    ("requests.trusted", "People whose requests skip approval", "#rq-requests-trusted", _REQ + " trusted approve"),
    ("requests.banned", "People who can't request", "#rq-requests-banned", _REQ + " blocked users ban"),
    ("requests.blocked_terms", "Blocked words in requests", "#rq-requests-blocked_terms", _REQ + " filter ban explicit"),
    ("listener_dashboard.enabled", "My music page for listeners", "#rq-listener_dashboard-enabled", "home mixes you page listeners switch"),
    ("listener_dashboard.self_sources", "Listeners add their own playlists", "#rq-listener_dashboard-self_sources", "youtube playlist source"),
    ("listener_dashboard.max_sources", "Most playlists per listener", "#rq-listener_dashboard-max_sources", "limit how many"),
    ("listener_dashboard.playlist_files", "Listeners add playlists from a file", "#rq-listener_dashboard-playlist_files", "spotify csv import upload"),
    ("listener_dashboard.artist_photos", "Photos of artists", "#rq-listener_dashboard-artist_photos", "picture face avatar profile pfp image deezer youtube channel"),
    ("listener_dashboard.lookback", "Listeners look back at their month and year", "#rq-listener_dashboard-lookback", "wrapped replay recap year in review stats"),
    ("listener_dashboard.story", "The year as a story on top of Home", "#rq-listener_dashboard-story", "wrapped banner season december click through cards"),
    ("listener_dashboard.story_more", "A month, half a year and all time as a story", "#rq-listener_dashboard-story_more", "wrapped monthly half year all time click through cards"),
    ("listener_dashboard.story_from", "First day of the year's story", "#rq-listener_dashboard-story_from", "wrapped season start date december"),
    ("listener_dashboard.story_to", "Last day of the year's story", "#rq-listener_dashboard-story_to", "wrapped season end date december"),
    ("listener_dashboard.discovery_max_per_week", "Most Discovery songs a week", "#rq-listener_dashboard-discovery_max_per_week", "limit new songs listeners"),
    ("listener_dashboard.password_change", "Listeners change their own password", "#rq-listener_dashboard-password_change", "login security"),
    ("listener_dashboard.password_reset", "Listeners can ask for a password reset", "#rq-listener_dashboard-password_reset", "forgot password login"),
    ("listener_dashboard.password_min_length", "Shortest new password", "#rq-listener_dashboard-password_min_length", "length security characters listeners"),
    ("listener_dashboard.password_tries_per_10min", "Wrong current passwords allowed", "#rq-listener_dashboard-password_tries_per_10min", "attempts security listeners"),
    ("listener_dashboard.wallpaper_account", "Listeners keep their look on their account", "#rq-listener_dashboard-wallpaper_account", "wallpaper theme sync"),
    ("listener_dashboard.wallpaper_mb", "Wallpaper space per account", "#rq-listener_dashboard-wallpaper_mb", "upload size limit listeners", "MB"),
    ("listener_dashboard.taste_lastfm", "Listeners connect Last.fm", "#rq-listener_dashboard-taste_lastfm", "lastfm taste import"),
    ("listener_dashboard.taste_listenbrainz", "Listeners connect ListenBrainz", "#rq-listener_dashboard-taste_listenbrainz", "taste import scrobble"),
    ("listener_dashboard.taste_youtube", "Listeners upload their YouTube history", "#rq-listener_dashboard-taste_youtube", "google takeout taste import"),
    ("listener_dashboard.taste_spotify", "Listeners upload their Spotify history", "#rq-listener_dashboard-taste_spotify", "taste import data download"),
    ("listener_dashboard.taste_mal", "Listeners connect MyAnimeList", "#rq-listener_dashboard-taste_mal", "mal anime openings taste import"),
    ("listener_dashboard.taste_anilist", "Listeners connect AniList", "#rq-listener_dashboard-taste_anilist", "anilist anime openings taste import"),
    ("onboarding.enabled", "Welcome steps for new listeners", "#rq-onboarding-enabled", "onboarding first sign in taste starter"),
    ("onboarding.pool", "Starter Mix songs from", "#rq-onboarding-pool", "new listeners onboarding welcome", {"shared": "Whole server", "own": "Their own library"}),
    ("onboarding.previews", "Keep-or-skip songs", "#rq-onboarding-previews", "new listeners onboarding welcome try how many"),
    ("onboarding.starter_size", "Starter Mix size", "#rq-onboarding-starter_size", "new listeners onboarding welcome how many songs"),
    ("onboarding.popular_row", "Popular on this server", "#rq-onboarding-popular_row", "new listeners onboarding row"),
    ("users.new_listener_ramp", "Gentle start for new listeners", "[data-ramp]", "slow downloads first days"),
    ("users.multiuser", "Multi-user", "[data-mu]", "other listeners people switch everyone"),
    ("users.owner_pool_rule", "Keep my music separate", "[data-pool]", "private mixes smart lists only mine"),
    ("users.hide_listener_titles", "Hide listeners' song titles from admins", "[data-hide]", "privacy private names see"))
_at("listeners/collections", ("", "Shared collections", ("New listeners get it", "#sc-name", "Collections"), "share music folder family people who gets"))
_at("settings/security",
    ("admin_web.require_two_step", "Two-step sign-in for admins", "[data-two]", "2fa mfa two factor authenticator code totp security two step"),
    ("", "Turn off two-step for a lost phone", ("[data-two-off]", "#sx-two"), "2fa mfa two factor recovery locked out code"),
    ("admin_web.access", "Who can open the Admin tab", "[aria-label=\"Who can open the Admin tab\"]", "security admin outside block",
     {"any": "Admins, from anywhere", "tailnet": "Admins on Tailscale", "local": "Only this computer"}),
    ("admin_web.allow_ranges", "Always allowed addresses", "#cx-admin-web-allow-ranges", "ip range admin whitelist security"),
    ("listener_web.session_hours", "Stay signed in for", "#cx-listener-web-session-hours", "session logout login expires remember", "hours"),
    ("listener_web.keep_days", "Keep a device signed in", "#cx-listener-web-keep-days",
     "remember me stay logged in session own phone computer lost shared device sign out", "days"),
    ("listener_web.two_step_days", "Remember where a two-step code worked for", "#cx-listener-web-two-step-days",
     "2fa mfa two factor authenticator code every time familiar trusted device browser network ip address ask", "days"),
    ("listener_web.login_fails_per_10min", "Wrong passwords allowed", "#cx-listener-web-login-fails-per-10min", "login attempts lock brute force security tries"),
    ("listener_web.blocked_logins", "Logins that may never sign in", "#cx-listener-web-blocked-logins", "block ban user account security"),
    ("listener_web.trusted_proxies", "Trusted proxies", "#cx-listener-web-trusted-proxies", "reverse proxy caddy nginx forwarded"),
    ("", "Devices that can open the dashboard", ("[data-ip]", "#sx-dev", "#sx-chk"), "tailscale tailnet phone laptop allow security"),
    ("", "Security checklist", "#sx-chk", "safe check before sharing guests tailscale grant"))
_TAGS = "slowed sped up nightcore reverb tempo speed versions"
_at("library/tagging",
    ("config.tag_others", "Write tags into songs Sonomill didn't add", "[data-others]", "own files music genres replaygain edit metadata"),
    ("tempo_tags.enabled", "Tag slowed and sped-up versions", "[aria-label=\"Tag these versions\"]", _TAGS),
    ("tempo_tags.mixes", "Slowed and sped-up songs in daily mixes", "[aria-label=\"In daily mixes\"]", _TAGS, {"mixed": "Mixed in", "fewer": "Fewer", "none": "None"}),
    ("tempo_tags.fewer_share", "Fewer keeps up to", "#tt-share", _TAGS + " share percent", "share"),
    ("tempo_tags.own_mix", "A mix of its own for slowed and sped-up songs", "[name=\"own_mix\"]", _TAGS),
    ("tempo_tags.names", "Names of the slowed and sped-up tags", "#tt-n-slowed", _TAGS + " genre rename", "names"),
    ("tempo_tags.title_only", "Tag from the title alone", "[name=\"keep_unbacked\"]", _TAGS),
    ("tempo_tags.tiers", "Slower and faster groups", "[name=\"tiers\"]", _TAGS))
_at("settings/sources", ("", "Radio stations", ("#rs-q", "#sx-rs"), "internet radio stream web live add find fm"))
_at("settings/people", ("", "Share links", "#sx-sl", "sharing public link guest send song album expire"))
_at("settings/library",
    ("", "Look for new songs now", "#sx-ls-scan", "scan rescan refresh navidrome songs not showing update library"),
    ("", "Libraries", "#sx-ls-libs", "navidrome folders rename default new accounts"),
    ("", "Add a library", ("#ls-add-path", "#sx-ls-libs"), "navidrome folder second music another drive"))
_at("library/names", ("", "Tidy file names", "#tn-tpl", "rename files folders layout organise sort artist album"))
_at("library/health",
    ("", "File check", ".card", "broken untagged songs missing covers duplicates repair"),
    ("extras.better_copies", "Better copies by themselves", ("#bc-on", "#sx-bc"), "upgrade quality lossless flac replace youtube copy album lidarr swap bitrate"),
    ("better_copies.per_night", "Better copies a night", ("#bc-n", "#sx-bc"), "upgrade quality limit"),
    ("", "Missing files", "#sx-mf", "gone deleted songs navidrome remove greyed out unavailable"))
_at("library/follow",
    ("", "Follow an artist", "#fw-name", "following new releases albums discography"),
    ("config.lidarr_albums", "Get albums with Lidarr", ("[data-lidarr-switch]", "#fw-name"), "lidarr download arr switch"))
_at("library/tags", ("config.activity_tags", "Activity tags", ("#at-name", "Activity tags"), "gym study workout sleep mood labels playlist", "count"))
_at("library/playlist",
    ("playlistbox.enabled", "Playlist box", (".pb-offbtn", ".pb-off", "#pb-q"), "describe make a playlist ai prompt switch"),
    ("playlistbox.knowledge", "Playlist box: world knowledge", (".pb-know", "#pb-q"), "shows games names looked up web", {"wikipedia": "Wikipedia", "big_model": "Bigger model", "off": "Off"}),
    ("playlistbox.length", "Playlist box: number of songs", (".pb-n", "#pb-q"), "how many length"))
_at("system/machines", ("", "Restart Sonomill", "#sx-rst", "reboot stop turn off shut down power"),
    ("", "Laptop on or off", ("#sx-lap",), "worker wake sleep shut down second computer"))
_at("system/backups", ("", "See the last backup", "#sx-sono", "backup restore when size snapshots"),
    ("", "How to restore a backup", "#sx-restore", "recover disaster lost broken"))
_at("system/ask", ("", "Ask box", "#sx-ask", "ask ai question chat assistant server"))
_file(("sources.quarantine", "Folder where new songs wait", "quarantine incoming soundcloud bandcamp", "empty"),
      ("sources.promote_to", "Folder for songs added from SoundCloud and Bandcamp", "promote library", "empty"),
      ("sources.bandcampsync", "bandcampsync program", "bandcamp purchases tool", "empty"))


# ---- reading values ----------------------------------------------------------------------------------------------------
def _config():
    import sonopaths
    try:
        d = json.loads(sonopaths.CONFIG_FILE.read_text(encoding="utf-8-sig") or "{}")
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def example():
    """config.example.json: every key the configuration file knows, with what counts when it is missing."""
    try:
        return json.loads((sonomill.settings.app_folder() / "config.example.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _covers():
    from sonomill.covers import settings as S
    return S.load()


def _lyrics():
    from sonomill.lyrics import settings as S
    return S.load()


def _worker():
    from sonomill.worker import settings as S
    return S.load()


def _exposure(block):
    from sonomill.settings import exposure as X
    return {k.split(".", 1)[1]: v for k, v in X.load().items() if k.startswith(block + ".")}


def _alerts():
    from sonomill.ops import health_alerts as H
    s = H.settings()
    return {k: s.get(k) for k in ("enabled", "min_level", "repeat_hours", "checks")}


def _guard():
    from sonomill.ops import diskguard
    return diskguard.settings()


def _backup():
    from sonomill.ops import backup
    return backup.settings()


def _updates():
    import updatecheck
    return updatecheck.settings()


def _listener(block):
    from sonoweb import settings as S
    return {"requests": S.requests, "onboarding": S.onboarding, "listener_dashboard": S.dash}[block]()


def _keys():
    from sonomill.core import sonokeys
    return {k: bool(sonokeys.get(k)) for k in sonokeys.SERVICES}


def _tempo():
    from sonomill.audio import tempo_tags
    return tempo_tags.settings(_config())


def _box():
    from sonomill.mixes import playlistbox
    return playlistbox.settings(True)


def _users():
    from sonomill.core import users as U
    try:
        raw = json.loads(U.CONFIG.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raw = {}
    return {k: raw.get(k) is True for k in ("multiuser", "owner_pool_rule", "new_listener_ramp", "hide_listener_titles")}


def _sound():
    from sonomill.audio import sound_data            # 24 Dec 2026: comes with roadmap 85
    return {"on": bool(sound_data.status().get("on"))}


BLOCKS = {"covers": _covers, "lyrics": _lyrics, "worker": _worker, "alerts": _alerts, "guard": _guard, "backup": _backup,
          "updates": _updates, "keys": _keys, "tempo_tags": _tempo, "playlistbox": _box, "users": _users, "sound_data": _sound,
          **{b: (lambda b=b: _exposure(b)) for b in ("listener_web", "admin_web", "fast_path")},
          **{b: (lambda b=b: _listener(b)) for b in ("requests", "onboarding", "listener_dashboard")}}


# the configuration file's blocks that a module above reads under another name
ALIAS = {"cover_processing": "covers"}
# keys the file may hold that config.example.json doesn't show, with what counts when they are missing
MORE = {"config.tag_others": False, "config.lidarr_albums": False, "extras.better_copies": False, "better_copies.per_night": 10}


def _file_values():
    """"block.key" -> value for everything read straight from the configuration file; "config.key" for the top level."""
    cfg, out = _config(), dict(MORE)
    for src in (example(), cfg):
        for k, v in src.items():
            if k.startswith("_"):
                continue
            if isinstance(v, dict):
                out.update({"%s.%s" % (ALIAS.get(k, k), x): y for x, y in v.items() if not x.startswith("_")})
            else:
                out["config." + k] = v
    out["cookies.ytdlp_cookies"] = out.pop("config.ytdlp_cookies", "")
    for k in ("soundcloud_cookies", "bandcamp_cookies"):
        out["cookies." + k] = out.pop("sources." + k, "")
    out["keys.musicbrainz_contact"] = out.pop("sources.musicbrainz_contact", "")
    return out


def stored():
    """"block.key" -> the value in force, for every setting Sonomill stores (the ones in the browser aside). A part that
    can't be read is left out, so one broken file never hides the rest."""
    out = _file_values()
    for block, read in BLOCKS.items():
        try:
            for k, v in read().items():
                if isinstance(v, dict) and block in ("guard", "backup"):
                    out.update({"%s.%s.%s" % (block, k, x): y for x, y in v.items()})
                else:
                    out["%s.%s" % (block, k)] = v
        except Exception:
            continue
    return out


def words_for(v, show, key=""):
    """The value as the command bar says it, or "" when there is nothing short to say."""
    if key.startswith(("keys.", "cookies.")):
        return "Set" if v and v != "none" else "Not set"
    if isinstance(v, bool):
        return show[v] if isinstance(show, dict) and v in show else "On" if v else "Off"
    if isinstance(show, dict):
        return show.get(v, "") if isinstance(v, (str, int)) else ""
    if show == "pause":
        return "Paused" if v else "Not paused"
    if show == "taste":
        from sonomill.settings import mixes
        return {"own": "Your own numbers"}.get(mixes.closeness(), mixes.closeness().capitalize())
    if show == "any" and not v:
        return "Any time"
    if show == "zone" and not v:
        return "This computer's own"
    if show == "share":
        return "%d%%" % round(float(v or 0) * 100)
    if show == "names":
        return ", ".join(str(x) for x in v.values()) if isinstance(v, dict) else ""
    if isinstance(v, (list, tuple)):
        return ", ".join(PLACES.get(x, str(x)) for x in v) if key in ("covers.ai_also", "worker.fallback") and v else (str(len(v)) if v else "None")
    if isinstance(v, dict) or v is None:
        return ""
    if v == "":
        return "Not set"
    if isinstance(v, float) and v == int(v):
        v = int(v)
    unit = show if show in ("GB", "MB", "%", "°C", "seconds", "minutes", "hours", "days") else ""
    return "%s%s%s" % (v, "" if unit in ("%", "°C", "") else " ", unit)


def entries():
    """The list for the dashboard: name, words, where, how to land on it, and the value in force. A setting this version
    doesn't store is left out."""
    have, out = stored(), []
    for e in _ENTRIES:
        key = e["key"]
        if key and not key.startswith("look.") and key not in have:
            continue
        page, tab = e["at"].split("/")
        row = {"key": key, "name": e["name"], "page": page, "tab": tab, "find": e["find"], "words": e["words"], "value": ""}
        if key.startswith("look."):
            row["show"] = e["show"]
        elif key:
            row["value"] = words_for(have[key], e["show"], key)
        out.append(row)
    return out + _jobs()


DAY = dict(zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")))


def _when(j):
    if not j["enabled"]:
        return "Off"
    kind, v = j["kind"], str(j["value"])
    if kind == "weekly" and " " in v:
        days, at = v.split(" ", 1)
        return "%s at %s" % (", ".join(DAY.get(d, d) for d in days.split(",")), at)
    return {"daily": "Daily at %s", "every": "Every %s"}.get(kind, "%s") % v


def _jobs():
    """One entry for each scheduled job the Schedule page lists."""
    try:
        from sonomill.settings import schedule
        jobs = schedule.rows()
        import sonopaths
        windows = sonopaths.SCHEDULER == "windows" and not schedule.scheduler_running()      # its tasks have times of their own
    except Exception:
        return []
    return [{"key": "", "name": "When it runs: " + j["title"], "page": "settings", "tab": "schedule",
             "find": ['[data-job="%s"]' % j["name"], "Job times"], "words": "schedule time job night task cron switch off", "value": "Set in Windows" if windows else _when(j)} for j in jobs]
