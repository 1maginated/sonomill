// mixes.js - a mix's songs on the listener page (14 Dec 2026, roadmap item 28a; sonoweb/playlistweb.py).
// Any button with data-mix="<playlist id>" (the mix cards on Home and Mixes) opens the dialog: the songs, an "Add to" button
// per song (static/addto.js), "Keep a copy" (a playlist of your own that Sonomill's next run won't replace) and, where
// Navidrome shares this page's host name, a link that opens the mix in Navidrome. On Sonomill's own mixes, "More like
// this" / "Less like this" steer the next mixes (item 28b, sonoweb/mixfeedback.py), and "Refresh now" asks for a new draw
// of a Daily mix today (item 28c, mixrefresh.py). Everything runs with your own login.
"use strict";
(() => {
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));
  const e2 = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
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
  const dlg = () => document.getElementById("mixDlg");
  const mmss = (s) => (s > 0 ? Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0") : "");

  // Navidrome sits at the root of the same host when this page is published under a sub-path behind a proxy
  // (web.base_path "/sonomill", the default). Served straight from its own port, or at "/", there's no safe guess.
  function navidromeLink(id) {
    const base = typeof BASE === "string" ? BASE : "/";
    if (base === "/" || location.port) return "";
    return `${location.origin}/app/#/playlist/${encodeURIComponent(id)}/show`;
  }

  function close() { const d = dlg(); if (d && d.open) d.close(); }

  async function open(id, name, opener) {
    const d = dlg(); if (!d) return;
    d.innerHTML = `<h2 id="mixDlgT">${e2(name)}</h2><p class="muted">Loading the songs...</p>
      <div class="row end"><button type="button" data-close>Close</button></div>`;
    wireClose(d, opener);
    if (!d.open) d.showModal();
    let m;
    try { m = await call("/api/playlists/tracks?id=" + encodeURIComponent(id)); }
    catch (x) {
      d.innerHTML = `<h2 id="mixDlgT">${e2(name)}</h2><p class="err" role="alert">${e2(x.message)}</p>
        <div class="row end"><button type="button" data-close>Close</button></div>`;
      wireClose(d, opener); return;
    }
    const songs = m.songs || [];
    const nav = navidromeLink(m.id);
    const mins = Math.round(songs.reduce((t, s) => t + (s.duration || 0), 0) / 60);
    d.innerHTML = `<h2 id="mixDlgT">${e2(m.name)}</h2>
      <p class="muted small">${songs.length} songs${mins ? ` · ${mins} min` : ""}</p>
      <div class="row mixacts">
        <button type="button" class="primary" data-keep aria-expanded="false" aria-controls="mixKeep">Keep a copy</button>
        ${nav ? `<a class="as-btn" href="${e2(nav)}" target="_blank" rel="noopener">Open in Navidrome</a>` : ""}
        ${m.refresh ? `<button type="button" data-refresh ${m.refresh.pending || !m.refresh.left ? "disabled" : ""}>${m.refresh.pending ? "Refreshing..." : "Refresh now"}</button>` : ""}
      </div>
      ${m.refresh ? `<p class="muted small" data-refresh-note>${e2(refreshNote(m.refresh))}</p>` : ""}
      ${m.kind !== "other" ? `<div class="mixvote"><span class="muted small">Steer your next mixes</span>
        <div class="seg" role="group" aria-label="Steer your next mixes">
          <button type="button" data-vote="more" aria-pressed="${m.vote === "more"}">More like this</button>
          <button type="button" data-vote="less" aria-pressed="${m.vote === "less"}">Less like this</button>
        </div></div>` : ""}
      <form id="mixKeep" class="mixkeep" hidden>
        <label>Name of your copy <input name="name" maxlength="60" autocomplete="off" required value="${e2(m.copy_name)}"></label>
        <p class="muted small">Sonomill rebuilds this mix on its next run. Your copy is a playlist of your own, so it stays as it is.</p>
        <div class="row end"><button class="primary" type="submit">Save my copy</button></div>
        <p class="err" role="alert"></p>
      </form>
      ${songs.length ? `<ol class="mixsongs">${songs.map((s) => `<li>
          <div class="what"><b>${e2(s.title)}</b><span>${e2(s.artist)}${s.duration ? " · " + mmss(s.duration) : ""}</span></div>
          <button type="button" class="addto" data-addto="${e2(s.id)}" data-title="${e2(s.title + (s.artist ? " - " + s.artist : ""))}">Add to</button>
        </li>`).join("")}</ol>` : `<p class="calm">This mix is empty right now. It fills again on Sonomill's next run.</p>`}
      <div class="row end"><button type="button" data-close>Close</button></div>`;
    wireClose(d, opener);
    wireKeep(d, m);
    wireVote(d, m);
    wireRefresh(d, m);
    const first = d.querySelector("[data-keep]"); if (first) first.focus();
  }

  function wireClose(d, opener) {
    d.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", close));
    d.onclose = () => { if (opener && document.contains(opener)) opener.focus(); };
  }

  function wireKeep(d, m) {
    const toggle = d.querySelector("[data-keep]"), f = d.querySelector("#mixKeep");
    if (!toggle || !f) return;
    toggle.addEventListener("click", () => {
      f.hidden = !f.hidden; toggle.setAttribute("aria-expanded", String(!f.hidden));
      if (!f.hidden) { f.name.focus(); f.name.select(); }
    });
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const btn = f.querySelector("button[type=submit]"), err = f.querySelector(".err");
      btn.disabled = true; err.textContent = "";
      try {
        const r = await call("/api/playlists/copy", { playlist: m.id, name: f.name.value.trim() });
        if (window.SonoAddTo) window.SonoAddTo.forget();     // the new list shows up in "Add to" next time
        close(); say(r.message);
      } catch (x) { err.textContent = x.message; }
      finally { btn.disabled = false; }
    });
  }

  // 28b: one vote per mix; tapping the pressed button again takes the vote back
  function wireVote(d, m) {
    const bs = [...d.querySelectorAll("[data-vote]")];
    bs.forEach((b) => b.addEventListener("click", async () => {
      const vote = b.getAttribute("aria-pressed") === "true" ? "none" : b.dataset.vote;
      bs.forEach((x) => { x.disabled = true; });
      try {
        const r = await call("/api/playlists/feedback", { playlist: m.id, vote });
        m.vote = r.vote || "";
        bs.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.vote === m.vote)));
        say(r.message);
      } catch (x) { say(x.message); }
      finally { bs.forEach((x) => { x.disabled = false; }); }
    }));
  }

  // 28c: a new draw of one Daily mix today, a few times a day (mixrefresh.py); Sonomill's next run makes it
  function refreshNote(r) {
    if (r.pending) return "A new list is on its way. It's ready within about 10 minutes; open the mix again then.";
    if (!r.left) return "You've used today's refreshes. Mixes change by themselves at 4 AM.";
    return `Swaps today's songs for new ones. ${r.left} ${r.left === 1 ? "refresh" : "refreshes"} left today.`;
  }

  function wireRefresh(d, m) {
    const b = d.querySelector("[data-refresh]"), note = d.querySelector("[data-refresh-note]");
    if (!b) return;
    b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        const r = await call("/api/playlists/refresh", { playlist: m.id });
        m.refresh = { left: r.left, pending: true };
        b.textContent = "Refreshing...";
        say(r.message);
      } catch (x) { b.disabled = false; say(x.message); }
      if (note) note.textContent = refreshNote(m.refresh);
    });
  }

  document.addEventListener("click", (ev) => {
    const b = ev.target.closest && ev.target.closest("button[data-mix]");
    if (b) { ev.preventDefault(); open(b.dataset.mix, b.dataset.name || "", b); }
  });
  window.SonoMixes = { open };
})();
