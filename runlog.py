"""Moved to sonomill.ops.runlog (cleanup stage 4). This file only forwards to it.

A Windows task registered before the move runs this file by name (the nightly digest's run log), so it stays until that task is
registered again with the script in contrib/windows/, which calls `python -m sonomill.ops.runlog` directly. Importing this file
raises ImportError: import sonomill.ops.runlog instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.ops.runlog", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.ops.runlog: import that module instead" % __name__)
