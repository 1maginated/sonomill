"""Sonomill Worker agent (was laptop-agent.py until 7 Dec 2026): the optional Windows companion on the second computer.

This agent is deliberately dependency-free and binds to one explicitly selected IPv4
interface. Every endpoint requires the per-install token. Service actions also use
commands configured by the computer's owner.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import hmac
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT_DEFAULT = 8189
MAX_HANDLERS = 8
MAX_AUTH_CLIENTS = 1024
MAX_BLOB_KB = 8192
WATCH_NAME = re.compile(r"^[A-Za-z0-9_. -]{1,100}\.exe$", re.I)
SERVICE_NAMES = ("lmstudio", "comfy")
_bad_tokens: dict[str, list[float]] = {}
_lock_until: dict[str, float] = {}
_auth_lock = threading.Lock()
_git_lock = threading.Lock()
GIT_PULL_TIMEOUT = 120
THROTTLE_BITS = ((0x1, "gpu_idle"), (0x2, "app_clocks"), (0x4, "sw_power_cap"), (0x8, "hw_slowdown"), (0x10, "sync_boost"),
                 (0x20, "sw_thermal"), (0x40, "hw_thermal"), (0x80, "hw_power_brake"), (0x100, "display_clocks"))


def _read_config(path: Path) -> dict:
    path = path.resolve()
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SystemExit("Cannot read agent config (%s). Run install.ps1 first." % type(exc).__name__)
    if not isinstance(value, dict):
        raise SystemExit("Agent config must be a JSON object.")
    address = value.get("bind_address", "")
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        raise SystemExit("Agent config needs an explicit IPv4 bind_address.")
    private_ranges = (ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12"),
                      ipaddress.ip_network("192.168.0.0/16"), ipaddress.ip_network("100.64.0.0/10"))
    if ip.version != 4 or ip.is_unspecified or ip.is_loopback or ip.is_multicast or not any(ip in net for net in private_ranges):
        raise SystemExit("bind_address must be a specific private LAN or Tailscale IPv4 address.")
    port = value.get("port", PORT_DEFAULT)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise SystemExit("port must be between 1024 and 65535.")
    token_file = Path(value.get("token_file", ""))
    if not token_file.is_file():
        raise SystemExit("Token file is missing. Re-run install.ps1 with the server token file.")
    try:
        token = token_file.read_text(encoding="utf-8").strip()
    except OSError:
        raise SystemExit("Token file cannot be read.")
    if len(token) < 40:
        raise SystemExit("Token is too short; generate a fresh token on the Sonomill server.")
    services_file = Path(value.get("services_file", ""))
    if not services_file.is_absolute():
        services_file = path.parent / services_file
    try:
        services = json.loads(services_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        services = {}
    if not isinstance(services, dict):
        services = {}
    return {"address": str(ip), "port": port, "token": token, "services": services,
            "services_file": str(services_file), "git_pull_script": _git_script(value.get("git_pull_script"))}


def _git_script(raw) -> str | None:
    """W1 (7 Dec 2026): the one script POST /git/pull may run, set by the computer's owner in agent.json. Only an absolute
    path to an existing .ps1 file counts; anything else turns the route off."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    p = Path(raw.strip())
    if not p.is_absolute() or p.suffix.lower() != ".ps1" or not p.is_file():
        return None
    return str(p.resolve())


def _git_pull(settings: dict) -> tuple[int, dict]:
    """Run the configured pull script with -Force (the server's "Pull now"). Nothing from the request reaches the command line.
    One pull at a time; 120 s limit. -> (http code, {ok, note} or {ok, error})."""
    script = settings.get("git_pull_script")
    if not script:
        return 404, {"ok": False, "error": "git pull is not set up on this Worker"}
    if not _git_lock.acquire(blocking=False):
        return 409, {"ok": False, "error": "a pull is already running"}
    try:
        run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, "-Force"],
                             capture_output=True, text=True, timeout=GIT_PULL_TIMEOUT,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return 504, {"ok": False, "error": "the pull took longer than %d s" % GIT_PULL_TIMEOUT}
    except (OSError, subprocess.SubprocessError) as exc:
        return 502, {"ok": False, "error": "could not run the pull script (%s)" % type(exc).__name__}
    finally:
        _git_lock.release()
    lines = [x.strip() for x in ((run.stdout or "") + "\n" + (run.stderr or "")).splitlines() if x.strip()]
    note = (lines[-1] if lines else "no output")[:300]
    return (200 if run.returncode == 0 else 502), {"ok": run.returncode == 0, "note": note}


def _power() -> tuple[bool | None, int | None]:
    if os.name != "nt":
        return None, None

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte), ("Reserved1", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    status = SYSTEM_POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None, None
    ac = True if status.ACLineStatus == 1 else False if status.ACLineStatus == 0 else None
    pct = int(status.BatteryLifePercent) if status.BatteryLifePercent <= 100 else None
    return ac, pct


def _idle_seconds() -> int | None:
    if os.name != "nt":
        return None

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    elapsed = (ctypes.windll.kernel32.GetTickCount64() - info.dwTime) & 0xFFFFFFFF
    return int(elapsed // 1000)


def _shell32():
    return ctypes.windll.shell32


def _notification_state() -> int | None:
    """Windows' "may I show a notification now" state (SHQueryUserNotificationState): 2 busy (any fullscreen window),
    3 a Direct3D fullscreen game, 4 presentation mode, 5 normal. The server's block_fullscreen rule refuses 3 and 4.
    8 Dec 2026 (PRE-06): the agent always sent None, so that rule never fired. None when it cannot be read."""
    if os.name != "nt":
        return None
    state = ctypes.c_int(0)
    try:
        result = _shell32().SHQueryUserNotificationState(ctypes.byref(state))
    except (AttributeError, OSError):
        return None
    return int(state.value) if result == 0 else None


def _memory() -> tuple[float | None, float | None]:
    if os.name != "nt":
        return None, None

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    info = MEMORYSTATUSEX()
    info.dwLength = ctypes.sizeof(info)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        return None, None
    gb = float(1024 ** 3)
    return round(info.ullTotalPhys / gb, 1), round(info.ullAvailPhys / gb, 1)


def _cpu_percent() -> float | None:
    if os.name != "nt":
        return None

    class FILETIME(ctypes.Structure):
        _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]

    def ticks(value: FILETIME) -> int:
        return (value.high << 32) | value.low

    def sample() -> tuple[int, int] | None:
        idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        return ticks(idle), ticks(kernel) + ticks(user)

    first = sample()
    if first is None:
        return None
    time.sleep(0.12)
    second = sample()
    if second is None:
        return None
    idle_delta, total_delta = second[0] - first[0], second[1] - first[1]
    if total_delta <= 0:
        return None
    return round(max(0.0, min(100.0, 100.0 * (1 - idle_delta / total_delta))), 1)


def _gpu() -> dict:
    empty = {"gpu_util": None, "vram_used_gb": None, "vram_total_gb": None, "gpu_temp": None}
    try:
        run = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if run.returncode != 0:
            return empty
        row = next(csv.reader(run.stdout.splitlines()))
        if len(row) < 4:
            return empty

        def number(raw: str) -> float | None:
            raw = raw.strip()
            if not raw or raw.upper() in ("N/A", "[N/A]"):
                return None
            return float(raw)

        util, used, total, temp = (number(x) for x in row[:4])
        return {"gpu_util": util, "vram_used_gb": round(used / 1024, 2) if used is not None else None,
                "vram_total_gb": round(total / 1024, 2) if total is not None else None, "gpu_temp": temp}
    except (OSError, subprocess.SubprocessError, ValueError, StopIteration):
        return empty


def _watched(names: list[str]) -> list[str]:
    if os.name != "nt":
        return []
    wanted = {name.casefold() for name in names[:30] if isinstance(name, str) and WATCH_NAME.fullmatch(name)}
    if not wanted:
        return []
    try:
        run = subprocess.run(["tasklist.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=3,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        running = {row[0].casefold() for row in csv.reader(run.stdout.splitlines()) if row}
        return [name for name in names[:30] if isinstance(name, str) and name.casefold() in wanted and name.casefold() in running]
    except (OSError, subprocess.SubprocessError, csv.Error):
        return []


def _status(watch: str = "") -> dict:
    names = [part.strip() for part in watch[:4096].split(",") if part.strip()][:30]
    ac, battery = _power()
    total, free = _memory()
    return {"ok": True, "ac": ac, "battery_pct": battery, "idle_sec": _idle_seconds(),
            "cpu_pct": _cpu_percent(), "ram_total_gb": total, "ram_free_gb": free,
            "watched_running": _watched(names), "notif_state": _notification_state(), **_gpu()}


GPU_STATS_QUERY = "power.draw,clocks.sm,clocks.max.sm,clocks.mem,clocks.max.mem,fan.speed,pstate,utilization.memory,power.limit,clocks_throttle_reasons.active"


def _parse_gpu_stats(line: str) -> dict:
    """One nvidia-smi row for GPU_STATS_QUERY -> the /stats gpu fields the old v2 agent gave (W1). {} when it cannot be read."""
    row = [x.strip() for x in line.split(",")]
    if len(row) < 10:
        return {}

    def num(raw: str, kind=float):
        if not raw or raw.upper() in ("N/A", "[N/A]") or raw.startswith("[Not"):
            return None
        try:
            return kind(float(raw))
        except ValueError:
            return None
    try:
        bits = int(row[9], 16)
    except ValueError:
        bits = None
    return {"power_w": num(row[0]), "sm_mhz": num(row[1], int), "sm_max_mhz": num(row[2], int), "mem_mhz": num(row[3], int),
            "mem_max_mhz": num(row[4], int), "fan_pct": num(row[5], int), "pstate": row[6] or None,
            "mem_util_pct": num(row[7], int), "power_limit_w": num(row[8]),
            "throttle": None if bits is None else [name for bit, name in THROTTLE_BITS if bits & bit]}


def _gpu_stats() -> dict:
    try:
        run = subprocess.run(["nvidia-smi", "--query-gpu=" + GPU_STATS_QUERY, "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return _parse_gpu_stats(run.stdout.splitlines()[0]) if run.returncode == 0 and run.stdout.strip() else {}
    except (OSError, subprocess.SubprocessError, IndexError):
        return {}


def _stats() -> dict:
    status = _status()
    gpu = {"power_w": None, "sm_mhz": None, "sm_max_mhz": None, "mem_mhz": None,
           "mem_max_mhz": None, "fan_pct": None, "pstate": None, "temp_c": status["gpu_temp"],
           "util_pct": status["gpu_util"], "mem_util_pct": None, "memory_used_gb": status["vram_used_gb"],
           "memory_total_gb": status["vram_total_gb"], "power_limit_w": None, "throttle": None}
    gpu.update(_gpu_stats())
    return {"gpu": gpu, "cpu": {"clocks": {}, "util_pct": status["cpu_pct"]}, "battery": {}, "battery_pct": status["battery_pct"],
            "ac": status["ac"], "lhm": None}


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def _service_config(settings: dict, name: str) -> dict | None:
    value = settings.get("services", {}).get(name)
    if not isinstance(value, dict):
        return None
    port = value.get("port")
    start, stop = value.get("start"), value.get("stop")
    if not isinstance(port, int) or not 1 <= port <= 65535:
        return None
    if not isinstance(start, list) or not start or not all(isinstance(x, str) and x for x in start):
        return None
    if not isinstance(stop, list) or not stop or not all(isinstance(x, str) and x for x in stop):
        return None
    return value


def _service_state(settings: dict) -> dict:
    output = {}
    for name, default_port in (("lmstudio", 1234), ("comfy", 8188)):
        conf = _service_config(settings, name)
        port = conf.get("port", default_port) if conf else default_port
        output[name] = {"running": _port_open(port), "available": conf is not None,
                        "note": None if conf else "Configure start and stop commands in services.json."}
    return output


def _service_action(settings: dict, name: str, action: str) -> dict:
    if name not in SERVICE_NAMES or action not in ("start", "stop"):
        return {"ok": False, "error": "unknown service or action"}
    conf = _service_config(settings, name)
    if conf is None:
        return {"ok": False, "error": "service is not configured in services.json"}
    port = conf["port"]
    running = _port_open(port)
    if (action == "start" and running) or (action == "stop" and not running):
        return {"ok": True, "note": "already %s" % ("running" if running else "stopped")}
    command = conf[action]
    if not command:
        return {"ok": False, "error": "no %s command is configured" % action}
    cwd = conf.get("cwd") or None
    if cwd and not Path(cwd).is_dir():
        return {"ok": False, "error": "configured working directory does not exist"}
    try:
        proc = subprocess.Popen(command, cwd=cwd, shell=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": "could not run configured command (%s)" % type(exc).__name__}
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        state = _port_open(port)
        if action == "start" and state:
            return {"ok": True, "note": "service is answering"}
        if action == "stop" and not state:
            return {"ok": True, "note": "service stopped"}
        code = proc.poll()
        if code not in (None, 0):
            return {"ok": False, "error": "configured command exited with code %s" % code}
        time.sleep(0.4)
    return {"ok": False, "error": "service did not reach the requested state within 30 seconds"}


def _settings_with_current_services(settings: dict) -> dict:
    """Re-read service commands so edits to services.json apply without restarting the logon task."""
    path = settings.get("services_file")
    if not path:
        return settings
    try:
        services = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        services = {}
    current = dict(settings)
    current["services"] = services if isinstance(services, dict) else {}
    return current


def _auth_result(provided: str, expected: str, client: str) -> int | None:
    """Return None when authorized, or the HTTP status to use for a rejected request."""
    now = time.monotonic()
    with _auth_lock:
        for address, until in list(_lock_until.items()):
            if until <= now:
                _lock_until.pop(address, None)
        for address, attempts in list(_bad_tokens.items()):
            attempts = [stamp for stamp in attempts if now - stamp < 300]
            if attempts:
                _bad_tokens[address] = attempts
            else:
                _bad_tokens.pop(address, None)
        if now < _lock_until.get(client, 0.0):
            return 429
        ok = hmac.compare_digest(provided.encode("utf-8", "replace"), expected.encode("utf-8"))
        if ok:
            _bad_tokens.pop(client, None)
            return None
        if client not in _bad_tokens and len(_bad_tokens) >= MAX_AUTH_CLIENTS:
            oldest = min(_bad_tokens, key=lambda address: _bad_tokens[address][-1])
            _bad_tokens.pop(oldest, None)
        attempts = _bad_tokens.setdefault(client, [])
        attempts.append(now)
        if len(attempts) >= 10:
            _bad_tokens.pop(client, None)
            if client not in _lock_until and len(_lock_until) >= MAX_AUTH_CLIENTS:
                oldest = min(_lock_until, key=_lock_until.get)
                _lock_until.pop(oldest, None)
            _lock_until[client] = now + 300
            return 429
        return 401


class Handler(BaseHTTPRequestHandler):
    server_version = "SonomillWorker/1"
    sys_version = ""
    timeout = 10

    @property
    def settings(self) -> dict:
        return self.server.settings  # type: ignore[attr-defined]

    def _send_json(self, status: int, value: dict) -> None:
        data = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - stdlib HTTP handler API
        path = urllib.parse.urlsplit(self.path)
        if path.path not in ("/status", "/stats", "/svc", "/blob"):
            self._send_json(404, {"error": "not found"})
            return
        if not self._authorize():
            return
        if path.path == "/status":
            query = urllib.parse.parse_qs(path.query)
            self._send_json(200, _status((query.get("watch") or [""])[0]))
        elif path.path == "/stats":
            self._send_json(200, _stats())
        elif path.path == "/svc":
            self._send_json(200, _service_state(_settings_with_current_services(self.settings)))
        elif path.path == "/blob":
            try:
                kb = int((urllib.parse.parse_qs(path.query).get("kb") or ["1"])[0])
            except ValueError:
                self._send_json(400, {"error": "kb must be an integer"})
                return
            if not 0 <= kb <= MAX_BLOB_KB:
                self._send_json(400, {"error": "kb must be between 0 and %d" % MAX_BLOB_KB})
                return
            data = b"x" * (kb * 1024)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        else:
            self._send_json(404, {"error": "not found"})

    def _authorize(self) -> bool:
        code = _auth_result(self.headers.get("X-Agent-Token", ""), self.settings["token"],
                            str(self.client_address[0]))
        if code is None:
            return True
        message = "temporarily locked after repeated invalid tokens" if code == 429 else "invalid token"
        self._send_json(code, {"ok": False, "error": message})
        return False

    def do_POST(self) -> None:  # noqa: N802 - stdlib HTTP handler API
        parts = urllib.parse.urlsplit(self.path).path.strip("/").split("/")
        if parts == ["git", "pull"]:
            if not self._authorize():
                return
            code, result = _git_pull(self.settings)
            self._send_json(code, result)
            return
        if len(parts) != 3 or parts[0] != "svc" or parts[1] not in SERVICE_NAMES or parts[2] not in ("start", "stop"):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        if not self._authorize():
            return
        result = _service_action(_settings_with_current_services(self.settings), parts[1], parts[2])
        self._send_json(200 if result.get("ok") else 409, result)

    def log_message(self, fmt: str, *args: object) -> None:
        # Do not record client addresses, query strings, or any caller-supplied data.
        return


class BoundedHTTPServer(ThreadingHTTPServer):
    request_queue_size = 64
    max_handlers = MAX_HANDLERS

    def __init__(self, *args, **kwargs):
        self._handler_slots = threading.BoundedSemaphore(self.max_handlers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._handler_slots.acquire(timeout=2):
            try:
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._handler_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._handler_slots.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sonomill Worker: status and service agent for the second computer")
    parser.add_argument("--config", default=str(Path(__file__).with_name("agent.json")))
    args = parser.parse_args()
    if os.name != "nt":
        raise SystemExit("The Sonomill Worker agent currently supports Windows only.")
    settings = _read_config(Path(args.config))
    started = time.monotonic()
    while True:
        try:
            server = BoundedHTTPServer((settings["address"], settings["port"]), Handler)
            break
        except OSError as exc:
            # Windows can start the logon task before Wi-Fi/Tailscale has assigned
            # the selected address. Keep the task alive and retry only that condition.
            if getattr(exc, "winerror", None) != 10049 and getattr(exc, "errno", None) not in (99, 10049):
                raise SystemExit("Could not bind to the selected interface (%s). Check the address and port." % type(exc).__name__)
            delay = 15 if time.monotonic() - started < 600 else 60
            if sys.stdout is not None:
                print("Selected interface is not ready; retrying in %d seconds." % delay, flush=True)
            time.sleep(delay)
    server.settings = settings  # type: ignore[attr-defined]
    server.daemon_threads = True
    if sys.stdout is not None:
        print("Sonomill Worker listening on %s:%d. Press Ctrl+C to stop." % (settings["address"], settings["port"]))
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
