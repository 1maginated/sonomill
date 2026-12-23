"""Build hook (30 Nov 2026, packaging): puts the app files into the wheel as sonomill/_app, so `sonomill setup` can copy them
into the home folder. The list of files is sonomill.home.payload_files(), the same one the Docker entrypoint uses."""
import os, shutil, sys
from setuptools import setup
from setuptools.command.build_py import build_py

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sonomill.home import BUILD_FILE, build_version, package_version, payload_files  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


class BuildWithApp(build_py):
    def run(self):
        super().run()
        root = ROOT
        dest = os.path.join(self.build_lib, "sonomill", "_app")
        for rel in payload_files(root):
            d = os.path.join(dest, *rel.split("/"))
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(os.path.join(root, *rel.split("/")), d)
        with open(os.path.join(self.build_lib, "sonomill", BUILD_FILE), "w", encoding="utf-8") as f:
            f.write(build_version(root) + "\n")            # which Beta this is (sonomill/home.py version())


setup(version=package_version(ROOT), cmdclass={"build_py": BuildWithApp})
