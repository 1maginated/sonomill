// account.js - the Password card on the You page (10 Dec 2026). Changes the listener's own Navidrome password through
// POST /api/me/password (sonoweb/server.py): Navidrome checks the current one, wrong guesses are limited, and other
// devices signed in to this page are signed out. No inline styles (CSP style-src 'self'); the length bar is set through
// element.style, which CSP allows. Passwords stay in the form fields only and are cleared after every try.
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);

  async function send(body) {
    const url = typeof U === "function" ? U("/api/me/password") : "api/me/password";
    const r = await fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" },
                                 body: JSON.stringify(body) });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) { const err = new Error(d.error || "Something went wrong. Try again."); err.status = r.status; throw err; }
    return d;
  }

  window.SonoAccount = {
    // me = the /api/me answer; el = an empty <section> on the You page
    render(el, me) {
      if (window.SonoApps) window.SonoApps.render(document.getElementById("appsSlot") || el, me);         // 25 Dec 2026 (roadmap 78j): Your music apps, the card before this one
      if (window.SonoDevices) window.SonoDevices.render(el);       // 30 Dec 2026 (roadmap 79d): Where you're signed in, after the Two-step card
      if (window.SonoTwoStep) window.SonoTwoStep.render(el, me);   // 21 Dec 2026 (roadmap 56): the Two-step card after this one
      const pc = (me && me.password_change) || {};
      const user = (me && me.user && me.user.username) || "";
      el.className = "hcard glass thick rise pwcard";
      el.setAttribute("aria-labelledby", "pwT");
      if (!pc.enabled) {
        el.innerHTML = `<div class="hhead"><h2 id="pwT">Password</h2></div>
          <p class="calm">Changing your password here is switched off on this server. Ask the admin if you need a new one.</p>`;
        return;
      }
      const min = pc.min_length || 8;
      el.innerHTML = `<div class="hhead"><h2 id="pwT">Password</h2><span class="muted small">the same login as your music app</span></div>
        <form id="pwForm" class="pwform" novalidate>
          <input type="text" name="username" autocomplete="username" value="${h(user)}" hidden readonly>
          <label>Current password <input name="current" type="password" autocomplete="current-password" required></label>
          <label>New password <input name="new" type="password" autocomplete="new-password" minlength="${min}" maxlength="128" required aria-describedby="pwHint"></label>
          <div class="pwlen" aria-hidden="true"><i></i></div>
          <p class="small muted" id="pwHint">At least ${min} characters. A few unrelated words make a strong one.</p>
          <label>New password again <input name="confirm" type="password" autocomplete="new-password" maxlength="128" required></label>
          <label class="opt pwshow"><span>Show passwords</span><input type="checkbox" class="switch" name="show"></label>
          ${pc.scripts_login ? `<p class="callout small">Sonomill's own server jobs sign in with this login. After the change, save the new password on the server with python -m sonomill.accounts.set_login, or those jobs can't reach your music.</p>` : ""}
          <p class="err small" id="pwErr" role="alert"></p>
          <div class="row end"><button class="primary" type="submit">Change password</button></div>
          <p class="small muted">After the change, sign in to your music apps with the new password. Other browsers signed in here are signed out.</p>
        </form>`;
      const f = el.querySelector("#pwForm"), err = el.querySelector("#pwErr"), bar = el.querySelector(".pwlen i"), hint = el.querySelector("#pwHint");
      const btn = f.querySelector("button[type=submit]");
      const fields = [f.current, f.new, f.confirm];
      f.show.addEventListener("change", () => fields.forEach((i) => { i.type = f.show.checked ? "text" : "password"; }));
      f.new.addEventListener("input", () => {
        const n = f.new.value.length;
        bar.style.setProperty("width", Math.min(100, Math.round(n / min * 100)) + "%");
        bar.parentElement.classList.toggle("ok", n >= min);
        hint.textContent = n && n < min ? `${min - n} more character${min - n === 1 ? "" : "s"}.` : `At least ${min} characters. A few unrelated words make a strong one.`;
      });
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        err.textContent = "";
        const cur = f.current.value, nw = f.new.value, again = f.confirm.value;
        const bad = !cur ? ["Enter your current password.", f.current]
          : nw.length < min ? [`Your new password needs at least ${min} characters.`, f.new]
          : nw !== again ? ["The two new passwords don't match.", f.confirm]
          : nw === cur ? ["Pick a password that's different from your current one.", f.new] : null;
        if (bad) { err.textContent = bad[0]; bad[1].setAttribute("aria-invalid", "true"); bad[1].focus(); return; }
        fields.forEach((i) => i.removeAttribute("aria-invalid"));
        btn.disabled = true; btn.textContent = "Changing...";
        try {
          const r = await send({ current: cur, new: nw, confirm: again });
          fields.forEach((i) => { i.value = ""; });
          f.new.dispatchEvent(new Event("input"));
          say(r.message);
          if (r.sign_in_again) { if (typeof show === "function") show("login"); return; }
          err.textContent = "";
        } catch (x) {
          f.current.value = "";
          err.textContent = x.message;
          if (x.status === 401 && /current password/.test(x.message)) { f.current.setAttribute("aria-invalid", "true"); f.current.focus(); }
          else if (x.status === 401 && typeof show === "function") show("login");
        } finally { btn.disabled = false; btn.textContent = "Change password"; }
      });
    },
  };
})();
