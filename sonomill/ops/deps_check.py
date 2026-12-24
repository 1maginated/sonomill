r"""deps-check.py (21 Nov 2026, review item 5): read-only. Compares the installed Python packages with requirements.txt and reports
the external tools the scripts need (yt-dlp, ffmpeg, docker, restic, rclone). Exit 0 = all present at the pinned versions,
1 = something missing or at another version. Also writes digest\deps-check.json for morning-check / feedhealth.
    python -m sonomill.ops.deps_check
"""
import json, re, shutil, subprocess, sys, time
from importlib import metadata
from pathlib import Path

import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths

HERE = Path(str(sonopaths.NAV))
TOOLS = {"yt-dlp": ["--version"], "ffmpeg": ["-version"], "docker": ["--version"],
         "restic": ["version"], "rclone": ["version"]}
LOCAL_TOOLS = HERE / "tools" / "backup"


def main():
    rows, bad = [], 0
    for line in (HERE / "requirements.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s;]+)", line.strip())
        if not m: continue
        name, want = m.groups()
        try: have = metadata.version(name)
        except metadata.PackageNotFoundError: have = None
        # a line with a condition ("; python_version < ...") may be left out by pip on this computer
        ok = have == want or (have is None and ";" in line.split("#")[0])
        bad += not ok
        rows.append({"kind": "python", "name": name, "want": want, "have": have, "ok": ok})
    for t, args in TOOLS.items():
        exe = shutil.which(t) or (str(LOCAL_TOOLS / (t + ".exe")) if (LOCAL_TOOLS / (t + ".exe")).exists() else None)
        ver = None
        if exe:
            try:
                out = subprocess.run([exe] + args, capture_output=True, text=True, timeout=20,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
                ver = (out.strip().splitlines() or [""])[0][:80]
            except Exception as e:
                ver = "error: %s" % e
        ok = bool(exe)
        bad += not ok
        rows.append({"kind": "tool", "name": t, "want": "present", "have": ver, "ok": ok})
    for r in rows:
        print("%-4s %-7s %-26s want %-12s have %s" % ("ok" if r["ok"] else "BAD", r["kind"], r["name"], r["want"], r["have"]))
    (HERE / "digest").mkdir(exist_ok=True)
    (HERE / "digest" / "deps-check.json").write_text(json.dumps(
        {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "python": sys.version.split()[0], "problems": bad, "rows": rows}), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
