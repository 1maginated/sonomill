// apps.js - "Your music apps" on the You page (25 Dec 2026, roadmap 78j; sonoweb/appsweb.py, docs/designs/listener-apps-78j.md).
// What Navidrome's own website offers a person about their own account: the apps that play as them, a password for one app, a
// Quick Connect code, and sending plays on to ListenBrainz or Last.fm. It asks for the password first and closes again by
// itself. A new app password is on the page until Done and nowhere else. No inline styles (CSP style-src 'self').
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const TITLE = "Your music apps", FEW = 5;
  // About how much one minute of music takes at each quality: kbps x 60 / 8, in MB
  const MB = (n) => (n * 60 / 8 / 1000).toFixed(1).replace(/\.0$/, "");

  async function req(body) {
    const url = typeof U === "function" ? U("/api/me/apps") : "api/me/apps";
    const r = await fetch(url, body ? { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) }
      : { credentials: "same-origin", headers: { "X-Sonomill": "1" } });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) { const err = new Error(d.error || "Something went wrong. Try again."); err.status = r.status; throw err; }
    return d;
  }

  function seen(t, now) {
    const at = Date.parse(t);
    if (!t || Number.isNaN(at)) return "not used yet";
    const d = Math.floor((now - at) / 86400000);
    return d < 1 ? "used in the last day" : d === 1 ? "used yesterday" : d < 60 ? `used ${d} days ago` : `last used in ${new Date(at).toLocaleDateString(undefined, { month: "long", year: "numeric" })}`;
  }
  function quality(a, all) {
    const opts = [0, ...all]; if (!opts.includes(a.bitrate)) opts.splice(1, 0, a.bitrate);
    return `<select data-quality="${h(a.id)}" aria-label="Sound quality in ${h(a.name)}">${opts.map((n) => `<option value="${n}"${n === a.bitrate ? " selected" : ""}>${n ? `Up to ${n} kbps, ${MB(n)} MB a minute` : "Full quality"}</option>`).join("")}</select>`;
  }
  const app = (a, d, now) => `<li><div class="what"><b>${h(a.name)}</b><span>${h([a.device, seen(a.seen, now), a.key ? "has its own password" : ""].filter(Boolean).join(", "))}</span></div>
    <div class="maacts">${quality(a, d.qualities)}${a.key ? `<button type="button" class="small-btn" data-remove="${h(a.id)}" data-name="${h(a.name)}">Remove</button>` : ""}</div></li>`;

  function appsPart(d, st, now) {
    const list = (rows) => `<ul class="list wrap">${rows.map((a) => app(a, d, now)).join("")}</ul>`, more = d.apps.slice(FEW);
    const make = st.key ? `<div class="mabox" role="group" aria-labelledby="maKeyT"><b id="maKeyT">${h(st.key.name)} has its own password</b>
        <p class="small">In the app, use the same server address as in your other music apps, and these two:</p>
        <label for="maUser">Username</label><div class="row"><input id="maUser" readonly value="${h(d.username)}"><button type="button" data-copy="maUser">Copy</button></div>
        <label for="maKey">App password</label><div class="row"><input id="maKey" readonly value="${h(st.key.key)}" spellcheck="false" autocomplete="off"><button type="button" data-copy="maKey">Copy</button></div>
        <p class="small muted">It's shown only this once. If the app says it's wrong, look in its sign-in settings for API key or legacy sign-in. An app with neither needs your own password.</p>
        <div class="row end"><button type="button" class="primary" data-done>Done</button></div></div>`
      : st.adding ? `<form class="mabox" data-f="add" novalidate><label>What do you call this app? <input name="name" maxlength="60" autocomplete="off" placeholder="Kitchen tablet" required></label>
        <p class="small muted">You get a password that only this app uses. Remove it whenever you like: your other apps and your own password stay as they are.</p>
        <p class="err small" role="alert"></p><div class="row end"><button type="button" data-cancel>Cancel</button><button type="submit" class="primary">Make the password</button></div></form>`
        : '<div class="row"><button type="button" data-add>Make a password for one app</button></div>';
    return `<section aria-labelledby="maAppsT"><h3 id="maAppsT">Apps that play as you</h3>
      ${d.apps.length ? `${list(d.apps.slice(0, FEW))}${more.length ? `<details><summary>Show ${more.length} older ${more.length === 1 ? "app" : "apps"}</summary>${list(more)}</details>` : ""}
        <p class="small muted">A lower quality saves mobile data. It counts when an app streams, and a few apps ignore it. See one that isn't yours? Change your password below.</p>`
      : '<p class="calm">No app has played as you yet.</p>'}${make}</section>`;
  }

  function codePart(d, st) {
    if (!d.code) return "";
    return `<section aria-labelledby="maCodeT"><h3 id="maCodeT">Sign in with a code</h3>${st.ask
      ? `<div class="mabox"><p><b>${h(st.ask.app)}</b>${st.ask.device ? ` on <b>${h(st.ask.device)}</b>` : ""} wants to sign in as you. Let it in only if you're looking at that app right now.</p>
        <p class="err small" role="alert"></p><div class="row end"><button type="button" data-no>Don't</button><button type="button" class="primary" data-approve>Let it in</button></div></div>`
      : `<p class="small muted">Apps made for Jellyfin, like Finamp, can show 6 digits instead of asking for your password. Their server address is the one your music app uses, with /jellyfin at the end.</p>
        <form class="maline" data-f="code" novalidate><label>Code from the app <input name="code" inputmode="numeric" autocomplete="off" maxlength="9" required></label><button type="submit">Next</button><p class="err small" role="alert"></p></form>`}</section>`;
  }

  function sendPart(d, st) {
    if (!d.listenbrainz && !d.lastfm) return "";
    const row = (id, name, on, form) => `<li><div class="what"><b>${name}</b><span>${on ? "Connected. Songs you play here show on your profile there." : "Not connected."}</span></div>
      <div class="maacts">${on ? `<button type="button" class="small-btn" data-off="${id}" data-name="${name}">Disconnect</button>` : form ? "" : `<button type="button" class="small-btn" data-on="${id}">Connect</button>`}</div>${on ? "" : form}</li>`;
    const lb = st.lb ? `<form class="mabox" data-f="listenbrainz" novalidate><label>Your ListenBrainz user token <input name="token" type="password" autocomplete="off" spellcheck="false" maxlength="100" required></label>
      <p class="small muted">Copy it from <a href="https://listenbrainz.org/settings/" target="_blank" rel="noopener">your ListenBrainz settings</a>. Navidrome keeps it, and this page never shows it again.</p>
      <p class="err small" role="alert"></p><div class="row end"><button type="button" data-cancel>Cancel</button><button type="submit" class="primary">Connect</button></div></form>` : "";
    const fm = st.fm ? `<div class="mabox"><p class="small" role="status">${h(st.fm)}</p><div class="row end"><button type="button" data-cancel>${st.waiting ? "Stop waiting" : "OK"}</button></div></div>` : "";
    return `<section aria-labelledby="maSendT"><h3 id="maSendT">Send your plays on</h3><p class="small muted">Only if you keep a profile on one of these.</p>
      <ul class="list wrap">${d.listenbrainz ? row("listenbrainz", "ListenBrainz", d.listenbrainz.on, lb) : ""}${d.lastfm ? row("lastfm", "Last.fm", d.lastfm.on, fm) : ""}</ul></section>`;
  }

  function html(d, st, now) {
    if (!d || !d.open) {
      return `<div class="hhead"><h2 id="maT">${TITLE}</h2></div>
        <p class="calm">See which apps play as you, use less mobile data on your phone, or give one app its own password.</p>
        <form class="maline" data-f="open" novalidate><input type="text" name="username" autocomplete="username" value="${h(st.user)}" hidden readonly>
          <label>Your password <input name="password" type="password" autocomplete="current-password" required></label><button type="submit" class="primary">Open</button><p class="err small" role="alert">${h(st.note)}</p></form>
        <p class="small muted">It's the one you signed in here with. This closes again by itself after 10 minutes.</p>`;
    }
    return `<div class="hhead"><h2 id="maT">${TITLE}</h2><button type="button" class="linkbtn" data-close>Close</button></div>${appsPart(d, st, now)}${codePart(d, st)}${sendPart(d, st)}`;
  }

  // Where Last.fm sends the browser back to: this page's own address, so nobody has to set Navidrome's
  const back = (base, link) => `${new URL("api/lastfm/done", base).href}?uid=${encodeURIComponent(link)}`;
  const lastfm = (base, key, link) => `https://www.last.fm/api/auth/?api_key=${encodeURIComponent(key)}&cb=${encodeURIComponent(back(base, link))}`;

  let D = null, el = null, closes = 0, run = 0;      // kept across redraws of the page; a new password is lost only on Done, Close or a reload
  const fresh = (note) => ({ user: "", note: note || "", key: null, adding: false, ask: null, lb: false, fm: "", waiting: false });
  let ST = fresh();

  function paint(focus) {
    if (!el) return;
    el.innerHTML = html(D, ST, Date.now());
    const f = focus && el.querySelector(focus);
    if (f) f.focus();
  }
  function shut(note) {
    clearTimeout(closes); run += 1; D = null; const user = ST.user; ST = fresh(note); ST.user = user;
  }
  function opened(d) {
    D = d; clearTimeout(closes);
    closes = setTimeout(() => { shut("Closed after 10 minutes."); paint(); }, d.minutes * 60000);
  }
  function failed(x, box) {
    if (x.status === 401) { shut(); paint(); if (typeof show === "function") show("login"); return; }
    if (x.status === 409 && /password again/.test(x.message)) { shut(x.message); paint("input[name=password]"); return; }
    const e = box && box.querySelector(".err");
    if (e) e.textContent = x.message; else say(x.message);
  }

  async function submit(f) {
    const kind = f.dataset.f, btn = f.querySelector("button[type=submit]"), field = { open: "password", add: "name", code: "code", listenbrainz: "token" }[kind], inp = f[field] || f.elements[field];
    const v = kind === "open" ? inp.value : inp.value.trim();
    if (!v) { f.querySelector(".err").textContent = { open: "Enter your password.", add: "Give the app a name.", code: "Enter the 6 digits.", listenbrainz: "Paste your token." }[kind]; inp.focus(); return; }
    btn.disabled = true;
    try {
      const d = await req({ action: kind, [field]: v });
      if (kind === "open") { ST.note = ""; opened(d); paint("[data-close]"); return; }
      if (kind === "code") { ST.ask = d; paint("[data-approve]"); return; }
      D = d.view || D;
      if (kind === "add") { ST.adding = false; ST.key = { name: v, key: d.key }; paint("#maKey"); return; }
      ST.lb = false; say(d.message); paint("[data-off=listenbrainz]");
    } catch (x) {
      if (kind === "open") inp.value = "";
      failed(x, f);
      if (inp.isConnected) { inp.setAttribute("aria-invalid", "true"); inp.focus(); }
    } finally { if (btn.isConnected) btn.disabled = false; }
  }

  // Last.fm asks for the yes on its own site. The tab opens on the press, or the browser would block it; then this page looks
  // every three seconds whether Navidrome has the answer.
  async function connectLastfm() {
    const tab = window.open("about:blank", "_blank"), mine = run += 1;
    if (!tab) { ST.fm = "Your browser blocked the Last.fm tab. Allow pop-ups for this page, then press Connect again."; ST.waiting = false; return paint(); }
    tab.opener = null;
    try { const d = await req({ action: "lastfm" }); tab.location.href = lastfm(document.baseURI, d.key, d.link); }
    catch (x) { tab.close(); return failed(x); }
    ST.fm = "Say yes in the Last.fm tab, then come back here."; ST.waiting = true; paint();
    for (let i = 0; i < 100 && mine === run; i++) {
      await new Promise((r) => setTimeout(r, 3000));
      if (mine !== run) return;
      let on = false; const gone = tab.closed;
      try { on = (await req({ action: "lastfm_check" })).on; } catch (x) { return failed(x); }
      if (mine !== run) return;
      if (on) { D.lastfm.on = true; ST.fm = ""; ST.waiting = false; say("Last.fm is connected."); return paint(); }
      if (gone) break;
    }
    if (mine !== run) return;
    ST.waiting = false; ST.fm = "Last.fm didn't confirm it. Press OK, then Connect to try again."; paint();
  }

  async function copy(input) {
    input.focus(); input.select();
    try { await navigator.clipboard.writeText(input.value); return true; }
    catch (e) { try { return document.execCommand("copy"); } catch (x) { return false; } }     // http pages have no clipboard
  }

  async function press(b) {
    const s = b.dataset, box = b.closest(".mabox");
    if (s.copy) return say(await copy(el.querySelector("#" + s.copy)) ? "Copied" : "It's selected. Press Ctrl+C to copy it.");
    if ("add" in s) { ST.adding = true; return paint("input[name=name]"); }
    if ("done" in s) { ST.key = null; return paint("[data-add]"); }
    if ("no" in s) { ST.ask = null; return paint("input[name=code]"); }
    if ("cancel" in s) { run += 1; ST.adding = ST.lb = ST.waiting = false; ST.fm = ""; return paint(box && box.closest("li") ? "[data-on]" : "[data-add]"); }
    if (s.on === "listenbrainz") { ST.lb = true; return paint("input[name=token]"); }
    if (s.on === "lastfm") return connectLastfm();
    if (s.remove && !window.confirm(`Remove the password of ${s.name}? The app stops playing until you sign it in again.`)) return null;
    if (s.off && !window.confirm(`Disconnect ${s.name}? What's on your profile there stays.`)) return null;
    b.disabled = true;
    try {
      if ("close" in s) { shut(); paint(); await req({ action: "close" }); return null; }
      const d = await req("approve" in s ? { action: "approve", code: ST.ask.code } : s.remove ? { action: "remove", id: s.remove } : { action: s.off + "_off" });
      D = d.view || D; if ("approve" in s) ST.ask = null;
      say(d.message); paint(s.off ? `[data-on=${s.off}]` : "[data-add]");
    } catch (x) { failed(x, box); }
    finally { if (b.isConnected) b.disabled = false; }
    return null;
  }

  async function pick(sel) {
    sel.disabled = true;
    try { const id = sel.dataset.quality, d = await req({ action: "quality", id, bitrate: Number(sel.value) }); D = d.view || D; say(d.message); const open = !!el.querySelector("details[open]"); paint(); if (open) el.querySelector("details").open = true; const n = [...el.querySelectorAll("select")].find((x) => x.dataset.quality === id); if (n) n.focus(); }
    catch (x) { failed(x); if (sel.isConnected) { const a = D && D.apps.find((y) => y.id === sel.dataset.quality); if (a) sel.value = a.bitrate; sel.disabled = false; } }
  }

  window.SonoApps = {
    _html: html, _seen: seen, _lastfm: lastfm, _fresh: fresh,                 // for tests/test_listener_apps.py
    // before = the Password card: this one goes in front of it
    async render(before, me) {
      if (el && el.isConnected && el !== before) el.remove();
      el = document.createElement("section");
      el.id = "appsCard"; el.className = "hcard glass thick rise wide appscard"; el.setAttribute("aria-labelledby", "maT");
      before.before(el);
      const user = (me && me.user && me.user.username) || "";
      if (ST.user && ST.user !== user) shut();                              // somebody else signed in on this page
      ST.user = user;
      el.addEventListener("submit", (e) => { const f = e.target.closest("form[data-f]"); if (f) { e.preventDefault(); submit(f); } });
      el.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b && b.type !== "submit") press(b); });
      el.addEventListener("change", (e) => { const s = e.target.closest("select[data-quality]"); if (s) pick(s); });
      paint();
      if (!D) { try { const d = await req(); if (d.open && !D) { opened(d); paint(); } } catch (x) { /* it stays closed */ } }
    },
  };
})();
