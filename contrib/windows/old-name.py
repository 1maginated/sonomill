"""Lets a script name from before the sonomill package keep working in another folder, such as the music folder.

Copy this file there under the old name (daily-mixes.py, prune-removed.py, ...). Run, it starts the app's own code for that
name, so updates reach it. It finds the app through SONO_NAV, or a sonomill-home.txt beside it with the app folder's path.
"""
import os
import runpy
import sys


def app_folder():
    here = os.path.dirname(os.path.abspath(__file__))
    if os.environ.get("SONO_NAV"):
        return os.environ["SONO_NAV"]
    try:
        with open(os.path.join(here, "sonomill-home.txt"), encoding="utf-8-sig") as f:
            return f.readline().strip()
    except OSError:
        sys.exit("Put a sonomill-home.txt beside %s: one line with Sonomill's folder." % os.path.basename(__file__))


if __name__ == "__main__":
    sys.path.insert(0, app_folder())
    from sonomill import moved
    name = os.path.basename(__file__)
    if not moved.module_for(name):
        sys.exit("%s isn't an old Sonomill script name: rename this copy, for example to daily-mixes.py." % name)
    runpy.run_module(moved.module_for(name), run_name="__main__", alter_sys=True)
