"""Moved to sonomill.settings.admin_setup (cleanup stage 4). This file only forwards to it.

A task, a guide or a habit made before the move may still run this file by name, so it stays as a few lines that run the
module. Imported by its old name, as older copies of our scripts do, it hands over the module itself.
New code: from sonomill.settings import admin_setup
"""
if __name__ == "__main__":
    import runpy
    runpy.run_module("sonomill.settings.admin_setup", run_name="__main__", alter_sys=True)
else:
    import importlib
    import sys
    sys.modules[__name__] = importlib.import_module("sonomill.settings.admin_setup")
