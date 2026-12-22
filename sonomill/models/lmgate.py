r"""lmgate.py: ONE reliable way to use a model that lives on the laptop, through LM Link and this server's own LM Studio (http://localhost:1234).
Why: the same model id can exist on both machines, and LM Studio quietly serves whatever is loaded locally. So nothing here trusts a model name:
  - the model must be listed on the laptop device by `lms ls` (a model that is Local to the server is refused),
  - the laptop's own hard rules (switch, AC power, idle, no game: laptop_llm.check) must pass before anything is loaded,
  - after loading, `lms ps --json` must say the model's deviceIdentifier is the laptop's id, and this is re-checked while it is in use.
Anything unconfirmed returns a reason string and the caller falls back to cloud models. Never raises.
Use:  ok, why = ensure("zai-org/glm-4.6v-flash");  txt = chat(model, messages, ...);  release(model)"""
import sonomill.models  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, re, socket, subprocess, time, urllib.request, urllib.error, sys

BASE = "http://%s:1234" % (_sp.CFG.get("ai_host") or "localhost")   # LM Studio only (lms CLI); 30 Nov 2026: host from config "ai_host"
# 22 Dec 2026: this was the original server's laptop by name, so LM Link never worked on any other install.
_DEVICE = re.compile(r"-[ \t]*(\S[^\n]*?)\s*\n\s*Status:\s*(\w+)\s*\n\s*Identifier:\s*([0-9a-f]+)")
_name = {"t": 0.0, "v": None}
NAME_TTL = 300


def _lms(*args, timeout=60):
    p = subprocess.run(["lms", *args], capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return (p.stdout or "") + (p.stderr or "")


def devices(text):
    """[(name, connected, identifier)] of the other computers in `lms link status`. This one is left out."""
    here = socket.gethostname().lower()
    return [(m.group(1), m.group(2).lower() == "connected", m.group(3)) for m in _DEVICE.finditer(text or "")
            if m.group(1).lower() != here]


def pick_name(found, wanted=""):
    """The Worker's LM Link name: config.json "lm_link_device" when set, else the only connected computer, else the only one
    there is. None when that leaves a choice: nothing is sent to a computer we would be guessing."""
    if wanted:
        return wanted
    for names in ({n for n, on, _i in found if on}, {n for n, _on, _i in found}):
        if len(names) == 1:
            return names.pop()
    return None


def device_name():
    if _name["v"] is None or time.time() - _name["t"] > NAME_TTL:
        wanted = str(_sp.CFG.get("lm_link_device") or "").strip()
        _name.update(t=time.time(), v=pick_name([] if wanted else devices(_lms("link", "status", timeout=30)), wanted))
    return _name["v"]


def laptop_id():
    """Identifier of the CONNECTED laptop device from `lms link status`, or None (two entries of one name can exist)."""
    name = device_name()
    return next((i for n, on, i in devices(_lms("link", "status", timeout=30)) if n == name and on), None) if name else None


def ls_rows(model):
    """`lms ls` rows whose FIRST word is exactly this model key. The device column wraps onto the next line when the output is narrow,
    so each row is joined with its indented continuation lines first (found 28 Oct 22:50: matching the raw line missed the device)."""
    rows, cur = [], None
    for l in _lms("ls", timeout=40).splitlines():
        if not l.strip():
            continue
        if not l[0].isspace():
            cur = [l]
            rows.append(cur)
        elif cur is not None:
            cur.append(l)
    joined = [" ".join(x.strip() for x in r) for r in rows]
    return [t for t in joined if t.split() and t.split()[0] == model]


def row_device(txt, name):
    return bool(re.search(r"(?:^|\s)%s(?:\s|$)" % re.escape(name), txt))


def on_laptop_disk(model):
    """True only if `lms ls` shows this model key on the laptop device and NOT as Local."""
    rows = ls_rows(model)
    if not rows:
        return False, "model %s is not listed by lms ls" % model
    name = device_name()
    on_laptop = bool(name) and any(row_device(r, name) for r in rows)
    on_local = any(row_device(r, "Local") for r in rows)
    if on_local and not on_laptop:
        return False, "model %s lives on the server (Local), not on the laptop" % model
    return on_laptop, "" if on_laptop else "model %s is not on the laptop" % model


def placement(model):
    """(state, why): 'laptop' | 'local' | 'not loaded' | 'unknown'."""
    try:
        rows = json.loads(_lms("ps", "--json", timeout=30))
    except Exception:
        return "unknown", "could not read lms ps"
    lid = laptop_id()
    for r in rows:
        if r.get("identifier") == model or r.get("modelKey") == model:
            dev = r.get("deviceIdentifier")
            if dev and lid and dev == lid:
                return "laptop", ""
            return ("local" if not dev else "unknown"), "loaded with deviceIdentifier %r (laptop is %r)" % (dev, lid)
    return "not loaded", ""


def parse_ls(text, name=None):
    """{model key: set of devices} from the text of `lms ls`. A key can be on both machines ({'Local', the laptop's name}). Rows are joined with their
    indented continuation lines first (the device column wraps when the console is narrow), and ' (1 variant)' after the key is ignored."""
    rows, cur = [], None
    for l in (text or "").splitlines():
        if not l.strip():
            continue
        if not l[0].isspace():
            cur = [l]
            rows.append(cur)
        elif cur is not None:
            cur.append(l)
    out = {}
    for r in rows:
        t = " ".join(x.strip() for x in r).split()
        if len(t) < 2 or t[0] in ("LLM", "EMBEDDING", "You"):
            continue
        devs = {d for d in ("Local", name) if d and row_device(" ".join(t), d)}
        if devs:
            out.setdefault(t[0], set()).update(devs)
    return out


def ls_map(exe="lms", timeout=15):
    """Which machine holds each model: {key: {'Local'} | {the laptop's name} | both} from one `lms ls` (about 0.6 s). Raises when the call fails;
    a caller treats that as 'unknown' and filters nothing. Runs without a console window."""
    p = subprocess.run([exe, "ls"], capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace", creationflags=(0x08000000 if os.name == "nt" else 0))
    return parse_ls(p.stdout, device_name())


def ensure(model, context=8192):
    """Load `model` on the laptop and prove it is there. Returns (ok, why)."""
    try:
        from sonomill.worker import llm as LL
        st0, _ = placement(model)       # a model already running on the laptop is held to the "running" rules (its own RAM/VRAM use must not stop it); starting one needs the stricter "idle" rules
        ok, reasons = LL.wait_free(phase="running" if st0 == "laptop" else "idle")   # waits only when the worker setting says so
        if not ok:
            return False, "laptop rules say no: " + "; ".join(reasons)[:200]
        if not laptop_id():
            return False, "laptop is not connected in LM Link"
        ok, why = on_laptop_disk(model)
        if not ok:
            return False, why
        st, _ = placement(model)
        if st == "local":
            return False, "%s is already loaded on the SERVER; unload it first (lms unload %s)" % (model, model)
        loaded_here = st != "laptop"
        if loaded_here:
            _lms("load", model, "-y", "-c", str(context), timeout=900)
        st, why = placement(model)
        if st == "laptop" and loaded_here:
            _mark(model)        # 14 Dec 2026: worker_free.py unloads it again when the laptop is paused, busy or unused
        return (st == "laptop"), ("" if st == "laptop" else "after load the model is %s (%s)" % (st, why))
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, str(e)[:160])


def chat(model, messages, max_tokens=2500, temperature=0.2, timeout=420):
    """One chat call on this server's LM Studio. Returns (text, error). Does not check placement; call placement() around batches."""
    body = json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}).encode()
    try:
        rq = urllib.request.Request(BASE + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return (json.load(r)["choices"][0]["message"].get("content") or ""), None
    except urllib.error.HTTPError as e:
        return "", "HTTP %d" % e.code
    except Exception as e:
        return "", type(e).__name__


def _mark(model):
    try:
        from sonomill.worker import free as worker_free
        worker_free.mark("link", name=model)
    except Exception:
        pass


def release(model):
    try:
        _lms("unload", model, timeout=60)
    except Exception:
        pass
    try:
        from sonomill.worker import free as worker_free
        worker_free.forget("link", name=model)
    except Exception:
        pass


if __name__ == "__main__":
    print("laptop id:", laptop_id())
    for m in sys.argv[1:]:
        print(m, "| on laptop disk:", on_laptop_disk(m), "| placement:", placement(m))
