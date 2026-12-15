"""Moved to sonomill.lyrics.align (cleanup stage 4). This file only forwards to it.

A schedule.json, a task or a habit made before the move may still run this file by name, so it stays as a few lines that run
the module. Importing this file raises ImportError: import sonomill.lyrics.align instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.lyrics.align", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.lyrics.align: import that module instead" % __name__)
