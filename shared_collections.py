"""Moved to sonomill.accounts.shared (cleanup stage 4). This file only forwards to it.

A task, a guide or a habit made before the move may still run this file by name, so it stays as a few lines that run the
module. The original server's own copy of daily-mixes.py, in its music folder, still imports it by this name, so an import
gets the module itself. New code: from sonomill.accounts import shared
"""
if __name__ == "__main__":
    import runpy
    runpy.run_module("sonomill.accounts.shared", run_name="__main__", alter_sys=True)
else:
    import importlib
    import sys
    sys.modules[__name__] = importlib.import_module("sonomill.accounts.shared")
