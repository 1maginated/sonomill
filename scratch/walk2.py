import json, os, re, subprocess, sys, time, multiprocessing as mp
sys.path.insert(0, "scratch"); from lib import *; from walk import ADMIN
ROWS = [h for h in ADMIN if not h.startswith("#/settings/menu/") and "nothing" not in h]
def dlg(x):
    return x.p.evaluate("()=>{const d=[...document.querySelectorAll('dialog[open],[role=dialog],[role=alertdialog]')].filter(e=>e.offsetWidth).pop();return d?d.innerText:''}")
def yes(x):
    t = dlg(x)
    if t:
        x.say("DIALOG:", re.sub(r"\s*\n\s*", " | ", t)[:700])
        x.p.evaluate("()=>{const d=[...document.querySelectorAll('dialog[open],[role=dialog],[role=alertdialog]')].filter(e=>e.offsetWidth).pop();const b=[...d.querySelectorAll('button')];(b.find(e=>/pri|danger|primary/.test(e.className))||b[b.length-1]).click()}")
        x.settle(1)
    return t
def step(x, title, fn, wait=2):
    try: fn()
    except Exception as e: x.say("!! STEP", title, repr(e)[:250])
    x.settle(wait); yes(x); time.sleep(1)
    toast = x.p.evaluate("()=>[...document.querySelectorAll('.toast,#toast,[role=status],[role=alert]')].filter(e=>e.offsetWidth&&e.innerText.trim()).map(e=>e.innerText.trim().slice(0,240)).join(' // ')")
    x.say("STEP", title, "->", toast); x.snap(title)
def admin_flow():
    with sync_playwright() as p:
        x = Walk(p, "flow-admin")
        try:
            x.login("boss", "made-up-pass-1")
            step(x, "wrong password for this is me", lambda: (x.p.fill("#sg-pass", "nope-nope-nope"), x.p.press("#sg-pass", "Enter")), 3)
            step(x, "this is me", lambda: (x.p.fill("#sg-pass", "made-up-pass-1"), x.p.press("#sg-pass", "Enter")), 5)
            step(x, "bad playlist link", lambda: (x.p.fill("#sg-pl-link", "https://example.com/abc"), x.p.press("#sg-pl-link", "Enter")), 3)
            step(x, "playlist", lambda: (x.p.fill("#sg-pl-link", "https://www.youtube.com/playlist?list=PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI"), x.p.press("#sg-pl-link", "Enter")), 5)
            step(x, "start sync", lambda: x.p.click("text=/Start it now/", timeout=5000), 6)
            step(x, "back up now", lambda: x.p.click("button:has-text('Back up now')", timeout=5000), 12)
            x.p.goto(BASE + "admin/#/listeners/add"); x.settle(3)
            x.p.set_viewport_size({"width": 375, "height": 780}); x.settle(1); x.snap("service admin phone"); x.p.set_viewport_size({"width": 1280, "height": 900}); x.settle(.5); x.snap("service admin pc")
            step(x, "make service admin", lambda: x.p.click("[data-do=make_service]"), 2); x.settle(4); x.snap("after make service")
            def lib():
                x.p.goto(BASE + "admin/#/settings/library"); x.settle(3); x.snap("library settings")
            lib()
            step(x, "new accounts get it off", lambda: x.p.click("[data-lib] .switchrow button:has-text('Off')"), 2)
            try: x.p.click("#page button:has-text('Save')", timeout=2500); x.settle(2); yes(x)
            except Exception as e: x.say("no save", repr(e)[:80])
            x.p.goto(BASE + "admin/#/listeners/add"); x.settle(4); x.snap("add, checks again")
            step(x, "add lena", lambda: (x.p.fill("#lx-disp", "Lena"), x.p.fill("#lx-yt", "https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf"), x.p.click("[data-do=add]")), 14)
            step(x, "multi-user on", lambda: (x.p.goto(BASE + "admin/#/settings/people"), x.settle(3), x.p.evaluate("()=>{const r=[...document.querySelectorAll('#page *')].filter(e=>e.children.length&&/^Multi-user/.test((e.innerText||'').trim())).pop();[...(r.closest('.lx-num,.row,.set-row,div')||r).parentElement.querySelectorAll('button')].find(b=>b.innerText.trim()=='On').click()}")), 3)
            x.p.goto(BASE + "admin/#/listeners/people"); x.settle(3); x.snap("people with lena")
            for i in range(10):
                st = subprocess.run("docker compose exec -T scheduler cat /sonomill/digest/scheduler-status.json", shell=True, capture_output=True, text=True).stdout
                try: x.say("jobs", {k: (v.get("state"), v.get("last_exit")) for k, v in json.loads(st)["jobs"].items() if not k.startswith("_") and v.get("last_start")})
                except Exception as e: x.say("status", e)
                time.sleep(4)
                if i > 2: break
        finally: x.b.close()
def crawl(name, w, dark):
    with sync_playwright() as p:
        x = Walk(p, name, w, 780 if w < 500 else 900, dark)
        try:
            x.login("boss", "made-up-pass-1"); x.snap("after sign-in")
            for h in ROWS:
                try: x.p.goto(BASE + "admin/" + h); x.settle(.8); x.snap(h)
                except Exception as e: x.say("!! CRAWL", h, repr(e)[:300])
        finally: x.b.close()
def listener(name, w, dark, u, pw):
    with sync_playwright() as p:
        x = Walk(p, name, w, 780 if w < 500 else 900, dark)
        try:
            x.p.goto(BASE); x.settle(1); x.snap("signed out")
            step(x, "wrong password", lambda: (x.p.fill("#loginForm [name=username]", u), x.p.fill("#loginForm [name=password]", "nope"), x.p.click("#loginForm button[type=submit]")))
            if u != "boss": step(x, "forgot password open", lambda: x.p.click("#forgotBtn"))
            x.p.goto(BASE); x.settle(1); x.login(u, pw); x.snap("signed in")
            for i in range(9):      # the welcome steps, if they show
                if not x.p.is_visible("#onb"): break
                x.p.evaluate("()=>{const b=[...document.querySelectorAll('#onbBody button')].filter(e=>e.offsetWidth&&!e.disabled).slice(0,4);b.forEach(e=>e.click())}"); time.sleep(.6)
                n = x.p.evaluate("()=>{const b=[...document.querySelectorAll('#onbNav button')].filter(e=>e.offsetWidth);const c=b.find(e=>/primary/.test(e.className)&&!e.disabled)||b.filter(e=>!e.disabled).pop();if(!c)return 'none';const t=c.innerText;c.click();return t}")
                x.settle(1.5); x.snap("welcome %d after %s" % (i, n))
            for v in ("home", "find", "mixes", "you"):
                try: x.p.click(".tab[data-view=%s]" % v, timeout=3000); x.settle(1.5); x.snap("view " + v)
                except Exception as e: x.say("!! no tab", v, repr(e)[:120])
            x.p.click(".tab[data-view=find]"); x.settle(1)
            step(x, "search something in the library", lambda: (x.p.fill("#q", "glass rivers"), x.p.press("#q", "Enter")), 6)
            step(x, "search nothing", lambda: (x.p.fill("#q", "zzqqxxyy 12345 nothing"), x.p.press("#q", "Enter")), 6)
            step(x, "paste a tiktok link", lambda: (x.p.fill("#q", "https://vm.tiktok.com/ZMabcdefg/"), x.p.press("#q", "Enter")), 6)
            step(x, "paste a youtube link", lambda: (x.p.fill("#q", "https://youtu.be/dQw4w9WgXcQ"), x.p.press("#q", "Enter")), 8)
            x.p.reload(); x.settle(2); x.snap("after reload")
            step(x, "back button", lambda: x.p.go_back(), 1)
        finally: x.b.close()
def par(*jobs):
    ps = [mp.Process(target=f, args=a) for f, a in jobs]; [q.start() for q in ps]; [q.join() for q in ps]
def sh(c): r = subprocess.run(c, shell=True, capture_output=True, text=True); print("$", c, "->", r.returncode, (r.stdout + r.stderr)[-500:]); return r
if __name__ == "__main__":
    admin_flow()
    t = open("out/flow-admin/text.txt").read()
    m = re.search(r"(?i)password[^\n]{0,40}\n?\s*[:|]?\s*([A-Za-z0-9_-]{14,})", t.split("[", 1)[-1][t.find("add lena"):]) if "add lena" in t else None
    pw = os.environ.get("LENA", "made-up-pass-2")
    # Lena's password: set through Navidrome so the walk knows it
    sh("""python3 - <<'P'
import json,urllib.request as u
def c(m,p,b=None,t=None):
    r=u.Request('http://127.0.0.1:4533'+p,json.dumps(b).encode() if b is not None else None,{'Content-Type':'application/json',**({'X-ND-Authorization':'Bearer '+t} if t else {})},method=m); return json.load(u.urlopen(r))
t=c('POST','/auth/login',{'username':'boss','password':'made-up-pass-1'})['token']
us=c('GET','/api/user',None,t); print([x['userName'] for x in us])
l=[x for x in us if x['userName']=='lena']
if l: l=l[0]; l.update(password='made-up-pass-2',changePassword=True); c('PUT','/api/user/'+l['id'],l,t); print('set')
P""")
    sh("python scratch/seed.py plays boss made-up-pass-1")
    sh("docker compose exec -T scheduler python scheduler.py now nightly-digest 2>&1 | tail -25")
    sh("docker compose exec -T scheduler python scheduler.py now library-sync 2>&1 | tail -8")
    listener("lena-phone-light", 375, False, "lena", pw); time.sleep(20); listener("lena-pc-dark", 1280, True, "lena", pw); time.sleep(20); listener("boss-phone-dark", 375, True, "boss", "made-up-pass-1")
