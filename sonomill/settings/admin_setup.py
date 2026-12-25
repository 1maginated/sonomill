r"""sonomill/settings/admin_setup.py, was admin_setup.py (15 Dec 2026, roadmap 44a): the checks behind the admin's Get started guide.

The plan is docs/designs/admin-onboarding.md. Each step has a check that runs by itself; the guide only shows the result and
links the screen that already does the step. Standard library only.

    facts()            reads this install once: Owner's link, the scripts' login, the music folder, the main playlist,
                       songs on disk, how Sonomill starts, backups, alerts, the MusicBrainz contact, plays from a phone. Any read that fails
                       gives None ("can't tell"), never an exception.
    evaluate(f, st)    pure: the steps with done / todo / skipped / unknown and one plain line each.
    summary(steps)     pure: how many required steps are done, the next one, and whether setup is done.
    is_new(f, st)      pure: should the guide open by itself? Only on a new install (the listener setup's rule: an
                       existing install is never pushed into it, and anything unclear counts as not new).
    read_state() / change(action, step)
                       the guide's own state in <home>\admin-setup.json, shared by every admin (owner's pick, 15 Dec):
                       {"skipped": [...], "later": t, "hidden": t, "kept_password": t, "alert_seen": t, "done_at": t}.

Owner's picks on 15 Dec: backups are recommended with a clear same-disk warning, not required; one shared state.
"""
import sonomill.settings  # noqa: F401,E402  (puts the app folder on the import path)
import json
import os
import shutil
import time
from pathlib import Path

import sonopaths
from sonomill.core import sonokeys
from sonomill.core.durable import replace_retry  # noqa: E402

STATE_FILE = Path(os.environ.get("SONO_ADMIN_SETUP") or (sonopaths.NAV / "admin-setup.json"))
AUDIO = (".mp3", ".m4a", ".opus", ".ogg", ".flac", ".webm", ".aac", ".wav")
REQUIRED, RECOMMENDED, LATER = "required", "recommended", "later"

# id, kind, title, why (one plain sentence), where (the dashboard route that already does it, "" = docs only)
STEPS = [
    ("me", REQUIRED, "This is me",
     "Sonomill needs to know which Navidrome account is yours, and a login its own jobs can use.", "listeners/people"),
    ("music", REQUIRED, "Music folder",
     "Sonomill puts songs here and Navidrome plays them from here, so both must use the same folder.", "settings/storage"),
    ("playlist", REQUIRED, "Your first playlist",
     "This is the playlist Sonomill keeps in sync with your library.", "listeners/people"),
    ("sync", REQUIRED, "First sync",
     "The first sync downloads your playlist. After that it runs by itself every few minutes.", "settings/schedule"),
    ("startup", RECOMMENDED, "Start with this PC",
     "Sonomill starts again by itself after a restart or a power cut, so syncs and mixes keep running.",
     "settings/startup"),
    ("backups", RECOMMENDED, "Backups",
     "A nightly backup keeps your settings, play history and Navidrome's database safe. Best on another disk.",
     "settings/storage"),
    ("alerts", RECOMMENDED, "Phone alerts",
     "Sonomill tells your phone when something breaks, so you hear about it before your listeners do.", "settings/alerts"),
    ("contact", RECOMMENDED, "MusicBrainz contact",
     "The tag services ask every app for a contact e-mail; without one they may slow Sonomill down.", "settings/keys"),
    ("phone", RECOMMENDED, "Your phone",
     "Add the server to a Subsonic app and turn on \"report plays\", so Sonomill learns from what you play.",
     "settings/connect"),
    # 23 Dec 2026 (roadmap 81; the owner: make browser listens easy to find on a fresh install)
    ("browser", RECOMMENDED, "Songs you play on YouTube",
     "Play music on YouTube on a computer? A free browser add-on tells Sonomill, so those songs shape your mixes too. The steps "
     "are on your listener page under You, and everyone you invite has them on theirs.", "listeners/people"),
    # 25 Dec 2026 (roadmap 82; the owner: off by default, but known to people installing it)
    ("radar", RECOMMENDED, "Release Radar",
     "Optional: a playlist for each listener of new songs by the artists they play, filled every night. It downloads songs, up "
     "to 3 GB for everybody together unless you change that. Songs nobody keeps leave after 4 weeks and are deleted later.",
     "settings/mixes"),
    ("own_songs", RECOMMENDED, "Songs you already have",
     "If your music folder already holds songs, choose whether Sonomill may write tags into them. Off leaves them as they "
     "are, and is the default.", "library/tagging"),
    ("tidy_names", RECOMMENDED, "Tidy file names",
     "Optional, for the songs you brought: Sonomill can rename and sort them from their tags. You see a preview first, "
     "nothing changes until you press Rename, and Undo puts every name back.", "library/names"),
    ("reach", LATER, "Listen away from home", "Pick a safe way for phones to reach Sonomill outside your home.",
     "settings/connect"),
    ("ai", LATER, "AI extras", ("Genre tags, the playlist box, the Ask box and covers, on this PC, on a second computer or "
                                "with a hosted key. Nothing leaves your machines unless you add a hosted service."), "settings/models"),
    ("worker", LATER, "A second computer", "Let a laptop or desktop do the AI work when it is idle.", "settings/worker"),
    ("updates", LATER, "Updates", "Stable is the default. Beta gets every change first.", "settings/updates"),
    ("listeners", LATER, "Invite listeners", "Give friends and family their own library and mixes.", "listeners/add"),
    # 21 Dec 2026 (roadmap 65, finding A2): Lidarr (54) needs an address and a key, so it is offered here rather than found
    ("lidarr", LATER, "Get albums with Lidarr",
     "If you already run Lidarr, Sonomill can hand it the new albums of artists you follow. Add its address and API key in "
     "Services and keys, then switch it on here.", "library/follow"),
    # 21 Dec 2026 (roadmap 51 step 2): the Sonomill Bridge plugin, put into Navidrome and connected with one button
    ("bridge", LATER, "Every player's plays",
     "Put the Sonomill plugin into Navidrome, so plays and skips from every app reach Sonomill, not only the phone app "
     "that reports them.", "settings/navidrome"),
]
KINDS = {s[0]: s[1] for s in STEPS}
# Required steps that _kind() makes optional on some installs (roadmap 65 A1): they can be skipped, and a skip only counts
# while the step is optional there.
SOMETIMES_OPTIONAL = ("playlist",)
ACTIONS = ("skip", "unskip", "later", "hide", "show", "kept_password", "alert_seen")


# ---- reading the install ---------------------------------------------------------------------------------------------
def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _has_audio(root, limit=1):
    """True once `limit` audio files are found under root (stops early: a big library is not walked)."""
    n = 0
    for _dir, dirs, files in os.walk(str(root)):
        dirs[:] = [d for d in dirs if not d.startswith((".", "_"))]
        n += sum(1 for f in files if f.lower().endswith(AUDIO))
        if n >= limit:
            return True
    return False


OWN_CAP = 1000


def _own_songs(root, cap=OWN_CAP):
    """Audio files in the music folder outside Sonomill's own folders (roadmap 48c), counted up to cap."""
    from sonomill.tags import ownership
    mine, n = ownership.folders(), 0
    for top in Path(root).iterdir():
        if top.is_file():
            n += top.name.lower().endswith(AUDIO)
        elif top.is_dir() and top.name.lower() not in mine and not top.name.startswith("."):
            for _dir, dirs, files in os.walk(str(top)):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                n += sum(1 for x in files if x.lower().endswith(AUDIO))
                if n >= cap:
                    return cap
    return min(n, cap)


def _sono_songs(root):
    """True when Sonomill's own folders in the music folder hold a song (roadmap 65 A1): songs the admin brought with them
    don't make an install "not new"."""
    from sonomill.tags import ownership
    mine = ownership.folders()
    return any(top.is_dir() and top.name.lower() in mine and _has_audio(top) for top in Path(root).iterdir())


def _tag_others():
    """(chosen, on) for Library > Overview's switch "Write tags into songs Sonomill didn't add"."""
    from sonomill.tags import ownership
    return ownership.KEY in ownership._read(ownership._config_file()), ownership.write_others()


def _renamed():
    """Songs moved by renames that weren't undone (roadmap 48g step 4): 0 when Tidy names was never used."""
    from sonomill.ops import rename_apply
    n = 0
    for f in rename_apply.undo_files(sonopaths.DIGEST):
        rec = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(rec, dict) and rec.get("status") == "done":
            n += int(rec.get("moved") or 0)
    return n


def _device(path):
    """st_dev of the path, or of its nearest existing parent (a backup folder may not exist before the first run)."""
    p = Path(path)
    for q in [p] + list(p.parents):
        try:
            return os.stat(str(q)).st_dev
        except OSError:
            continue
    return None


def _linked(nd_id):
    nd_id = str(nd_id or "").strip()
    return bool(nd_id) and not nd_id.upper().startswith("PASTE")


def _owner_plays():
    from sonomill.core import users
    d = json.loads((Path(str(users.state_dir(users.OWNER_UID))) / "digest.json").read_text(encoding="utf-8-sig"))
    return int(((d.get("history") or {}).get("plays")) or 0)


def _sync_problem():
    """21 Dec 2026 (onboarding testing, 2): why the last library-sync failed, from its log, while its last run failed. Get
    started used to say only "No songs downloaded yet" while every sync stopped at an unreadable playlist."""
    st = json.loads((sonopaths.DIGEST / "scheduler-status.json").read_text(encoding="utf-8"))
    job = (st.get("jobs") or {}).get("library-sync") or {}
    if job.get("last_exit") in (None, 0):
        return ""
    lines = (sonopaths.MUSIC / "sync.log").read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
    for line in reversed(lines):
        if "Could not read playlist" in line:
            return line.split("  ", 1)[-1].strip()[:240]
    return ""


SYNC_ALIVE_S = 700      # a run is stopped after 600 s, so an older "downloading" is a run that was cut off


def _sync_now():
    """22 Dec 2026 (from the fresh-install test): what the last sync did, from sync.py's own note, and whether YouTube holds
    downloads back. Two failed downloads used to show as "No songs downloaded yet"."""
    from sonomill.fetch import sync, ytwait
    d = sync.last_status()
    return {"busy": d.get("state") in ("reading", "downloading") and time.time() - float(d.get("t") or 0) < SYNC_ALIVE_S,
            "state": d.get("state") or "", "total": int(d.get("total") or 0), "ok": int(d.get("ok") or 0),
            "failed": int(d.get("failed") or 0), "given_up": int(d.get("given_up") or 0),
            "error": plain_download_error(d.get("error")), "youtube": ytwait.words()}


def _synced():
    """True once the sync itself brought a song: archive.txt has a line for each. 23 Dec 2026 (fresh-install test): one MP3
    copied in by hand finished "First sync" while every download failed."""
    from sonomill.fetch import sources
    return bool(sources._have())


def plain_download_error(err):
    """yt-dlp's last words about a song as one plain sentence, "" for none."""
    e = " ".join(str(err or "").replace("ERROR:", "").split())
    low = e.lower()
    if not e or "not a bot" in low or low.startswith("waiting:"):
        return ""                                  # ytwait.words() says it better
    if "ffmpeg" in low or "ffprobe" in low:
        return "ffmpeg isn't installed, or this window opened before it was. Install it, then start Sonomill again."
    if low == "filenotfounderror":
        return "yt-dlp, the program that downloads, isn't installed."
    if low == "timeoutexpired":
        return "It took too long. A slow connection does this."
    if "age" in low and "sign in" in low:
        return "YouTube wants a signed-in account for it (age-restricted)."
    if any(w in low for w in ("getaddrinfo", "timed out", "unable to connect", "connection refused", "name resolution")):
        return "YouTube couldn't be reached. Check this computer's internet connection."
    return e.split(" | ")[0][:200]


def _cookie_note():
    """The browser-cookie note sources.py leaves when it had to read without cookies (only from the last two days)."""
    d = json.loads((sonopaths.MUSIC / "cookies-status.json").read_text(encoding="utf-8"))
    if time.time() - float(d.get("t") or 0) > 2 * 86400:
        return ""
    return str(d.get("setting") or "your browser")


def _phone_seen():
    p = sonopaths.DIGEST / "nowplaying-api.jsonl"
    return (p.is_file() and p.stat().st_size > 0) or (_try(_owner_plays, 0) or 0) > 0


def _browser_seen():
    p = sonopaths.DIGEST / "youtube-listens.jsonl"
    return p.is_file() and p.stat().st_size > 0


def _backup_facts():
    from sonomill.ops import backup
    repo, local = backup.repository()
    st = backup.read_status() or {}
    same = None
    if local:
        a, b = _device(repo), _device(sonopaths.LIB)
        same = (a == b) if a is not None and b is not None else None
    here = st.get("repository") in (None, backup.mask_repo(repo))      # a backup in the folder used before doesn't count
    return {"backup_local": local, "backup_same_disk": same, "backup_ok": bool(st.get("ok")) and not st.get("off") and here,
            "backup_off": bool(st.get("off")) or not backup.settings().get("enabled", True),
            "restic": bool(_try(backup.restic_bin)), "backup_key_ready": bool(_try(lambda: sonokeys.is_set("backup_password")))}


def _restic_offer():
    from sonomill.ops import resticget
    return resticget.status()


def _alerts_set():
    from sonomill.ops import health_alerts
    t = health_alerts.targets()
    return bool(t.get("ntfy") or t.get("webhook"))


def _alerts_tested():
    """True once a message went out to the address saved now: a test or an alert sent before the last change to it doesn't
    count (22 Dec 2026: Get started offered "I got the test" before there was a topic)."""
    from sonomill.ops import health_alerts
    t, sent = health_alerts.targets(), health_alerts.delivery()
    changed = sonokeys.updated()
    return any(t.get(k) and (sent.get(k) or {}).get("ok_at") and sent[k]["ok_at"] >= (changed.get(key) or 0)
               for k, key in (("ntfy", "ntfy_url"), ("webhook", "alert_webhook_url")))


def _alerts_failing():
    from sonomill.ops import health_alerts
    return [k for k, _a, _w in health_alerts.failing() if k != "heartbeat"]


def _stop_gb():
    from sonomill.ops import diskguard
    return float(((diskguard.settings() or {}).get("library") or {}).get("stop") or 10)


def _startup():
    """sonomill/ops/startup.py's answer: how Sonomill starts here, and whether it starts by itself (roadmap 64)."""
    from sonomill.ops import startup
    return startup.status(sonopaths.NAV)


def _any_playlist(users):
    """True when any of the owner's playlists has a saved link. 21 Dec 2026 (onboarding testing, B): any playlist completes
    the step, not only the one Sonomill used to call "main" ("a playlist is a playlist", the owner)."""
    links = users.secret(users.OWNER_UID, "sources") or {}
    return any(links.get(s.get("id")) for s in users.owner().get("sources") or [])


def _radar_on():
    from sonomill.settings import mixes
    return bool(mixes.SETTINGS.values()["requests.radar_enabled"])


def facts():
    """One read of this install. Every value can be None: that check then shows "can't tell" instead of failing."""
    from sonomill.core import users
    f = {}
    owner = _try(users.owner, {}) or {}
    f["owner_linked"] = _linked(owner.get("nd_user_id")) if owner else None
    f["scripts_login"] = any((sonopaths.NAV / n).is_file() for n in ("navidrome-login.key", "navidrome-service.key"))
    lib = sonopaths.LIB
    f["music_exists"] = lib.is_dir()
    f["music_writable"] = bool(f["music_exists"] and os.access(str(lib), os.W_OK))
    f["music_free_gb"] = _try(lambda: round(shutil.disk_usage(str(lib)).free / 1e9, 1)) if f["music_exists"] else None
    f["music_stop_gb"] = _try(_stop_gb, 10.0)
    f["playlist_link"] = _try(lambda: _any_playlist(users))
    f["songs"] = _try(lambda: _has_audio(lib)) if f["music_exists"] else False
    f["sono_songs"] = _try(lambda: _sono_songs(lib)) if f["music_exists"] else False
    f["sync_problem"] = _try(_sync_problem, "")
    f["sync"] = _try(_sync_now, {}) or {}
    f["synced"] = _try(_synced)
    f["cookie_note"] = _try(_cookie_note, "")
    f.update(_try(_backup_facts, {}) or {})
    f["alerts"] = _try(_alerts_set)
    f["alerts_tested"] = _try(_alerts_tested, True)
    f["alerts_failing"] = _try(_alerts_failing, [])
    f["contact"] = _try(lambda: bool(sonokeys.get("musicbrainz_contact")))
    f["phone"] = _try(_phone_seen)
    f["browser"] = _try(_browser_seen)
    f["radar"] = _try(_radar_on)
    f["own_songs"] = _try(lambda: _own_songs(lib)) if f["music_exists"] else 0
    f["tag_others_chosen"], f["tag_others"] = _try(_tag_others, (None, None))
    f["renamed"] = _try(_renamed)
    f["startup"] = _try(_startup)
    return f


# ---- pure parts ------------------------------------------------------------------------------------------------------
def _kind(sid, f):
    """A step's kind for this install. Roadmap 65 A1 (20 Dec 2026): with songs of their own already in the music folder and no
    playlist link, the playlist is optional, so an admin who only brought a library can finish setup."""
    if sid == "playlist" and (f or {}).get("own_songs") and not (f or {}).get("playlist_link"):
        return RECOMMENDED
    return KINDS[sid]


def _step(sid, status, text, kind=None):
    kind = kind or KINDS[sid]
    meta = next(s for s in STEPS if s[0] == sid)
    return {"id": sid, "kind": kind, "title": meta[2], "why": meta[3], "where": meta[4], "status": status, "text": text}


def _check(sid, f, st):
    """(status, text) for one step from the facts. status: done | todo | unknown."""
    if sid == "me":
        if f.get("owner_linked") is None:
            return "unknown", "Can't read users.json."
        if f.get("owner_linked") and f.get("scripts_login"):
            return "done", "Your account is linked and Sonomill's jobs can sign in."
        if f.get("owner_linked"):
            return "todo", "Your account is linked. Sonomill's jobs still need a login to sign in with."
        return "todo", "Not linked yet."
    if sid == "music":
        if not f.get("music_exists"):
            return "todo", "The music folder doesn't exist yet."
        if not f.get("music_writable"):
            return "todo", "Sonomill can't write to the music folder."
        free, stop = f.get("music_free_gb"), f.get("music_stop_gb") or 10
        if free is not None and free < stop:
            return "todo", "Only %.0f GB free; downloads stop under %.0f GB." % (free, stop)
        return "done", ("%.0f GB free." % free) if free is not None else "The folder is ready."
    if sid == "playlist":
        if f.get("playlist_link") is None:
            return "unknown", "Can't read the playlist link."
        if f["playlist_link"]:
            return "done", "Your playlist is saved."
        if f.get("own_songs"):
            return "todo", "Optional: your own songs already fill the library. Sonomill can also add songs from a YouTube playlist."
        return "todo", "No playlist link yet."
    if sid == "sync":
        # 21 Dec 2026 (onboarding testing, 2): say why the sync stops, and when it had to read without the browser's cookies
        ck = ("%s's cookies couldn't be read, so Sonomill reads without them. Private playlists need a cookies setting in "
              "Settings > Music sources." % str(f["cookie_note"]).capitalize()) if f.get("cookie_note") else ""
        now = f.get("sync") or {}
        mine = bool(f.get("songs") and f.get("playlist_link") and f.get("synced") is False)      # songs, but none from the sync
        if mine:
            f = dict(f, songs=False)
        n = now.get("failed", 0) + now.get("given_up", 0)
        why = now.get("youtube") or (("%d song%s couldn't be downloaded. %s" % (n, "" if n == 1 else "s", now.get("error") or "")).strip()
                                     if n else "")
        if f.get("songs") and (why or ck):
            return "done", "Songs are in your library. " + (why or ck)
        if not f.get("songs") and f.get("playlist_link") and now.get("busy"):
            if now.get("state") == "downloading":
                return "todo", ("Downloading now: %d of %d done. %s" % (now.get("ok", 0), now.get("total", 0), why)).strip()
            return "todo", why or "Reading your playlist now."
        if not f.get("songs") and why and not f.get("sync_problem"):
            return "todo", ("%s %s" % (why, "" if now.get("youtube") else ck)).strip()
        if not f.get("songs") and f.get("sync_problem"):
            return "todo", ("The last sync stopped: %s %s" % (f["sync_problem"], ck)).strip()
        if not f.get("songs") and ck:
            return "todo", "No songs downloaded yet. " + ck
        if f.get("songs"):
            return "done", "Songs are in your library."
        if mine:
            return "todo", "Your library has songs, but none from your playlist yet."
        return "todo", "No songs downloaded yet." if f.get("playlist_link") else "Add your playlist first."
    if sid == "startup":
        # Roadmap 64 step 2 (20 Dec 2026): a pipx install can switch the start on in Settings > Startup; Docker and the
        # original server's own scheduled tasks start Sonomill already, so for them the step is done with a plain reason.
        s = f.get("startup")
        if not isinstance(s, dict):
            return "unknown", "Can't tell how Sonomill starts on this computer."
        if not s.get("can_switch"):
            return "done", s.get("title") or "Started another way."
        if s.get("on"):
            return "done", s.get("title") or "Starts by itself."
        if s.get("old"):
            return "todo", "The one you have is old: Windows stops it after 3 days, or on battery. Switch it on again to repair it."
        return "todo", "Off. Sonomill stops when this PC restarts, until you start it again."
    if sid == "backups":
        if f.get("backup_off"):
            return "todo", "Backups are switched off."
        if not f.get("restic") and f.get("restic") is not None:       # first: without it nothing is backed up anywhere
            return "todo", "The backup program (restic) isn't on this computer yet."
        if f.get("backup_same_disk"):
            return "todo", "Backups go to the same disk as your music, so one broken disk loses both. You can choose another drive."
        if not f.get("backup_ok"):
            return "todo", "No backup has finished yet."
        if not st.get("kept_password"):
            return "todo", "Write down the backup password; without it a backup can't be restored."
        return "done", "Backed up%s." % ("" if f.get("backup_local") is False else " on another disk")
    if sid == "alerts":
        if not f.get("alerts"):
            return "todo", "No phone alert topic yet."
        if f.get("alerts_failing"):
            return "todo", "The last alert didn't go through. Check the topic, then send a test."
        if st.get("alert_seen"):
            return "done", "Alerts reach your phone."
        return "todo", ("Sent. Press \"I got the test\" when it's on your phone." if f.get("alerts_tested")
                        else "Your topic is saved. Send a test to see that it reaches your phone.")
    if sid == "contact":
        if f.get("contact") is None:
            return "unknown", "Can't read Services and keys."
        return ("done", "Contact saved.") if f["contact"] else ("todo", "No contact e-mail yet.")
    if sid == "phone":
        return ("done", "A phone app has played a song.") if f.get("phone") else ("todo", "No plays from a phone app yet.")
    if sid == "browser":
        return ("done", "A browser has sent its first song.") if f.get("browser") else ("todo", "No songs from a browser yet.")
    if sid == "radar":
        if f.get("radar") is None:
            return "unknown", "Can't read the settings."
        return ("done", "On. The first new songs arrive overnight.") if f["radar"] else ("todo", "Off. You can switch it on in Mixes and Discovery.")
    if sid == "own_songs":
        if f.get("tag_others_chosen"):
            return "done", ("Sonomill writes tags into them too." if f.get("tag_others")
                            else "Sonomill leaves them as they are.")
        n = f.get("own_songs")
        if n is None:
            return "unknown", "Can't read the music folder."
        if not n:
            return "done", "No songs of your own in the music folder yet. Any you add stay as they are."
        return "todo", "%s%d song%s Sonomill didn't add. Choose whether Sonomill may write tags into them." % (
            "At least " if n >= OWN_CAP else "", n, "" if n == 1 else "s")
    if sid == "tidy_names":
        # Roadmap 48g step 4 (19 Dec 2026): offered next to the 48c switch, off by default. It only asks for a look when
        # there are songs to tidy and the switch lets Sonomill touch them; otherwise it is done with a plain reason.
        if f.get("renamed"):
            n = f["renamed"]
            return "done", "Renamed %d song%s. Undo is on Library > Tidy names." % (n, "" if n == 1 else "s")
        if f.get("own_songs") is None:
            return "unknown", "Can't read the music folder."
        if not f.get("own_songs"):
            return "done", "No songs of your own to rename."
        if not f.get("tag_others"):
            return "done", "Off. Renaming needs the switch in the step above; your file names stay as they are."
        return "todo", "Optional. Look at the preview; nothing is renamed until you press Rename."
    return "todo", ""


def evaluate(f, st):
    st = st or {}
    skipped = set(st.get("skipped") or [])
    out = []
    for sid, kind, *_rest in STEPS:
        if kind == LATER:
            out.append(_step(sid, "skipped" if sid in skipped else "later", ""))
            continue
        kind = _kind(sid, f)
        status, text = _check(sid, f or {}, st)
        if status != "done" and kind != REQUIRED and sid in skipped:
            status = "skipped"
        out.append(_step(sid, status, text, kind))
    return out


def summary(steps):
    req = [s for s in steps if s["kind"] == REQUIRED]
    done = sum(1 for s in req if s["status"] == "done")
    nxt = next((s for s in steps if s["kind"] != LATER and s["status"] in ("todo", "unknown")), None)
    return {"required_done": done, "required_total": len(req), "done": done == len(req),
            "next": {"id": nxt["id"], "title": nxt["title"]} if nxt else None}


def is_new(f, st):
    """Open the guide by itself? Only on a new install: no playlist link, no songs, no backup, and never dismissed or
    finished. A fact that can't be read (None) counts as "not new", so an existing install is never pushed into it.
    Roadmap 65 A1 (20 Dec 2026): "no songs" means none in Sonomill's own folders (sono_songs), so a fresh install pointed
    at a library the admin already has still opens the guide. Facts from before then (no sono_songs) use any song."""
    st = st or {}
    if st.get("done_at") or st.get("later") or st.get("hidden"):
        return False
    f = f or {}
    for k in ("playlist_link", "sono_songs" if "sono_songs" in f else "songs", "backup_ok"):
        if f.get(k) is None or f.get(k):
            return False
    return True


def unfinished(st=None):
    """After signing in on the listener page, does this admin belong in the guide first? (24 Dec 2026, roadmap 86: a new admin
    landed on their own empty music pages and had to find Admin.) Yes while Sonomill has added no song yet and nobody finished,
    postponed or hid the guide. Wider than is_new, which stops at the first playlist link; cheaper than status(), since
    every admin sign-in asks. Anything it can't read counts as no, so a running install is never sent there."""
    from sonomill.core import users
    st = read_state() if st is None else st
    if st.get("done_at") or st.get("later") or st.get("hidden"):
        return False
    lib = sonopaths.LIB
    if _try(lib.is_dir, False):
        return _try(lambda: not _sono_songs(lib), False)
    owner = _try(users.owner)            # no music folder: only a new install when the admin isn't linked yet
    return owner is not None and not _linked((owner or {}).get("nd_user_id"))


# ---- the guide's own state -------------------------------------------------------------------------------------------
def read_state(path=None):
    try:
        d = json.loads(Path(path or STATE_FILE).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(st, path=None):
    p = Path(path or STATE_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
    replace_retry(str(tmp), str(p))


def apply(st, action, step=None, now=None):
    """Pure: the new state after one action. Raises ValueError for a step that can't take it."""
    st = dict(st or {})
    now = now or time.time()
    if action not in ACTIONS:
        raise ValueError("unknown action")
    if action in ("skip", "unskip"):
        if step not in KINDS:
            raise ValueError("unknown step")
        if KINDS[step] == REQUIRED and step not in SOMETIMES_OPTIONAL:
            raise ValueError("A required step can't be skipped. \"I'll do this later\" closes the whole guide instead.")
        sk = [s for s in (st.get("skipped") or []) if s != step]
        st["skipped"] = sk + [step] if action == "skip" else sk
    elif action == "show":
        st.pop("hidden", None)
        st.pop("later", None)
    else:
        st[action] = now
    return st


def change(action, step=None, path=None):
    st = apply(read_state(path), action, step)
    write_state(st, path)
    return st


def status(f=None, st=None, path=None):
    """Everything the guide shows. Records done_at the first time every required step is done."""
    st = read_state(path) if st is None else st
    f = facts() if f is None else f
    steps = evaluate(f, st)
    for x in steps:                     # 21 Dec 2026 (onboarding testing, 14): what the backups step may offer
        if x["id"] == "backups":
            x["key_ready"] = bool(f.get("backup_key_ready"))
            x["can_back_up"] = bool(f.get("restic")) and not f.get("backup_off")
            if f.get("restic") is False and not f.get("backup_off"):   # 25 Dec 2026 (roadmap 71): the page offers Get it
                x["restic"] = _try(_restic_offer)
        elif x["id"] == "alerts":       # 22 Dec 2026: "Send a test" needs a topic, "I got the test" a test that was sent
            x["can_test"], x["tested"] = bool(f.get("alerts")), bool(f.get("alerts") and f.get("alerts_tested"))
        elif x["id"] == "sync":
            x["busy"] = bool((f.get("sync") or {}).get("busy"))
            x["youtube"] = bool((f.get("sync") or {}).get("youtube"))
    sm = summary(steps)
    if sm["done"] and not st.get("done_at"):
        st = dict(st, done_at=time.time())
        _try(lambda: write_state(st, path))
    return {"steps": steps, "summary": sm, "new_install": is_new(f, st), "state": {
        k: st.get(k) for k in ("later", "hidden", "done_at", "kept_password", "alert_seen")}}


# ---- the preview (22 Dec 2026, roadmap 65b) ---------------------------------------------------------------------------
def preview(done=(), state=None):
    """The guide as a brand-new install shows it, for looking only: made-up facts, nothing read from this install and
    nothing written. done: the steps the admin has pressed through; state: the guide's own answers so far (apply())."""
    done, st = set(done or ()), dict(state or {}, done_at=1)          # done_at: status() then has nothing to record
    f = {"owner_linked": "me" in done, "scripts_login": "me" in done, "music_exists": True, "music_writable": True,
         "music_free_gb": 120.0, "music_stop_gb": 10.0, "playlist_link": "playlist" in done, "songs": "sync" in done,
         "sono_songs": "sync" in done, "sync_problem": "", "cookie_note": "", "restic": True, "backup_off": False,
         "backup_same_disk": False, "backup_ok": "backups" in done, "backup_key_ready": "backups" in done,
         "alerts": "alerts" in done, "alerts_tested": "alerts" in done, "alerts_failing": [], "sync": {}, "contact": "contact" in done, "phone": "phone" in done,
         "browser": "browser" in done, "radar": "radar" in done,
         "own_songs": 0, "startup": {"can_switch": True, "on": "startup" in done, "title": ""}}
    return dict(status(f, st), preview=True, new_install=False)


def preview_step(done, state, action, step=None):
    """One press in the preview: the guide's own small actions change its made-up state, anything else finishes that step.
    -> (done, state). Raises ValueError like apply()."""
    done, state = [s for s in (done or []) if s in KINDS], {k: v for k, v in dict(state or {}).items()
                                                            if k in ("skipped", "kept_password", "alert_seen")}
    if action == "finish":
        if step not in KINDS or KINDS[step] == LATER:
            raise ValueError("unknown step")
        return done + [step] * (step not in done), state
    if action in ("skip", "unskip", "kept_password", "alert_seen"):
        return done, apply(state, action, step, now=1)
    return done, state


if __name__ == "__main__":
    s = status()
    print("Setup: %(required_done)d of %(required_total)d required steps done" % s["summary"])
    for x in s["steps"]:
        print("  %-8s %-11s %-22s %s" % (x["status"], x["kind"], x["title"], x["text"]))
