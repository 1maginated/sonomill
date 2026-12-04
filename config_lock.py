"""Shared in-process and cross-process locking for config.json read/modify/write operations."""
import errno
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_registry_guard = threading.Lock()
_path_locks = {}


def _local_lock(path):
    key = os.path.normcase(str(Path(path).resolve()))
    with _registry_guard:
        return _path_locks.setdefault(key, threading.Lock())


@contextmanager
def lock_config(path):
    """Serialize config read/modify/replace sequences across threads and processes."""
    path = Path(path)
    with _local_lock(path):
        lock_path = path.with_name(path.name + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+b") as lock_file:
            lock_file.seek(0, os.SEEK_END)
            if lock_file.tell() == 0:
                lock_file.write(b"\0")
                lock_file.flush()
            lock_file.seek(0)
            if os.name == "nt":
                import msvcrt

                while True:
                    try:
                        msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        if getattr(exc, "winerror", None) not in (33, 36) and exc.errno not in (errno.EACCES, errno.EDEADLK):
                            raise
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
