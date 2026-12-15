// taste.js - the Taste sources card on the You page (15 Dec 2026, roadmap 42a; plan docs/designs/taste-connectors-42.md).
// GET/POST /api/me/taste (sonoweb/tasteweb.py). A listener connects their public Last.fm name; Sonomill reads their top,
// loved and recent songs once a week (or on "Update now") and lets them nudge mixes a little or more. The page only ever
// gets counts and times, never the songs read. No inline styles (CSP style-src 'self').
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const url = () => (typeof U === "function" ? U("/api/me/taste") : "api/me/taste");
  const LEVEL = { off: "Off", little: "A little", more: "More" };
  const WHAT = {
    lastfm: "Your public Last.fm profile: your top songs of the last six months, your loved songs and the last 90 days of scrobbles. Nothing is posted to Last.fm and no password is needed.",
  };

  async function req(body) {
    const r = await fetch(url(), body ? { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) }
      : { credentials: "same-origin", headers: { "X-Sonomill": "1" } });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) { const err = new Error(d.error || "Something went wrong. Try again."); err.status = r.status; throw err; }
    return d;
  }

  function when(t) {
    if (!t) return "";
    const s = Math.max(0, Date.now() / 1000 - t);
    return s < 3600 ? "less than an hour ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " days ago";
  }

  function state(s) {
    if (s.pending) return `<span class="muted small">Reading ${h(s.name)} in the next few minutes.</span>`;
    if (s.error) return `<span class="err small">${h(s.error)}</span>`;
    return `<span class="muted small">${s.updated_at ? `${Number(s.matched || 0).toLocaleString()} songs read, ${when(s.updated_at)}` : "Not read yet."}</span>`;
  }

  function row(s) {
    if (!s.connected) {
      return `<li class="taste-src"><div class="what"><b>${h(s.name)}</b><span>${h(WHAT[s.id] || "")}</span></div>
        <form class="srcform" data-connect="${h(s.id)}">
          <label>Your ${h(s.name)} user name <input name="user" maxlength="15" autocomplete="off" autocapitalize="off" spellcheck="false" required></label>
          <div class="row end"><button class="primary" type="submit">Connect ${h(s.name)}</button></div>
        </form></li>`;
    }
    return `<li class="taste-src"><div class="what"><b>${h(s.name)}</b><span>Connected as ${h(s.user)}. ${state(s)}</span></div>
      <div class="row end"><button class="small-btn" data-update="${h(s.id)}" ${s.pending ? "disabled" : ""}>Update now</button>
      <button class="small-btn" data-disconnect="${h(s.id)}" data-name="${h(s.name)}">Disconnect and delete</button></div></li>`;
  }

  function paint(el, d) {
    const srcs = (d.sources || []).filter((s) => s.allowed || s.connected);
    if (!srcs.length) {
      el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2></div><p class="calm">The admin hasn't switched on any taste sources on this server.</p>`;
      return;
    }
    const any = srcs.some((s) => s.connected);
    const levels = (d.levels || []).map((l) => `<button type="button" role="radio" data-level="${h(l.id)}" aria-checked="${l.id === d.level}">${h(LEVEL[l.id] || l.id)}</button>`).join("");
    el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2><span class="muted small">what you listen to elsewhere</span></div>
      <p class="small muted">Connect a service you use and Sonomill leans your mixes toward what you play there. Songs you already played here aren't counted twice. Read again once a week.</p>
      <ul class="list compact wrap">${srcs.map(row).join("")}</ul>
      ${any ? `<div class="lk"><span class="lbl">How much it counts <span class="muted small">at most ${Math.round(((d.levels || []).find((l) => l.id === "more") || { share: 0.2 }).share * 100)}% of a song's score</span></span>
        <div class="seg" role="radiogroup" aria-label="How much taste sources count">${levels}</div></div>` : ""}
      <p class="small muted">Disconnecting deletes everything read from that service at once.</p>`;
  }

  async function act(el, body, btn) {
    if (btn) btn.disabled = true;
    try { const d = await req(body); paint(el, d); return d; }
    catch (x) { say(x.message); if (x.status === 401 && typeof show === "function") show("login"); }
    finally { if (btn && btn.isConnected) btn.disabled = false; }
    return null;
  }

  window.SonoTaste = {
    // el = an empty <section> on the You page
    async render(el) {
      el.className = "hcard glass thick rise wide tastecard";
      el.setAttribute("aria-labelledby", "tasteT");
      el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2></div>${typeof skel === "function" ? skel(1) : ""}`;
      if (!el.dataset.wired) {
        el.dataset.wired = "1";
        el.addEventListener("submit", async (e) => {
          const f = e.target.closest("form[data-connect]");
          if (!f) return;
          e.preventDefault();
          const d = await act(el, { action: "connect", source: f.dataset.connect, user: f.user.value.trim() }, f.querySelector("button"));
          if (d) say("Connected. Sonomill reads it in the next few minutes.");
        });
        el.addEventListener("click", async (e) => {
          const b = e.target.closest("button");
          if (!b) return;
          if (b.dataset.update) { const d = await act(el, { action: "update", source: b.dataset.update }, b); if (d) say("Reading it again in the next few minutes."); }
          else if (b.dataset.disconnect) {
            if (!window.confirm(`Disconnect ${b.dataset.name} and delete what was read from it?`)) return;
            const d = await act(el, { action: "disconnect", source: b.dataset.disconnect }, b); if (d) say(`${b.dataset.name} disconnected and deleted.`);
          } else if (b.dataset.level) await act(el, { action: "level", level: b.dataset.level }, b);
        });
      }
      try { paint(el, await req()); }
      catch (x) { el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2></div><p class="calm">${h(x.message)}</p>`; }
    },
  };
})();
