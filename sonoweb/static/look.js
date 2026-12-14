// look.js - how the listener page looks for this listener on this device (8 Dec 2026, Front room redesign).
// Theme, wallpaper (a built-in one or your own picture), glass strength, larger text and calm motion. Saved in this
// browser only, per listener (localStorage "sono.look@<username>" and "sono.look.own@<username>"); your own picture never
// leaves the device. 10 Dec 2026: these used to be one browser-wide key, so whoever signed in next on the same browser got
// the last listener's wallpaper. app.js calls SonoLook.use(username) after sign-in and SonoLook.use("") on sign-out;
// "sono.look.who" remembers the last listener on this device so the first frame is still drawn with their look. Loaded in
// <head> so the page is drawn with the right theme and wallpaper from the first frame. The glass picks up its colour from the wallpaper
// (--tint), never from the brand red. No inline styles: the page's CSP allows style-src 'self' only, so values go
// through element.style.setProperty, which CSP allows.
"use strict";
(function () {
  const BASEKEY = "sono.look", WHO = "sono.look.who", root = document.documentElement;
  const WALLS = { none: "Plain", dusk: "Dusk", fern: "Fern", city: "Night city" };
  const DEF = { theme: "auto", wall: "none", glass: 60, large: false, calm: false };
  let L = Object.assign({}, DEF), own = "", who = "", KEY = "", OWN = "";
  // the old browser-wide keys can't be told apart by listener, so they are dropped rather than handed to whoever signs in
  try { localStorage.removeItem(BASEKEY); localStorage.removeItem(BASEKEY + ".own"); } catch (e) { /* storage blocked */ }
  function load(name) {
    who = String(name || "");
    KEY = who ? BASEKEY + "@" + who : ""; OWN = who ? BASEKEY + ".own@" + who : "";
    L = Object.assign({}, DEF); own = "";
    if (!who) return;
    try { L = Object.assign(L, JSON.parse(localStorage.getItem(KEY) || "{}")); own = localStorage.getItem(OWN) || ""; } catch (e) { /* storage blocked */ }
  }
  try { load(localStorage.getItem(WHO)); } catch (e) { load(""); }
  const base = () => new URL(".", document.baseURI).pathname;

  function save() { if (!KEY) return; try { localStorage.setItem(KEY, JSON.stringify(L)); } catch (e) { /* storage blocked */ } }
  function wallUrl() {
    if (L.wall === "own" && own) return own;
    if (WALLS[L.wall] && L.wall !== "none") return base() + "static/wall/" + L.wall + ".jpg";
    return "";
  }
  function tint(url) {
    if (!url) { root.style.removeProperty("--tint"); return; }
    const img = new Image();
    img.onload = () => {
      try {
        const c = document.createElement("canvas"); c.width = 24; c.height = 16;
        const x = c.getContext("2d"); x.drawImage(img, 0, 0, 24, 16);
        const d = x.getImageData(0, 0, 24, 16).data, px = [];
        for (let i = 0; i < d.length; i += 4) px.push([d[i], d[i + 1], d[i + 2], d[i] * .3 + d[i + 1] * .59 + d[i + 2] * .11]);
        px.sort((a, b) => b[3] - a[3]);
        const top = px.slice(0, Math.ceil(px.length / 3)), avg = (k) => Math.round(top.reduce((s, p) => s + p[k], 0) / top.length);
        root.style.setProperty("--tint", `rgb(${avg(0)} ${avg(1)} ${avg(2)})`);
        const sat = (p) => Math.max(p[0], p[1], p[2]) - Math.min(p[0], p[1], p[2]), pool = px.slice().sort((a, b) => sat(b) + b[3] * .3 - sat(a) - a[3] * .3), pick = [];
        for (const p of pool) if (pick.length < 5 && pick.every((q) => Math.abs(q[0] - p[0]) + Math.abs(q[1] - p[1]) + Math.abs(q[2] - p[2]) > 70)) pick.push(p);
        document.querySelectorAll("[data-swatches]").forEach((el) => {
          el.replaceChildren(...pick.map((p) => { const i = document.createElement("i"); i.style.setProperty("background", `rgb(${p[0]} ${p[1]} ${p[2]})`); return i; }));
        });
      } catch (e) { /* a picture the browser can't read keeps the neutral glass */ }
    };
    img.src = url;
  }
  function apply() {
    if (L.theme === "auto") root.removeAttribute("data-theme"); else root.dataset.theme = L.theme;
    root.toggleAttribute("data-large", !!L.large);
    root.toggleAttribute("data-calm", !!L.calm);
    const url = wallUrl();
    root.toggleAttribute("data-wall", !!url);
    if (url) root.style.setProperty("--wall", `url("${url.replace(/["\\\n]/g, "")}")`); else root.style.removeProperty("--wall");
    const g = Math.max(0, Math.min(100, +L.glass || 0)) / 100;
    root.style.setProperty("--lg", g.toFixed(2));
    tint(url);
  }
  apply();

  // shrink a picture to at most 1920 px wide and keep it as a JPEG in this browser
  async function useFile(file) {
    if (!file || !/^image\//.test(file.type)) throw new Error("Choose a JPG, PNG or WebP picture.");
    if (file.size > 25e6) throw new Error("That picture is over 25 MB. Choose a smaller one.");
    const bmp = await createImageBitmap(file);
    const w = Math.min(1920, bmp.width), h = Math.round(bmp.height * w / bmp.width);
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    c.getContext("2d").drawImage(bmp, 0, 0, w, h);
    for (const q of [.82, .7, .55]) {
      const url = c.toDataURL("image/jpeg", q);
      if (!OWN) throw new Error("Sign in to keep your own picture.");
      try { localStorage.setItem(OWN, url); own = url; L.wall = "own"; save(); apply(); return; } catch (e) { /* too big: try smaller */ }
    }
    throw new Error("This browser has no room to keep that picture. Try a smaller one.");
  }

  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  // the Appearance card on the You page (home.js calls this with an empty element)
  window.SonoLook = {
    // switch to this listener's look ("" = signed out: the plain default look, and the device forgets who was here)
    use(name) {
      name = String(name || "");
      try { if (name) localStorage.setItem(WHO, name); else localStorage.removeItem(WHO); } catch (e) { /* storage blocked */ }
      if (name === who && name) return;
      load(name); apply();
    },
    set(k, v) { L[k] = v; save(); apply(); },
    render(el) {
      const seg = (name, opts, cur) => `<div class="seg" role="radiogroup" aria-label="${name}">${opts.map(([v, t]) =>
        `<button type="button" role="radio" data-${name}="${v}" aria-checked="${String(v) === String(cur)}">${t}</button>`).join("")}</div>`;
      const thumbs = Object.entries(WALLS).map(([k, t]) => `<button type="button" class="wthumb w-${k}" data-wall="${k}" aria-pressed="${L.wall === k}"><span>${t}</span></button>`).join("")
        + (own ? `<button type="button" class="wthumb w-own" data-wall="own" aria-pressed="${L.wall === "own"}"><span>Your picture</span></button>` : "");
      el.innerHTML = `<div class="hhead"><h2>Appearance</h2><span class="muted small">saved on this device</span></div>
        <div class="look">
          <div class="lk"><span class="lbl">Wallpaper</span><div class="wthumbs">${thumbs}</div>
            <label class="drop"><input type="file" accept="image/jpeg,image/png,image/webp" id="lookFile"><b>Use your own picture</b><span class="muted small">JPG, PNG or WebP. It stays in this browser; nobody else sees it.</span></label>
            ${own ? `<button type="button" class="small-btn" id="lookForget">Remove your picture</button>` : ""}</div>
          <div class="lk"><span class="lbl">Colours from your wallpaper <span class="muted small">used for the glass</span></span><div class="swatches" data-swatches></div></div>
          <div class="lk"><span class="lbl">Theme</span>${seg("theme", [["light", "Light"], ["dark", "Dark"], ["auto", "Follow device"]], L.theme)}</div>
          <div class="lk"><label class="lbl" for="lookGlass">Glass <span class="muted small">clear to frosted</span></label><input id="lookGlass" type="range" min="0" max="100" value="${L.glass}"></div>
          <label class="opt"><span><b>Larger text</b><span class="muted small">reading text at 17 px</span></span><input type="checkbox" class="switch" id="lookLarge" ${L.large ? "checked" : ""}></label>
          <label class="opt"><span><b>Calm motion</b><span class="muted small">no entrance animation or moving sheen</span></span><input type="checkbox" class="switch" id="lookCalm" ${L.calm ? "checked" : ""}></label>
        </div>`;
      const set = (k, v) => { L[k] = v; save(); const go = () => apply(); document.startViewTransition && !L.calm ? document.startViewTransition(go) : go(); };
      el.querySelectorAll("[data-theme]").forEach((b) => b.addEventListener("click", () => { set("theme", b.dataset.theme); el.querySelectorAll("[data-theme]").forEach((x) => x.setAttribute("aria-checked", x === b)); }));
      el.querySelectorAll("[data-wall]").forEach((b) => b.addEventListener("click", () => { set("wall", b.dataset.wall); el.querySelectorAll("[data-wall]").forEach((x) => x.setAttribute("aria-pressed", x === b)); }));
      el.querySelector("#lookGlass").addEventListener("input", (e) => { L.glass = +e.target.value; save(); apply(); });
      el.querySelector("#lookLarge").addEventListener("change", (e) => set("large", e.target.checked));
      el.querySelector("#lookCalm").addEventListener("change", (e) => set("calm", e.target.checked));
      el.querySelector("#lookFile").addEventListener("change", async (e) => {
        try { await useFile(e.target.files[0]); say("Wallpaper set."); window.SonoLook.render(el); } catch (err) { say(err.message); }
      });
      const f = el.querySelector("#lookForget");
      if (f) f.addEventListener("click", () => { try { if (OWN) localStorage.removeItem(OWN); } catch (e) { /* ignore */ } own = ""; if (L.wall === "own") L.wall = "none"; save(); apply(); window.SonoLook.render(el); say("Your picture was removed."); });
      const ow = el.querySelector(".w-own");
      if (ow) ow.style.setProperty("background-image", `url("${own}")`);
      tint(wallUrl());
    },
  };
})();
