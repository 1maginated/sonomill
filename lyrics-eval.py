"""Moved to sonomill.lyrics.evaluate (cleanup stage 4). This file only forwards to it.

A schedule.json, a task or a habit made before the move may still run this file by name, so it stays as a few lines that run
the module. Importing this file raises ImportError: import sonomill.lyrics.evaluate instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.lyrics.evaluate", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.lyrics.evaluate: import that module instead" % __name__)
