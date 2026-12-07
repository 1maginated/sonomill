"""Claude Code hooks for the Sonomill repo (VAULT-02, docs/ROADMAP.md).

One script, three guards, chosen by the first argument:

  bash   PreToolUse on Bash.  Refuses commands that start Docker (owner rule after the 2 Dec 2026 outage)
         and runs the test suite before a `git commit`; a failing suite refuses the commit.
  write  PreToolUse on Write/Edit.  Refuses writing a backup copy (*.bak*) inside a served folder
         (site/, dashboard/static/, sonoweb/static/), the cause of SEC-01.

Standard library only, so it works on the Windows server and in Linux cloud sessions.
Reads the hook payload as JSON on stdin. Exit code 2 blocks the tool call and shows stderr to Claude.
Set SONOMILL_HOOKS_SKIP_TESTS=1 to skip the test run (for example on a docs-only commit you already tested).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVED = ("site/", "dashboard/static/", "sonoweb/static/")

DOCKER_START = re.compile(
    r"""(?ix)
    (^|[\s;&|(])(
        docker(\.exe)?\s+(start|run|compose\s+up|-compose\s+up|desktop\s+start|context\s+use)\b
      | docker-compose(\.exe)?\s+up\b
      | com\.docker\.backend
      | ["']?docker\s+desktop(\.exe)?["']?
      | start-process\b[^\n]*docker
      | net\s+start\s+com\.docker
      | wsl(\.exe)?\s+[^\n]*docker-desktop
    )""")
GIT_COMMIT = re.compile(r"(^|[\s;&|(])git(\s+-C\s+\S+)?\s+commit\b")


def block(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(2)


def check_bash(command: str) -> None:
    if DOCKER_START.search(command):
        block("Blocked by .claude/hooks/guard.py: never start Docker from an agent shell (owner rule, "
              "2 Dec 2026 outage). Ask the owner to start Docker Desktop themselves.")
    if GIT_COMMIT.search(command) and os.environ.get("SONOMILL_HOOKS_SKIP_TESTS") != "1":
        proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
                              cwd=ROOT, capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-25:])
            block("Blocked by .claude/hooks/guard.py: the tests fail, so the commit was not made. "
                  "Fix them first (CI runs the same command).\n" + tail)


def check_write(file_path: str) -> None:
    try:
        rel = Path(file_path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return
    name = rel.rsplit("/", 1)[-1].lower()
    if rel.startswith(SERVED) and (".bak" in name or name.endswith(("~", ".orig"))):
        block(f"Blocked by .claude/hooks/guard.py: {rel} is a backup copy inside a served folder, where anyone "
              "could download it (SEC-01). Put backups outside site/, dashboard/static/ and sonoweb/static/.")


def main(argv: list[str]) -> None:
    mode = argv[1] if len(argv) > 1 else ""
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return
    tool_input = payload.get("tool_input") or {}
    if mode == "bash":
        check_bash(str(tool_input.get("command", "")))
    elif mode == "write":
        check_write(str(tool_input.get("file_path", "")))


if __name__ == "__main__":
    main(sys.argv)
