"""Moved to sonomill.worker.client (cleanup stage 4). This file only forwards to it.

A habit, a task or a guide made before the move may still run this file by name, so it stays as a few lines that run the module.
Importing this file raises ImportError: import sonomill.worker.client instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.worker.client", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.worker.client: import that module instead" % __name__)
