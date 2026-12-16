"""Moved to sonomill.tags.gym_classify (cleanup stage 4). This file only forwards to it.

A habit or a guide made before the move may still run this file by name, so it stays as a few lines that run the module.
Importing this file raises ImportError: import sonomill.tags.gym_classify instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.tags.gym_classify", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.tags.gym_classify: import that module instead" % __name__)
