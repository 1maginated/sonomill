"""Shared in-process and cross-process locking for config.json read/modify/write operations."""
import errno
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_registry_guard = threading.Lock()


def read_text_retry(path, tries=10, delay=0.1):
    """Read config.json, retrying briefly on PermissionError. BUG-11 (7 Dec 2026): on Windows, opening the file while another
    process os.replace()s it can fail for a moment; that must not crash a scheduled task at import. FileNotFoundError and
    any other error are raised at once."""
    for attempt in range(tries):
        try:
            return Path(path).read_text(encoding="utf-8-sig")
        except PermissionError:
            if attempt + 1 >= tries:
                raise
            time.sleep(delay)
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
