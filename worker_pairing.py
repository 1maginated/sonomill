"""Moved to sonomill.worker.pairing (cleanup stage 4). This file only forwards to it.

A habit, a task or a guide made before the move may still run this file by name, so it stays as a few lines that run the module.
Importing this file raises ImportError: import sonomill.worker.pairing instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.worker.pairing", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.worker.pairing: import that module instead" % __name__)
