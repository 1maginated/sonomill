r"""Installs and upgrades the Sonomill app inside a home folder.

Sonomill keeps its code and its state (users.json, config.json, digest/, tokens, logs) in one folder, the way the original
server's C:\navidrome works. So an install is: copy the app's files into that folder; an upgrade is: copy the new files over
the old ones. Only files that belong to the app are ever written or removed:

  * .sonomill-manifest.json in the home folder lists every app file with its SHA-256 from the last install
  * a file the new version still ships is replaced, unless you edited it (its hash differs from the manifest): then the new
    one is written next to it as <name>.new and the upgrade says so
  * a file the old version shipped and the new one does not is removed, again only when unedited
  * everything not in the manifest (your settings, data, logs, music) is never touched

The payload is the app as shipped: inside the pipx wheel (sonomill/_app), at /opt/sonomill in the Docker image, or a git
checkout (SONO_PAYLOAD or the folder above this package). Standard library only.
"""
import hashlib, json, os, shutil, sys, time
from contextlib import contextmanager
from pathlib import Path

MANIFEST = ".sonomill-manifest.json"
# What is never part of the payload, even when it sits in a checkout.
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "_dev", "node_modules", ".venv", "venv"}          # anywhere
SKIP_TOP = {".github", "tests", "design-system", "sonomill", "build", "dist", "digest", "music", "navidrome-data", "ai", "docker"}   # top level
SKIP_SUFFIX = (".pyc", ".log", ".jsonl", ".db", ".db-shm", ".db-wal", ".key", ".token", ".token.previous", ".bak", ".lock", ".tmp", ".new",
               ".egg-info")
SKIP_NAMES = {"users.json", "users.secrets.json", "keys.secrets.json", "tavily-key.txt", "schedule.json", "config.json", ".env", MANIFEST, "pyproject.toml",
              "setup.py", "MANIFEST.in", "Dockerfile", "compose.yaml", ".dockerignore", ".gitignore", ".gitleaks.toml"}


def default_home():
    """SONO_HOME, else %USERPROFILE%\\Sonomill on Windows and ~/sonomill elsewhere."""
    if os.environ.get("SONO_HOME"):
        return Path(os.environ["SONO_HOME"]).expanduser()
    return Path.home() / ("Sonomill" if os.name == "nt" else "sonomill")


def payload_dir():
    if os.environ.get("SONO_PAYLOAD"):
        return Path(os.environ["SONO_PAYLOAD"])
    here = Path(__file__).resolve().parent
    if (here / "_app" / "sonopaths.py").exists():
        return here / "_app"                       # installed wheel
    if (here.parent / "sonopaths.py").exists():
        return here.parent                         # git checkout or the Docker image
    raise SystemExit("Sonomill: cannot find the app files (set SONO_PAYLOAD)")


def _plugin_ok(rel):
    """navidrome-plugin/ ships only its README, LICENSE and the built .ndp in dist/ (not the Go source)."""
    return rel in ("navidrome-plugin/README.md", "navidrome-plugin/LICENSE") or rel.startswith("navidrome-plugin/dist/")


def payload_files(root):
    """Relative POSIX paths of the app files under root."""
    root = Path(root)
    out = []
    for dirpath, dirs, files in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (rel_dir == "" and d in SKIP_TOP) and not d.endswith(".egg-info") and not d.startswith("_edge_profile")
                         and not (rel_dir.startswith("navidrome-plugin/") and not (rel_dir + d).startswith("navidrome-plugin/dist")))
        for f in sorted(files):
            r = rel_dir + f
            if f in SKIP_NAMES or f.endswith(SKIP_SUFFIX) or ".bak-" in f.casefold():
                continue
            if r.startswith("navidrome-plugin/") and not _plugin_ok(r):
                continue
            out.append(r)
    return out


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


@contextmanager
def _locked(home):
    """One installer at a time per home folder (three containers start together on one volume)."""
    lock = Path(home) / ".sonomill-install.lock"
    f = open(lock, "a+")
    try:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        except ImportError:
            import msvcrt
            for _ in range(600):
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.5)
        yield
    finally:
        f.close()


def install(home=None, payload=None, log=print):
    """Copies the payload into home. -> dict(added, updated, kept_edited, removed, unchanged)."""
    home = Path(home or default_home())
    src = Path(payload or payload_dir())
    home.mkdir(parents=True, exist_ok=True)
    stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "kept_edited": []}
    with _locked(home):
        try:
            old = json.loads((home / MANIFEST).read_text(encoding="utf-8")).get("files", {})
        except (OSError, ValueError):
            old = {}
        if src.resolve() == home.resolve():
            raise SystemExit("Sonomill: the home folder is the app folder itself (%s); nothing to install" % home)
        new = {}
        for rel in payload_files(src):
            s = src / rel
            d = home / rel
            h = _sha(s)
            new[rel] = h
            if d.exists():
                cur = _sha(d)
                if cur == h:
                    stats["unchanged"] += 1
                    continue
                if rel in old and cur != old[rel]:
                    shutil.copy2(s, d.with_name(d.name + ".new"))
                    stats["kept_edited"].append(rel)
                    new[rel] = old[rel]        # still "ours" at the old hash: a later upgrade can replace it once you revert
                    continue
                if rel not in old:
                    # a file with the same name that an earlier install did not write: yours, keep it
                    shutil.copy2(s, d.with_name(d.name + ".new"))
                    stats["kept_edited"].append(rel)
                    new.pop(rel)
                    continue
                stats["updated"] += 1
            else:
                stats["added"] += 1
            d.parent.mkdir(parents=True, exist_ok=True)
            tmp = d.with_name(d.name + ".tmp")
            shutil.copy2(s, tmp)
            os.replace(tmp, d)
        for rel, h in old.items():
            if rel in new:
                continue
            d = home / rel
            try:
                if d.exists() and _sha(d) == h:
                    d.unlink()
                    stats["removed"] += 1
            except OSError:
                pass
        ver = "unknown"
        try:
            from sonomill import __version__ as ver
        except Exception:
            pass
        tmp = home / (MANIFEST + ".tmp")
        tmp.write_text(json.dumps({"version": ver, "installed": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": new}, indent=0),
                       encoding="utf-8")
        os.replace(tmp, home / MANIFEST)
    for rel in stats["kept_edited"]:
        log("kept your edited %s; the new version is next to it as %s.new" % (rel, rel))
    return stats


def first_run_files(home, log=print):
    """Creates the settings files from their examples when they do not exist yet. Never overwrites."""
    home = Path(home)
    made = []
    pairs = [("config.example.json", "dashboard/config.json"), ("users.example.json", "users.json"),
             ("users.secrets.example.json", "users.secrets.json")]
    cfg_env = os.environ.get("SONO_CONFIG")
    for src, dst in pairs:
        d = Path(cfg_env) if (cfg_env and dst == "dashboard/config.json") else home / dst
        if not d.exists() and (home / src).exists():
            d.parent.mkdir(parents=True, exist_ok=True)
            text = (home / src).read_text(encoding="utf-8")
            if dst == "users.secrets.json":
                # no placeholder links: a sync with a fake playlist would fail every 8 minutes
                text = json.dumps({"_note": json.loads(text).get("_note", ""), "u1": {"sources": {}}}, indent=2) + "\n"
            if dst == "dashboard/config.json":
                cfg = json.loads(text)
                for k in ("nav", "music", "nd_data", "ai"):
                    cfg.pop(k, None)          # the defaults (folders inside the home folder) or the SONO_* variables win
                cfg.setdefault("scheduler", "builtin")
                text = json.dumps(cfg, indent=2) + "\n"
            d.write_text(text, encoding="utf-8")
            made.append(str(d))
    for p in made:
        log("created %s from its example; edit it to set up your install" % p)
    return made
