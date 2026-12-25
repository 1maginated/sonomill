r"""sonomill/settings/ndchange.py - change Navidrome's own settings, with an automatic way back (25 Dec 2026, roadmap 78m).

Navidrome reads its settings once, when it starts, and has no way to change them while it runs. So a change is written into its settings
file and Navidrome is restarted. A value it can't use keeps it from starting, and then nobody has music. That is why one change goes:

  1  look first: Navidrome answers now, its file can be read, and the file has nothing in it that Navidrome hasn't read yet
  2  copy the file beside itself, note in digest/navidrome-change.json that a change is on its way, write the new values (ndfile.py)
  3  restart Navidrome's container, wait until it answers, and read every value back
  4  if it doesn't start, doesn't answer or kept the old value: put the copy back, restart again, and say what happened

recover() finishes step 4 for a change that was cut off (the PC lost power, the dashboard was restarted). The dashboard calls it when it
starts and every ten minutes.

Sonomill can do this where it runs on the same computer as Navidrome's container, outside Docker. Everywhere else by_hand() gives the
line, the file and the command. An environment variable wins over the file, so a setting that one decides goes by hand too.

A key or a secret is never in the notes, the log or an answer.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
import sonopaths
from sonomill.core import durable
from sonomill.settings import ndfile, ndserver

ANSWER_S = 120                                                        # how long Navidrome gets to answer after a restart
DOCKER_S = 600                                                        # how long recover() waits for Docker after the PC started
ASIDE = ".before-sonomill"                                            # the copy, beside the file
OFF = "0"                                                             # Scanner.Schedule: no planned scan


class Refused(ValueError):
    """What was asked can't be done; the message says why in plain words."""


# ---- the settings --------------------------------------------------------------------------------------------------------
_HOURS = {"24h": "One day", "168h": "One week", "720h": "30 days", "8760h": "One year"}
# key -> (name in the question, kind). Kinds: "switch", "secret", "mix" (is sonomill first in the list?) or {value: words}.
SETTINGS = {
    "EnableDownloads": ("Downloads in apps", "switch"),
    "EnableSharing": ("Share links", "switch"),
    "DefaultShareExpiration": ("How long a share link works", _HOURS),
    "DefaultDownloadableShare": ("Share links allow downloads", "switch"),
    "Jellyfin.Enabled": ("Jellyfin apps can connect", "switch"),
    "Jellyfin.QuickConnect": ("Jellyfin apps sign in with a code", "switch"),
    "Scanner.Schedule": ("Look through the whole folder", {"@every 2m": "Every 2 minutes", "@every 15m": "Every 15 minutes", "@every 1h": "Every hour", "@every 6h": "Every 6 hours",
                                                           "@every 24h": "Once a day", OFF: "Never, only when a file changes"}),
    "Scanner.ScanOnStartup": ("Look for new songs when Navidrome starts", "switch"),
    "Scanner.PurgeMissing": ("Songs whose file is gone", {"never": "Remember them", "full": "Forget them after a full scan", "always": "Forget them after every scan"}),
    "Agents": ("Instant Mix uses Sonomill's picks", "mix"),
    "LastFM.Enabled": ("Last.fm", "switch"),
    "LastFM.ApiKey": ("Last.fm key", "secret"),
    "LastFM.Secret": ("Last.fm secret", "secret"),
    "ListenBrainz.Enabled": ("ListenBrainz", "switch"),
    "EnableInsightsCollector": ("Anonymous usage numbers", "switch"),
}
OUTSIDE = ("Agents", "LastFM.Enabled", "ListenBrainz.Enabled", "EnableInsightsCollector")       # off as long as EnableExternalServices is
# what a change means for other people, said before it happens
CARE = {("Scanner.PurgeMissing", "full"): "Navidrome then forgets the plays, likes and playlist places of songs whose file is gone, for good.",
        ("Scanner.PurgeMissing", "always"): "Navidrome then forgets the plays, likes and playlist places of songs whose file is gone, for good. That includes a music disk that is unplugged for a moment.",
        ("EnableSharing", True): "Anyone who has a share link can play it without an account.",
        ("Jellyfin.Enabled", True): "It is one more way to sign in, wherever Navidrome can be reached from."}
# Sonomill's own docker-compose.yml sets these three -> their line in .env
IN_ENV = {"Scanner.Schedule": "SONO_ND_SCANNER_SCHEDULE", "EnableSharing": "SONO_ND_ENABLESHARING", "Agents": "SONO_ND_AGENTS"}
RECREATE = "docker compose up -d --no-deps navidrome"


def _agents(v):
    return [a.strip() for a in str(v or "").split(",") if a.strip()]


def shown(key, cfg):
    """The value the page works with. A secret is only ever True or False (set or not)."""
    kind, v = SETTINGS[key][1], cfg[key]
    if kind == "secret":
        return bool(v)
    if kind == "mix":
        return _agents(v)[:1] == ["sonomill"]
    if kind == "switch":
        return bool(v)
    if key == "Scanner.Schedule":
        return v or OFF
    if key == "DefaultShareExpiration" and isinstance(v, (int, float)):
        return ndserver._time(v)
    return str(v)


def _words(key, v):
    kind = SETTINGS[key][1]
    return ("on" if v else "off") if kind in ("switch", "mix") else "a new one" if kind == "secret" else kind.get(v, v)


def clean(changes, cfg):
    """What differs from now, checked -> {key: value for the page's terms}. ValueError says what is wrong."""
    out = {}
    for k, v in (changes or {}).items():
        if k not in SETTINGS:
            raise ValueError("Unknown setting.")
        name, kind = SETTINGS[k]
        if k not in cfg:
            raise ValueError("This Navidrome doesn't have the setting %s." % name)
        if kind == "secret":
            v = str(v or "").strip().lower()
            if not v:
                continue                                              # an empty box leaves it as it is
            if not re.fullmatch(r"[0-9a-f]{32}", v):
                raise ValueError("%s: Last.fm's are 32 long, with only the digits 0 to 9 and the letters a to f." % name)
        elif kind in ("switch", "mix"):
            if not isinstance(v, bool):
                raise ValueError("A switch is on or off.")
        elif v != shown(k, cfg) and v not in kind:
            raise ValueError("Pick one of the choices for %s." % name)
        if kind == "secret" or v != shown(k, cfg):
            out[k] = v
    shut = [SETTINGS[k][0] for k in out if k in OUTSIDE] if cfg.get("EnableExternalServices") is False else []
    if shut:
        raise ValueError("%s: Navidrome is set to use no outside services at all (EnableExternalServices), so this wouldn't change anything." % shut[0])
    return out


def _stored(key, v, cfg):
    """The page's value as Navidrome's file wants it."""
    if SETTINGS[key][1] != "mix":
        return v
    from sonomill.ops import bridge
    rest = [a for a in _agents(cfg["Agents"]) if a != "sonomill"]
    return ",".join((["sonomill"] + rest if rest else _agents(bridge.AGENTS)) if v else rest)


def _took(key, want, cfg):
    """Whether Navidrome, asked again, has the value that was written."""
    got = cfg.get(key)
    if key not in cfg:
        return False
    if SETTINGS.get(key, ("", ""))[1] == "secret":                     # it shows the first and last character
        return str(got) == want[0] + "*" * (len(want) - 2) + want[-1]
    if key == "DefaultShareExpiration":
        return isinstance(got, (int, float)) and ndserver._time(got) == want
    if key == "Scanner.Schedule":
        return (got or OFF) == want
    return got == want


# ---- Navidrome's container -----------------------------------------------------------------------------------------------
def _docker(*args, timeout=30):
    from sonomill.ops import funnelstat
    try:
        p = subprocess.run([funnelstat.DOCKER, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=funnelstat.NO_WIN)
        return p.returncode, p.stdout or "", p.stderr or ""
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", type(e).__name__


def name():
    return os.environ.get("SONO_ND_CONTAINER") or "navidrome"


def _when(text):
    try:
        return datetime.fromisoformat(re.sub(r"\.(\d{1,6})\d*", r".\1", str(text)).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def container():
    """{"status", "started", "ports", "host_net", "env": names that are set, "file"} or None. The values of the variables hold keys and
    passwords, so they are dropped here."""
    rc, out, _ = _docker("inspect", "--type", "container", name())
    try:
        d = json.loads(out)[0] if rc == 0 else None
        if not d:
            return None
        env = dict(e.partition("=")[::2] for e in d["Config"].get("Env") or [])
        ports = {p.get("HostPort") for rows in (d["NetworkSettings"].get("Ports") or {}).values() for p in rows or []}
        return {"status": str(d["State"].get("Status")), "started": _when(d["State"].get("StartedAt")), "ports": {int(p) for p in ports if str(p).isdigit()},
                "host_net": (d.get("HostConfig") or {}).get("NetworkMode") == "host", "env": {k for k, v in env.items() if v}, "file": env.get("ND_CONFIGFILE") or ""}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None


def _bundled(box):
    """Whether Navidrome runs from Sonomill's own docker-compose.yml, whose .env has a line for the three in IN_ENV."""
    from sonomill.ops import bridge
    if bridge.in_docker():
        return bool(os.environ.get("SONO_ND_PORT"))                   # that file hands it to Sonomill's containers
    try:
        return bool(box) and "SONO_ND_ENABLESHARING" in (Path(sonopaths.NAV) / "docker-compose.yml").read_text(encoding="utf-8")
    except OSError:
        return False


def route(read=None):
    """{"ok", "why", "file": where its settings file is for Sonomill, "env": variables that win over it, "docker", "bundled", "native": the
    file as Navidrome names it}. "why" says what is in the way when Sonomill can't make a change itself."""
    from sonomill.ops import bridge
    read = read or ndserver._read()
    out = {"ok": False, "why": "", "file": None, "env": set(), "docker": True, "bundled": False, "native": str(read.get("file") or "")}
    if bridge.in_docker():
        out.update(bundled=_bundled(None), why="Sonomill runs inside Docker here. From there it can only read Navidrome's folder, and it can't restart Navidrome.")
        return out
    box = container()
    if not box:
        out["docker"] = str((read.get("cfg") or {}).get("DataFolder") or "").rstrip("/") == "/data"
        out["why"] = ("Navidrome runs in Docker, but Sonomill can't reach Docker on this computer." if out["docker"] else
                      "Navidrome runs as a program of its own here. Restarting it needs rights that Sonomill doesn't have.")
        return out
    out.update(env=box["env"], bundled=_bundled(box))
    port = ndserver._port(urlsplit(sonopaths.NAVIDROME_URL))
    if port not in box["ports"] and not box["host_net"]:
        out["why"] = "The container called %s isn't the Navidrome that Sonomill uses: it doesn't answer on port %d." % (name(), port)
        return out
    data, inside = Path(sonopaths.ND_DATA), out["native"] or box["file"]
    if not inside.startswith("/data/") or ".." in inside or not inside.endswith(".toml"):
        out["why"] = "Navidrome keeps its settings in a place Sonomill doesn't know (%s)." % (inside or "no file is named")
        return out
    if not (data / "navidrome.db").is_file():
        out["why"] = "Sonomill doesn't know where Navidrome's data folder is on this computer (nd_data in the configuration file)."
        return out
    out["file"] = data / inside[len("/data/"):]
    if not os.access(out["file"].parent, os.W_OK) or (out["file"].exists() and not os.access(out["file"], os.W_OK)):
        out["why"] = "Sonomill may not write in Navidrome's data folder."
        return out
    out["ok"] = True
    return out


def split(new, way):
    """-> (what Sonomill can change itself, what goes by hand)"""
    own = {k: v for k, v in new.items() if way["ok"] and ndserver.env_name(k) not in way["env"]}
    return own, {k: v for k, v in new.items() if k not in own}


def by_hand(new, way, cfg):
    """[{"where", "lines", "then", "code"}]: what to write for each value, and the command after it. A key is left out of its line."""
    env, compose, file = [], [], []
    for k, v in new.items():
        v = "paste it here" if SETTINGS[k][1] == "secret" else _stored(k, v, cfg)
        plain = ndfile.value(v) if isinstance(v, bool) else str(v)
        if way["docker"] and way["bundled"] and k in IN_ENV:
            env.append("%s=%s" % (IN_ENV[k], plain))
        elif way["docker"] and (not way["bundled"] or ndserver.env_name(k) in way["env"]):
            compose.append("%s: %s" % (ndserver.env_name(k), json.dumps(plain, ensure_ascii=False)))
        else:
            file.append((k, "%s = %s" % (k, ndfile.value(v))))
    out = []
    if env:
        out.append({"where": "In .env, next to docker-compose.yml", "lines": env, "then": "Then run this in that folder", "code": RECREATE})
    if compose:
        out.append({"where": "In docker-compose.yml, under environment of navidrome. Change the line if it is there already", "lines": compose, "then": "Then run this in that folder", "code": RECREATE})
    if file:
        native = way["native"]
        ini = native.lower().endswith(".ini")
        where = ("In navidrome.toml in Navidrome's data folder (SONO_ND_DATA in .env)" if way["docker"] else "In %s" % native if native else "In navidrome.toml, in the folder Navidrome starts from")
        tables = sorted({k.partition(".")[0] for k, _ in file if "." in k})
        where += ", anywhere under [default]" if ini else ", at the top. Make the file if it isn't there" + (
            ". If it has a part called %s already, put the line there, without the word before the dot" % " or ".join("[%s]" % t for t in tables) if tables else "")
        out.append({"where": where, "lines": [t for _, t in file], "then": "Then run this in the folder with docker-compose.yml" if way["docker"] else "Then restart Navidrome",
                    "code": "docker compose restart navidrome" if way["docker"] else ""})
    return out


# ---- the note of a change ------------------------------------------------------------------------------------------------
_RUN = threading.Lock()


def _note():
    return Path(sonopaths.DIGEST) / "navidrome-change.json"


def load():
    try:
        d = json.loads(_note().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(rec, **more):
    rec.update(more)
    _note().parent.mkdir(parents=True, exist_ok=True)
    durable.atomic_write_text(str(_note()), json.dumps(rec, indent=1, ensure_ascii=False))


def _lock():
    return str(_note().with_suffix(".lock"))


def _take():
    """True when this program may work on Navidrome's settings now; False while another one does."""
    if not _RUN.acquire(blocking=False):
        return False
    _note().parent.mkdir(parents=True, exist_ok=True)
    try:
        mine = open(_lock(), encoding="utf-8").read().split("|")[0] == str(os.getpid())
    except OSError:
        mine = False
    if not mine and durable.take_lock(_lock(), name_contains="", max_age_h=1):
        _RUN.release()
        return False
    return True


def _drop():
    try:
        os.remove(_lock())
    except OSError:
        pass
    _RUN.release()


def running():
    return load().get("state") == "running"


# ---- writing, restarting, waiting ----------------------------------------------------------------------------------------
def _sha(raw):
    import hashlib
    return hashlib.sha256(raw).hexdigest()


def _write(path, raw, like=None):
    """Replace the file in one step. A new one can be read by Sonomill and Navidrome only, since keys are kept in it."""
    tmp = Path(str(path) + ".new")
    with open(tmp, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    try:
        if like is not None:
            shutil.copystat(like, tmp)
            os.utime(tmp)
        elif os.name != "nt":
            owner = (path.parent / "navidrome.db").stat().st_uid
            if os.geteuid() == 0:
                os.chown(tmp, owner, -1)
            os.chmod(tmp, 0o600 if owner in (0, os.geteuid()) or os.geteuid() == 0 else 0o644)
    except OSError:
        pass
    durable.replace_retry(str(tmp), str(path))


def _put_back(rec):
    file, aside = Path(rec["file"]), Path(rec["file"] + ASIDE)
    if rec.get("had_file"):
        tmp = str(file) + ".new"
        shutil.copy2(aside, tmp)
        durable.replace_retry(tmp, str(file))
    elif file.exists():
        os.remove(file)


def _ping():
    try:
        with urllib.request.urlopen(sonopaths.NAVIDROME_URL.rstrip("/") + "/ping", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _said(since, file):
    """Why Navidrome stopped, in its own words from the container's log, without any key that stands in its file."""
    _rc, out, err = _docker("logs", "--since", str(int(since)), "--tail", "200", name())
    rows = (out + "\n" + err).splitlines()
    at = next((i for i in range(len(rows) - 1, -1, -1) if "FATAL" in rows[i] or "level=fatal" in rows[i]), None)
    if at is None:
        return ""
    more = [r for r in rows[at + 1:at + 4] if r.strip()][:1] if rows[at].rstrip().endswith(":") else []        # the reason is on the next line
    text = re.sub(r"\s+", " ", re.sub(r"\(see http\S+\)", "", re.sub(r"^.*?FATAL:\s*", "", " ".join([rows[at], *more])))).replace(" :", ":").strip()
    try:
        hide = [str(v) for k, v in ndfile.flat(ndfile.parse(Path(file).read_text(encoding="utf-8"))).items() if ndserver._secret(k) and v]
    except (OSError, ValueError):
        return ""                                                     # a file that can't be read back can't be checked for keys either
    for v in hide:
        text = text.replace(v, "(hidden)")
    return text[:240]


def _restart():
    """-> (did Docker do it, what it said)"""
    rc, _out, err = _docker("restart", name(), timeout=120)
    return rc == 0, err.strip().splitlines()[-1][:160] if err.strip() else ""


def _wait(limit):
    """After a restart: True once Navidrome answers and stays up, False when it keeps stopping or the time is over."""
    end, good, starts = time.monotonic() + limit, 0, set()
    while time.monotonic() < end:
        box = container()
        if box:
            starts.add(box["started"])
            if len(starts) > 2 or box["status"] in ("exited", "dead"):
                return False                                          # Docker starts it again and again: it can't use its settings
        good = good + 1 if box and box["status"] == "running" and _ping() else 0
        if good >= 3:
            return True
        time.sleep(1)
    return False


def _config(api):
    for wait in (0, 1, 2, 4, None):
        r = ndserver._fetch(api)
        if r["state"] == "ok" or wait is None:
            return r
        time.sleep(wait)


def _log(text):
    print("%s navidrome settings: %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), text), flush=True)


def _alert(title, text, level):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), title, text, level)
    except Exception:                                                 # no phone alerts, or offline
        pass


def _undo(rec, why, touched=True):
    """Step 4. `touched`: Navidrome may have been restarted with the new file."""
    _save(rec, step="undo", reason=why)
    _put_back(rec)
    ok = True
    if touched:
        _restart()
        ok = _wait(ANSWER_S)
        if not ok:                                                    # once more: Docker may have been the one that was busy
            _restart()
            ok = _wait(ANSWER_S)
    ndserver.forget()
    if ok:
        _save(rec, state="undone", step="", ended=time.time(), message="%s The old settings are back%s." % (why, ", and Navidrome answers again" if touched else " and Navidrome wasn't restarted"))
        _log("put back: %s" % why)
        _alert("Navidrome's settings were put back", rec["message"], "warn")
    else:
        _save(rec, state="down", step="", ended=time.time(), message="%s The old settings are back, but Navidrome still doesn't answer. Look at its log with: docker logs %s" % (why, name()))
        _log("NAVIDROME DOESN'T ANSWER after the old settings came back: %s" % why)
        _alert("Navidrome doesn't answer", rec["message"], "bad")
    return ok


def _run(rec, raw, values, api):
    """Steps 2 to 4. `rec` is the note, `raw` the new file, `values` what Navidrome should say afterwards."""
    file = Path(rec["file"])
    try:
        try:
            _write(file, raw, like=file if rec["had_file"] else None)
        except OSError as e:
            return _undo(rec, "The settings file couldn't be written (%s)." % type(e).__name__, touched=False)
        since = time.time() - 60                                      # Docker's own clock may be a little behind
        _save(rec, step="restart")
        done, said = _restart()
        if not done:
            return _undo(rec, "Docker didn't restart Navidrome%s." % (" (%s)" % said if said else ""))
        _save(rec, step="wait")
        if not _wait(ANSWER_S):
            said = _said(since, file)
            return _undo(rec, "Navidrome didn't start with the new settings%s" % (". It said: %s." % said.rstrip(".") if said else "."))
        now = _config(api)
        if now["state"] != "ok":
            return _undo(rec, "Navidrome started, but Sonomill couldn't read its settings back.")
        kept = [k for k, v in values.items() if not _took(k, v, now["cfg"])]
        if kept:
            names = ", ".join(SETTINGS[k][0] if k in SETTINGS else k for k in kept)
            return _undo(rec, "Navidrome started, but it didn't take the new value for %s. Something stronger than the file sets it, such as the environment variable %s." % (
                names, ndserver.env_name(kept[0])))
        ndserver.forget()
        _save(rec, state="done", step="", ended=time.time(), sha=_sha(raw), message="Saved. Navidrome runs with the new settings.")
        _log("done: %s" % rec["words"])
        return True
    except Exception as e:                                            # nothing may end this without the old file back in place
        _log("failed: %s" % type(e).__name__)
        try:
            return _undo(rec, "Something went wrong here (%s)." % type(e).__name__)
        except Exception as e2:
            _save(rec, reason="Something went wrong here (%s)." % type(e2).__name__)         # still "running", so recover() tries again
            return False
    finally:
        _drop()


def words(new):
    return "; ".join("%s: %s" % (SETTINGS[k][0], _words(k, v)) for k, v in new.items())


def prepare(new, api=None, way=None):
    """Everything that can be checked without touching Navidrome -> a function that starts the change. Raises Refused."""
    read = _config(api) if api is not None else ndserver._read(fresh=True)
    if read["state"] != "ok":
        raise Refused(read["sentence"])
    cfg, way = read["cfg"], way or route(read)
    if not way["ok"]:
        raise Refused(way["why"])
    values = {k: _stored(k, v, cfg) if k in SETTINGS else v for k, v in new.items()}
    file = way["file"]
    try:
        old = file.read_bytes() if file.exists() else None
        text = (old or b"").decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("Navidrome's settings file isn't plain text.") from None
    except OSError as e:
        raise Refused("Navidrome's settings file can't be read (%s)." % type(e).__name__) from None
    box = container() or {}
    if old and file.stat().st_mtime > box.get("started", 0) and _sha(old) != load().get("sha"):
        raise Refused("Somebody changed navidrome.toml after Navidrome started, so nobody knows yet whether it can start with it. Restart Navidrome once, then come back here.")
    try:
        raw = ndfile.change(text or "# Navidrome's settings. Sonomill's Settings page writes here too; your own lines stay as they are.\n", values).encode("utf-8")
    except ndfile.Unclear as e:
        raise Refused("%s The file is %s." % (e, file)) from None
    if api is None:
        api = ndserver._connect()                                     # signed in before the restart, so checking needs no new sign-in

    def go(by="", wait=False):
        if not _take():
            raise Refused("A change is on its way already. Wait until it's done.")
        try:
            if running():
                raise Refused("The last change was cut off. Sonomill is putting the old settings back first.")
            if old is not None:
                shutil.copy2(file, str(file) + ASIDE)
                if Path(str(file) + ASIDE).read_bytes() != old:
                    raise OSError("copy")
            rec = {"sha": load().get("sha")}
            _save(rec, state="running", step="write", started=time.time(), ended=None, by=by, words=words({k: v for k, v in new.items() if k in SETTINGS}), file=str(file), had_file=old is not None,
                  message="", reason="")
        except Refused:
            _drop()
            raise
        except OSError as e:
            _drop()
            raise Refused("There is no safe copy of the settings file (%s), so nothing was changed." % type(e).__name__) from None
        _log("change by %s: %s" % (by or "somebody", rec["words"]))
        if wait:
            return _run(rec, raw, values, api)
        threading.Thread(target=_run, args=(rec, raw, values, api), daemon=True).start()
        return None
    return go


def recover(limit=DOCKER_S):
    """Finish a change that was cut off: the old settings come back. True when there was one and Navidrome answers again."""
    if not running() or not _take():
        return False
    try:
        rec = load()
        if rec.get("state") != "running":
            return False
        _log("a change was cut off; putting the old settings back")
        why = rec.get("reason") or "Sonomill was stopped in the middle of the change."
        _save(rec, step="undo")
        _put_back(rec)                                                # first, so that whatever starts Navidrome next starts it right
        if durable.wait_until(lambda: container() is not None, limit, every_s=5):
            return _undo(rec, why)
        _save(rec, reason=why)
        return False
    except Exception as e:
        _log("couldn't finish: %s" % type(e).__name__)
        return False
    finally:
        _drop()


# ---- for the page --------------------------------------------------------------------------------------------------------
def listening(api=None):
    """The names of people who play something now."""
    try:
        api = api or ndserver._connect()
        rows = api.subsonic("getNowPlaying").get("nowPlaying", {}).get("entry") or []
        return sorted({str(r.get("username")) for r in rows if r.get("username") and int(r.get("minutesAgo") or 0) <= 5})
    except Exception:
        return []


def question(new, who):
    care = [CARE[(k, v)] for k, v in new.items() if (k, v) in CARE]
    now = "%s %s listening now." % (" and ".join([", ".join(who[:-1]), who[-1]] if len(who) > 1 else who), "is" if len(who) == 1 else "are") if who else ""
    return " ".join(x for x in ["Change %s?" % words(new), *care, "Navidrome restarts, so the music stops for everyone, usually for less than a minute.", now,
                                "If Navidrome doesn't come back with it, Sonomill puts the old settings back by itself."] if x)


def view(fresh=False):
    """What Settings > Navidrome draws. While a change runs, Navidrome isn't asked."""
    rec = load()
    last = {k: rec.get(k) for k in ("state", "step", "words", "message", "started", "ended", "by")} if rec.get("state") else None
    if rec.get("state") == "running":
        return {"state": "running", "last": last}
    read = ndserver._read(fresh=fresh)
    if read["state"] != "ok":
        return {"state": read["state"], "last": last}
    cfg, way = read["cfg"], route(read)
    have = [k for k in SETTINGS if k in cfg]
    hand = [k for k in have if way["ok"] and ndserver.env_name(k) in way["env"]]
    return {"state": "ok", "last": last, "can": way["ok"], "why": way["why"], "values": {k: shown(k, cfg) for k in have}, "secrets": [k for k in have if SETTINGS[k][1] == "secret"],
            "choices": {k: list(SETTINGS[k][1].items()) for k in have if isinstance(SETTINGS[k][1], dict)}, "hand": hand,
            "outside": cfg.get("EnableExternalServices") is not False}


def main(argv=None):
    """python -m sonomill.settings.ndchange: finish a change that was cut off (the dashboard does the same when it starts)."""
    if not running():
        print("No change of Navidrome's settings is waiting.")
        return 0
    return 0 if recover() else 1


if __name__ == "__main__":
    raise SystemExit(main())
