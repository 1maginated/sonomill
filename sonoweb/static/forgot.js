// forgot.js - "Forgot your password?" on the sign-in card (13 Dec 2026, roadmap item 27).
// The listener asks with their username; an admin approves in Admin > Listeners; the listener then sets a new password here,
// on the same device. The request lives on the server and is tied to this browser by an HttpOnly cookie, so closing the tab
// is fine: opening Sonomill again on this device shows where the request stands. Server side: sonoweb/server.py /api/forgot*,
// dashboard/pwreset.py. No inline styles (CSP style-src 'self'). Passwords stay in the form fields and are cleared after use.
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));
  const box = document.getElementById("forgotBox"), signin = document.getElementById("signinBox"), link = document.getElementById("forgotLink");
  let poll = 0, enabled = false;

  async function call(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) };
    const r = await fetch(url(path), Object.assign({ credentials: "same-origin" }, opt));
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }

  function stopPoll() { clearTimeout(poll); poll = 0; }
  function toSignin(name) {
    stopPoll();
    box.hidden = true; box.innerHTML = ""; signin.hidden = false;
    const f = document.getElementById("loginForm");
    if (name && f && !f.username.value) f.username.value = name;
    if (f) (f.username.value ? f.password : f.username).focus();
  }
  function panel(html) {
    signin.hidden = true; box.hidden = false; box.className = "fpbox";
    box.innerHTML = html;
    const first = box.querySelector("input, button.primary");
    if (first) first.focus();
  }

  function ask(name) {
    stopPoll();
    panel(`<h1>Reset your password</h1>
      <p class="muted">Enter your username. An admin gets a message to approve it, then you set a new password here, on this device. Nobody has to send you anything.</p>
      <form id="fpAsk" novalidate>
        <label>Username <input name="username" autocomplete="username" required value="${h(name || "")}"></label>
        <p class="err small" id="fpErr" role="alert"></p>
        <div class="row"><button class="primary" type="submit">Ask for a reset</button><button type="button" data-fp="back">Back to sign in</button></div>
      </form>`);
    const f = box.querySelector("#fpAsk"), err = box.querySelector("#fpErr");
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = f.username.value.trim();
      if (!name) { err.textContent = "Enter your username."; f.username.focus(); return; }
      const b = f.querySelector("button.primary"); b.disabled = true; err.textContent = "";
      try { const d = await call("/api/forgot", { username: name }); waiting(d.login || name); }
      catch (x) { err.textContent = x.message; }
      finally { b.disabled = false; }
    });
  }

  function waiting(name) {
    panel(`<h1>Waiting for an admin</h1>
      <p class="muted">You asked to reset the password for <span class="fpname">${h(name)}</span>. An admin has a message about it. It goes faster if you tell them you asked.</p>
      <p class="muted">You can close this page. When you open Sonomill again on this device, you'll continue here. The request runs out after 7 days.</p>
      <p class="err small" id="fpErr" role="alert"></p>
      <div class="row"><button class="primary" type="button" data-fp="check">Check again</button><button type="button" data-fp="back">Sign in instead</button><button type="button" data-fp="cancel">Cancel the request</button></div>`);
    stopPoll();
    const tick = () => { poll = setTimeout(async () => { if (!box.hidden && !document.hidden) await refresh(true); if (poll) tick(); }, 20000); };
    tick();
  }

  function approved(d) {
    stopPoll();
    const min = d.min_length || 12;
    const until = d.until ? new Date(d.until * 1000).toLocaleString([], { weekday: "long", hour: "2-digit", minute: "2-digit" }) : "";
    panel(`<h1>Set a new password</h1>
      <p class="muted">An admin approved the reset for <span class="fpname">${h(d.login)}</span>. The new password works here and in your music apps${until ? `. Set it before ${h(until)}` : ""}.</p>
      <form id="fpSet" class="pwform" novalidate>
        <input type="text" name="username" autocomplete="username" value="${h(d.login)}" hidden readonly>
        <label>New password <input name="new" type="password" autocomplete="new-password" minlength="${min}" maxlength="128" required aria-describedby="fpHint"></label>
        <div class="pwlen" aria-hidden="true"><i></i></div>
        <p class="small muted" id="fpHint">At least ${min} characters. A few unrelated words make a strong one.</p>
        <label>New password again <input name="confirm" type="password" autocomplete="new-password" maxlength="128" required></label>
        <label class="opt pwshow"><span>Show passwords</span><input type="checkbox" class="switch" name="show"></label>
        <p class="err small" id="fpErr" role="alert"></p>
        <div class="row"><button class="primary" type="submit">Set new password</button><button type="button" data-fp="cancel">Cancel the reset</button></div>
      </form>`);
    const f = box.querySelector("#fpSet"), err = box.querySelector("#fpErr"), bar = box.querySelector(".pwlen i"), hint = box.querySelector("#fpHint");
    f.show.addEventListener("change", () => [f.new, f.confirm].forEach((i) => { i.type = f.show.checked ? "text" : "password"; }));
    f.new.addEventListener("input", () => {
      const n = f.new.value.length;
      bar.style.setProperty("width", Math.min(100, Math.round(n / min * 100)) + "%");
      bar.parentElement.classList.toggle("ok", n >= min);
      hint.textContent = n && n < min ? `${min - n} more character${min - n === 1 ? "" : "s"}.` : `At least ${min} characters. A few unrelated words make a strong one.`;
    });
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const nw = f.new.value, again = f.confirm.value;
      const bad = nw.length < min ? [`Your new password needs at least ${min} characters.`, f.new]
        : nw !== again ? ["The two passwords don't match.", f.confirm]
        : nw.trim().toLowerCase() === String(d.login).toLowerCase() ? ["Your password can't be your username.", f.new] : null;
      [f.new, f.confirm].forEach((i) => i.removeAttribute("aria-invalid"));
      if (bad) { err.textContent = bad[0]; bad[1].setAttribute("aria-invalid", "true"); bad[1].focus(); return; }
      const b = f.querySelector("button.primary"); b.disabled = true; b.textContent = "Setting..."; err.textContent = "";
      try {
        const r = await call("/api/forgot/set", { new: nw, confirm: again });
        f.new.value = ""; f.confirm.value = "";
        if (typeof toast === "function") toast(r.message, { ms: 7000 });
        toSignin(d.login);
      } catch (x) { err.textContent = x.message; }
      finally { b.disabled = false; b.textContent = "Set new password"; }
    });
  }

  function ended(state, name) {
    stopPoll();
    const say = state === "denied"
      ? ["The reset wasn't approved", "An admin didn't approve this request. If you still need a new password, ask an admin directly."]
      : ["The reset request ran out", "Nobody answered within 7 days, or the approval passed its 24 hours. You can ask again."];
    panel(`<h1>${say[0]}</h1><p class="muted">${say[1]}</p>
      <div class="row"><button class="primary" type="button" data-fp="ask">Ask again</button><button type="button" data-fp="back">Back to sign in</button></div>`);
    box.dataset.name = name || "";
  }

  // where this device's request stands; quiet: a polling check keeps the current panel on a network error
  async function refresh(quiet) {
    let d;
    try { d = await call("/api/forgot"); }
    catch (x) { if (!quiet) { const e = box.querySelector("#fpErr"); if (e) e.textContent = x.message; } return; }
    enabled = !!d.enabled;
    if (link) link.hidden = !enabled;
    if (d.state === "waiting") { if (!quiet || !box.querySelector("[data-fp=check]")) waiting(d.login); return; }
    if (d.state === "approved") return approved(d);
    if (d.state === "denied" || d.state === "expired") return ended(d.state, d.login);
    if (!box.hidden && quiet) toSignin();
  }

  box.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-fp]"); if (!b) return;
    const k = b.dataset.fp;
    if (k === "back") return toSignin(box.querySelector(".fpname") ? box.querySelector(".fpname").textContent : (box.dataset.name || ""));
    if (k === "ask") return ask(box.dataset.name || "");
    if (k === "check") { b.disabled = true; await refresh(false); b.disabled = false; return; }
    if (k === "cancel") {
      b.disabled = true;
      try { await call("/api/forgot/cancel", {}); if (typeof toast === "function") toast("Reset request cancelled"); } catch (x) { /* the cookie is cleared either way */ }
      return toSignin();
    }
  });
  if (link) link.addEventListener("click", () => { const f = document.getElementById("loginForm"); ask(f ? f.username.value.trim() : ""); });

  // called by app.js each time the sign-in card is shown
  window.SonoForgot = { onLogin() { refresh(true).then(() => { if (box.hidden) signin.hidden = false; }); } };
  if (!document.getElementById("login").hidden) window.SonoForgot.onLogin();   // the card was shown before this file loaded
})();
