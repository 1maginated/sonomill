"""Create the per-install Sonomill Worker token (worker/worker.token) consumed by laptop_ctl.py; never displays the token."""
from __future__ import annotations

import argparse
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sonopaths


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a unique Sonomill Worker token")
    parser.add_argument("--rotate", action="store_true", help="replace an existing token (requires restarting both sides)")
    args = parser.parse_args()
    path = sonopaths.NAV / "worker" / "worker.token"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not args.rotate:
        print("A token already exists at %s. Use --rotate only if you intend to replace it." % path)
        return 2
    token = secrets.token_urlsafe(48)
    if args.rotate:
        # Keep rotation recoverable without exposing the prior token or overwriting it.
        backup = path.with_name("worker.token.previous")
        if path.exists():
            if backup.exists():
                print("Refusing to rotate: %s already exists; move it aside manually first." % backup)
                return 2
            os.replace(path, backup)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(token + "\n")
    print("Created a unique token at %s. Transfer this file privately to the Worker computer's installer; it was not printed." % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
