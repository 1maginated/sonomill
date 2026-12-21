"""Moved to sonomill.ops.health_alerts (cleanup stage 4). This file only forwards to it.

A Windows task registered before the move runs this file by name (the health alert checks), so it stays until that task is
registered again with the script in contrib/windows/, which calls `python -m sonomill.ops.health_alerts` directly. Importing this file
raises ImportError: import sonomill.ops.health_alerts instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.ops.health_alerts", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.ops.health_alerts: import that module instead" % __name__)
