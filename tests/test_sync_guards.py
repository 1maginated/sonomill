r"""OPS-04 (20 Nov 2026): the guards on the laptop -> server path, tested on throw-away git repos.

git-apply-laptop.ps1 is what the server's Git Auto Sync runs before it pushes: it brings laptop commits from the "agent" remote into
the live tree, but only when every guard passes. These tests build, in a temporary folder, a bare repo (the remote), a "server"
clone (the live tree) and a "laptop" clone, then run the real script with -Repo/-Remote/-LogFile pointed at them. Nothing outside
the temporary folder is touched. Windows only (PowerShell, git, tar).
Covered: a clean fast-forward with .bak-laptop backups; a disjoint merge; both sides changing one file (exit 3); uncommitted live
edits in an incoming file (exit 2); an incoming key-like file (exit 6, the "fake key test"); an incoming .py or .ps1 that does
not parse (exit 6); the dry run changing nothing; and rollback of an applied commit (git revert, and the .bak-laptop copy)."""
import glob, os, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "git-apply-laptop.ps1")
ENV = dict(os.environ, GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="test",
           GIT_COMMITTER_EMAIL="t@example.invalid", GIT_TERMINAL_PROMPT="0")


def git(cwd, *args, check=True):
    p = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "init.defaultBranch=main"] + list(args), cwd=cwd, env=ENV,
                       capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), p.stderr.strip()))
    return p.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


@unittest.skipUnless(os.name == "nt" and shutil.which("git") and os.path.exists(SCRIPT), "needs Windows, git and git-apply-laptop.ps1")
class SyncGuardsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sync-guards-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bare, self.server, self.laptop = (os.path.join(self.tmp, n) for n in ("remote.git", "server", "laptop"))
        self.log = os.path.join(self.tmp, "git-apply.log")
        git(self.tmp, "init", "--bare", "-b", "main", self.bare)
        os.makedirs(self.server)
        git(self.server, "init", "-b", "main")
        git(self.server, "config", "core.autocrlf", "false")   # repo-local, so the script's own git calls agree with these helpers
        git(self.server, "remote", "add", "agent", self.bare)
        write(os.path.join(self.server, "a.py"), "print('a v1')\n")
        write(os.path.join(self.server, "b.txt"), "b v1\n")
        write(os.path.join(self.server, "c.ps1"), "Write-Host 'c v1'\n")
        git(self.server, "add", "-A"); git(self.server, "commit", "-m", "base")
        git(self.server, "push", "-q", "agent", "main")
        git(self.tmp, "clone", "-q", self.bare, self.laptop)
        git(self.laptop, "config", "core.autocrlf", "false")

    def laptop_commit(self, files, msg="laptop work"):
        for name, text in files.items():
            write(os.path.join(self.laptop, name), text)
        git(self.laptop, "add", "-A"); git(self.laptop, "commit", "-q", "-m", msg)
        git(self.laptop, "push", "-q", "origin", "main")

    def server_commit(self, files, msg="server work"):
        for name, text in files.items():
            write(os.path.join(self.server, name), text)
        git(self.server, "add", "-A"); git(self.server, "commit", "-q", "-m", msg)

    def apply(self, *extra):
        p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, "-Repo", self.server,
                            "-Remote", "agent", "-Branch", "main", "-LogFile", self.log] + list(extra),
                           capture_output=True, text=True, env=ENV, timeout=180)
        log = read(self.log) if os.path.exists(self.log) else ""
        return p.returncode, log + p.stdout

    def head(self):
        return git(self.server, "rev-parse", "HEAD")

    # ---------------------------------------------------------------- the normal paths
    def test_fast_forward_applies_and_backs_up_overwritten_files(self):
        self.laptop_commit({"a.py": "print('a v2')\n", "new.md": "hello\n"})
        code, out = self.apply()
        self.assertEqual(code, 0, out)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('a v2')\n")
        self.assertTrue(os.path.exists(os.path.join(self.server, "new.md")))
        baks = glob.glob(os.path.join(self.server, "a.py.bak-laptop-*"))
        self.assertEqual(len(baks), 1, "no .bak-laptop copy of the overwritten file")
        self.assertEqual(read(baks[0]), "print('a v1')\n")
        self.assertIn("APPLIED (fast-forward)", out)

    def test_dry_run_changes_nothing(self):
        self.laptop_commit({"a.py": "print('a v2')\n"})
        before = self.head()
        code, out = self.apply("-DryRun")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), before)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('a v1')\n")
        self.assertIn("DRY RUN", out)

    def test_disjoint_changes_are_merged(self):
        self.laptop_commit({"a.py": "print('a v2')\n"})
        self.server_commit({"b.txt": "b v2 (server)\n"})
        code, out = self.apply()
        self.assertEqual(code, 0, out)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('a v2')\n")
        self.assertEqual(read(os.path.join(self.server, "b.txt")), "b v2 (server)\n")
        self.assertIn("APPLIED (merge)", out)

    # ---------------------------------------------------------------- the guards
    def test_both_sides_changed_the_same_file_is_blocked(self):
        self.laptop_commit({"a.py": "print('laptop')\n"})
        self.server_commit({"a.py": "print('server')\n"})
        before = self.head()
        code, out = self.apply()
        self.assertEqual(code, 3, out)
        self.assertEqual(self.head(), before)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('server')\n")

    def test_uncommitted_live_edit_in_an_incoming_file_is_blocked(self):
        self.laptop_commit({"a.py": "print('laptop')\n"})
        write(os.path.join(self.server, "a.py"), "print('live edit, not committed')\n")
        code, out = self.apply()
        self.assertEqual(code, 2, out)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('live edit, not committed')\n")

    def test_fake_key_file_is_blocked(self):
        self.laptop_commit({"service.key": "FAKE-KEY-0000-NOT-A-SECRET\n", "a.py": "print('a v2')\n"})
        before = self.head()
        code, out = self.apply()
        self.assertEqual(code, 6, out)
        self.assertEqual(self.head(), before)
        self.assertFalse(os.path.exists(os.path.join(self.server, "service.key")))
        self.assertIn("secret/db list", out)

    def test_database_file_is_blocked(self):
        self.laptop_commit({"copy.db": "not really a database\n"})
        code, out = self.apply()
        self.assertEqual(code, 6, out)

    # 23 Nov 2026 (OPS-04): the shared lists in sync-guards.ps1
    def test_receiver_token_and_secret_backup_are_blocked(self):
        self.laptop_commit({"digest/users/u9/receiver-token.txt": "FAKE\n", "users.secrets.json.bak-x": "{}\n"})
        code, out = self.apply()
        self.assertEqual(code, 6, out)

    def test_guarded_file_is_held_until_approved(self):
        self.laptop_commit({"users.json": "{\"owner_device_ips\": []}\n", "a.py": "print('a v2')\n"})
        before = self.head()
        code, out = self.apply()
        self.assertEqual(code, 7, out)
        self.assertIn("HELD", out)
        self.assertEqual(self.head(), before)
        self.assertFalse(os.path.exists(os.path.join(self.server, "users.json")))
        code, out = self.apply("-ApproveHeld")
        self.assertEqual(code, 0, out)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('a v2')\n")

    def test_python_that_does_not_parse_is_blocked(self):
        self.laptop_commit({"a.py": "def broken(:\n    pass\n"})
        before = self.head()
        code, out = self.apply()
        self.assertEqual(code, 6, out)
        self.assertEqual(self.head(), before)
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('a v1')\n")

    def test_powershell_that_does_not_parse_is_blocked(self):
        self.laptop_commit({"c.ps1": "if ($true) { Write-Host 'missing brace'\n"})
        code, out = self.apply()
        self.assertEqual(code, 6, out)
        self.assertEqual(read(os.path.join(self.server, "c.ps1")), "Write-Host 'c v1'\n")

    # ---------------------------------------------------------------- rollback after an apply
    def test_applied_commit_can_be_rolled_back(self):
        self.laptop_commit({"a.py": "print('a v2')\n"})
        self.assertEqual(self.apply()[0], 0)
        git(self.server, "revert", "--no-edit", "HEAD")                  # rollback 1: revert the laptop commit
        self.assertEqual(read(os.path.join(self.server, "a.py")), "print('a v1')\n")
        bak = glob.glob(os.path.join(self.server, "a.py.bak-laptop-*"))[0]  # rollback 2: the .bak-laptop copy holds the old file
        self.assertEqual(read(bak), "print('a v1')\n")
        self.assertEqual(git(self.server, "status", "--porcelain", "--untracked-files=no"), "", "revert left the tree dirty")


if __name__ == "__main__":
    unittest.main()
