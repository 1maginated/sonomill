r"""sonomill/mixes/audiomuse_setup.py, was audiomuse_setup.py (30 Nov 2026, playlist box #18): write audiomuse\.env for the AudioMuse-AI service, then (optionally) start it.

    python -m sonomill.mixes.audiomuse_setup             dry run: says what it would write, prints no secret
    python -m sonomill.mixes.audiomuse_setup --write     write audiomuse\.env (keeps any value already there, fills the missing ones)
    python -m sonomill.mixes.audiomuse_setup --write --up   ... and run docker compose up -d

AudioMuse-AI (AGPL-3.0) runs as its own Docker stack (audiomuse\docker-compose.yaml); Sonomill only calls its HTTP API.
Navidrome login: the service admin (navidrome-service.key, via nd_admin.service_login()), because AudioMuse must read every
listener's library. Random values are made for the AudioMuse password, API token, JWT secret and PostgreSQL password.
Nothing secret is ever printed; .env is git-ignored (the root .gitignore ignores every .env).
"""
import sonomill.mixes  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, secrets, subprocess, sys
from pathlib import Path

HERE = sonomill.mixes.app_folder()
AM_DIR = HERE / "audiomuse"
ENV = AM_DIR / ".env"
COMPOSE = AM_DIR / "docker-compose.yaml"
SECRET_KEYS = ("POSTGRES_PASSWORD", "AUDIOMUSE_PASSWORD", "API_TOKEN", "JWT_SECRET", "NAVIDROME_PASSWORD")
DEFAULTS = {"TZ": "UTC", "POSTGRES_USER": "audiomuse", "AUDIOMUSE_USER": "sonomill", "FRONTEND_PORT": "8010",
            "NAVIDROME_URL": "http://navidrome:4533", "NAVIDROME_NETWORK": "navidrome_default",
            "LYRICS_ENABLED": "false", "CHROMAPRINT_COLLECTION_ENABLED": "false", "NEURAL_FINGERPRINT_ENABLED": "false",
            "AUDIOMUSE_WORKER_CPUS": "6"}


def read_env(path=ENV):
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def plan(current, login):
    """The full .env dict: current values win, then defaults, then fresh random secrets. login = (user, pw) or None."""
    env = dict(DEFAULTS)
    env.update({k: v for k, v in current.items() if v})
    if login and not current.get("NAVIDROME_USER"):
        env["NAVIDROME_USER"], env["NAVIDROME_PASSWORD"] = login
    for k in ("POSTGRES_PASSWORD", "AUDIOMUSE_PASSWORD", "API_TOKEN", "JWT_SECRET"):
        if not env.get(k):
            env[k] = secrets.token_urlsafe(32)
    return env


def render(env):
    lines = ["# Written by audiomuse_setup.py. Secrets: keep private, never commit (git-ignored)."]
    lines += ["%s=%s" % (k, env[k]) for k in sorted(env)]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--up", action="store_true")
    a = ap.parse_args(argv)
    from sonomill.accounts import navidrome as nd_admin
    login = nd_admin.service_login() or nd_admin.admin_login()
    cur = read_env()
    env = plan(cur, login)
    missing = [k for k in ("NAVIDROME_USER", "NAVIDROME_PASSWORD") if not env.get(k)]
    for k in sorted(env):
        shown = "(set)" if k in SECRET_KEYS or k == "NAVIDROME_USER" else env[k]
        print("  %-32s %s%s" % (k, shown, "" if k in cur else "   <- new"))
    if missing:
        sys.exit("No Navidrome admin login found (run python -m sonomill.accounts.set_login --service). Nothing written.")
    if not a.write:
        print("Dry run. Add --write to save %s." % ENV)
        return 0
    ENV.write_text(render(env), encoding="utf-8")
    print("wrote", ENV)
    if a.up:
        r = subprocess.run(["docker", "compose", "-f", str(COMPOSE), "--env-file", str(ENV), "up", "-d"])
        return r.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
