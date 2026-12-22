"""Moved to sonomill.mixes.skew_report (cleanup stage 4). This file only forwards to it.

A task, a guide or a habit made before the move may still run this file by name, so it stays as a few lines that run the
module. Imported by its old name, as older copies of our scripts do, it hands over the module itself.
New code: from sonomill.mixes import skew_report
"""
if __name__ == "__main__":
    import runpy
    runpy.run_module("sonomill.mixes.skew_report", run_name="__main__", alter_sys=True)
else:
    import importlib
    import sys
    sys.modules[__name__] = importlib.import_module("sonomill.mixes.skew_report")
