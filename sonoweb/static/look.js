// look.js - how the listener page looks for this listener (8 Dec 2026, Front room redesign).
// Theme, wallpaper (a built-in one or your own picture), glass strength, larger text and calm motion. Saved in this
// browser, per listener (localStorage "sono.look@<username>", "sono.look.own@<username>" and, since 14 Dec, the phone
// picture "sono.look.ownm@<username>"). 10 Dec 2026: these used to be one browser-wide key, so whoever signed in next on
// the same browser got the last listener's wallpaper. app.js calls SonoLook.use(username) after sign-in and
// SonoLook.use("") on sign-out; "sono.look.who" remembers the last listener on this device so the first frame is still
// drawn with their look. Loaded in <head> so the page is drawn with the right theme and wallpaper from the first frame.
// 14 Dec 2026 (roadmap item 26, docs/designs/wallpapers-26.md):
// - "Keep my look on my account" (opt-in): the look and the listener's pictures are kept on the server for their account
//   (sonoweb/lookweb.py, /api/me/look), so they follow them to any browser. "sono.look.acct@<username>" remembers the
//   switch and the picture versions, so the first frame is right before the server answers.
// - A phone picture: screens up to 720 px wide show it when "Your picture" is the wallpaper (--wall-m, style.css).
// - The five colours picked from the wallpaper are tokens --tone-1 .. --tone-5 (with data-tones on <html>), used for the
//   glass edge, the focus ring and a light card wash only (style.css). Never the brand red.
// - 23 Dec 2026 (roadmap 59): the picture itself is shown as it is. Until then a wash over the whole picture made the words on
//   it readable, and any picture a little brighter than "mostly dark" got up to 52% white while the built-in ones got 0 to 21%.
//   Now fit() works out, from the part this screen shows, whether white or near-black words read better on it, how strong the
//   small backing right behind those words has to be (often none), and how full the glass cards' fill has to be. Each strength
//   follows the picture smoothly. Dark mode dims every picture the same.
// No inline styles: the page's CSP allows style-src 'self' only, so values go through element.style.setProperty.
"use strict";
(function () {
  const BASEKEY = "sono.look", WHO = "sono.look.who", root = document.documentElement;
  // 21 Dec 2026 (roadmap 59 part 2): every built-in wallpaper is drawn by tools/wallpapers.py. Dusk, Fern and Night city were
  // redrawn on 22 Dec under the names they had, so a look saved with one of them shows the new drawing.
  const WALLS = { none: "Plain", "orbit-night": "Orbit, ink", "orbit-paper": "Orbit, paper", "groove-kiln": "Groove, kiln",
    "groove-rose": "Groove, rose", dusk: "Dusk", fern: "Fern", city: "Night city" };
  const DEF = { theme: "auto", wall: "none", glass: 60, large: false, calm: false };
  const NOACCT = { enabled: true, keep: false, desktop: null, mobile: null };
  let L = Object.assign({}, DEF), own = "", ownM = "", who = "", KEY = "", OWN = "", OWNM = "", ACCT = "";
  let acct = Object.assign({}, NOACCT), lastEl = null, tintSeq = 0, pushTimer = 0;
  // the old browser-wide keys can't be told apart by listener, so they are dropped rather than handed to whoever signs in
  try { localStorage.removeItem(BASEKEY); localStorage.removeItem(BASEKEY + ".own"); } catch (e) { /* storage blocked */ }
  function load(name) {
    who = String(name || "");
    KEY = who ? BASEKEY + "@" + who : ""; OWN = who ? BASEKEY + ".own@" + who : "";
    OWNM = who ? BASEKEY + ".ownm@" + who : ""; ACCT = who ? BASEKEY + ".acct@" + who : "";
    L = Object.assign({}, DEF); own = ""; ownM = ""; acct = Object.assign({}, NOACCT);
    if (!who) return;
    try {
      L = Object.assign(L, JSON.parse(localStorage.getItem(KEY) || "{}"));
      own = localStorage.getItem(OWN) || ""; ownM = localStorage.getItem(OWNM) || "";
      acct = Object.assign(acct, JSON.parse(localStorage.getItem(ACCT) || "{}"));
    } catch (e) { /* storage blocked */ }
  }
  try { load(localStorage.getItem(WHO)); } catch (e) { load(""); }
  const base = () => new URL(".", document.baseURI).pathname;
  const API = () => base() + "api/me/look";
  const online = () => typeof fetch === "function" && !!who;
  const say = (m) => (typeof toast === "function" ? toast(m) : null);

  function saveAcct() { if (!ACCT) return; try { localStorage.setItem(ACCT, JSON.stringify(acct)); } catch (e) { /* storage blocked */ } }
  let changed = 0;                                    // how often the listener changed something on this page
  function save(push) {
    if (push !== false) changed++;
    if (!KEY) return;
    try { localStorage.setItem(KEY, JSON.stringify(L)); } catch (e) { /* storage blocked */ }
    if (push === false || !acct.keep || !online()) return;
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => post("", { keep: true, look: L }).catch(() => say("Your look couldn't be saved to your account. It's still saved on this device.")), 700);
  }
  function acctUrl(which) { return acct.keep && acct[which] ? API() + "/picture/" + which + "?v=" + encodeURIComponent(acct[which]) : ""; }
  function ownUrl() { return acctUrl("desktop") || own; }
  function wallUrl() {
    if (L.wall === "own") return ownUrl();
    if (WALLS[L.wall] && L.wall !== "none") return base() + "static/wall/" + L.wall + ".jpg";
    return "";
  }
  function phoneUrl() { return L.wall === "own" ? (acctUrl("mobile") || ownM) : ""; }
  const cssUrl = (u) => `url("${u.replace(/["\\\n]/g, "")}")`;

  function tones(pick) {
    for (let i = 1; i <= 5; i++) {
      const p = pick.length ? pick[(i - 1) % pick.length] : null;
      if (p) root.style.setProperty("--tone-" + i, `rgb(${p[0]} ${p[1]} ${p[2]})`); else root.style.removeProperty("--tone-" + i);
    }
    root.toggleAttribute("data-tones", pick.length > 0);
  }
  const lin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  // [x, y, width, height] of the part of a w by h picture that `center / cover` shows on a W by H screen.
  function shown(w, h, W, H) {
    if (!(w > 0 && h > 0 && W > 0 && H > 0)) return [0, 0, w || 1, h || 1];
    const k = Math.min(w / W, h / H), sw = W * k, sh = H * k;
    return [(w - sw) / 2, (h - sh) / 2, sw, sh];
  }
  // Everything below reads at 4.5:1 or better (WCAG). `over` is laid on each pixel the way a browser mixes it: in screen values.
  const mix = (p, over, a) => over.map((o, i) => a * o + (1 - a) * p[i]);
  const lumOf = (p) => 0.2126 * lin(p[0]) + 0.7152 * lin(p[1]) + 0.0722 * lin(p[2]);
  // The least strength (0 to 1, in hundredths) of a layer `over` that makes `text` read on this share of the picture's pixels.
  function strength(px, text, over, share) {
    const t = lumOf(text), dark = t < 0.18, edge = dark ? 4.5 * (t + 0.05) - 0.05 : (t + 0.05) / 4.5 - 0.05;
    const reads = (a) => px.filter((p) => { const l = lumOf(mix(p, over, a)); return dark ? l >= edge : l <= edge; }).length >= share * px.length;
    let lo = 0, hi = 100;
    while (lo < hi) { const m = (lo + hi) >> 1; if (reads(m / 100)) hi = m; else lo = m + 1; }
    return lo / 100;
  }
  // The same colours are in style.css: the words, their backing (WORD_*), the dark wash (DIM, .30 at the top) and the cards.
  const INK = [21, 21, 21], WHITE = [255, 255, 255], WORD_LIGHT = [244, 244, 244], DIM = [12, 12, 14], DIM_A = 0.30;
  const ON_WALL = 0.85, ON_CARD = 0.75;        // the cards blur the picture behind them, so its few darkest or lightest spots even out
  function fit(px) {
    if (!px || !px.length) return null;
    const night = px.map((p) => mix(p, DIM, DIM_A));
    const ink = strength(px, INK, WORD_LIGHT, ON_WALL), white = strength(px, WHITE, DIM, ON_WALL);
    return { white: white < ink, words: Math.min(white, ink), wordsDark: strength(night, [241, 241, 241], DIM, ON_WALL),
      card: Math.max(0.42, strength(px, [71, 71, 71], WHITE, ON_CARD)), cardDark: Math.max(0.46, strength(night, [166, 170, 176], [34, 32, 32], ON_CARD)) };
  }
  const FIT = { "--word-a": "words", "--word-dark-a": "wordsDark", "--card-a": "card", "--card-dark-a": "cardDark" };
  function setFit(f) {                         // without one (a picture the browser can't read) style.css keeps a plain wash
    for (const n in FIT) if (f) root.style.setProperty(n, String(f[FIT[n]])); else root.style.removeProperty(n);
    root.toggleAttribute("data-wall-read", !!f);
    root.toggleAttribute("data-wall-dark", !!f && f.white);
  }
  function tint(url) {
    const seq = ++tintSeq;
    if (!url) { root.style.removeProperty("--tint"); setFit(null); tones([]); return; }
    const img = new Image();
    img.onload = () => {
      if (seq !== tintSeq) return;                   // the wallpaper changed again while this one loaded
      try {
        const c = document.createElement("canvas"); c.width = 24; c.height = 16;
        const x = c.getContext("2d"); x.drawImage(img, 0, 0, 24, 16);
        const d = x.getImageData(0, 0, 24, 16).data, px = [];
        for (let i = 0; i < d.length; i += 4) px.push([d[i], d[i + 1], d[i + 2], d[i] * .3 + d[i + 1] * .59 + d[i + 2] * .11]);
        // the words are judged on the part this screen shows: a phone sees the middle third of a wide picture
        x.drawImage(img, ...shown(img.naturalWidth, img.naturalHeight, window.innerWidth, window.innerHeight), 0, 0, 24, 16);
        const v = x.getImageData(0, 0, 24, 16).data, seen = [];
        for (let i = 0; i < v.length; i += 4) seen.push([v[i], v[i + 1], v[i + 2]]);
        setFit(fit(seen));
        px.sort((a, b) => b[3] - a[3]);
        const top = px.slice(0, Math.ceil(px.length / 3)), avg = (k) => Math.round(top.reduce((s, p) => s + p[k], 0) / top.length);
        root.style.setProperty("--tint", `rgb(${avg(0)} ${avg(1)} ${avg(2)})`);
        const sat = (p) => Math.max(p[0], p[1], p[2]) - Math.min(p[0], p[1], p[2]), pool = px.slice().sort((a, b) => sat(b) + b[3] * .3 - sat(a) - a[3] * .3), pick = [];
        for (const p of pool) if (pick.length < 5 && pick.every((q) => Math.abs(q[0] - p[0]) + Math.abs(q[1] - p[1]) + Math.abs(q[2] - p[2]) > 70)) pick.push(p);
        tones(pick);
        document.querySelectorAll("[data-swatches]").forEach((el) => {
          el.replaceChildren(...pick.map((p) => { const i = document.createElement("i"); i.style.setProperty("background", `rgb(${p[0]} ${p[1]} ${p[2]})`); return i; }));
        });
      } catch (e) { setFit(null); tones([]); /* a picture the browser can't read keeps the neutral glass and wash */ }
    };
    img.src = url;
  }
  const BARS = ["light", "dark"].map((t) => document.querySelector(`meta[name="theme-color"][media*="${t}"]`)).filter(Boolean).map((el) => [el, el.content]);
  function apply() {
    if (L.theme === "auto") root.removeAttribute("data-theme"); else root.dataset.theme = L.theme;
    // the frame of an installed window takes its colour from here; the two colours are index.html's, for a light and a dark device
    BARS.forEach(([el, own], i) => { el.content = L.theme === "auto" ? own : BARS[L.theme === "dark" ? 1 : 0][1]; });
    root.toggleAttribute("data-large", !!L.large);
    root.toggleAttribute("data-calm", !!L.calm);
    const url = wallUrl(), m = phoneUrl();
    root.toggleAttribute("data-wall", !!url);
    if (url) root.style.setProperty("--wall", cssUrl(url)); else root.style.removeProperty("--wall");
    root.toggleAttribute("data-wall-m", !!m);
    if (m) root.style.setProperty("--wall-m", cssUrl(m)); else root.style.removeProperty("--wall-m");
    const g = Math.max(0, Math.min(100, +L.glass || 0)) / 100;
    root.style.setProperty("--lg", g.toFixed(2));
    const narrow = m && typeof window.matchMedia === "function" && window.matchMedia("(max-width: 720px)").matches;
    tint(narrow ? m : url);                          // the tones follow the picture this screen shows
  }
  apply();

  // ---------------------------------------------------------------------------------------------- the account copy
  async function call(path, opts) {
    const r = await fetch(API() + path, Object.assign({ credentials: "same-origin" }, opts || {}));
    let d = {};
    try { d = await r.json(); } catch (e) { /* not JSON */ }
    if (!r.ok) throw new Error(d.error || "The server didn't answer. Try again in a minute.");
    return d;
  }
  const post = (path, body) => call(path, { method: "POST", headers: { "X-Sonomill": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) });
  function setAcct(d) {
    const p = d.pictures || {};
    acct = { enabled: d.enabled !== false, keep: !!d.keep, desktop: p.desktop || null, mobile: p.mobile || null };
    saveAcct();
  }
  async function pull() {
    const me = who, was = changed;
    try {
      const d = await call("");
      if (me !== who) return;                         // someone else signed in meanwhile
      setAcct(d);
      if (d.keep && changed !== was) save();          // changed while this was on its way: that is the newer look, so it goes to the account
      else if (d.keep && d.look) { L = Object.assign({}, DEF, d.look); save(false); }
      apply();
      if (lastEl) window.SonoLook.render(lastEl);
    } catch (e) { /* offline or signed out: this browser's copy stands */ }
  }
  function dataBlob(u) {
    const bin = atob(u.split(",", 2)[1] || ""), a = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
    return new Blob([a], { type: "image/jpeg" });
  }
  async function upload(which, blob) {
    const d = await call("/picture/" + which, { method: "POST", headers: { "X-Sonomill": "1", "Content-Type": "image/jpeg" }, body: blob });
    acct[which] = d.version; saveAcct();
  }
  // a picture kept on the account, as a data URL for this browser (null when it can't be read)
  async function fetchDown(which) {
    if (!acctUrl(which)) return null;
    const r = await fetch(acctUrl(which), { credentials: "same-origin" });
    if (!r.ok) return null;
    const b = await r.blob();
    return await new Promise((ok) => { const f = new FileReader(); f.onload = () => ok(String(f.result)); f.onerror = () => ok(null); f.readAsDataURL(b); });
  }
  function keepLocal(which, url) {
    const k = which === "mobile" ? OWNM : OWN;
    try { localStorage.setItem(k, url); } catch (e) { return false; }
    if (which === "mobile") ownM = url; else own = url;
    return true;
  }
  async function keepOn() {
    setAcct(await post("", { keep: true, look: L }));
    let failed = "";
    for (const [which, url] of [["desktop", own], ["mobile", ownM]]) {
      if (!url) continue;
      try { await upload(which, dataBlob(url)); } catch (e) { failed = e.message; }
    }
    apply();
    say(failed ? "Your settings follow your account now, but a picture wasn't kept: " + failed
      : "Your look follows your account now, on any browser you sign in on.");
  }
  async function keepOff() {
    let lost = false;
    for (const which of ["desktop", "mobile"]) {
      if (!acct[which]) continue;
      const url = await fetchDown(which).catch(() => null);
      if (!url || !keepLocal(which, url)) lost = true;
    }
    setAcct(await post("", { keep: false }));
    if (lost && L.wall === "own" && !own) { L.wall = "none"; save(false); }
    apply();
    say(lost ? "Your look is no longer kept on your account. A picture didn't fit in this browser, so choose it again if you want it."
      : "Your look is no longer kept on your account. This browser keeps it.");
  }

  // shrink a picture and keep it: on the account when that's on (the server re-encodes it), otherwise in this browser
  async function useFile(file, which) {
    if (!file || !/^image\//.test(file.type)) throw new Error("Choose a JPG, PNG or WebP picture.");
    if (file.size > 25e6) throw new Error("That picture is over 25 MB. Choose a smaller one.");
    if (!OWN) throw new Error("Sign in to keep your own picture.");
    const bmp = await createImageBitmap(file);
    const draw = (maxW, maxH) => {
      const s = Math.min(1, maxW / bmp.width, maxH / bmp.height), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(bmp.width * s)); c.height = Math.max(1, Math.round(bmp.height * s));
      c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
      return c;
    };
    if (acct.keep && online()) {
      const c = which === "mobile" ? draw(1440, 3200) : draw(2560, 2560);
      const blob = await new Promise((ok) => c.toBlob(ok, "image/jpeg", .9));
      if (!blob) throw new Error("This browser couldn't read that picture.");
      await upload(which, blob);
    } else {
      const c = which === "mobile" ? draw(1080, 2400) : draw(1920, 1920);
      let kept = false;
      for (const q of [.82, .7, .55]) if (keepLocal(which, c.toDataURL("image/jpeg", q))) { kept = true; break; }
      if (!kept) throw new Error("This browser has no room to keep that picture. Try a smaller one.");
    }
    L.wall = "own"; save(); apply();
  }
  async function forget(which) {
    if (acct.keep && acct[which] && online()) setAcct(await post("/picture/" + which + "/remove", {}));
    try { localStorage.removeItem(which === "mobile" ? OWNM : OWN); } catch (e) { /* ignore */ }
    if (which === "mobile") ownM = ""; else own = "";
    if (which === "desktop" && L.wall === "own" && !ownUrl()) L.wall = "none";
    save(); apply();
  }

  // the Appearance card on the You page (home.js and app.js call this with an empty element)
  window.SonoLook = {
    _fit: fit, _shown: shown,   // for the tests (tests/test_look_scrim.py)
    // switch to this listener's look ("" = signed out: the plain default look, and the device forgets who was here)
    use(name) {
      name = String(name || "");
      try { if (name) localStorage.setItem(WHO, name); else localStorage.removeItem(WHO); } catch (e) { /* storage blocked */ }
      if (name !== who || !name) { load(name); apply(); }
      if (online()) pull();
    },
    set(k, v) { L[k] = v; save(); apply(); },
    render(el) {
      lastEl = el;
      const hasOwn = !!ownUrl(), hasM = !!(acctUrl("mobile") || ownM), canKeep = acct.enabled && online();
      const seg = (name, opts, cur) => `<div class="seg" role="radiogroup" aria-label="${name}">${opts.map(([v, t]) =>
        `<button type="button" role="radio" data-${name}="${v}" aria-checked="${String(v) === String(cur)}">${t}</button>`).join("")}</div>`;
      const thumbs = Object.entries(WALLS).map(([k, t]) => `<button type="button" class="wthumb w-${k}" data-wall="${k}" aria-pressed="${L.wall === k}"><span>${t}</span></button>`).join("")
        + (hasOwn ? `<button type="button" class="wthumb w-own" data-wall="own" aria-pressed="${L.wall === "own"}"><span>Your picture</span></button>` : "");
      const where = acct.keep ? "Kept on this server for your account." : "It stays in this browser; nobody else sees it.";
      el.innerHTML = `<div class="hhead"><h2>Appearance</h2><span class="muted small">${acct.keep ? "saved to your account" : "saved on this device"}</span></div>
        <div class="look">
          ${canKeep || acct.keep ? `<label class="opt"><span><b>Keep my look on my account</b><span class="muted small">Your wallpaper and these settings follow you to any browser you sign in on. Your pictures are stored on this Sonomill server with location and camera details removed.</span></span><input type="checkbox" class="switch" id="lookKeep" ${acct.keep ? "checked" : ""}></label>` : ""}
          <div class="lk"><span class="lbl">Wallpaper</span><div class="wthumbs">${thumbs}</div>
            <label class="drop"><input type="file" accept="image/jpeg,image/png,image/webp" id="lookFile"><b>Use your own picture</b><span class="muted small">JPG, PNG or WebP. ${where}</span></label>
            ${hasOwn ? `<button type="button" class="small-btn drop-rm" id="lookForget">Remove your picture</button>` : ""}
            <label class="drop"><input type="file" accept="image/jpeg,image/png,image/webp" id="lookFileM"><b>${hasM ? "Change the phone picture" : "Use a different picture on your phone"}</b><span class="muted small">Shown on narrow screens when Your picture is the wallpaper. Tall pictures fit best.</span></label>
            ${hasM ? `<button type="button" class="small-btn drop-rm" id="lookForgetM">Remove the phone picture</button>` : ""}</div>
          <div class="lk"><span class="lbl">Colours from your wallpaper <span class="muted small">used for the glass edges, the focus ring and a light card tint</span></span><div class="swatches" data-swatches></div></div>
          <div class="lk"><span class="lbl">Theme</span>${seg("theme", [["light", "Light"], ["dark", "Dark"], ["auto", "Follow device"]], L.theme)}</div>
          <div class="lk"><label class="lbl" for="lookGlass">Glass <span class="muted small">clear to frosted</span></label><input id="lookGlass" type="range" min="0" max="100" value="${L.glass}"></div>
          <label class="opt"><span><b>Larger text</b><span class="muted small">makes reading text bigger</span></span><input type="checkbox" class="switch" id="lookLarge" ${L.large ? "checked" : ""}></label>
          <label class="opt"><span><b>Calm motion</b><span class="muted small">less movement on the page</span></span><input type="checkbox" class="switch" id="lookCalm" ${L.calm ? "checked" : ""}></label>
        </div>`;
      const set = (k, v) => { L[k] = v; save(); const go = () => apply(); document.startViewTransition && !L.calm ? document.startViewTransition(go) : go(); };
      const again = () => window.SonoLook.render(el);
      el.querySelectorAll("[data-theme]").forEach((b) => b.addEventListener("click", () => { set("theme", b.dataset.theme); el.querySelectorAll("[data-theme]").forEach((x) => x.setAttribute("aria-checked", x === b)); }));
      el.querySelectorAll("[data-wall]").forEach((b) => b.addEventListener("click", () => { set("wall", b.dataset.wall); el.querySelectorAll("[data-wall]").forEach((x) => x.setAttribute("aria-pressed", x === b)); }));
      el.querySelector("#lookGlass").addEventListener("input", (e) => { L.glass = +e.target.value; save(); apply(); });
      el.querySelector("#lookLarge").addEventListener("change", (e) => set("large", e.target.checked));
      el.querySelector("#lookCalm").addEventListener("change", (e) => set("calm", e.target.checked));
      const keep = el.querySelector("#lookKeep");
      if (keep) keep.addEventListener("change", async (e) => {
        const on = e.target.checked;
        e.target.disabled = true;
        try { await (on ? keepOn() : keepOff()); } catch (err) { say(err.message); }
        again();
      });
      const pick = (id, which, done) => el.querySelector(id).addEventListener("change", async (e) => {
        try { await useFile(e.target.files[0], which); say(done); } catch (err) { say(err.message); }
        again();
      });
      pick("#lookFile", "desktop", "Wallpaper set.");
      pick("#lookFileM", "mobile", "Phone picture set.");
      const drop = (id, which, done) => { const b = el.querySelector(id); if (b) b.addEventListener("click", async () => {
        try { await forget(which); say(done); } catch (err) { say(err.message); }
        again();
      }); };
      drop("#lookForget", "desktop", "Your picture was removed.");
      drop("#lookForgetM", "mobile", "The phone picture was removed.");
      const ow = el.querySelector(".w-own");
      if (ow) ow.style.setProperty("background-image", cssUrl(ownUrl()));
      tint(wallUrl());
    },
  };
})();
