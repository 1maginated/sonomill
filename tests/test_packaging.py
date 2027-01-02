r"""Packaging (30 Nov 2026): the installer that copies the app into a home folder, and the files Docker and pipx rely on.

Covered: a fresh install copies the app and writes the manifest; an upgrade replaces unedited files, keeps an edited one (the
new version lands next to it as .new), removes a file the new version dropped only when unedited, and never touches settings,
data or a same-named file it did not write; settings files are created once from their examples; the payload leaves out tests,
secrets, data and the plugin's Go source; pyproject.toml pins the same versions as requirements.txt; docker-compose.yml
runs only Navidrome without a profile (the original server's way) and the Sonomill services under "sonomill";
sonopaths' new settings (AI backend, cookies, path mapping).
"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from sonomill import home as H  # noqa: E402


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-pkg-"))
        self.src, self.home = self.tmp / "src", self.tmp / "home"
        self.write(self.src / "a.py", "v1")
        self.write(self.src / "dashboard" / "b.py", "v1")
        self.write(self.src / "old.py", "v1")
        self.write(self.src / "scheduler.py", "scheduler")
        self.write(self.src / "sonopaths.py", "paths")
        self.write(self.src / "listen_receiver.py", "receiver")
        self.write(self.src / "dashboard" / "server.py", "server")
        self.write(self.src / "config.example.json", json.dumps({"nav": "C:\\x", "music": "D:\\y", "players": {}}))
        self.write(self.src / "users.example.json", "{}")
        self.write(self.src / "users.secrets.example.json", "{}")
        self.write(self.src / "tests" / "test_x.py", "t")
        self.write(self.src / "users.json", "SECRET")
        self.write(self.src / "x.key", "SECRET")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_private_local_folder_is_never_shipped(self):
        self.write(self.src / "local" / "panels" / "mine.py", "PRIVATE")
        files = H.payload_files(self.src)
        self.assertIn("dashboard/b.py", files)
        self.assertFalse([f for f in files if f.startswith("local/")])

    @staticmethod
    def write(p, text):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_install_and_upgrade(self):
        st = H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual(st["added"], 10)
        self.assertFalse((self.home / "tests").exists())
        self.assertFalse((self.home / "users.json").exists(), "a settings file in the payload folder is never shipped")
        self.assertFalse((self.home / "x.key").exists())
        man = json.loads((self.home / H.MANIFEST).read_text())["files"]
        self.assertIn("dashboard/b.py", man)

        # the user's own state and an edit
        self.write(self.home / "users.json", "mine")
        self.write(self.home / "digest" / "runs.jsonl", "data")
        self.write(self.home / "dashboard" / "b.py", "my edit")
        # the new version: a.py and b.py change, old.py is gone, new.py is new
        self.write(self.src / "a.py", "v2")
        self.write(self.src / "dashboard" / "b.py", "v2")
        (self.src / "old.py").unlink()
        self.write(self.src / "new.py", "v2")
        st = H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual((self.home / "a.py").read_text(), "v2")
        self.assertEqual((self.home / "dashboard" / "b.py").read_text(), "my edit", "an edited file is kept")
        self.assertEqual((self.home / "dashboard" / "b.py.new").read_text(), "v2")
        self.assertEqual(st["kept_edited"], ["dashboard/b.py"])
        self.assertFalse((self.home / "old.py").exists(), "a dropped, unedited file is removed")
        self.assertTrue((self.home / "new.py").exists())
        self.assertEqual((self.home / "users.json").read_text(), "mine")
        self.assertEqual((self.home / "digest" / "runs.jsonl").read_text(), "data")

    def test_an_installed_beta_knows_its_version(self):
        """22 Dec 2026: beta 49 installed with pipx said 0.3.0 and offered beta 49 as an update."""
        import updatecheck
        from sonomill import __version__
        self.assertEqual(H.version(), __version__)                               # a git copy: no build file
        made = Path(H.__file__).with_name(H.BUILD_FILE)
        read = Path.read_text
        for said, want in (("0.3.1-beta.49\n", "0.3.1-beta.49"), ("\n", __version__), ("main", __version__)):
            with mock.patch.object(Path, "read_text", lambda p, *a, **k: said if p == made else read(p, *a, **k)):
                self.assertEqual(H.version(), want)
                H.install(self.home, self.src, log=lambda *a: None)
                self.assertEqual(updatecheck.installed(self.home), want)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_the_build_reads_its_version_from_the_tag_or_the_docker_build(self):
        self.assertEqual(H.build_version(self.src, {"SONO_BUILD": "v0.3.1-beta.7"}), "0.3.1-beta.7")
        self.assertEqual(H.build_version(self.src, {"SONO_BUILD": "nightly"}), "")
        self.assertEqual(H.build_version(self.src, {}), "")                      # no git folder
        repo = self.tmp / "repo"
        repo.mkdir()

        def git(*a):
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                            "-c", "tag.gpgsign=false", *a], check=True, capture_output=True)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "one")
        self.assertEqual(H.build_version(repo, {}), "")
        for t in ("v0.3.1-beta.9", "v0.3.1-beta.10", "site-7"):
            git("tag", t)
        self.assertEqual(H.build_version(repo, {}), "0.3.1-beta.10")
        git("commit", "-q", "--allow-empty", "-m", "two")
        self.assertEqual(H.build_version(repo, {}), "0.3.1-beta.10")              # after a Beta, before the next one
        git("tag", "v0.4.0")
        git("tag", "v0.3.1-beta.11")
        self.assertEqual(H.build_version(repo, {}), "0.4.0")
        # 24 Dec 2026: a Beta of 0.5.1 came out before 0.5.0 itself
        git("tag", "v0.5.1-beta.1")
        git("commit", "-q", "--allow-empty", "-m", "three")
        self.assertEqual(H.build_version(repo, {}), "0.5.1-beta.1")
        git("tag", "v0.5.0")
        self.assertEqual(H.build_version(repo, {}), "0.5.0")
        self.assertIn("SONO_BUILD=${TAG#v}", (REPO / ".github" / "workflows" / "images.yml").read_text(encoding="utf-8"))
        self.assertIn("ARG SONO_BUILD", (REPO / "Dockerfile").read_text(encoding="utf-8"))

    def test_the_package_has_the_betas_own_number(self):
        # 23 Dec 2026: every Beta was "sonomill 0.3.0" to pipx, which then called a real upgrade "unchanged"
        from sonomill import __version__
        for said, want in (("0.3.1-beta.54", "0.3.1b54"), ("v0.4.0", "0.4.0"), ("nightly", __version__)):
            self.assertEqual(H.package_version(self.src, {"SONO_BUILD": said}), want)
        self.assertEqual(H.package_version(self.src, {}), __version__)
        self.assertIn("setup(version=package_version(ROOT)", (REPO / "setup.py").read_text(encoding="utf-8"))
        self.assertNotIn("[tool.setuptools.dynamic]", (REPO / "pyproject.toml").read_text(encoding="utf-8"))   # it would win

    def test_same_name_file_not_written_by_us_is_kept(self):
        self.write(self.home / "a.py", "someone else's")
        self.write(self.home / "a.py.new", "owner's recovery copy")
        H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual((self.home / "a.py").read_text(), "someone else's")
        self.assertEqual((self.home / "a.py.new").read_text(), "owner's recovery copy")
        self.assertEqual((self.home / "a.py.new-1").read_text(), "v1")

    def test_empty_payload_is_rejected_before_home_creation(self):
        empty = self.tmp / "empty-payload"
        empty.mkdir()
        with self.assertRaisesRegex(SystemExit, "payload"):
            H.install(self.home, empty, log=lambda *a: None)
        self.assertFalse(self.home.exists())

    def test_blank_payload_override_is_rejected(self):
        with mock.patch.dict(os.environ, {"SONO_PAYLOAD": " "}):
            with self.assertRaisesRegex(SystemExit, "payload"):
                H.payload_dir()

    def test_manifest_path_cannot_delete_outside_home(self):
        import hashlib
        self.home.mkdir()
        outside = self.tmp / "outside.py"
        outside.write_text("keep", encoding="utf-8")
        manifest = {"files": {"../outside.py": hashlib.sha256(b"keep").hexdigest()}}
        self.write(self.home / H.MANIFEST, json.dumps(manifest))

        with self.assertRaisesRegex(SystemExit, "manifest|path|home"):
            H.install(self.home, self.src, log=lambda *a: None)

        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    def test_destination_junction_cannot_escape_home(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.home.mkdir()
        link = self.home / "redirect"
        if os.name == "nt":
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)],
                                    capture_output=True, text=True)
            if result.returncode:
                self.skipTest("directory junction creation failed: %s" % result.returncode)
        else:
            try:
                link.symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError) as e:
                self.skipTest("directory symlinks are unavailable: %s" % type(e).__name__)
        self.write(self.src / "redirect" / "escaped.py", "payload")

        with self.assertRaisesRegex(SystemExit, "symlink|outside|home|path"):
            H.install(self.home, self.src, log=lambda *a: None)

        self.assertFalse((outside / "escaped.py").exists())

    def test_existing_new_file_is_preserved_for_edited_app_file(self):
        H.install(self.home, self.src, log=lambda *a: None)
        self.write(self.home / "a.py", "owner edit")
        self.write(self.home / "a.py.new", "owner recovery copy")
        self.write(self.src / "a.py", "v2")

        H.install(self.home, self.src, log=lambda *a: None)

        self.assertEqual((self.home / "a.py").read_text(), "owner edit")
        self.assertEqual((self.home / "a.py.new").read_text(), "owner recovery copy")
        self.assertEqual((self.home / "a.py.new-1").read_text(), "v2")

    def test_repeated_starts_do_not_pile_up_recovery_copies(self):
        """BUG-06 (7 Dec 2026): each container start runs setup; the same new version must not add .new-1, .new-2 ..."""
        H.install(self.home, self.src, log=lambda *a: None)
        self.write(self.home / "a.py", "owner edit")
        self.write(self.home / "a.py.new", "owner recovery copy")
        self.write(self.src / "a.py", "v2")
        for _ in range(4):
            H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual(sorted(p.name for p in self.home.glob("a.py.new*")), ["a.py.new", "a.py.new-1"])
        self.assertEqual((self.home / "a.py.new").read_text(), "owner recovery copy")
        self.write(self.src / "a.py", "v3")                       # a real upgrade adds exactly one more
        H.install(self.home, self.src, log=lambda *a: None)
        H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual((self.home / "a.py.new-2").read_text(), "v3")
        self.assertFalse((self.home / "a.py.new-3").exists())

    def test_windows_lock_timeout_never_grants_critical_section(self):
        class AlwaysBusy:
            LK_NBLCK = 1
            def __init__(self):
                self.calls = 0
            def locking(self, fd, mode, length):
                self.calls += 1
                raise OSError("busy")

        fake = AlwaysBusy()
        with mock.patch.object(H.time, "sleep"):
            with self.assertRaisesRegex(TimeoutError, "lock"):
                with tempfile.TemporaryFile() as f:
                    H._acquire_windows_lock(f, fake, attempts=3, delay=0)
        self.assertEqual(fake.calls, 3)

    def test_edited_dropped_file_is_kept(self):
        H.install(self.home, self.src, log=lambda *a: None)
        self.write(self.home / "old.py", "edited")
        (self.src / "old.py").unlink()
        H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual((self.home / "old.py").read_text(), "edited")

    def test_first_run_files(self):
        H.install(self.home, self.src, log=lambda *a: None)
        old = os.environ.pop("SONO_CONFIG", None)
        try:
            made = H.first_run_files(self.home, log=lambda *a: None)
            self.assertEqual(len(made), 3)
            cfg = json.loads((self.home / "dashboard" / "config.json").read_text())
            self.assertNotIn("nav", cfg, "the example's Windows folders are not copied into a new install")
            self.assertEqual(cfg["scheduler"], "builtin")
            self.write(self.home / "users.json", "mine")
            self.assertEqual(H.first_run_files(self.home, log=lambda *a: None), [])
            self.assertEqual((self.home / "users.json").read_text(), "mine")
        finally:
            if old is not None:
                os.environ["SONO_CONFIG"] = old


class RepoFilesTest(unittest.TestCase):
    def test_payload_of_this_repo(self):
        files = H.payload_files(REPO)
        self.assertIn("scheduler.py", files)
        self.assertIn("schedule.default.json", files)
        self.assertIn("dashboard/server.py", files)
        self.assertIn("navidrome-plugin/dist/sonomill.ndp", files)
        self.assertIn("contrib/windows/Register-DigestTask.ps1", files)      # optional Windows tasks ship (cleanup stage 3)
        for f in files:
            self.assertFalse(f.startswith(("tests/", ".git/", "sonomill/", "docker/", "tools/")), f)   # tools/ is for developers
            self.assertFalse(f.endswith((".go", ".key", ".token", ".db")), f)
            self.assertNotIn(f, ("users.json", "users.secrets.json", "dashboard/config.json", ".env"))

    def test_pyproject_pins_match_requirements(self):
        req = {}
        for line in (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Za-z0-9_.\-]+)==(.+)", line.split("#")[0].strip())
            if m:
                req[m.group(1).lower()] = m.group(2)
        text = (REPO / "pyproject.toml").read_text()        # 'single quotes' around a pin with a condition
        py = dict((a.lower(), b) for a, b in re.findall(r'"([A-Za-z0-9_.\-]+)==([^"]+)"', text)
                  + re.findall(r"'([A-Za-z0-9_.\-]+)==([^']+)'", text))
        self.assertEqual(req, py)

    def test_the_windows_steps_install_git_before_pipx_needs_it(self):
        # 23 Dec 2026: "pipx install git+https://..." stops on a clean Windows without Git, and so does pipx itself in the
        # window that was open while winget ran.
        for name in ("INSTALL.md", "site/index.html"):
            text = (REPO / name).read_text(encoding="utf-8")
            text = text[text.index("winget install"):]
            order = [text.index(x) for x in ("Git.Git", "Python.Python.3.13", "py -3.13 -m pip install --user pipx",
                                             "pipx ensurepath", "pipx install git+https")]
            self.assertEqual(order, sorted(order), name)
            self.assertIn("new", text[order[1]:order[2]], name)
            self.assertIn("new", text[order[3]:order[4]], name)

    def test_compose_profiles(self):
        text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
        nav = text.split("\n  navidrome:\n", 1)[1].split("\n  scheduler:\n", 1)[0]
        self.assertNotIn("profiles:", nav, "Navidrome runs without a profile, as on the original server")
        self.assertIn('profiles: ["sonomill"]', text)
        self.assertIn("COMPOSE_PROFILES=sonomill", (REPO / ".env.example").read_text(encoding="utf-8"))
        self.assertNotIn("0.0.0.0:", text, "no port is published on every interface")
        self.assertIn('user: "${PUID:-1000}:${PGID:-1000}"', text)
        self.assertIn("- ALL", text)
        self.assertIn("no-new-privileges:true", text)
        # BUG-05 (7 Dec 2026): yt-dlp updates go to the home volume (writable by the non-root user), never into the image
        entry = (REPO / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("SONO_YTDLP_UPDATE", text)
        self.assertIn('--no-deps --target "$TOOLS.new" yt-dlp yt-dlp-ejs deno', entry)
        self.assertIn('PATH="$TOOLS/bin:$PATH"', entry)

    def test_yt_dlp_comes_with_what_it_needs_for_youtube(self):
        # 23 Dec 2026: the plain package has neither its YouTube scripts nor a program to run them
        for name in ("pyproject.toml", "Dockerfile"):
            self.assertIn('"yt-dlp[default,deno]>=', (REPO / name).read_text(encoding="utf-8"), name)

    def test_new_folders_are_handed_to_the_container_user(self):
        # G3a (9 Dec 2026): on Linux, Docker creates missing bind folders as root; init-folders hands them to PUID:PGID
        text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
        init = text.split("\n  init-folders:\n", 1)[1].split("\n  navidrome:\n", 1)[0]
        for host in ("SONO_HOME_DIR", "SONO_MUSIC_DIR", "SONO_LIBRARY", "SONO_LISTENERS", "SONO_BACKUP_DIR"):
            self.assertIn("${" + host, init, host)
        self.assertIn("- CHOWN", init)
        self.assertIn("find ", init, "a folder that holds files is left alone")
        anchor = text.split("x-sonomill: &sonomill\n", 1)[1].split("\nservices:\n", 1)[0]
        sched = text.split("\n  scheduler:\n", 1)[1].split("\n  dashboard:\n", 1)[0]
        nav = text.split("\n  navidrome:\n", 1)[1].split("\n  scheduler:\n", 1)[0]
        for part in (anchor, sched, nav):
            self.assertIn("init-folders:", part)
            self.assertIn("service_completed_successfully", part)
        self.assertIn("required: false", nav, "a Navidrome-only setup has no init-folders")

    def test_plugin_archive_contains_current_manifest_and_receiver_host(self):
        source = json.loads((REPO / "navidrome-plugin" / "manifest.json").read_text(encoding="utf-8"))
        archive = REPO / "navidrome-plugin" / "dist" / "sonomill.ndp"
        with zipfile.ZipFile(archive) as ndp:
            packaged = json.loads(ndp.read("manifest.json").decode("utf-8"))
        self.assertEqual(packaged, source)
        self.assertIn("receiver", packaged["permissions"]["http"]["requiredHosts"])
        # BUG-07 (7 Dec 2026): the default must reach the receiver's plugin route, not its Web Scrobbler route
        default = packaged["config"]["schema"]["properties"]["event_url"]["default"]
        self.assertTrue(default.endswith(":8766/plugin"), default)
        self.assertNotEqual(packaged["version"], "0.1.0", "a changed package needs a new version")


class ServiceCommandTest(unittest.TestCase):
    def test_service_command_quoting(self):
        from sonomill import cli
        argv = cli.service_argv("/home/a b/Sono mill")
        self.assertEqual(argv[-3:], ["run", "--home", "/home/a b/Sono mill"])
        self.assertEqual(cli._systemd_quote("/home/a b"), '"/home/a b"')
        self.assertEqual(cli._systemd_quote("/plain"), "/plain")
        self.assertEqual(cli._systemd_quote("50%"), "50%%")


class SettingsTest(unittest.TestCase):
    def test_llm_base_and_cookies(self):
        import sonopaths as s
        saved = dict(s.CFG)
        try:
            for k in ("ai_url", "ai_host", "ai_backend"):
                s.CFG.pop(k, None)
            self.assertEqual(s.llm_base("lmstudio"), "http://127.0.0.1:1234/v1")
            self.assertEqual(s.llm_base("ollama"), "http://127.0.0.1:11434/v1")
            self.assertIsNone(s.llm_base("off"))
            s.CFG["ai_host"] = "ollama"
            self.assertEqual(s.llm_base("ollama"), "http://ollama:11434/v1")
            s.CFG["ai_url"] = "http://box:8080"
            self.assertEqual(s.llm_base("openai"), "http://box:8080/v1")
        finally:
            s.CFG.clear(); s.CFG.update(saved)
        self.assertEqual(s.ytdlp_cookie_args(""), [])
        self.assertEqual(s.ytdlp_cookie_args("none"), [])
        self.assertEqual(s.ytdlp_cookie_args("firefox"), ["--cookies-from-browser", "firefox"])
        self.assertEqual(s.ytdlp_cookie_args("/sonomill/cookies.txt"), ["--cookies", "/sonomill/cookies.txt"])

    def test_local_path(self):
        import sonopaths as s
        self.assertEqual(s.local_path("C:\\navidrome\\digest\\x.log"), os.path.join(str(s.NAV), "digest", "x.log"))
        self.assertEqual(s.local_path("D:\\Music"), str(s.MUSIC))
        self.assertEqual(s.local_path("{music}/covers"), os.path.join(str(s.MUSIC), "covers"))
        self.assertEqual(s.local_path("E:\\elsewhere"), "E:\\elsewhere")

    def test_sysstat(self):
        from sonomill.ops import sysstat
        idle, total = sysstat.cpu_times()
        self.assertGreaterEqual(total, idle)
        m = sysstat.mem()
        if m:
            self.assertGreater(m[0], 0)


if __name__ == "__main__":
    unittest.main()
