// twostep.js - the Two-step sign-in card on the You page and the code step at sign-in (21 Dec 2026, roadmap 56).
// Server side: sonoweb/twostep.py and sonoweb/server.py (/api/login/code, /api/me/two-step/*). Turning it on shows a QR
// code (qrcode.js, MIT, drawn here in the browser: the key never goes to another site) and the key as text, and takes
// effect only once a code from the app is typed back. The recovery codes are shown once. Turning it off, or new recovery
// codes, need a current code. 26 Dec 2026: the code is asked only somewhere new (sonoweb/places.py), and the card says where it
// isn't asked and can forget those places. Navidrome's own sign-in and the music apps keep using the password alone; the card says so.
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));

  async function post(path, body) {
    const r = await fetch(url(path), { method: "POST", credentials: "same-origin",
                                       headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body || {}) });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) { const err = new Error(d.error || "Something went wrong. Try again."); err.status = r.status; throw err; }
    return d;
  }

  function qrImg(text) {
    if (typeof qrcode !== "function") return "";
    try { const q = qrcode(0, "M"); q.addData(text); q.make(); return `<img class="tsqr" alt="QR code for your authenticator app" src="${q.createDataURL(5, 2)}">`; }
    catch (e) { return ""; }
  }
  const grouped = (key) => key.replace(/(.{4})/g, "$1 ").trim();

  function codeForm(id, label, button) {
    return `<form class="tsform" data-f="${id}" novalidate>
      <label>${h(label)} <input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="20" required></label>
      <p class="err small" role="alert"></p>
      <div class="row end"><button type="button" data-cancel>Cancel</button><button class="primary" type="submit">${h(button)}</button></div></form>`;
  }

  function recoveryBlock(codes) {
    return `<p class="callout small">Recovery codes: each one signs you in once if you lose your phone. Save them now, they aren't shown again.</p>
      <ol class="tscodes">${codes.map((c) => `<li><code>${h(c)}</code></li>`).join("")}</ol>
      <div class="row end"><button type="button" data-copy>Copy codes</button><button class="primary" type="button" data-done>I've saved them</button></div>`;
  }

  // where a code is asked, in words: the server's own number of days, and what it remembers for this account
  function where(st) {
    const days = st.remember_days || 0, p = st.places || {};
    if (!days) return "This server asks for a code every time you sign in here.";
    const n = (x, one) => `${x} ${one}${x === 1 ? "" : "s"}`;
    const kept = [p.browsers && n(p.browsers, "browser"), p.networks && n(p.networks, "network")].filter(Boolean).join(" and ");
    return `You're asked for a code when both the browser and the network are new for your account, and after a new password. `
      + (kept ? `Remembered now: ${kept}, each until ${n(days, "day")} after its last sign-in.` : "Nothing is remembered yet, so the next sign-in asks.");
  }

  function render(card, me) {
    const st = (me && me.two_step) || { on: false };
    const note = `<p class="small muted">This covers signing in to this page and the Admin tab. Your music apps and Navidrome keep using your password alone.</p>`;
    card.className = "hcard glass thick rise tscard";
    card.setAttribute("aria-labelledby", "tsT");
    const need = me && me.admin_two_step && !st.on
      ? `<p class="callout small">This server asks admins for two-step sign-in. Turn it on here and the Admin tab opens again.</p>` : "";
    const head = `<div class="hhead"><h2 id="tsT">Two-step sign-in</h2><span class="muted small">${st.on ? "on" : "off"}</span></div>`;
    if (st.unknown) {                        // its file on the server can't be read: neither on nor off
      card.innerHTML = `<div class="hhead"><h2 id="tsT">Two-step sign-in</h2><span class="muted small">unavailable</span></div>
        <p class="calm">The server can't read who has two-step sign-in on. You stay signed in, but nobody can sign in here until the admin repairs it.</p>${note}`;
      return;
    }
    if (!st.on) {
      card.innerHTML = `${head}${need}<p class="calm">After your password, this page can ask for a code from an authenticator app on your phone when you sign in somewhere new, so a stolen password alone can't get in from there.</p>${note}
        <div class="row end"><button class="primary" type="button" data-start>Turn on</button></div>`;
    } else {
      const places = ((st.places || {}).browsers || 0) + ((st.places || {}).networks || 0);
      const since = st.since ? new Date(st.since * 1000).toLocaleDateString() : "";
      card.innerHTML = `${head}<p class="calm">On${since ? ` since ${h(since)}` : ""}. ${st.recovery_left} recovery code${st.recovery_left === 1 ? "" : "s"} left.</p>
        <p class="small" data-where>${h(where(st))}</p>${note}
        <div class="row end tsbtns">${places ? `<button type="button" data-forget>Ask everywhere again</button>` : ""}<button type="button" data-new>New recovery codes</button><button type="button" data-off>Turn off</button></div>`;
    }
    wire(card, me);
  }

  function wire(card, me) {
    const again = (status) => { me.two_step = status || me.two_step; render(card, me); };
    const start = card.querySelector("[data-start]");
    if (start) start.addEventListener("click", async () => {
      start.disabled = true;
      try {
        const r = await post("/api/me/two-step/start");
        card.innerHTML = `<div class="hhead"><h2 id="tsT">Two-step sign-in</h2><span class="muted small">setting up</span></div>
          <ol class="tssteps small">
            <li>Open your authenticator app and add an account by scanning this code. On this phone? Use <a href="${h(r.uri)}">Open in my app</a>.</li>
            <li>Type the 6-digit code the app shows.</li></ol>
          <div class="tsqrbox">${qrImg(r.uri)}</div>
          <p class="small muted">Can't scan? Type this key in the app: <code class="tskey">${h(grouped(r.key))}</code></p>
          ${codeForm("confirm", "Code from the app", "Turn on")}`;
        bindCode(card, "confirm", async (code) => {
          const d = await post("/api/me/two-step/confirm", { code });
          say(d.message);
          me.admin_two_step = false;
          showCodes(card, me, d.recovery, d.status);
        }, () => render(card, me));
      } catch (e) { say(e.message); start.disabled = false; }
    });
    const forget = card.querySelector("[data-forget]");
    if (forget) forget.addEventListener("click", async () => {
      forget.disabled = true;
      try { const d = await post("/api/me/two-step/forget"); say(d.message); again(d.status); const t = card.querySelector("h2"); t.tabIndex = -1; t.focus(); }
      catch (e) { say(e.message); forget.disabled = false; }
    });
    const off = card.querySelector("[data-off]");
    if (off) off.addEventListener("click", () => {
      card.querySelector(".tsbtns").outerHTML = codeForm("off", "A code from your app, or a recovery code", "Turn off");
      bindCode(card, "off", async (code) => { const d = await post("/api/me/two-step/off", { code }); say(d.message); again(d.status); }, () => render(card, me));
    });
    const nw = card.querySelector("[data-new]");
    if (nw) nw.addEventListener("click", () => {
      card.querySelector(".tsbtns").outerHTML = codeForm("recovery", "A code from your app, or a recovery code", "Make new codes");
      bindCode(card, "recovery", async (code) => { const d = await post("/api/me/two-step/recovery", { code }); say(d.message); showCodes(card, me, d.recovery, d.status); },
               () => render(card, me));
    });
  }

  function bindCode(card, id, send, cancel) {
    const f = card.querySelector(`[data-f="${id}"]`), err = f.querySelector(".err"), btn = f.querySelector("button[type=submit]");
    f.code.focus();
    f.querySelector("[data-cancel]").addEventListener("click", cancel);
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      err.textContent = "";
      const code = f.code.value.trim();
      if (!code) { err.textContent = "Enter the 6-digit code from your authenticator app."; f.code.focus(); return; }
      btn.disabled = true;
      try { await send(code); }
      catch (x) { err.textContent = x.message; f.code.value = ""; f.code.setAttribute("aria-invalid", "true"); f.code.focus(); btn.disabled = false; }
    });
  }

  function showCodes(card, me, codes, status) {
    me.two_step = status || me.two_step;
    card.innerHTML = `<div class="hhead"><h2 id="tsT">Two-step sign-in</h2><span class="muted small">on</span></div>${recoveryBlock(codes || [])}`;
    card.querySelector("[data-copy]").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(codes.join("\n")); say("Copied. Paste them somewhere safe, like a password manager."); }
      catch (e) { say("Couldn't copy here. Select the codes and copy them by hand."); }
    });
    card.querySelector("[data-done]").addEventListener("click", () => render(card, me));
  }

  // The sign-in page's second step: the password was right, so the page asks for the code with the server's ticket.
  function ask(ticket, done, days) {
    const f = document.getElementById("codeForm"), pw = document.getElementById("loginForm"), err = document.getElementById("codeErr");
    document.getElementById("codeKeep").hidden = !days;                       // 0 = this server asks every time
    document.getElementById("codeWhy").textContent = (days ? "This browser and network aren't remembered for your account. " : "") + "Type the 6-digit code from your authenticator app.";
    f.remember.checked = true;
    pw.hidden = true; f.hidden = false; err.textContent = ""; f.code.value = ""; f.code.focus();
    const back = () => { f.hidden = true; pw.hidden = false; f.onsubmit = null; pw.password.focus(); };
    document.getElementById("codeBack").onclick = back;
    f.onsubmit = async (e) => {
      e.preventDefault();
      err.textContent = "";
      const btn = f.querySelector("button[type=submit]"); btn.disabled = true;
      try { const me = await post("/api/login/code", { ticket, code: f.code.value.trim(), remember: !!days && f.remember.checked }); f.code.value = ""; f.hidden = true; pw.hidden = false; f.onsubmit = null; done(me); }
      catch (x) {
        f.code.value = "";
        if (/password again/.test(x.message)) { back(); document.getElementById("loginErr").textContent = x.message; }
        else { err.textContent = x.message; f.code.focus(); }
      } finally { btn.disabled = false; }
    };
  }

  let jump = /[?&]two-step\b/.test(location.search);   // the Admin tab sent an admin here to turn it on (sonoweb/server.py)

  window.SonoTwoStep = {
    // true once, right after the Admin tab sent this admin here
    wanted: (me) => !!(jump && me && me.admin_two_step),
    // after = the Password card's <section>; the Two-step card goes right after it
    render(after, me) {
      if (!after || !me) return;
      let card = after.parentElement && after.parentElement.querySelector("#tsCard");
      if (!card) { card = document.createElement("section"); card.id = "tsCard"; after.insertAdjacentElement("afterend", card); }
      render(card, me);
      if (jump && me.admin_two_step) { jump = false; card.scrollIntoView({ block: "center" }); }
    },
    ask,
  };
})();
