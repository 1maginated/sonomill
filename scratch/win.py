import json, os, shutil, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
os.makedirs("out", exist_ok=True); LOG = open("out/log.txt", "w", encoding="utf-8")
def say(*a): print(*a, flush=True); print(*a, file=LOG, flush=True)
def run(c, cwd=None, t=900, tail=1200, env=None):
    t0 = time.time()
    f = open("out/cmd.tmp", "w+b")        # a file, not a pipe: a background child that inherits a pipe would keep us waiting
    try: rc = subprocess.run(c, shell=isinstance(c, str), cwd=cwd, stdout=f, stderr=f, stdin=subprocess.DEVNULL, timeout=t, env=env).returncode
    except subprocess.TimeoutExpired: rc = "TIMEOUT"
    f.seek(0); o = f.read().decode("utf-8", "replace"); f.close()
    say("\n$", c, "->", rc, "%.0fs" % (time.time() - t0)); say(o[-tail:].strip()); return rc, o
def get(u, b=None, t=30):
    r = urllib.request.Request(u, json.dumps(b).encode() if b is not None else None, {"X-Dash": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=t) as x: return x.status, x.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf-8", "replace")
    except Exception as e: return 0, repr(e)
def up(wait=120):
    t0 = time.time()
    while time.time() - t0 < wait:
        a, b = get("http://127.0.0.1:4540/healthz", t=5)[0], get("http://127.0.0.1:4541/sonomill/api/ping", t=5)[0]
        if a == 200 and b == 200: say("UP: dashboard and listener page after %.0fs" % (time.time() - t0)); return True
        time.sleep(3)
    say("!! NOT UP", a, b); return False
def info(): say("info", get("http://127.0.0.1:4540/api/info")[1][:300])
def act(p, a, b): r = get("http://127.0.0.1:4540/api/action/%s/%s" % (p, a), b, 120); say("ACT", p, a, r[0], r[1][:600]); return r
SHA = os.environ["GITHUB_SHA"]; MAIN = subprocess.run("git rev-parse HEAD~1", shell=True, capture_output=True, text=True).stdout.strip()
URL = "git+https://github.com/1maginated/sonomill@"
H = Path.home() / "Sonomill"
def pipx():
    run("python -m pip install -q pipx"); os.environ["PATH"] = str(Path.home() / ".local" / "bin") + ";" + os.environ["PATH"]
    say("restic on this computer:", shutil.which("restic"))
    run("python -m pipx install " + URL + "v0.4.0"); run("sonomill setup", tail=2500); run("sonomill start"); up(); info()
    cfg = H / "dashboard" / "config.json"; d = json.loads(cfg.read_text("utf-8")) if cfg.exists() else {}
    d["mark"] = "kept"; d.setdefault("requests", {})["per_day_user"] = 7; cfg.write_text(json.dumps(d, indent=1), "utf-8")
    users = (H / "users.json").read_bytes()
    run("sonomill stop"); run("python -m pipx install --force " + URL + MAIN); run("sonomill upgrade", tail=2500); run("sonomill start"); ok = up(); info()
    d = json.loads(cfg.read_text("utf-8")); say("settings kept:", d.get("mark"), d.get("requests"), "| users.json same:", (H / "users.json").read_bytes() == users)
    say("left-over .new files:", [str(p.relative_to(H)) for p in H.rglob("*.new")][:10])
    if ok:
        r = act("storage_settings", "get_restic", {}); 
        try: q = json.loads(r[1])
        except Exception: q = {}
        say("asked:", q.get("needs_confirm") or q)
        act("storage_settings", "get_restic", {"confirm": True, "confirmed": True})
        for _ in range(40):
            time.sleep(3)
            if (H / "helpers" / "restic.exe").exists(): break
        say("restic.exe:", [(p.name, p.stat().st_size) for p in (H / "helpers").glob("*")] if (H / "helpers").exists() else "no helpers folder")
        run("sonomill doctor", tail=1500)
        run("sonomill script backup.py run", tail=2500); run("sonomill script backup.py status", tail=900)
        run(["sonomill", "script", "backup.py", "restore", "latest", "--target", str(Path.home() / "restored")], tail=900)
        say("restored:", len(list((Path.home() / "restored").rglob("*"))), "files")
        for u in ("overview", ""): pass
        run("sonomill service install"); run('schtasks /Query /TN Sonomill /V /FO LIST | findstr /C:"Task To Run" /C:"Status"')
        run("sonomill shortcuts install")
    run("sonomill stop"); time.sleep(3); say("still answering after stop:", get("http://127.0.0.1:4540/healthz", t=5)[0])
    say("\n===== the way back to 0.4.0")
    run("python -m pipx install --force " + URL + "v0.4.0"); run("sonomill upgrade", tail=2500); run("sonomill start"); up(); info(); run("sonomill stop")
    for f in (H / "digest" / "scheduler").glob("*.log"): say("== tail", f.name, f.read_text("utf-8", "replace")[-1500:])
def restic():
    os.environ["SONO_HOME"] = str(H); run("python -m pip install -q .", tail=600); run("python -m sonomill.cli setup --quiet"); run("python -m sonomill.cli start"); up()
    act("storage_settings", "get_restic", {"confirm": True, "confirmed": True}); t0 = time.time()
    while time.time() - t0 < 90 and not (H / "helpers" / "restic.exe").exists(): time.sleep(1)
    say("restic.exe after %.0fs:" % (time.time() - t0), [(p.name, p.stat().st_size) for p in (H / "helpers").glob("*")] if (H / "helpers").exists() else "no helpers folder")
    time.sleep(2); act("storage_settings", "get_restic", {"confirm": True, "confirmed": True})
    run("python -m sonomill.cli doctor", tail=1100); run([str(H / "helpers" / "restic.exe"), "version"])
    import sqlite3; nd = H / "navidrome-data"; nd.mkdir(exist_ok=True); c = sqlite3.connect(nd / "navidrome.db"); c.execute("create table if not exists t(a)"); c.commit(); c.close()
    r = get("http://127.0.0.1:4540/api/panel/serverhealth")[1]; i = r.find("restic"); say("backups page:", r[max(0, i - 300):i + 300])
    run("python -m sonomill.cli script backup.py run", tail=2500); run("python -m sonomill.cli script backup.py status"); run("python -m sonomill.cli script backup.py snapshots")
    run(["python", "-m", "sonomill.cli", "script", "backup.py", "restore", "latest", "--target", str(Path.home() / "restored")])
    fs = [p for p in (Path.home() / "restored").rglob("*") if p.is_file()]; say("restored", len(fs), "files:", sorted({p.name for p in fs if p.suffix in (".json", ".db")})[:14])
    run("python -m sonomill.cli stop")
def updater():
    N = Path("C:/navidrome"); run('git clone -q https://github.com/1maginated/sonomill C:\\navidrome'); run("git checkout -q v0.4.0", cwd=N)
    run("python -m pip install -q -r requirements.txt", cwd=N)
    env = dict(os.environ)
    if not (N / "dashboard" / "config.json").exists(): (N / "dashboard" / "config.json").write_text('{"mark": "kept", "updates": {"channel": "beta"}}', "utf-8")
    for s in ("Dashboard", "Sonoweb", "Updater", "NowPlayingPoll"): run(["powershell", "-ExecutionPolicy", "Bypass", "-File", str(N / "contrib" / "windows" / ("Register-%sTask.ps1" % s))], cwd=N, tail=300)
    for t in ("Navidrome Dashboard", "Sonomill Listener Page"): run(["schtasks", "/Run", "/TN", t], tail=200)
    if not up(60):
        for t in ("Navidrome Dashboard", "Sonomill Listener Page"): run('schtasks /Query /TN "%s" /V /FO LIST | findstr /C:"Last Result" /C:"Status" /C:"Logon Mode"' % t)
    say("before", get("http://127.0.0.1:4540/api/info")[1][:200])
    tag = subprocess.run("git tag --sort=-creatordate", shell=True, cwd=N, capture_output=True, text=True).stdout.split()[0]; say("newest tag", tag)
    run("python updater.py run --target " + tag, cwd=N, tail=3000); run("git describe --tags", cwd=N); up(90); say("after", get("http://127.0.0.1:4540/api/info")[1][:200])
    run("python updater.py status", cwd=N, tail=1500)
    say("settings:", (N / "dashboard" / "config.json").read_text("utf-8")[:200]); run("git status --short", cwd=N)
    for p in ("setup", "updates", "startup", "restart", "schedule", "tasks", "serverhealth", "storage_settings"):
        r = get("http://127.0.0.1:4540/api/panel/" + p); say("panel", p, r[0], r[1][:260])
    say("\n===== the way back"); run("python updater.py rollback", cwd=N, tail=2500); run("git describe --tags", cwd=N); up(90); say("back", get("http://127.0.0.1:4540/api/info")[1][:200])
    for f in ("update-run.log",): say("==", f, (N / f).read_text("utf-8", "replace")[-2500:] if (N / f).exists() else "none")
{"pipx": pipx, "updater": updater, "restic": restic}[sys.argv[1]]()
