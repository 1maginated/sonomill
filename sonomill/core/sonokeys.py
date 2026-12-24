r"""sonokeys (2 Dec 2026): the one place for the keys, contacts and logins Sonomill uses with outside services.

Every install brings its own. Nothing here defaults to anyone's personal key or address: an empty value means "not set", and
each feature that needs one says so and skips that step.

Where a value comes from (first match wins):
  1. an environment variable  SONO_<ID>          e.g. SONO_LASTFM_API_KEY, SONO_MUSICBRAINZ_CONTACT (Docker: put it in .env)
  2. dashboard\keys.secrets.json                 written by the dashboard's Settings > Services and keys (git-ignored,
                                                 never exported, never copied over by an upgrade; 0600 on Linux/macOS)
  3. an older key file next to the project       lastfm.key, freellm.key (installs from
                                                 before this file keep working; Settings shows "older key file")
  4. for the MusicBrainz contact only: config.json "sources" "musicbrainz_contact"

Secrets are never printed, logged or sent back to a browser in full: status() gives "set" plus at most the last 4 characters.
Standard library only, no side effects on import.
"""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import sonomill.core  # noqa: E402  (puts the app folder on the import path)
from sonomill.core.durable import replace_retry  # noqa: E402

_HERE = sonomill.core.app_folder()
PROJECT_URL = "https://github.com/1maginated/sonomill"     # the public project page: used in User-Agents when no contact is set
VERSION = "0.1"
MAX_LEN = 512
_LOCK = threading.Lock()


def _config_file():
    return Path(os.environ.get("SONO_CONFIG") or (_HERE / "dashboard" / "config.json"))


def store_file():
    """dashboard\\keys.secrets.json next to config.json (SONO_KEYS_FILE wins, for tests)."""
    return Path(os.environ.get("SONO_KEYS_FILE") or (_config_file().parent / "keys.secrets.json"))


def _nav():
    try:
        import sonopaths
        return Path(sonopaths.NAV)
    except Exception:
        return _HERE


# id -> what it is. kind: secret (masked) or contact (an e-mail or web address, partly shown). local_only: only the
# server's owner (this PC or their tailnet, never an admin through the listener page) sees or changes it.
SERVICES = {
    "musicbrainz_contact": {
        "label": "MusicBrainz contact", "kind": "contact",
        "what": "Your e-mail or web address. Sent in the User-Agent of every MusicBrainz, Cover Art Archive, LRCLIB and Wikipedia "
                "request, as those services ask, so they can reach you instead of blocking every Sonomill install.",
        "used_by": "Matching songs to MusicBrainz (extsources.py), album covers, lyrics, the playlist box",
        "get_url": "https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting#Provide_meaningful_User-Agent_strings",
        "get_hint": "No account needed. Use an address you read.",
        "placeholder": "you@example.com", "legacy": None},
    "lastfm_api_key": {
        "label": "Last.fm API key", "kind": "secret",
        "what": "Optional. Reads a listener's own Last.fm for their taste, and similar artists that Deezer doesn't know. Since "
                "1 December 2026 Last.fm only answers a key whose owner pays for Last.fm Pro. Nothing else needs it: ListenBrainz "
                "(taste) and Deezer (similar artists) are free and need no key.",
        "used_by": "You > Taste sources, weekly discovery", "get_url": "https://www.last.fm/api/account/create",
        "get_hint": "Needs Last.fm Pro. Create an API account on Last.fm and paste the API key (not the shared secret).",
        "placeholder": "32 letters and digits", "legacy": "lastfm.key"},
    "mal_client_id": {
        "label": "MyAnimeList Client ID", "kind": "secret",
        "what": "Lets listeners connect their public MyAnimeList anime list on the You page, so openings and endings of the shows "
                "they watch count toward their mixes and discovery. Sent only to MyAnimeList.",
        "used_by": "taste_sources.py", "get_url": "https://myanimelist.net/apiconfig",
        "get_hint": "Free. Create an API client on MyAnimeList (App Type: other) and paste its Client ID (not the secret).",
        "placeholder": "32 letters and digits", "legacy": None},
    # 18 Dec 2026 (roadmap 48e): recognise songs with missing tags by their sound
    "acoustid_key": {
        "label": "AcoustID key", "kind": "secret",
        "what": "Lets Sonomill recognise songs whose tags are missing or only say \"Track 01\" by their sound, and suggest "
                "the right artist, title and album. Only the audio fingerprint and the song's length are sent, to AcoustID.",
        "used_by": "sonomill/tags/soundid.py (needs fpcalc: Library > Recognise > Get it)", "get_url": "https://acoustid.org/new-application",
        "get_hint": "Free. Sign in on AcoustID, register an application and paste its API key.",
        "placeholder": "10 letters and digits", "legacy": None},
    # 22 Dec 2026: AcoustID wants the person's own key next to the application's from 1 January 2027 (acoustid.org/webservice)
    "acoustid_user_key": {
        "label": "AcoustID user key", "kind": "secret",
        "what": "Your own AcoustID key, next to the application key above. From 1 January 2027 AcoustID answers no lookup without it, so "
                "Library > Recognise needs both. Sent only to AcoustID.",
        "used_by": "sonomill/tags/soundid.py", "get_url": "https://acoustid.org/api-key",
        "get_hint": "Free. Sign in on AcoustID and copy the key on that page.",
        "placeholder": "10 letters and digits", "legacy": None},
    "ai_api_key": {
        "label": "Hosted AI key", "kind": "secret",
        "what": "For the hosted service in Settings > AI and Worker (Google AI Studio's OpenAI endpoint, OpenRouter, a paid OpenAI "
                "account ...). Sent only to that service's address. LM Studio and Ollama on your own machines need no key.",
        "used_by": "Genre tagging, playlist box, playlist names (curator.py)",
        "get_url": "", "get_hint": "From the provider's API keys page.", "placeholder": "sk-...", "legacy": None},
    "freellm_key": {
        "label": "FreeLLMAPI key", "kind": "secret", "local_only": True,
        "what": "Only if you run a FreeLLMAPI gateway on this PC (port 31415): cloud fallback models for playlist names.",
        "used_by": "curator.py", "get_url": "", "get_hint": "The key your FreeLLMAPI gateway prints.",
        "placeholder": "", "legacy": "freellm.key"},
    # 2 Dec 2026: backups (backup.py, docs/BACKUPS.md) and alerts (health_alerts.py, docs/HEALTH.md)
    "backup_repository": {
        "label": "Backup location", "kind": "secret",
        "what": "Where the nightly backup goes, as a restic repository: a folder (/backups, D:/SonomillBackups), "
                "rclone:<remote>:<folder> after `rclone config` (Google Drive, OneDrive, Dropbox ...), sftp:user@host:/path, "
                "s3:... or b2:... Empty = a folder on this computer, which does not survive a dead disk.",
        "used_by": "backup.py (the nightly backup job)", "get_url": "https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html",
        "get_hint": "Start with rclone: it walks you through signing in to a cloud drive.", "placeholder": "rclone:gdrive:sonomill",
        "legacy": None},
    "backup_password": {
        "label": "Backup password", "kind": "secret", "local_only": True,
        "what": "Encrypts the backup. Made on the first run; print it with `sonomill script backup.py password` and keep it off this machine. "
                "Change it only when restoring onto a new machine: a different password cannot open the existing backup.",
        "used_by": "backup.py", "get_url": "", "get_hint": "Made for you on the first backup.", "placeholder": "", "legacy": None},
    # 18 Dec 2026 (roadmap 58): cover AI through Cloudflare Workers AI on a PC with no graphics card
    "cloudflare_account_id": {
        "label": "Cloudflare account ID", "kind": "secret",
        "what": "Only for cover AI in the cloud (Settings > Covers > Where it runs > Cloud service). The ID shown on your "
                "Cloudflare dashboard; it goes with the token below.",
        "used_by": "sonomill/covers/cloud.py", "get_url": "https://developers.cloudflare.com/fundamentals/account/find-account-and-zone-ids/",
        "get_hint": "Cloudflare dashboard > Workers AI > Use REST API shows the account ID.", "placeholder": "32 letters and numbers",
        "legacy": None},
    "cloudflare_ai_token": {
        "label": "Cloudflare Workers AI token", "kind": "secret",
        "what": "A Cloudflare API token with Workers AI permission. Each cover's thumbnail and a fixed prompt go to Cloudflare; "
                "the free daily allowance covers about 70 covers, and Sonomill stops at the daily number you set.",
        "used_by": "sonomill/covers/cloud.py", "get_url": "https://developers.cloudflare.com/workers-ai/get-started/rest-api/",
        "get_hint": "Workers AI > Use REST API > Create a Workers AI API Token.", "placeholder": "40 letters, numbers, - and _",
        "legacy": None},
    "ntfy_url": {
        "label": "Phone alerts (ntfy)", "kind": "secret",
        "what": "An ntfy topic address, e.g. https://ntfy.sh/sonomill-<something only you know>. Install the free ntfy app, "
                "subscribe to the same topic, and Sonomill sends a push when a health check turns bad and when it recovers.",
        "used_by": "health_alerts.py", "get_url": "https://docs.ntfy.sh/subscribe/phone/",
        "get_hint": "Free, no account. Pick a long random topic name: anyone who knows it can read the alerts.",
        "placeholder": "https://ntfy.sh/sonomill-k3x9...", "legacy": None},
    "alert_webhook_url": {
        "label": "Alert webhook", "kind": "secret",
        "what": "Optional: the same alerts to a Discord or Slack incoming webhook, or any address that takes a JSON POST.",
        "used_by": "health_alerts.py", "get_url": "https://support.discord.com/hc/en-us/articles/228383668",
        "get_hint": "Discord: channel settings, Integrations, Webhooks.", "placeholder": "https://discord.com/api/webhooks/...",
        "legacy": None},
    "heartbeat_url": {
        "label": "Check-in address", "kind": "secret",
        "what": "Optional, and the only way to hear about a machine that is completely down: Sonomill calls this address every "
                "few minutes, and the service alerts you when the calls stop. healthchecks.io (free for 20 checks) or a "
                "push monitor in Uptime Kuma on another machine.",
        "used_by": "health_alerts.py", "get_url": "https://healthchecks.io/",
        "get_hint": "Create a check with period 10 minutes and grace 20 minutes, and paste its ping URL.",
        "placeholder": "https://hc-ping.com/<uuid>", "legacy": None},
    "lidarr_url": {
        "label": "Lidarr address", "kind": "secret",
        "what": "Optional, for people who already run Lidarr: where it answers, e.g. http://localhost:8686. With its API key "
                "below, Sonomill can hand an album to Lidarr to get instead of downloading it itself.",
        "used_by": "sonomill/ops/lidarr.py", "get_url": "https://wiki.servarr.com/lidarr",
        "get_hint": "The address you open Lidarr at in a browser, without anything after the port.",
        "placeholder": "http://localhost:8686", "legacy": None},
    "lidarr_api_key": {
        "label": "Lidarr API key", "kind": "secret",
        "what": "Lidarr's own key. It only goes to the Lidarr address above.",
        "used_by": "sonomill/ops/lidarr.py", "get_url": "https://wiki.servarr.com/lidarr/settings#security",
        "get_hint": "Lidarr > Settings > General > Security > API Key.", "placeholder": "32 letters and numbers",
        "legacy": None},
}

# Logins kept as files (cookies). Their paths live in config.json; they are full logins, so only the owner changes them.
COOKIE_SETTINGS = {
    "ytdlp_cookies": {"label": "YouTube cookies", "path": ("ytdlp_cookies",),
                      "what": "A browser name (firefox, chrome, edge ...) or a cookies.txt file, for private playlists, age-restricted "
                              "videos, and when YouTube asks to \"confirm you're not a bot\". Empty = no cookies (Docker: a "
                              "cookies.txt in the home folder). A cookie is a full login to that account, and YouTube may restrict "
                              "an account used for downloading, so don't use your main one.",
                      "get_url": "https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp"},
    "soundcloud_cookies": {"label": "SoundCloud cookies", "path": ("sources", "soundcloud_cookies"),
                           "what": "Optional cookies.txt for SoundCloud (Go+ or private links you can play).",
                           "get_url": "https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp"},
    "bandcamp_cookies": {"label": "Bandcamp cookies", "path": ("sources", "bandcamp_cookies"),
                         "what": "bandcampsync's cookies.txt, only for downloading albums you bought (sources.bandcamp_purchases).",
                         "get_url": "https://github.com/meeb/bandcampsync#usage"},
}

# 19 Dec 2026 (roadmap 61, owner's notes: "it should only be green if Sonomill can ping the service"). Rows that only work
# together share one test (sonomill/settings/keytest.py), and a test result counts only for the values it was made with.
TEST_GROUPS = {"cloudflare_account_id": ("cloudflare_account_id", "cloudflare_ai_token"),
               "cloudflare_ai_token": ("cloudflare_account_id", "cloudflare_ai_token"),
               "backup_repository": ("backup_repository", "backup_password"),
               "backup_password": ("backup_repository", "backup_password"),
               "lidarr_url": ("lidarr_url", "lidarr_api_key"), "lidarr_api_key": ("lidarr_url", "lidarr_api_key")}
# The shapes services really use, so a wrong paste (an app name for a Client ID, the shared secret's label ...) is caught
# before it is saved. Only shapes the service documents; anything else is left to the Test.
_HEX32 = re.compile(r"^[0-9A-Fa-f]{32}$")
SHAPES = {
    "lastfm_api_key": (_HEX32, "A Last.fm API key is 32 characters, only digits and the letters a to f. Copy the API key from "
                               "your Last.fm API account page (not the shared secret)."),
    "mal_client_id": (_HEX32, "A MyAnimeList Client ID is 32 characters, only digits and the letters a to f. The name you gave "
                              "the app is not it: open myanimelist.net/apiconfig, edit your app and copy its Client ID."),
    "cloudflare_account_id": (_HEX32, "A Cloudflare account ID is 32 characters, only digits and the letters a to f."),
    "lidarr_api_key": (_HEX32, "A Lidarr API key is 32 characters, only digits and the letters a to f (Lidarr > Settings > "
                               "General > Security)."),
    "ntfy_url": (re.compile(r"^https?://[^\s/]+/[^\s]+$"), "Use the whole topic address, like https://ntfy.sh/your-topic."),
    "alert_webhook_url": (re.compile(r"^https?://\S+$"), "Use the whole webhook address, starting with https://."),
    "heartbeat_url": (re.compile(r"^https?://\S+$"), "Use the whole ping address, starting with https://."),
    "lidarr_url": (re.compile(r"^https?://[^\s/]+(:\d+)?/?$"), "Use the address Lidarr opens at, like http://localhost:8686."),
}

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_CONTACT = re.compile(r"^(?:[^\s@()]{1,64}@[^\s@()]{1,190}\.[A-Za-z]{2,}|https?://[^\s()]{3,200})$")


# ---- reading --------------------------------------------------------------------------------------------------------
def _read_store():
    try:
        with open(store_file(), encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _legacy(name):
    fn = SERVICES.get(name, {}).get("legacy")
    if not fn:
        return ""
    try:
        return (_nav() / fn).read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def _config_contact():
    try:
        with open(_config_file(), encoding="utf-8-sig") as f:
            v = ((json.load(f).get("sources") or {}).get("musicbrainz_contact") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""
    return "" if v.lower() in ("no-contact", "none") else v


def lookup(name):
    """(value, source) for one service id; ("", "") when not set. source: env | settings | older key file | config.json."""
    if name not in SERVICES:
        raise KeyError(name)
    v = (os.environ.get("SONO_" + name.upper()) or "").strip()
    if v:
        return v, "env"
    v = str(_read_store().get(name) or "").strip()
    if v:
        return v, "settings"
    v = _legacy(name)
    if v:
        return v, "older key file"
    if name == "musicbrainz_contact":
        v = _config_contact()
        if v:
            return v, "config.json"
    return "", ""


def is_set(name):
    """True when the service id has a value, without handing the value out (21 Dec 2026: Get started's backups step)."""
    return bool(lookup(name)[0])


def get(name):
    """The value for one service id, or "" when the installer has not set one."""
    return lookup(name)[0]


def user_agent(part=""):
    """The User-Agent for MusicBrainz, Cover Art Archive, LRCLIB, Wikipedia and the like:
    "Sonomill/0.1 ( you@example.com )", or the project page when this install has no contact yet."""
    contact = _CTRL.sub("", get("musicbrainz_contact")).replace("(", "").replace(")", "")[:200] or PROJECT_URL
    return "Sonomill%s/%s ( %s )" % (("-" + part) if part else "", VERSION, contact)


def llm_headers(url):
    """{"Authorization": "Bearer <key>"} for a call to the hosted AI service, else {}. The key goes only to that service's own
    address (Settings > AI models, sonomill.models.services; built from ai_backend "openai" / ai_url on installs that never
    changed the list), never to LM Studio or Ollama on any machine, or anywhere else. 21 Dec 2026 (roadmap 63): before,
    it went to whatever ai_backend pointed at, which with LM Studio meant this PC's LM Studio, which needs none."""
    if not get("ai_api_key"):
        return {}
    try:
        from sonomill.models import services
        return services.headers("hosted", url)
    except Exception:
        return {}


# ---- showing --------------------------------------------------------------------------------------------------------
def mask(name, value):
    if not value:
        return ""
    if SERVICES[name]["kind"] == "contact":
        if "@" in value:
            user, _, dom = value.partition("@")
            return user[:1] + "•••@" + dom
        return value if len(value) <= 40 else value[:37] + "..."
    return ("•••• " + value[-4:]) if len(value) >= 16 else "set"


def status(include_local=True):
    """One row per service for the Settings page. Never contains a full secret."""
    rows = []
    for name, s in SERVICES.items():
        if s.get("local_only") and not include_local:
            continue
        v, src = lookup(name)
        rows.append({"id": name, "label": s["label"], "kind": s["kind"], "what": s["what"], "used_by": s["used_by"],
                     "get_url": s["get_url"], "get_hint": s["get_hint"], "placeholder": s["placeholder"],
                     "local_only": bool(s.get("local_only")), "set": bool(v), "source": src, "shown": mask(name, v),
                     "env": "SONO_" + name.upper(), "editable": src != "env", "test": last_test(name) if v else None})
    return rows


# ---- tests (roadmap 61) ------------------------------------------------------------------------------------------------
def _sig(name):
    """A short fingerprint of the values a test of this row uses, so a result stops counting once any of them changes.
    Kept only in the private store, next to the values themselves."""
    vals = "\0".join(get(n) for n in TEST_GROUPS.get(name, (name,)))
    return hashlib.sha256(vals.encode("utf-8")).hexdigest()[:16]


def record_test(name, ok, why, at=None):
    """Save a test result for this row (and the rows tested with it). ok: True, False, or None when it could not be tried."""
    if name not in SERVICES:
        raise KeyError(name)
    res = {"ok": ok, "why": str(why or "")[:300], "at": int(at if at is not None else time.time()), "sig": _sig(name)}
    with _LOCK:
        d = _read_store()
        tests = d.setdefault("_tests", {})
        for n in TEST_GROUPS.get(name, (name,)):
            tests[n] = res
        _write_store(d)
    return {k: v for k, v in res.items() if k != "sig"}


def last_test(name):
    """{"ok", "why", "at"} of the newest test made with today's values, else None."""
    t = (_read_store().get("_tests") or {}).get(name)
    if not isinstance(t, dict) or t.get("sig") != _sig(name):
        return None
    return {"ok": t.get("ok"), "why": t.get("why") or "", "at": t.get("at")}


# ---- writing --------------------------------------------------------------------------------------------------------
def validate(name, value):
    """Cleaned value or ValueError with a sentence the page can show."""
    if name not in SERVICES:
        raise ValueError("Unknown service.")
    v = str(value if value is not None else "").strip()
    if not v:
        raise ValueError("Paste a value first, or use Remove.")
    if len(v) > MAX_LEN or _CTRL.search(v):
        raise ValueError("That does not look like a key: it is too long or has line breaks in it.")
    if SERVICES[name]["kind"] == "contact" and not _CONTACT.match(v):
        raise ValueError("Use an e-mail address (you@example.com) or a web address that starts with https://.")
    if SERVICES[name]["kind"] == "secret" and " " in v and name != "backup_repository":     # a folder may have a space in it
        raise ValueError("Keys have no spaces. Check that only the key was copied.")
    shape = SHAPES.get(name)
    if shape and not shape[0].match(v):
        raise ValueError(shape[1])
    return v


def _write_store(d):
    f = store_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    data = json.dumps(d, indent=2, ensure_ascii=False).encode("utf-8")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    try:
        os.chmod(str(tmp), 0o600)
    except OSError:
        pass
    replace_retry(str(tmp), str(f))


def set_value(name, value):
    v = validate(name, value)
    with _LOCK:
        d = _read_store()
        d[name] = v
        d.setdefault("_updated", {})[name] = int(time.time())
        d["_note"] = "Sonomill keys and contacts (Settings > Services and keys). Private: never commit or share this file."
        _write_store(d)
    return v


def updated():
    """{name: unix time} of the last save or removal here, for "was it tested since?" questions."""
    d = _read_store().get("_updated")
    return d if isinstance(d, dict) else {}


def clear(name):
    """Remove the value saved in Settings. An env var or an older key file still applies; status() says so."""
    if name not in SERVICES:
        raise ValueError("Unknown service.")
    with _LOCK:
        d = _read_store()
        d.pop(name, None)
        d.setdefault("_updated", {})[name] = int(time.time())
        _write_store(d)


if __name__ == "__main__":
    for r in status():
        print("%-20s %-4s %-15s %s" % (r["id"], "set" if r["set"] else "-", r["source"] or "", r["shown"]))
    print("User-Agent:", user_agent())
