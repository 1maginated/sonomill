"""Moved to sonomill.ops.morning_check (cleanup stage 4). This file only forwards to it.

A Windows task registered before the move runs this file by name (the Morning Check task), so it stays until that task is
registered again with the script in contrib/windows/, which calls `python -m sonomill.ops.morning_check` directly. Importing this file
raises ImportError: import sonomill.ops.morning_check instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.ops.morning_check", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.ops.morning_check: import that module instead" % __name__)
