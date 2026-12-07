"""Tests for .claude/hooks/guard.py (VAULT-02): Docker starts and served backup copies are refused."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / ".claude" / "hooks" / "guard.py"


def run(mode, tool_input, env=None):
    payload = json.dumps({"tool_name": "Bash" if mode == "bash" else "Write", "tool_input": tool_input})
    e = dict(os.environ, SONOMILL_HOOKS_SKIP_TESTS="1", **(env or {}))
    return subprocess.run([sys.executable, str(GUARD), mode], input=payload, capture_output=True,
                          text=True, cwd=ROOT, env=e, timeout=60)


class DockerGuard(unittest.TestCase):
    def test_docker_starts_are_blocked(self):
        for cmd in ("docker start audiomuse", "docker compose up -d", "cd x && docker-compose up",
                    'Start-Process "C:\\Program Files\\Docker\\Docker\\Docker Desktop.exe"',
                    "docker run --rm hello-world", "net start com.docker.service"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run("bash", {"command": cmd}).returncode, 2)

    def test_read_only_docker_and_other_commands_pass(self):
        for cmd in ("docker ps", "docker compose ps", "docker logs audiomuse", "ls docs", "git status",
                    "grep -r 'docker start' docs"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run("bash", {"command": cmd}).returncode, 0, cmd)

    def test_commit_passes_when_tests_are_skipped(self):
        self.assertEqual(run("bash", {"command": "git commit -m x"}).returncode, 0)


class ServedBackupGuard(unittest.TestCase):
    def test_backup_in_served_folder_is_blocked(self):
        for rel in ("sonoweb/static/app.js.bak-20261207", "site/index.html.bak", "dashboard/static/app/x.css~"):
            with self.subTest(rel=rel):
                self.assertEqual(run("write", {"file_path": str(ROOT / rel)}).returncode, 2)

    def test_normal_files_and_backups_elsewhere_pass(self):
        for rel in ("sonoweb/static/app.js", "site/index.html", "backups/app.js.bak-20261207", "docs/x.md"):
            with self.subTest(rel=rel):
                self.assertEqual(run("write", {"file_path": str(ROOT / rel)}).returncode, 0)

    def test_settings_file_wires_both_guards(self):
        cfg = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        commands = [h["command"] for m in cfg["hooks"]["PreToolUse"] for h in m["hooks"]]
        self.assertIn("python .claude/hooks/guard.py bash", commands)
        self.assertIn("python .claude/hooks/guard.py write", commands)


if __name__ == "__main__":
    unittest.main()
