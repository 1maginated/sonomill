import json, os, re, sys, time
from playwright.sync_api import sync_playwright
BASE = "http://127.0.0.1:4541/sonomill/"
OUT = "out"
class Walk:
    def __init__(s, p, name, w=1280, h=900, dark=False):
        s.name = name
        s.b = p.chromium.launch(channel="chrome")
        s.c = s.b.new_context(viewport={"width": w, "height": h}, color_scheme="dark" if dark else "light", has_touch=w < 500, is_mobile=w < 500, device_scale_factor=1, reduced_motion="reduce", timezone_id="America/Port_of_Spain", locale="en-US")
        s.p = s.c.new_page(); s.p.set_default_timeout(8000)
        s.err = []; s.n = 0; s.w = w
        s.p.on("console", lambda m: s.err.append("console " + m.type + ": " + m.text[:300]) if m.type in ("error", "warning") else None)
        s.p.on("pageerror", lambda e: s.err.append("PAGEERROR " + str(e)[:500]))
        s.p.on("response", lambda r: s.err.append("HTTP %s %s %s" % (r.status, r.request.method, r.url)) if r.status >= 400 else None)
        os.makedirs(OUT + "/" + name, exist_ok=True)
        s.log = open(OUT + "/" + name + "/text.txt", "w")
    def say(s, *a): print(*a, file=s.log, flush=True); print(s.name, *[str(x)[:200] for x in a])
    def settle(s, t=1.2):
        try: s.p.wait_for_load_state("networkidle", timeout=4000)
        except Exception: pass
        time.sleep(t)
    def snap(s, title, full=True):
        s.n += 1; f = "%s/%s/%02d-%s.png" % (OUT, s.name, s.n, re.sub(r"[^a-z0-9]+", "-", title.lower())[:50])
        try: s.p.screenshot(path=f, full_page=full)
        except Exception as e: s.say("shot failed", e)
        t = s.p.evaluate("""()=>{const v=e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return r.width>0&&r.height>0&&c.visibility!='hidden'};
          const m=document.querySelector('dialog[open]')||document.querySelector('[role=dialog],[role=alertdialog]')||document.querySelector('#page')||document.querySelector('#app')||document.body;
          const W=document.documentElement.clientWidth;
          const wide=[...document.querySelectorAll('body *')].filter(e=>v(e)&&e.getBoundingClientRect().right>W+2&&!e.closest('.side,.nav,[class*=scroll],pre,table')).slice(0,4).map(e=>e.tagName+'.'+String(e.className.baseVal??e.className).slice(0,60));
          const btn=[...m.querySelectorAll('button,a[href],input,select,summary')].filter(v);
          const noname=btn.filter(e=>!(e.innerText||'').trim()&&!e.getAttribute('aria-label')&&!e.title&&!(e.labels&&e.labels.length)&&!e.getAttribute('aria-labelledby')&&!e.placeholder).slice(0,4).map(e=>e.outerHTML.slice(0,120));
          return {url:location.pathname+location.hash,h1:(document.querySelector('h1')||{}).innerText,text:m.innerText,over:document.documentElement.scrollWidth>W+1?document.documentElement.scrollWidth:0,wide,noname}}""")
        s.say("\n######## [%02d] %s  %s  h1=%s" % (s.n, title, t["url"], t["h1"]))
        if t["over"]: s.say("!! page scrolls sideways", t["over"], t["wide"])
        if t["noname"]: s.say("!! no name", t["noname"])
        s.say(re.sub(r"\n\s*\n+", "\n", t["text"] or ""))
        for e in dict.fromkeys(s.err): s.say("!!", e)
        s.err.clear(); return t
    def login(s, u, pw):
        s.p.goto(BASE); s.settle(.5)
        s.p.fill("#loginForm [name=username]", u); s.p.fill("#loginForm [name=password]", pw); s.p.click("#loginForm button[type=submit]"); s.settle(2.5)
