r"""durable - small helpers so the artist scripts survive power cuts, restarts, crashes and a model that unloads mid-run (19 Oct).
  atomic_write_text / atomic_write_json : write to NAME.tmp, fsync, then os.replace - the old file is whole or the new one is, never half
  replace_retry                         : os.replace that waits out a short "file in use" (Windows, Navidrome or an antivirus scan has it open)
  move_into_place                       : move a finished song into the library in one step, also across drives (copy to a hidden .part, then os.replace)
  append_line                           : append one line to a .jsonl file, fsync it, and first repair a last line that a power cut left without its newline
  take_lock / lock_live                 : PID lock that also compares the process start time, so a reused PID after a restart is not mistaken for a live run
  Heartbeat                             : background thread that touches a flag file every minute while the process lives (the pipeline gate reads its age)
  wait_until                            : poll a check (network up, LM Studio up) for at most N seconds
"""
import os, io, csv, errno, json, shutil, time, atexit, threading, subprocess, urllib.request

try:
    import psutil
except Exception:
    psutil = None


WAITS = (0.05, 0.15, 0.4, 0.8, 1.5, 2.5, 4.0)      # about 9 seconds in all; most programs let go within the first two


def _waits():
    """Only Windows refuses to replace a file that is open; elsewhere a refusal is about rights and stays."""
    return WAITS if os.name == "nt" else WAITS[:2]


def replace_retry(src, dst):
    """os.replace(src, dst), tried again while another program (a reader, a sync app, an antivirus scan) has dst open."""
    for wait in (*_waits(), None):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _read_retry(read):
    """On Windows a file that is just being replaced, or that an antivirus scan holds, can't be opened for a moment: wait."""
    for wait in (*_waits(), None):
        try:
            return read()
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def read_text_retry(path, encoding="utf-8"):
    """A file's text, waiting the same way as replace_retry."""
    def read():
        with open(path, encoding=encoding) as f:
            return f.read()
    return _read_retry(read)


def read_bytes_retry(path):
    """A file's bytes, waiting the same way."""
    def read():
        with open(path, "rb") as f:
            return f.read()
    return _read_retry(read)


def _other_drive(e):
    return getattr(e, "errno", None) == errno.EXDEV or getattr(e, "winerror", None) == 17   # 17 = ERROR_NOT_SAME_DEVICE


def move_into_place(src, dst):
    """10 Dec 2026 (borrowed from musikat): a song appears in the library whole or not at all, so Navidrome never scans half a
    file. Same drive: one os.replace. Another drive (a quarantine or Docker volume elsewhere): copy to a hidden ".<name>.part"
    beside the target (Navidrome skips dot files), then os.replace, then remove the source. Overwrites dst, like os.replace."""
    src, dst = os.fspath(src), os.fspath(dst)
    try:
        replace_retry(src, dst)
        return
    except OSError as e:
        if not _other_drive(e):
            raise
    head, name = os.path.split(dst)
    part = os.path.join(head, "." + name + ".part")
    try:
        shutil.copy2(src, part)
        replace_retry(part, dst)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    os.remove(src)


def atomic_write_text(path, text, encoding="utf-8"):
    path = os.fspath(path)                  # a Path is fine too
    tmp = path + ".tmp"
    with open(tmp, "w", encoding=encoding, newline="") as f:
        f.write(text); f.flush(); os.fsync(f.fileno())
    replace_retry(tmp, path)


def atomic_write_json(path, obj, ensure_ascii=True):
    atomic_write_text(path, json.dumps(obj, ensure_ascii=ensure_ascii))


def append_line(path, line):
    """Appends one line and forces it to disk. A torn last line (no newline) from an earlier crash gets its newline first, so the next record is not glued onto it."""
    need_nl = False
    try:
        if os.path.getsize(path) > 0:
            with open(path, "rb") as f:
                f.seek(-1, 2); need_nl = f.read(1) != b"\n"
    except OSError:
        pass
    with open(path, "ab") as f:
        f.write((("\n" if need_nl else "") + line.rstrip("\r\n") + "\n").encode("utf-8"))
        f.flush(); os.fsync(f.fileno())


# ---------------------------------------------------------------- locks
def _start_time(pid):
    try: return psutil.Process(pid).create_time() if psutil else None
    except Exception: return None


def proc_alive(pid, name_contains=None, started=None):
    """True if PID is a live process (of that kind, started when the lock says). If it cannot be told, answers True (the safe side) - the lock's age limit still frees a truly dead lock."""
    if psutil:
        try:
            p = psutil.Process(pid)
            if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE: return False
            if name_contains and name_contains.lower() not in (p.name() or "").lower(): return False
            if started is not None and abs(p.create_time() - started) > 3: return False      # same PID, different process: the PC restarted
            return True
        except psutil.NoSuchProcess:
            return False
        except Exception:
            return True
    try:
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20).stdout
        for row in csv.reader(io.StringIO(out)):
            if len(row) >= 2 and row[1].strip() == str(pid):
                return (not name_contains) or name_contains.lower() in row[0].lower()
        return False
    except Exception:
        return True


def lock_live(path, name_contains="python", max_age_h=8):
    """True if the lock file belongs to a live process of that kind (lock text: 'PID' or 'PID|start time') and is younger than max_age_h."""
    try:
        parts = open(path, encoding="utf-8").read().strip().split("|")
        pid = int(parts[0]); started = float(parts[1]) if len(parts) > 1 else None
    except Exception:
        return False
    try:
        if time.time() - os.path.getmtime(path) > max_age_h * 3600: return False
    except OSError:
        return False
    return proc_alive(pid, name_contains, started)


def take_lock(path, name_contains="python", max_age_h=8):
    """Returns the PID of a live holder (and takes nothing), or 0 after taking the lock. The lock is removed again when this process exits normally; after a crash or a restart it is simply found stale."""
    if os.path.exists(path) and lock_live(path, name_contains, max_age_h):
        try: return int(open(path, encoding="utf-8").read().strip().split("|")[0])
        except Exception: return -1
    me = os.getpid(); st = _start_time(me)
    atomic_write_text(path, "%d|%s" % (me, st) if st else str(me))
    def _drop():
        try:
            if int(open(path, encoding="utf-8").read().strip().split("|")[0]) == me: os.remove(path)
        except Exception: pass
    atexit.register(_drop)
    return 0


# ---------------------------------------------------------------- heartbeat and waiting
class Heartbeat(threading.Thread):
    """Writes the flag file now and every `every` seconds until the process ends. If the process dies or the PC restarts the file simply gets old."""
    def __init__(self, path, every=60):
        super().__init__(daemon=True); self.path, self.every = path, every; self._stop_evt = threading.Event()

    def beat(self):
        try: atomic_write_text(self.path, json.dumps({"pid": os.getpid(), "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}))
        except Exception: pass

    def run(self):
        self.beat()
        while not self._stop_evt.wait(self.every): self.beat()

    def stop(self): self._stop_evt.set()


def wait_until(check, max_wait_s, every_s=30, say=None):
    """Polls check() until it is true; False if max_wait_s passes first."""
    t0 = time.time()
    while True:
        try:
            if check(): return True
        except Exception: pass
        if time.time() - t0 >= max_wait_s: return False
        if say: say(int(time.time() - t0))
        time.sleep(every_s)


def url_up(url, timeout=8):
    try:
        urllib.request.urlopen(url, timeout=timeout).read(64); return True
    except Exception:
        return False

