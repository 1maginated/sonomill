"""Moved to sonomill.discovery.curator_apply (cleanup stage 4). This file only forwards to it.

A habit, a task or a guide made before the move may still run this file by name, so it stays as a few lines that run the module.
Importing this file raises ImportError: import sonomill.discovery.curator_apply instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.discovery.curator_apply", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.discovery.curator_apply: import that module instead" % __name__)
