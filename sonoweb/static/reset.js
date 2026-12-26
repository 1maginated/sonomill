// reset.js - forgot password (14 Dec 2026, roadmap item 27; sonoweb/resetweb.py). On the sign-in page: ask for a reset,
// wait for an admin to approve it, then set the new password on this same browser. When signed in: "Was it you?" for an
// open request on your login (No denies it; Yes only tells the admin). While a request waits, the sign-in form stays usable under
// a note (25 Dec 2026: it used to be hidden, so a password the admin had set couldn't be typed). Plain DOM, no
// inline styles (CSP), passwords stay in the form fields only and are cleared after every try.
"use strict";
(() => {
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));
  const esc2 = (s) => (typeof esc === "function" ? esc(s) : String(s ?? ""));
  async function call(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Sonomill": "1" },
                                            body: JSON.stringify(body) };
    const r = await fetch(url(path), Object.assign({ credentials: "same-origin" }, opt));
    let d = {};
    try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }
  const box = () => document.getElementById("resetBox");
  const form = () => document.getElementById("loginForm");
  const link = () => document.getElementById("forgotBtn");
  const note = () => document.getElementById("resetNote");
  function open(on) {
    note().hidden = true; box().hidden = !on; form().hidden = on; link().hidden = on;
    if (!on) box().innerHTML = "";
  }
  const back = `<div class="row end"><button type="button" data-back>Back to sign in</button></div>`;
  function wireBack(then) {
    box().querySelector("[data-back]").addEventListener("click", () => { open(false); if (then) then(); });
  }

  function askForm(why) {
    open(true);
    box().innerHTML = `<h2>Reset your password</h2>
      <p class="muted">Enter your username. An admin approves the reset, then you pick a new password here, on this browser.</p>
      ${why ? `<p class="callout small">${esc2(why)}</p>` : ""}
      <form id="resetReq">
        <label>Username <input name="username" autocomplete="username" required maxlength="64"></label>
        <button class="primary" type="submit">Ask for a reset</button>
        <p class="err" role="alert"></p>
      </form>${back}`;
    wireBack(() => check(false));                          // an older request's note comes back with the form
    const f = box().querySelector("#resetReq");
    f.username.value = form().username.value || "";
    f.username.focus();
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = f.querySelector("button"); btn.disabled = true; f.querySelector(".err").textContent = "";
      try { const name = f.username.value.trim(); await call("/api/reset/request", { username: name }); waiting(name); }
      catch (err) { f.querySelector(".err").textContent = err.message; }
      finally { btn.disabled = false; }
    });
  }

  // a note above the sign-in form, which stays where it is
  function tell(html) { open(false); note().innerHTML = html; note().hidden = false; }
  function waiting(login, err) {
    tell(`<h2>Waiting for an admin</h2>
      <p>${err ? esc2(err) : `If ${login ? `<b>${esc2(login)}</b>` : "that name"} is a username here, an admin has been asked. Once they approve, you pick a new password on this same browser.`}</p>
      <p class="small">Wrong name? Tap Forgot password? and ask again. Already have a password? Sign in below.</p>
      <div class="row end"><button type="button" data-check>Check again</button></div>`);
    note().querySelector("[data-check]").addEventListener("click", () => check(true));
  }

  function newPassword(st) {
    open(true);
    const min = st.min_length || 8;
    const until = st.until ? new Date(st.until * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : "";
    box().innerHTML = `<h2>Pick a new password</h2>
      <p class="muted">An admin approved your reset.${until ? " You can set it until " + esc2(until) + "." : ""}</p>
      <form id="resetNew">
        <label>New password <input name="new" type="password" autocomplete="new-password" minlength="${min}" maxlength="128" required></label>
        <p class="small muted">At least ${min} characters, and not your username.</p>
        <label>New password again <input name="confirm" type="password" autocomplete="new-password" maxlength="128" required></label>
        <label class="opt pwshow"><span>Show passwords</span><input type="checkbox" class="switch" name="show"></label>
        <button class="primary" type="submit">Set new password</button>
        <p class="err" role="alert"></p>
      </form>${back}`;
    wireBack();
    const f = box().querySelector("#resetNew");
    const fields = [f.new, f.confirm];
    f.show.addEventListener("change", () => fields.forEach((i) => { i.type = f.show.checked ? "text" : "password"; }));
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const err = f.querySelector(".err"); err.textContent = "";
      const nw = f.new.value, again = f.confirm.value;
      if (nw.length < min) { err.textContent = `Your new password needs at least ${min} characters.`; return; }
      if (nw !== again) { err.textContent = "The two new passwords don't match."; return; }
      const btn = f.querySelector("button"); btn.disabled = true;
      try {
        const d = await call("/api/reset/finish", { new: nw, confirm: again });
        open(false);
        document.getElementById("loginErr").textContent = d.message;
        form().password.focus();
      } catch (x) { err.textContent = x.message; }
      finally { fields.forEach((i) => { i.value = ""; }); btn.disabled = false; }
    });
  }

  // how the last request ended: shown until somebody has signed in here since
  const SEEN = "sonomill.reset.seen";
  let told = "";
  const seen = () => { try { return localStorage.getItem(SEEN) || ""; } catch (e) { return ""; } };
  const ENDED = { set_by_admin: "An admin set a new password for you. Ask them for it, then sign in with it here.",
                  denied: "Your last reset request was denied, so your password didn't change. You can ask again.",
                  expired: "Your last reset request expired. You can ask again.",
                  superseded: "A newer reset request replaced the one from this browser. You can ask again here." };
  async function check(fromButton) {
    let st;
    try { st = await call("/api/reset/status"); } catch (e) { if (fromButton) waiting("", e.message); return; }
    link().hidden = st.enabled === false || !box().hidden;
    if (st.enabled === false) return;
    if (st.state === "approved") return newPassword(st);
    if (st.state === "waiting") return waiting(st.login);
    const mark = st.state + ":" + (st.at || "");
    if (ENDED[st.state] && (fromButton || seen() !== mark)) {
      tell(`<p>${esc2(ENDED[st.state])}</p>`);
      told = mark;
      if (st.state === "set_by_admin" && st.login && !form().username.value) form().username.value = st.login;
    } else if (fromButton) open(false);
  }

  async function signedIn() {
    if (told) { try { localStorage.setItem(SEEN, told); } catch (e) { /* private window */ } told = ""; note().hidden = true; }
    const el = document.getElementById("resetAsk");
    if (!el) return;
    let d;
    try { d = await call("/api/me/reset"); } catch (e) { return; }
    const r = (d.requests || []).find((x) => !x.answered);
    if (!r) { el.hidden = true; return; }
    const when = new Date(r.created * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
    el.innerHTML = `<h2>Did you ask to reset your password?</h2>
      <p>Someone asked to reset the password for your login on ${esc2(when)}, from ${esc2(r.device)}.</p>
      <p class="small muted">If it wasn't you, tap No and the request is cancelled. Your password stays the same either way until an admin approves it.</p>
      <div class="row end"><button type="button" data-a="no">No, it wasn't me</button><button class="primary" type="button" data-a="yes">Yes, it was me</button></div>`;
    el.hidden = false;
    el.querySelectorAll("button[data-a]").forEach((b) => b.addEventListener("click", async () => {
      el.querySelectorAll("button").forEach((x) => { x.disabled = true; });
      try {
        const res = await call("/api/me/reset/answer", { id: r.id, mine: b.dataset.a === "yes" });
        el.innerHTML = `<p>${esc2(res.message)}</p>`;
        setTimeout(() => { el.hidden = true; }, 6000);
      } catch (x) { el.innerHTML = `<p class="err">${esc2(x.message)}</p>`; }
    }));
  }

  let ready = false;
  function init() {
    if (ready || !link()) return;
    ready = true;
    link().addEventListener("click", () => askForm());
    check(false);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  window.SonoReset = { signedIn, check };
})();
