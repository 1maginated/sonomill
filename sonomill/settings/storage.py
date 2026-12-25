r"""sonomill/settings/storage.py, was storage_settings.py (14 Dec 2026, roadmap item 41c): what Settings > Storage and backups shows and saves.

  folders  where music, Sonomill's own data and the backups live, with free space. Read only here: moving the music
           folder also means changing Navidrome's own mount, so the path stays in Server config and the guide (and
           Sonomill never moves files by itself). The backup location itself is in Services and keys; an off-site one is
           shown masked (backup.mask_repo: its kind and last part, never a user name or key).
  guard    the storage guard's floors (diskguard.py, item 20), saved in users.json "storage_guard"
  where    22 Dec 2026 (from the fresh-install test): the backup folder can be picked here too, with this computer's drives to
           choose from. It is the same setting as Services and keys > Backup location; an online location is still set there.
  backup   what goes in and how many backups are kept (backup.py), saved in config.json "backup". The backup's time is
           the "backup" job in Settings > Schedule.

Both files are written under the config lock, with a timestamped copy next to them and an atomic replace. Standard
library only.
"""
import json
import re
import time
from pathlib import Path

import sonomill.settings  # noqa: F401  (puts the app folder, where sonopaths.py lives, on the import path)
from sonomill.core.config_lock import lock_config
import sonopaths
from sonomill.core.durable import replace_retry

GUARD_KEY = "storage_guard"
AREAS = ("library", "data")
GB_MAX = 100000.0
KEEP_LIMITS = {"daily": (1, 60), "weekly": (0, 52), "monthly": (0, 60)}
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
BACKUP_SWITCHES = ("enabled", "covers", "music")


def _users_file():
    from sonomill.core import users
    return Path(users.CONFIG)


def _config_file():
    return Path(sonopaths.CONFIG_FILE)


def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, mutate, tag):
    """mutate(whole file dict) under the lock; True when something changed."""
    path = Path(path)
    with lock_config(path):
        raw = _read(path)
        before = json.dumps(raw, sort_keys=True)
        mutate(raw)
        if json.dumps(raw, sort_keys=True) == before:
            return False
        if path.exists():
            path.with_name(path.name + ".bak-%s-%s" % (tag, time.strftime("%Y%m%d-%H%M%S"))).write_bytes(path.read_bytes())
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, path)
        return True


# ------------------------------------------------------------------------------------------------------------ read
def _free(path):
    from sonomill.ops import diskguard
    try:
        return round(diskguard.free_gb(path), 1)
    except OSError:
        return None


def folders():
    from sonomill.ops import backup
    out = [{"key": "library", "name": "Music", "path": str(sonopaths.LIB), "free_gb": _free(sonopaths.LIB)},
           {"key": "data", "name": "Sonomill's data", "path": str(sonopaths.NAV), "free_gb": _free(sonopaths.NAV)}]
    try:
        repo, local = backup.repository()
    except Exception:
        repo, local = backup.default_repository(), True
    out.append({"key": "backup", "name": "Backups", "path": str(repo) if local else backup.mask_repo(str(repo)), "offsite": not local,
                "free_gb": _free(repo) if local and Path(str(repo)).exists() else None})
    return out


def guard():
    from sonomill.ops import diskguard
    return diskguard.settings()


def backup_settings():
    from sonomill.ops import backup
    b = backup.settings()
    return {"enabled": bool(b["enabled"]), "covers": bool(b["covers"]), "music": bool(b["music"]),
            "keep": {k: int(b["keep"].get(k, 0)) for k in KEEP_LIMITS}, "check_day": str(b.get("check_day") or "sun")}


BACKUP_FOLDER = "SonomillBackups"


def _windows_drives():
    """["C:\\\\", "D:\\\\"]: fixed, removable and network drives that have a letter; CD drives and empty card readers left out."""
    import ctypes
    k, out = ctypes.windll.kernel32, []
    bits = k.GetLogicalDrives()
    for i in range(26):
        root = "%s:\\" % chr(65 + i)
        if bits >> i & 1 and k.GetDriveTypeW(ctypes.c_wchar_p(root)) in (2, 3, 4):
            out.append(root)
    return out


def _same_disk(a, b):
    from sonomill.settings import admin_setup
    x, y = admin_setup._device(a), admin_setup._device(b)
    return x is not None and x == y


def drives():
    """The drives a backup folder can go on, for the page: [{"name", "free_gb", "folder", "music": the music is on it}]. Only
    Windows has drive letters; elsewhere the folder is typed."""
    if sonopaths.os.name != "nt":
        return []
    out = []
    for root in _windows_drives():
        free = _free(root)
        if free is not None:
            out.append({"name": root[:2], "free_gb": free, "folder": root + BACKUP_FOLDER, "music": _same_disk(root, sonopaths.LIB)})
    return out


def backup_place():
    """Where backups go and what the page may offer: {"folder", "online", "same_disk", "fixed": "" | "docker" | "env", "drives"}."""
    from sonomill.core import sonokeys
    from sonomill.ops import backup, bridge
    repo, local = backup.repository()
    fixed = "env" if sonokeys.lookup("backup_repository")[1] == "env" else ("docker" if bridge.in_docker() else "")
    return {"folder": str(repo) if local else "", "online": not local, "fixed": fixed,
            "same_disk": bool(local and _same_disk(repo, sonopaths.LIB)), "drives": [] if fixed else drives()}


def clean_backup_folder(v, is_local=True):
    """-> the folder as one string, or ValueError with a sentence for people. Nothing is made or moved here."""
    v = str(v or "").strip().strip('"').strip()
    if not v:
        raise ValueError("Pick a drive or type a folder first.")
    if len(v) > 400 or any(ord(c) < 32 for c in v):
        raise ValueError("That folder name is too long or has line breaks in it.")
    if re.match(r"^[A-Za-z][A-Za-z0-9]+:", v):
        raise ValueError("That's an online location. Set it in Services and keys, Backup location.")
    p = Path(v)
    if not p.is_absolute():
        raise ValueError("Use the whole path, like %s." % ("D:\\" + BACKUP_FOLDER if sonopaths.os.name == "nt" else "/mnt/backup/sonomill"))
    if v.startswith(("\\\\", "//")) and not is_local:
        raise ValueError("A network folder can only be set on the server PC itself.")
    if p == Path(p.anchor):
        raise ValueError("Pick a folder on that drive, like %s." % (p / BACKUP_FOLDER))
    if ".." in p.parts:
        raise ValueError("Use the whole path, without \"..\".")
    for root, what in ((sonopaths.LIB, "the music folder"), (sonopaths.NAV, "Sonomill's own folder")):
        if p == Path(root) or Path(root) in p.parents:
            raise ValueError("Pick a folder outside %s." % what)
    if not Path(p.anchor).exists():
        raise ValueError("There's no drive %s on this computer right now." % p.anchor.rstrip("\\/"))
    if p.exists() and not p.is_dir():
        raise ValueError("That's a file, not a folder.")
    near = next((q for q in [p] + list(p.parents) if q.exists()), None)
    if near is None or not sonopaths.os.access(str(near), sonopaths.os.W_OK):
        raise ValueError("Sonomill can't write there. Pick a folder it can write to.")
    return str(p)


def save_backup_folder(folder):
    from sonomill.core import sonokeys
    sonokeys.set_value("backup_repository", folder)


def current():
    from sonomill.ops import resticget
    return {"folders": folders(), "guard": guard(), "backup": backup_settings(), "place": backup_place(), "restic": resticget.status()}


# ------------------------------------------------------------------------------------------------------------ check
def _gb(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < float(v) <= GB_MAX:
        raise ValueError("%s needs a number of GB above 0." % what)
    return round(float(v), 1)


def clean_guard(g):
    """-> the users.json block, or ValueError with a sentence for people."""
    if not isinstance(g, dict):
        raise ValueError("Nothing to save.")
    out = {"enabled": g.get("enabled", True) is not False}
    names = {"library": "The music drive", "data": "Sonomill's data drive"}
    for area in AREAS:
        a = g.get(area) if isinstance(g.get(area), dict) else {}
        stop = _gb(a.get("stop"), names[area] + "'s stop level")
        warn = _gb(a.get("warn"), names[area] + "'s warning level")
        resume = _gb(a.get("resume", stop + 5), names[area] + "'s start-again level")
        if warn < stop:
            raise ValueError("%s: the warning level can't be below the level where jobs stop." % names[area])
        if resume < stop:
            raise ValueError("%s: jobs can't start again below the level where they stop." % names[area])
        out[area] = {"warn": warn, "stop": stop, "resume": resume}
    return out


def clean_backup(b):
    if not isinstance(b, dict):
        raise ValueError("Nothing to save.")
    out = {}
    for k in BACKUP_SWITCHES:
        if k in b:
            if not isinstance(b[k], bool):
                raise ValueError("Pick on or off.")
            out[k] = b[k]
    if "keep" in b:
        keep = b["keep"] if isinstance(b["keep"], dict) else {}
        out["keep"] = {}
        for k, (lo, hi) in KEEP_LIMITS.items():
            v = keep.get(k)
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise ValueError("Keep %s backups: pick a whole number from %d to %d." % (k, lo, hi))
            out["keep"][k] = v
    if "check_day" in b:
        if b["check_day"] not in DAYS:
            raise ValueError("Pick a day for the weekly check.")
        out["check_day"] = b["check_day"]
    return out


# ------------------------------------------------------------------------------------------------------------ save
def save_guard(g):
    block = clean_guard(g)

    def put(raw):
        raw[GUARD_KEY] = block
    return _write(_users_file(), put, "storage")       # users.setting() reads the file each time; no cache to clear


def save_backup(b):
    block = clean_backup(b)

    def put(raw):
        cur = dict(raw.get("backup") or {}) if isinstance(raw.get("backup"), dict) else {}
        cur.update(block)
        raw["backup"] = cur
    return _write(_config_file(), put, "storage")
