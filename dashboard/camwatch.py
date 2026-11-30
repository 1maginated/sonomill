r"""camwatch.py (26 Oct 2026): security camera for the dashboard. Standard library + OpenCV + numpy.
How it behaves (all of it enforced here, tested in _dev\test_camwatch.py):
  - The camera is OFF (device released, LED off) unless the "not present" switch is armed OR someone is looking at the live preview (preview stops 15 s after the last request).
  - Arming starts a grace period (default 60 s) so you can leave the room; the picture is learned during it and nothing can trigger.
  - Motion = enough of a downscaled, blurred picture differs from a slowly learned background for several frames in a row. A sudden change of the whole picture
    (light switched, auto exposure) is treated as lighting, not movement.
  - On motion: ONE ntfy phone alert (text only, no picture leaves this PC) and a clip (3 s before, until 8 s after the last movement, at most 30 s) plus one still,
    saved under D:\CameraClips\<day>\ . Then a cool-down (default 120 s) before the next alert. Clips and stills older than 7 days are deleted; the folder is capped at 5 GB.
  - If the camera cannot be opened or delivers no pictures while armed for 60 s, one alert says so (a dead camera must not look like a quiet room).
  - State: C:\navidrome\camera-state.json (armed or not; survives a restart). Settings: C:\navidrome\camera-config.json (made on first start, incl. a random ntfy topic).
No face recognition here; that is a later, separate step."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import collections, json, os, re, secrets, shutil, subprocess, threading, time, urllib.request
from datetime import datetime
import cv2
import numpy as np

cv2.setNumThreads(1)          # one thread is plenty for 8 small pictures a second; the default (all cores) cost 3x more CPU

BASE = str(_sp.NAV)
STATE_FILE = BASE + r"\camera-state.json"
CONF_FILE = BASE + r"\camera-config.json"
DEFAULTS = {
    "camera_index": 0, "width": 640, "height": 480, "fps": 8,
    "arm_grace_sec": 60, "min_area_pct": 0.6, "min_consecutive": 3, "pixel_threshold": 25, "light_change_pct": 60.0,
    "cooldown_sec": 120, "clip_pre_sec": 3, "clip_post_sec": 12, "clip_max_sec": 900, "preview_idle_sec": 15,
    "hold_diff_pct": 0.25, "audio": True, "audio_device": "", "audio_bitrate": "64k",
    "warmup_frames": 20, "fail_alert_sec": 60,
    "clip_dir": r"D:\CameraClips", "retention_days": 7, "max_gb": 5.0,
    "ntfy_enabled": True, "ntfy_server": "https://ntfy.sh", "ntfy_topic": "",
}
ID_RE = re.compile(r"^\d{8}-\d{6}$")


def load_config():
    c = dict(DEFAULTS)
    try:
        with open(CONF_FILE, encoding="utf-8") as f:
            c.update(json.load(f))
    except Exception:
        pass
    if not c.get("ntfy_topic"):
        c["ntfy_topic"] = "navdash-" + secrets.token_urlsafe(12)
        try:
            tmp = CONF_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(c, f, indent=1)
            os.replace(tmp, CONF_FILE)
        except Exception:
            pass
    return c


def _ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    for g in (r"C:\ffmpeg\bin\ffmpeg.exe", r"C:\Program Files\ffmpeg\bin\ffmpeg.exe", os.path.expanduser(r"~\AppData\Local\Microsoft\WinGet\Links\ffmpeg.exe")):
        if os.path.isfile(g):
            return g
    return None


class Watcher:
    def __init__(self, cfg=None, clip_dir=None, state_file=None):
        self.cfg = cfg or load_config()
        self.clip_dir = clip_dir or self.cfg["clip_dir"]
        self.state_file = state_file or STATE_FILE
        self.lock = threading.RLock()
        self.notify = self._ntfy                     # tests replace this
        self.open_fn = self._open                    # tests replace this
        self.click_url = lambda: ""                  # the server sets this (dashboard address on the tailnet)
        self.bg = None; self.hits = 0; self.warm = 0
        self.pre = collections.deque()
        self.rec = None
        self.last_alert = 0.0
        self.latest = None; self.latest_t = 0.0
        self.last_preview = 0.0
        self.err = ""; self.fps_seen = 0.0; self.cam_open = False
        self.armed_at = time.time()
        self.fail_since = None; self.fail_alerted = False
        self.last_trigger = None
        self._st = (0.0, {})
        self._stop = False; self.thread = None; self._last_clean = 0.0
        self.last_frac = 0.0
        self.hist = collections.deque(maxlen=8); self.diff_frac = 0.0     # ~1 s of small pictures at 8 fps
        self._adev = (False, None)               # (looked up yet, device name)

    # ---- state -----------------------------------------------------------------------------------------------
    def _read_state(self):
        t, d = self._st
        if time.time() - t < 1.0:
            return d
        try:
            with open(self.state_file, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except Exception:
            d = {}
        self._st = (time.time(), d)
        return d

    def is_armed(self):
        return bool(self._read_state().get("armed"))

    def set_armed(self, on, by=""):
        d = {"armed": bool(on), "changed": datetime.now().isoformat(timespec="seconds"), "by": by[:60]}
        tmp = self.state_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, self.state_file)
        with self.lock:
            self._st = (time.time(), d)
            self.armed_at = time.time()
            self.bg = None; self.hits = 0; self.warm = 0; self.pre.clear()
            self.fail_since = None; self.fail_alerted = False
        return d

    # ---- motion ----------------------------------------------------------------------------------------------
    def _motion_fraction(self, frame):
        """Fraction (0..1) of the downscaled picture that differs from the learned background. Updates the background."""
        small = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(frame, (320, 240)), cv2.COLOR_BGR2GRAY), (21, 21), 0)
        # 17 Nov 2026: webcam auto-exposure and daylight shifts brighten or darken the whole picture a little (an empty room
        # gave peaks of 0.9 to 2.6%). Scale this picture so its average brightness matches the learned background before comparing.
        m = float(small.mean())
        self.last_mean, self.last_gain = m, 1.0
        if self.bg is not None:
            bm = float(self.bg.mean())
            if m > 1.0 and abs(m - bm) > 1.0:
                self.last_gain = max(0.5, min(2.0, bm / m))
                small = cv2.convertScaleAbs(small, alpha=self.last_gain)
        # change against the picture about 1 s ago: slow movement still shows, and nothing is left behind once the movement stops
        if self.hist:
            ref = self.hist[0] if len(self.hist) >= self.hist.maxlen else self.hist[-1]
            _, m2 = cv2.threshold(cv2.absdiff(small, ref), self.cfg["pixel_threshold"], 255, cv2.THRESH_BINARY)
            self.diff_frac = cv2.countNonZero(m2) / float(m2.size)
        self.hist.append(small)
        if self.bg is None:
            self.bg = small.astype("float32")
            return 0.0
        delta = cv2.absdiff(small, cv2.convertScaleAbs(self.bg))
        _, mask = cv2.threshold(delta, self.cfg["pixel_threshold"], 255, cv2.THRESH_BINARY)
        frac = cv2.countNonZero(mask) / float(mask.size)
        if frac * 100.0 >= self.cfg["light_change_pct"]:      # whole picture changed: lighting or exposure, learn it and ignore
            self.bg = small.astype("float32")
            return 0.0
        cv2.accumulateWeighted(small, self.bg, 0.05)
        return frac

    def process_frame(self, frame, now, armed=True):
        """One picture while armed. Returns "trigger" when a new alert was raised, else None."""
        with self.lock:
            frac = self._motion_fraction(frame)
            self.last_frac = frac
            self.warm += 1
            active = armed and self.warm > self.cfg["warmup_frames"] and (now - self.armed_at) >= self.cfg["arm_grace_sec"]
            motion = active and frac * 100.0 >= self.cfg["min_area_pct"]
            self.hits = self.hits + 1 if motion else 0
            self.pre.append((now, frame))
            while self.pre and now - self.pre[0][0] > self.cfg["clip_pre_sec"]:
                self.pre.popleft()
            if self.rec is not None:
                r = self.rec
                if r["wr"] is not None:
                    r["wr"].write(frame)
                r["frames"] += 1
                r["peak"] = max(r["peak"], frac)
                r["gain_dev"] = max(r.get("gain_dev", 0.0), abs(getattr(self, "last_gain", 1.0) - 1.0))
                if self.diff_frac * 100.0 >= self.cfg["hold_diff_pct"]:
                    r["last_motion"] = now           # any movement in the last second keeps the clip going; it ends clip_post_sec after the last one
                if now - r["last_motion"] > self.cfg["clip_post_sec"] or now - r["t0"] > self.cfg["clip_max_sec"]:
                    self._end_rec()
                return None
            if active and self.hits >= self.cfg["min_consecutive"]:
                alert = now - self.last_alert >= self.cfg["cooldown_sec"]       # the cool-down limits phone alerts only, never the recording
                if alert:
                    self.last_alert = now
                self._start_rec(frame, now, frac, alert)
                return "trigger" if alert else None
        return None

    # ---- recording and alerts --------------------------------------------------------------------------------
    def _start_rec(self, frame, now, frac, alert=True):
        dt = datetime.fromtimestamp(now)
        day, stamp = dt.strftime("%Y-%m-%d"), dt.strftime("%Y%m%d-%H%M%S")
        d = os.path.join(self.clip_dir, day)
        wr, thumb = None, None
        try:
            os.makedirs(d, exist_ok=True)
            h, w = frame.shape[:2]
            raw = os.path.join(d, stamp + ".raw.mp4")
            wr = cv2.VideoWriter(raw, cv2.VideoWriter_fourcc(*"mp4v"), float(self.cfg["fps"]), (w, h))
            if not wr.isOpened():
                wr = None
            thumb = os.path.join(d, stamp + ".jpg")
            cv2.imwrite(thumb, frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if wr is not None:
                for _, f in self.pre:
                    wr.write(f)
        except Exception as e:
            self.err = "clip: %s" % type(e).__name__
        pre_len = (now - self.pre[0][0]) if self.pre else 0.0
        self.rec = {"id": stamp, "day": day, "dir": d, "t0": now, "last_motion": now, "wr": wr, "raw": os.path.join(d, stamp + ".raw.mp4"),
                    "frames": len(self.pre), "peak": frac, "thumb": thumb, "pre_len": pre_len, "t_end": None,
                    "audio_proc": None, "audio_path": os.path.join(d, stamp + ".audio.mka"), "audio_t0": None,
                    "gain_dev": abs(getattr(self, "last_gain", 1.0) - 1.0), "bright": getattr(self, "last_mean", 0.0)}
        if wr is not None:
            self._start_audio(self.rec)
        self.last_trigger = {"id": stamp, "time": dt.isoformat(timespec="seconds"), "peak_pct": round(frac * 100, 1)}
        if alert:
            msg = "Movement detected in the room at %s (%.1f%% of the picture changed). Clip is being saved." % (dt.strftime("%H:%M:%S"), frac * 100)
            threading.Thread(target=self.notify, args=("Server camera: movement", msg, "high", "rotating_light"), daemon=True).start()

    # ---- sound from the camera's own microphone (ffmpeg, DirectShow; the video comes from OpenCV, the two do not share a device pin) -------------
    def _audio_device(self):
        if self._adev[0]:
            return self._adev[1]
        name = (self.cfg.get("audio_device") or "").strip() or None
        ff = _ffmpeg()
        if not name and ff:
            try:
                p = subprocess.run([ff, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"], capture_output=True, timeout=20,
                                   creationflags=(0x08000000 if os.name == "nt" else 0))
                out = (p.stderr or b"").decode("utf-8", "replace") + (p.stdout or b"").decode("utf-8", "replace")
                auds = re.findall(r'"([^"]+)"\s+\(audio\)', out)
                name = next((a for a in auds if "camera" in a.lower()), None)
            except Exception:
                name = None
        self._adev = (True, name)
        return name

    def _start_audio(self, r):
        # only for the real camera (tests replace open_fn) and only when switched on
        if not self.cfg.get("audio") or self.open_fn != self._open:
            return
        ff, dev = _ffmpeg(), None
        try:
            dev = self._audio_device() if ff else None
            if not dev:
                return
            r["audio_t0"] = time.time()
            r["audio_proc"] = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "dshow", "-i", "audio=" + dev, "-c:a", "aac",
                                                "-b:a", str(self.cfg.get("audio_bitrate", "64k")), "-f", "matroska", r["audio_path"]],
                                               stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=(0x08000000 if os.name == "nt" else 0))
        except Exception as e:
            r["audio_proc"] = None
            self.err = "audio: %s" % type(e).__name__

    def _stop_audio(self, r):
        # called in the finalize thread: ask ffmpeg to finish the file (q), then wait; True when a usable audio file exists
        p = r.get("audio_proc")
        if p is None:
            return False
        try:
            try:
                p.stdin.write(b"q"); p.stdin.flush(); p.stdin.close()
            except Exception:
                pass
            try:
                p.wait(timeout=8)
            except Exception:
                p.kill()
        except Exception:
            pass
        ap = r.get("audio_path")
        return bool(ap and os.path.isfile(ap) and os.path.getsize(ap) > 500)

    def _end_rec(self):
        r, self.rec = self.rec, None
        if not r:
            return
        r["t_end"] = time.time()
        try:
            if r["wr"] is not None:
                r["wr"].release()
        except Exception:
            pass
        threading.Thread(target=self._finalize, args=(r,), daemon=True).start()

    def _finalize(self, r):
        final = os.path.join(r["dir"], r["id"] + ".mp4")
        codec = "mp4v"
        try:
            have_audio = self._stop_audio(r)
            with_audio = False
            if r["wr"] is not None and os.path.isfile(r["raw"]):
                ff = _ffmpeg()
                done = False
                if ff:
                    # real length of the picture part (the camera may deliver fewer than fps pictures a second); stretch it so picture and sound line up
                    vdur = r["frames"] / float(self.cfg["fps"])
                    span = (r["t_end"] or time.time()) - (r["t0"] - r["pre_len"])
                    ratio = span / vdur if vdur > 0 else 1.0
                    vf = ["-vf", "setpts=PTS*%.4f" % ratio] if (0.5 < ratio < 2.0 and abs(ratio - 1.0) > 0.03) else []
                    off = max(0.0, (r["audio_t0"] or r["t0"]) - (r["t0"] - r["pre_len"]))
                    for use_audio in ((True, False) if have_audio else (False,)):
                        try:
                            cmd = [ff, "-y", "-loglevel", "error", "-i", r["raw"]]
                            if use_audio:
                                cmd += ["-itsoffset", "%.2f" % off, "-i", r["audio_path"]]
                            cmd += vf + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p"]
                            if use_audio:
                                cmd += ["-c:a", "aac", "-b:a", str(self.cfg.get("audio_bitrate", "64k")), "-map", "0:v:0", "-map", "1:a:0", "-t", "%.2f" % span]
                            cmd += ["-movflags", "+faststart", final]
                            p = subprocess.run(cmd, capture_output=True, timeout=300, creationflags=(0x08000000 if os.name == "nt" else 0))
                            done = p.returncode == 0 and os.path.isfile(final) and os.path.getsize(final) > 1000
                        except Exception:
                            done = False
                        if done:
                            with_audio = use_audio
                            break
                if done:
                    codec = "h264"
                    os.remove(r["raw"])
                else:
                    os.replace(r["raw"], final)
            try:
                if r.get("audio_path") and os.path.isfile(r["audio_path"]):
                    os.remove(r["audio_path"])
            except OSError:
                pass
            ev = {"id": r["id"], "time": datetime.fromtimestamp(r["t0"]).isoformat(timespec="seconds"), "peak_pct": round(r["peak"] * 100, 1),
                  "seconds": round(r["frames"] / float(self.cfg["fps"]), 1), "clip": r["day"] + "/" + r["id"] + ".mp4" if r["wr"] is not None else None,
                  "thumb": r["day"] + "/" + r["id"] + ".jpg", "codec": codec, "audio": with_audio,
                  "gain_dev": round(r.get("gain_dev", 0.0), 3), "bright": round(r.get("bright", 0.0), 0)}
            with open(os.path.join(self.clip_dir, "events.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(ev) + "\n")
        except Exception as e:
            self.err = "finalize: %s" % type(e).__name__

    def _ntfy(self, title, text, priority="default", tags=""):
        if not self.cfg.get("ntfy_enabled") or not self.cfg.get("ntfy_topic"):
            return False
        try:
            hdr = {"Title": title.encode("ascii", "replace").decode(), "Priority": priority, "Tags": tags}
            try:
                u = self.click_url()
                if u:
                    hdr["Click"] = u
            except Exception:
                pass
            req = urllib.request.Request(self.cfg["ntfy_server"].rstrip("/") + "/" + self.cfg["ntfy_topic"], data=text.encode("utf-8"), headers=hdr)
            with urllib.request.urlopen(req, timeout=15) as r:
                return 200 <= r.status < 300
        except Exception as e:
            self.err = "ntfy: %s" % type(e).__name__
            return False

    def test_alert(self):
        return self._ntfy("Server camera: test", "Test alert from the server camera. If you can read this on your phone, alerts work.", "default", "white_check_mark")

    # ---- camera thread ---------------------------------------------------------------------------------------
    def _open(self):
        idx = self.cfg["camera_index"]
        for be in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
            cap = cv2.VideoCapture(idx, be)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg["width"])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg["height"])
                ok, _ = cap.read()
                if ok:
                    return cap
            cap.release()
        return None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self._stop = False
        self.thread = threading.Thread(target=self._run, daemon=True, name="camwatch")
        self.thread.start()

    def _camera_failed(self, armed):
        now = time.time()
        if self.fail_since is None:
            self.fail_since = now
        if armed and not self.fail_alerted and now - self.fail_since >= self.cfg["fail_alert_sec"]:
            self.fail_alerted = True
            threading.Thread(target=self.notify, args=("Server camera: NOT WORKING", "The camera is armed but gives no picture (busy in another app or unplugged). The room is not being watched.", "urgent", "warning"), daemon=True).start()

    def _run(self):
        cap, last_proc, fails = None, 0.0, 0
        while not self._stop:
            try:
                armed = self.is_armed()
                prev = (time.time() - self.last_preview) < self.cfg["preview_idle_sec"]
                if not armed and not prev:
                    if cap is not None:
                        cap.release(); cap = None
                    with self.lock:
                        if self.rec:
                            self._end_rec()
                        self.latest = None; self.cam_open = False; self.bg = None; self.hits = 0; self.warm = 0; self.pre.clear()
                        self.fail_since = None; self.fail_alerted = False
                    time.sleep(0.5)
                    continue
                if cap is None:
                    cap = self.open_fn()
                    if cap is None:
                        self.cam_open = False
                        self.err = "camera could not be opened (in use by another app, or unplugged)"
                        self._camera_failed(armed)
                        time.sleep(5)
                        continue
                    self.cam_open = True; self.err = ""; fails = 0
                ok, frame = cap.read()          # blocks until the camera delivers a picture: this is what paces the loop (grab() alone returns at once and would spin a whole core)
                if not ok:
                    fails += 1
                    if fails > 20:
                        cap.release(); cap = None; self.cam_open = False
                        self.err = "camera stopped delivering pictures"
                        self._camera_failed(armed)
                    time.sleep(0.2)
                    continue
                fails = 0
                now = time.time()
                if now - last_proc < 1.0 / self.cfg["fps"]:
                    continue
                self.fps_seen = 0.8 * self.fps_seen + 0.2 / max(0.001, now - last_proc) if last_proc else self.fps_seen
                last_proc = now
                self.latest, self.latest_t = frame, now
                self.fail_since = None; self.fail_alerted = False
                if armed:
                    self.process_frame(frame, now, True)
                elif self.rec:
                    with self.lock:
                        self._end_rec()
                if now - self._last_clean > 3600:
                    self._last_clean = now
                    self.cleanup()
            except Exception as e:
                self.err = "loop: %s" % type(e).__name__
                time.sleep(2)

    # ---- views used by the dashboard ------------------------------------------------------------------------
    def snapshot(self, wait=4.0):
        """JPEG bytes of the newest picture (opens the camera for the preview if needed), or None."""
        self.last_preview = time.time()
        t0 = time.time()
        while (self.latest is None or time.time() - self.latest_t > 3) and time.time() - t0 < wait:
            time.sleep(0.1)
        f = self.latest
        if f is None:
            return None
        ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else None

    def status(self):
        st = self._read_state()
        armed = bool(st.get("armed"))
        now = time.time()
        prev = (now - self.last_preview) < self.cfg["preview_idle_sec"]
        grace = max(0, int(self.cfg["arm_grace_sec"] - (now - self.armed_at))) if armed else 0
        if not armed and not prev:
            phase = "off"
        elif armed and not self.cam_open and self.fail_since is not None:
            phase = "error"
        elif not armed:
            phase = "preview"
        elif self.rec:
            phase = "recording"
        elif grace > 0 or self.warm <= self.cfg["warmup_frames"]:
            phase = "grace"
        else:
            phase = "watching"
        return {"armed": armed, "phase": phase, "grace_left": grace, "camera_open": self.cam_open, "fps": round(self.fps_seen, 1), "error": self.err,
                "changed": st.get("changed"), "by": st.get("by"), "last_trigger": self.last_trigger, "motion_pct": round(self.last_frac * 100, 2),
                "ntfy_server": self.cfg["ntfy_server"], "ntfy_topic": self.cfg["ntfy_topic"], "ntfy_enabled": bool(self.cfg["ntfy_enabled"]),
                "cooldown_sec": self.cfg["cooldown_sec"], "retention_days": self.cfg["retention_days"]}

    def events(self, limit=15):
        out = []
        try:
            with open(os.path.join(self.clip_dir, "events.jsonl"), encoding="utf-8") as f:
                for line in f.readlines()[-200:]:
                    try:
                        e = json.loads(line)
                        if isinstance(e, dict) and ID_RE.match(str(e.get("id", ""))) and os.path.isfile(os.path.join(self.clip_dir, str(e.get("thumb", "")).replace("/", os.sep))):
                            out.append(e)
                    except ValueError:
                        pass
        except OSError:
            pass
        return out[::-1][:limit]

    def media_path(self, ev_id, kind):
        """Path of a saved clip (kind 'clip') or still ('thumb') for an event id, or None. The id is matched to a strict pattern, never used as a path."""
        if not ID_RE.match(str(ev_id)) or kind not in ("clip", "thumb"):
            return None
        day = "%s-%s-%s" % (ev_id[0:4], ev_id[4:6], ev_id[6:8])
        p = os.path.join(self.clip_dir, day, ev_id + (".mp4" if kind == "clip" else ".jpg"))
        return p if os.path.isfile(p) else None

    def cleanup(self):
        """Delete day folders older than retention_days, then the oldest ones while the folder is over max_gb."""
        try:
            days = sorted(d for d in os.listdir(self.clip_dir) if re.match(r"^\d{4}-\d{2}-\d{2}$", d) and os.path.isdir(os.path.join(self.clip_dir, d)))
            cut = datetime.fromtimestamp(time.time() - self.cfg["retention_days"] * 86400).strftime("%Y-%m-%d")
            for d in [d for d in days if d < cut]:
                shutil.rmtree(os.path.join(self.clip_dir, d), ignore_errors=True)
            days = [d for d in days if d >= cut]

            def size(d):
                return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(os.path.join(self.clip_dir, d)) for f in fs)
            total = sum(size(d) for d in days)
            while days and total > self.cfg["max_gb"] * 1e9 and len(days) > 1:
                d = days.pop(0)
                total -= size(d)
                shutil.rmtree(os.path.join(self.clip_dir, d), ignore_errors=True)
        except OSError:
            pass


_W = [None]
_wl = threading.Lock()


def get():
    with _wl:
        if _W[0] is None:
            _W[0] = Watcher()
        return _W[0]


def start(click_url=None):
    w = get()
    if click_url:
        w.click_url = click_url
    w.start()
    return w
