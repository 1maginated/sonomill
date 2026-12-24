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
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, time
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

MANIFEST = ".sonomill-manifest.json"
# What is never part of the payload, even when it sits in a checkout.
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "_dev", "node_modules", ".venv", "venv"}          # anywhere
SKIP_TOP = {".github", "tests", "design-system", "sonomill", "build", "dist", "digest", "music", "navidrome-data", "ai", "docker", "tools", "local", "helpers"}   # top level (local = owner's private panels)
SKIP_SUFFIX = (".pyc", ".log", ".jsonl", ".db", ".db-shm", ".db-wal", ".key", ".token", ".token.previous", ".bak", ".lock", ".tmp", ".new",
               ".egg-info")
SKIP_NAMES = {"users.json", "users.secrets.json", "admin-setup.json", "keys.secrets.json", "tavily-key.txt", "schedule.json", "config.json", ".env", MANIFEST,
              ".gitignore"}                                                                                 # anywhere
# Only at the top level: until 22 Dec 2026 these names were left out everywhere, and dashboard/panels/setup.py, the Get
# started page, never reached a pipx or Docker install.
SKIP_TOP_NAMES = {"pyproject.toml", "setup.py", "MANIFEST.in", "Dockerfile", "compose.yaml", ".dockerignore", ".gitleaks.toml"}
BUILD_FILE = "_build.txt"         # next to this file in an installed package: the release or Beta it was built from
_RELEASE = re.compile(r"\d+\.\d+\.\d+(?:-beta\.\d+)?")
REQUIRED_PAYLOAD = ("scheduler.py", "sonopaths.py", "listen_receiver.py", "dashboard/server.py",
                    "config.example.json", "users.example.json", "users.secrets.example.json")


def version():
    """The version this package was built as. sonomill/__init__.py keeps saying the last release between two releases, and a Beta
    is only a tag, so an installed Beta used to call itself 0.3.0 and offer the update it already was (22 Dec 2026)."""
    try:
        v = Path(__file__).with_name(BUILD_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        v = ""
    if _RELEASE.fullmatch(v):
        return v
    from sonomill import __version__
    return __version__


def build_version(root, env=None):
    """For setup.py: the release or Beta that is being built, or "". SONO_BUILD says it (the Docker build has no git folder), else
    the newest version tag in this commit's history: its own or, between two Betas, the last one. pipx builds from a full clone.
    A release tagged on this very commit always wins (24 Dec 2026): v0.4.1-beta.1 was made before v0.4.0, so it is in its history."""
    said = str((os.environ if env is None else env).get("SONO_BUILD") or "").strip().lstrip("v")
    if said:
        return said if _RELEASE.fullmatch(said) else ""
    if not (Path(root) / ".git").exists():
        return ""

    def order(v):                                # 0.3.1-beta.9 < 0.3.1-beta.10 < 0.3.1
        base, _, beta = v.partition("-beta.")
        return [int(n) for n in base.split(".")], not beta, int(beta or 0)

    def tags(which):
        try:
            r = subprocess.run(["git", "-C", str(root), "tag", which, "HEAD"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return []
        return [t[1:] for t in r.stdout.split() if t.startswith("v") and _RELEASE.fullmatch(t[1:])] if r.returncode == 0 else []
    return max((v for v in tags("--points-at") if "-" not in v), key=order, default="") or max(tags("--merged"), key=order, default="")


def package_version(root, env=None):
    """For setup.py: the package's number, in Python's spelling (0.3.1-beta.54 is 0.3.1b54). It used to be the last release's for
    every Beta, so pipx said "installed package sonomill 0.3.0" and "unchanged" after an upgrade that did change it (23 Dec 2026)."""
    from sonomill import __version__
    return (build_version(root, env) or __version__).replace("-beta.", "b")


def default_home():
    """SONO_HOME, else %USERPROFILE%\\Sonomill on Windows and ~/sonomill-home elsewhere.

    9 Dec 2026 (first-install rough edges): the Linux and macOS home used to be ~/sonomill, the same folder `git clone` makes
    for the Docker steps (and for running Navidrome from a clone next to a pipx install). It is ~/sonomill-home now, matching
    Docker's sonomill-home folder. An install made before keeps ~/sonomill: that folder has Sonomill's install manifest."""
    if os.environ.get("SONO_HOME"):
        return Path(os.environ["SONO_HOME"]).expanduser()
    if os.name == "nt":
        return Path.home() / "Sonomill"
    old = Path.home() / "sonomill"
    if (old / MANIFEST).is_file():
        return old
    return Path.home() / "sonomill-home"


def _is_checkout(home):
    """A git clone of Sonomill (the Docker install folder), which `sonomill setup` must never write app files into."""
    home = Path(home)
    return (home / ".git").exists() and any((home / n).exists() for n in ("docker-compose.yml", "pyproject.toml", "sonopaths.py"))


def _validate_payload(root):
    root = Path(root).expanduser()
    if not root.is_dir():
        raise SystemExit("Sonomill: app payload is not a directory: %s" % root)
    missing = [name for name in REQUIRED_PAYLOAD if not (root / name).is_file()]
    if missing:
        raise SystemExit("Sonomill: app payload is incomplete (%s); set SONO_PAYLOAD to the app checkout or package folder" %
                         ", ".join(missing))
    return root


def payload_dir():
    if os.environ.get("SONO_PAYLOAD"):
        root = Path(os.environ["SONO_PAYLOAD"])
    else:
        here = Path(__file__).resolve().parent
        if (here / "_app" / "sonopaths.py").exists():
            root = here / "_app"                   # installed wheel
        elif (here.parent / "sonopaths.py").exists():
            root = here.parent                     # git checkout or the Docker image
        else:
            raise SystemExit("Sonomill: cannot find the app files (set SONO_PAYLOAD)")
    return _validate_payload(root)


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
            if f in SKIP_NAMES or (not rel_dir and f in SKIP_TOP_NAMES) or f.endswith(SKIP_SUFFIX) or ".bak-" in f.casefold():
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
    mode = None
    lock_api = None
    try:
        try:
            import fcntl
        except ImportError:
            import msvcrt as lock_api
            _acquire_windows_lock(f, lock_api)
            mode = "windows"
        else:
            fcntl.flock(f, fcntl.LOCK_EX)
            lock_api = fcntl
            mode = "fcntl"
        yield
    finally:
        try:
            if mode == "windows":
                f.seek(0)
                lock_api.locking(f.fileno(), lock_api.LK_UNLCK, 1)
            elif mode == "fcntl":
                lock_api.flock(f, lock_api.LOCK_UN)
        finally:
            f.close()


def _acquire_windows_lock(f, lock_api, attempts=600, delay=0.5):
    for attempt in range(attempts):
        f.seek(0)
        try:
            lock_api.locking(f.fileno(), lock_api.LK_NBLCK, 1)
            return
        except OSError:
            if attempt + 1 < attempts:
                time.sleep(delay)
    raise TimeoutError("Sonomill: timed out waiting for the installation lock")


def _safe_home_path(home, rel):
    """Resolve a POSIX manifest path without permitting traversal or reparse-point escapes."""
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel:
        raise SystemExit("Sonomill: unsafe install manifest path %r" % (rel,))
    parts = rel.split("/")
    if any(part in ("", ".", "..") or ":" in part for part in parts):
        raise SystemExit("Sonomill: unsafe install manifest path %r" % rel)
    win_path = PureWindowsPath(rel)
    if win_path.drive or win_path.is_absolute():
        raise SystemExit("Sonomill: unsafe install manifest path %r" % rel)

    root = Path(home).resolve(strict=False)
    target = Path(home).joinpath(*parts)
    resolved = target.resolve(strict=False)
    if resolved != root and root not in resolved.parents:
        raise SystemExit("Sonomill: install path escapes the home folder: %s" % rel)

    current = Path(home)
    for part in parts:
        current = current / part
        is_junction = getattr(current, "is_junction", None)
        if current.is_symlink() or (callable(is_junction) and is_junction()):
            raise SystemExit("Sonomill: install path crosses a symlink or junction: %s" % rel)
    return target


def _read_manifest(home):
    path = Path(home) / MANIFEST
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise SystemExit("Sonomill: cannot read install manifest (%s)" % type(e).__name__) from e
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise SystemExit("Sonomill: install manifest must contain a files object")
    for rel, digest in files.items():
        _safe_home_path(home, rel)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SystemExit("Sonomill: install manifest has an invalid hash for %s" % rel)
    return files


def _atomic_copy(source, destination):
    fd, temporary = tempfile.mkstemp(prefix=".%s.sonomill-" % destination.name, suffix=".tmp", dir=str(destination.parent))
    os.close(fd)
    temporary = Path(temporary)
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _copy_new(source, destination):
    """Write a .new recovery copy with O_EXCL so an existing user file is never replaced. BUG-06 (7 Dec 2026): setup runs on
    every container start, so a recovery copy that already holds this exact version is reused instead of adding another
    .new-N each start; a new copy appears only when the shipped version changes."""
    want = _sha(source)
    for index in range(10000):
        suffix = ".new" if index == 0 else ".new-%d" % index
        candidate = destination.with_name(destination.name + suffix)
        if candidate.is_file() and not candidate.is_symlink():
            try:
                if _sha(candidate) == want:
                    return candidate
            except OSError:
                pass
        try:
            fd = os.open(str(candidate), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        except FileExistsError:
            continue
        try:
            with open(source, "rb") as src, os.fdopen(fd, "wb") as dst:
                shutil.copyfileobj(src, dst)
            shutil.copystat(source, candidate)
            return candidate
        except Exception:
            try:
                candidate.unlink()
            except OSError:
                pass
            raise
    raise FileExistsError("Sonomill: could not reserve a unique .new recovery filename for %s" % destination.name)


def install(home=None, payload=None, log=print):
    """Copies the payload into home. -> dict(added, updated, kept_edited, removed, unchanged)."""
    home = Path(home or default_home())
    src = _validate_payload(payload if payload is not None else payload_dir())
    if src.resolve() == home.resolve(strict=False):
        raise SystemExit("Sonomill: the home folder is the app folder itself (%s); nothing to install" % home)
    if _is_checkout(home) and not (home / MANIFEST).is_file():
        raise SystemExit("Sonomill: %s is a git clone of Sonomill (the Docker install folder), not a home folder. Pick another "
                         "home with --home or SONO_HOME (the default is %s)." % (home, Path.home() / ("Sonomill" if os.name == "nt" else "sonomill-home")))
    payload = payload_files(src)
    if not payload:
        raise SystemExit("Sonomill: app payload is empty; nothing to install")
    home.mkdir(parents=True, exist_ok=True)
    stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "kept_edited": []}
    recovery_files = {}
    with _locked(home):
        old = _read_manifest(home)
        destinations = {rel: _safe_home_path(home, rel) for rel in payload}
        new = {}
        for rel in payload:
            s = src / rel
            d = destinations[rel]
            h = _sha(s)
            new[rel] = h
            if d.exists():
                cur = _sha(d)
                if cur == h:
                    stats["unchanged"] += 1
                    continue
                if rel in old and cur != old[rel]:
                    recovery_files[rel] = _copy_new(s, d)
                    stats["kept_edited"].append(rel)
                    new[rel] = old[rel]        # still "ours" at the old hash: a later upgrade can replace it once you revert
                    continue
                if rel not in old:
                    # a file with the same name that an earlier install did not write: yours, keep it
                    recovery_files[rel] = _copy_new(s, d)
                    stats["kept_edited"].append(rel)
                    new.pop(rel)
                    continue
                stats["updated"] += 1
            else:
                stats["added"] += 1
            d.parent.mkdir(parents=True, exist_ok=True)
            _atomic_copy(s, d)
        for rel, h in old.items():
            if rel in new:
                continue
            d = _safe_home_path(home, rel)
            try:
                if d.exists() and _sha(d) == h:
                    d.unlink()
                    stats["removed"] += 1
            except OSError:
                pass
        ver = version()
        fd, temporary = tempfile.mkstemp(prefix=".%s.sonomill-" % MANIFEST, suffix=".tmp", dir=str(home))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": ver, "installed": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": new}, f, indent=0)
        os.replace(temporary, home / MANIFEST)
    for rel, recovery in recovery_files.items():
        log("kept your edited %s; the new version is next to it as %s" % (rel, recovery.relative_to(home).as_posix()))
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
