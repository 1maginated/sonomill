// addto.js - the "Add to" picker for songs already on the server (14 Dec 2026, roadmap item 40; sonoweb/playlistweb.py).
// Any button with data-addto="<song id>" opens it: your liked songs, one of your own playlists, or a new playlist.
// Everything runs with your own Navidrome login. Item 28 (mixes) will reuse SonoAddTo.open.
"use strict";
(() => {
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));
  const e2 = (s) => (typeof esc === "function" ? esc(s) : String(s ?? ""));
  const say = (m) => (typeof toast === "function" ? toast(m) : undefined);
  async function call(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Sonomill": "1" },
                                            body: JSON.stringify(body) };
    const r = await fetch(url(path), Object.assign({ credentials: "same-origin" }, opt));
    let d = {};
    try { d = await r.json(); } catch (x) { /* empty */ }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }
  let lists = null;                 // cached for this page; cleared after a new playlist
  const dlg = () => document.getElementById("addDlg");
  const said = (b) => b && b.hasAttribute("data-addto");       // its own button says "Added"; the three dots stay as they are

  function close() { const d = dlg(); if (d && d.open) d.close(); }

  let turn = 0;                     // the song the picker was opened for last; an answer that comes for an older one is left out

  async function open(song, title, opener) {
    const d = dlg(); if (!d) return;
    const mine = ++turn;
    d.innerHTML = `<h2 id="addDlgT">Add to</h2><p class="muted small">${e2(title)}</p><p class="muted">Loading your playlists...</p>`;
    if (!d.open) d.showModal();
    try { if (!lists) lists = (await call("/api/playlists/mine")).playlists || []; if (mine !== turn || !d.open) return; }
    catch (x) { if (mine !== turn || !d.open) return; d.innerHTML = `<h2 id="addDlgT">Add to</h2><p class="err">${e2(x.message)}</p><div class="row end"><button type="button" data-close>Close</button></div>`; wire(d, song, title, opener); return; }
    d.innerHTML = `<h2 id="addDlgT">Add to</h2><p class="muted small">${e2(title)}</p>
      <ul class="picks">
        <li><button type="button" data-pick="liked"><span>Liked songs</span></button></li>
        ${lists.map((p) => `<li><button type="button" data-pick="${e2(p.id)}"><span>${e2(p.name)}</span><span class="muted small">${p.songs}</span></button></li>`).join("")}
      </ul>
      ${lists.length ? "" : `<p class="muted small">You have no playlists of your own yet. Lists Sonomill makes for you aren't shown, because its next run would replace them.</p>`}
      <form id="addNew"><label>New playlist <input name="name" maxlength="60" autocomplete="off" required placeholder="Name"></label>
        <button class="primary" type="submit">Make it with this song</button><p class="err" role="alert"></p></form>
      <div class="row end"><button type="button" data-close>Close</button></div>`;
    wire(d, song, title, opener);
    const first = d.querySelector("[data-pick]"); if (first) first.focus();
  }

  function wire(d, song, title, opener) {
    d.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", close));
    d.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", async () => {
      d.querySelectorAll("button").forEach((x) => { x.disabled = true; });
      try {
        const r = await call("/api/playlists/add", { song, playlist: b.dataset.pick });
        close(); say(r.message);
        const p = (lists || []).find((x) => String(x.id) === b.dataset.pick); if (p && !r.already) p.songs += 1;
        if (said(opener) && !r.already) { opener.textContent = "Added"; }
      } catch (x) { say(x.message); d.querySelectorAll("button").forEach((y) => { y.disabled = false; }); }
    }));
    const f = d.querySelector("#addNew");
    if (f) f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const btn = f.querySelector("button"); btn.disabled = true; f.querySelector(".err").textContent = "";
      try {
        const r = await call("/api/playlists/new", { song, name: f.name.value.trim() });
        lists = null; close(); say(r.message);
        if (said(opener)) opener.textContent = "Added";
      } catch (x) { f.querySelector(".err").textContent = x.message; }
      finally { btn.disabled = false; }
    });
    d.addEventListener("close", () => { if (opener && document.contains(opener)) opener.focus(); }, { once: true });
  }

  document.addEventListener("click", (ev) => {
    const b = ev.target.closest && ev.target.closest("button[data-addto]");
    if (b) { ev.preventDefault(); open(b.dataset.addto, b.dataset.title || "", b); }
  });
  window.SonoAddTo = { open, forget: () => { lists = null; } };
})();
