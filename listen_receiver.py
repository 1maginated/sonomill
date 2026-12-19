"""Moved to sonomill.listening.listen_receiver (cleanup stage 4). This file only forwards to it.

A habit, a task or a guide made before the move may still run this file by name, so it stays as a few lines that run the module.
Importing this file raises ImportError: import sonomill.listening.listen_receiver instead.
"""
import runpy

if __name__ == "__main__":
    runpy.run_module("sonomill.listening.listen_receiver", run_name="__main__", alter_sys=True)
else:
    raise ImportError("%s moved to sonomill.listening.listen_receiver: import that module instead" % __name__)
