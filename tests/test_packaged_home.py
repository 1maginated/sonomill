"""22 Dec 2026: Sonomill installed with pipx or Docker. The home folder holds the app's files, and the `sonomill` package lives
elsewhere (site-packages, /opt/sonomill). Code that looked for a moved script in <home>/sonomill/... broke there and only
there: Listeners > Add someone, password resets, and adding a playlist on My music. So this test installs a home folder the
way `sonomill setup` does and uses it with the package outside it."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUN = r"""
import importlib, os, sys
home, folder, what = sys.argv[1:4]
os.chdir(home)
sys.path[:0] = [os.path.join(home, folder)]
sys.path.append(home)
import sonomill
assert not os.path.realpath(sonomill.__file__).startswith(os.path.realpath(home)), sonomill.__file__
for x in what.split(","):
    mod, _, fn = x.partition(":")
    m = importlib.import_module(mod)
    if fn:
        assert callable(getattr(m, fn)().main), x
print("ok")
"""


class PackagedHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sono-packaged-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.site, cls.home = cls.tmp / "site", cls.tmp / "home"
        shutil.copytree(REPO / "sonomill", cls.site / "sonomill", ignore=shutil.ignore_patterns("__pycache__"))
        r = cls.py("-c", "import sys\nfrom sonomill import home\nhome.install(sys.argv[1], log=lambda *a: None)\n"
                   "home.first_run_files(sys.argv[1], log=lambda *a: None)", str(cls.home), SONO_PAYLOAD=str(REPO))
        if r.returncode:
            raise AssertionError(r.stderr[-1500:])

    @classmethod
    def py(cls, *args, **more):
        env = {k: v for k, v in os.environ.items() if not k.startswith("SONO_")}
        env.update(PYTHONPATH=str(cls.site), SONO_HOME=str(cls.home), PYTHONDONTWRITEBYTECODE="1", **more)
        return subprocess.run([sys.executable, *args], cwd=str(cls.tmp), env=env, capture_output=True, text=True, timeout=120)

    def ok(self, folder, what):
        r = self.py("-c", RUN, str(self.home), folder, what)
        self.assertEqual((r.returncode, r.stdout.strip()[-2:]), (0, "ok"), (what, r.stderr[-1500:]))

    def test_the_home_has_no_package_of_its_own(self):
        self.assertTrue((self.home / "dashboard" / "server.py").is_file())
        self.assertFalse((self.home / "sonomill").exists())

    def test_every_page_reaches_the_home_folder(self):
        """22 Dec 2026: Settings > Get started said "no such panel", because every file called setup.py was left out."""
        for folder in ("dashboard", "sonoweb"):
            here = {p.relative_to(REPO).as_posix() for p in (REPO / folder).rglob("*")
                    if p.suffix in (".py", ".js", ".css", ".html") and "__pycache__" not in p.parts and not p.name.startswith("_")}
            shipped = {p.relative_to(self.home).as_posix() for p in (self.home / folder).rglob("*") if p.is_file()}
            self.assertGreater(len(here), 20)
            self.assertEqual({f for f in here - shipped if "/_dev/" not in f}, set())
        self.assertFalse((self.home / "setup.py").exists(), "the build's own setup.py stays out")
        self.ok("dashboard", "panels.setup")

    def test_adding_a_listener(self):
        self.ok("dashboard", "panels.listeners:_adm")

    def test_password_resets(self):
        self.ok("dashboard", "resetapi:_adm")

    def test_my_music(self):
        self.ok("sonoweb", "mydash:_admin")

    def test_listeners_and_keys_are_the_home_folders_own(self):
        r = self.py("-c", "import sys; sys.path.append(sys.argv[1])\nfrom sonomill.core import sonokeys, users\n"
                    "print(users.CONFIG); print(users.SECRETS); print(sonokeys.store_file())", str(self.home))
        home = self.home.resolve()
        self.assertEqual([Path(x).resolve() for x in r.stdout.split("\n") if x],
                         [home / "users.json", home / "users.secrets.json", home / "dashboard" / "keys.secrets.json"], r.stderr[-800:])

    def test_every_dashboard_panel_loads(self):
        self.ok("dashboard", ",".join("panels." + p.stem for p in sorted((self.home / "dashboard" / "panels").glob("*.py"))
                                      if p.stem != "__init__"))

    def test_no_code_looks_for_the_package_in_the_home_folder(self):
        pat = re.compile(r"""(?:NAV|HERE|ROOT|parent|\])\)? */ *["']sonomill["'] */""")
        bad = []
        for d in ("dashboard", "sonoweb", "sonomill"):
            for p in (REPO / d).rglob("*.py"):
                if pat.search(p.read_text(encoding="utf-8")):
                    bad.append(p.relative_to(REPO).as_posix())
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
