"""Moved to sonomill.fetch.prune_removed (cleanup stage 4). This file only forwards to it.

A task, a guide or a habit made before the move may still run this file by name, so it stays as a few lines that run the
module. It also works from another folder: put a copy there with a sonomill-home.txt next to it that holds the app folder's
path (the original server keeps one in its music folder), or set SONO_NAV.
"""
import os
import runpy
import sys


def app_folder():
    here = os.path.dirname(os.path.abspath(__file__))
    if os.environ.get("SONO_NAV"):
        return os.environ["SONO_NAV"]
    if not os.path.exists(os.path.join(here, "sonopaths.py")):
        try:
            with open(os.path.join(here, "sonomill-home.txt"), encoding="utf-8") as f:
                return f.readline().strip() or here
        except OSError:
            pass
    return here


if __name__ == "__main__":
    sys.path.insert(0, app_folder())
    runpy.run_module("sonomill.fetch.prune_removed", run_name="__main__", alter_sys=True)
else:
    import importlib
    sys.modules[__name__] = importlib.import_module("sonomill.fetch.prune_removed")
