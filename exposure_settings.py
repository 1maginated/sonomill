"""Moved to sonomill.settings.exposure (cleanup stage 4). This file only forwards to it.

A habit or a guide made before the move may still run this file by name, so it stays as a few lines that run the module.
Importing this file raises ImportError: import sonomill.settings.exposure instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.settings.exposure", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.settings.exposure: import that module instead" % __name__)
