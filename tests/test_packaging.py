r"""Packaging (30 Nov 2026): the installer that copies the app into a home folder, and the files Docker and pipx rely on.

Covered: a fresh install copies the app and writes the manifest; an upgrade replaces unedited files, keeps an edited one (the
new version lands next to it as .new), removes a file the new version dropped only when unedited, and never touches settings,
data or a same-named file it did not write; settings files are created once from their examples; the payload leaves out tests,
secrets, data and the plugin's Go source; pyproject.toml pins the same versions as requirements.txt; docker-compose.yml
runs only Navidrome without a profile (the original server's way) and the Sonomill services under "sonomill";
sonopaths' new settings (AI backend, cookies, path mapping).
"""
import json, os, re, shutil, sys, tempfile, unittest
from pathlib import Path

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
        self.write(self.src / "config.example.json", json.dumps({"nav": "C:\\x", "music": "D:\\y", "players": {}}))
        self.write(self.src / "users.example.json", "{}")
        self.write(self.src / "tests" / "test_x.py", "t")
        self.write(self.src / "users.json", "SECRET")
        self.write(self.src / "x.key", "SECRET")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def write(p, text):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_install_and_upgrade(self):
        st = H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual(st["added"], 5)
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

    def test_same_name_file_not_written_by_us_is_kept(self):
        self.write(self.home / "a.py", "someone else's")
        H.install(self.home, self.src, log=lambda *a: None)
        self.assertEqual((self.home / "a.py").read_text(), "someone else's")
        self.assertTrue((self.home / "a.py.new").exists())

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
            self.assertEqual(len(made), 2)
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
        for f in files:
            self.assertFalse(f.startswith(("tests/", ".git/", "sonomill/", "docker/")), f)
            self.assertFalse(f.endswith((".go", ".key", ".token", ".db")), f)
            self.assertNotIn(f, ("users.json", "users.secrets.json", "dashboard/config.json", ".env"))

    def test_pyproject_pins_match_requirements(self):
        req = {}
        for line in (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Za-z0-9_.\-]+)==(\S+)", line.strip())
            if m:
                req[m.group(1).lower()] = m.group(2)
        py = dict((a.lower(), b) for a, b in re.findall(r'"([A-Za-z0-9_.\-]+)==([^"]+)"', (REPO / "pyproject.toml").read_text()))
        self.assertEqual(req, py)

    def test_compose_profiles(self):
        text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
        nav = text.split("\n  navidrome:\n", 1)[1].split("\n  scheduler:\n", 1)[0]
        self.assertNotIn("profiles:", nav, "Navidrome runs without a profile, as on the original server")
        self.assertIn('profiles: ["sonomill"]', text)
        self.assertIn("COMPOSE_PROFILES=sonomill", (REPO / ".env.example").read_text(encoding="utf-8"))
        self.assertNotIn("0.0.0.0:", text, "no port is published on every interface")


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
        import sysstat
        idle, total = sysstat.cpu_times()
        self.assertGreaterEqual(total, idle)
        m = sysstat.mem()
        if m:
            self.assertGreater(m[0], 0)


if __name__ == "__main__":
    unittest.main()
