// box.js - the "describe a playlist" box on the listener page (30 Nov 2026, section B #18). Server side: sonoweb/boxweb.py.
// Self-contained on purpose: it adds its own tab and section, so app.js and index.html need only one <script> line.
"use strict";
(function () {
  const q = (s, el = document) => el.querySelector(s);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  async function call(path, body, keepalive = false) {
    // keepalive lets a delete that is sent as the page closes still reach the server (11 Dec 2026)
    const opt = body === undefined ? {} : { method: "POST", keepalive, headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) };
    // U() (app.js) adds the page base, so this works when the page is published under a path such as /sonomill/
    const url = typeof U === "function" ? U(path) : path;
    const r = await fetch(url, Object.assign({ credentials: "same-origin" }, opt));
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }
  const say = (m) => { const t = q("#toast"); if (!t) return; t.textContent = m; t.classList.add("show"); clearTimeout(say._t); say._t = setTimeout(() => t.classList.remove("show"), 3500); };

  // 30 Dec 2026 (roadmap 79): a page of its own under Library, opened from Add music. The lists it made stand with the others in
  // Library, and Delete is in the menu of such a list (mixes.js)
  const nav = q("#nav"), host = q("#describe");
  if (!nav || !host) return;
  const sec = document.createElement("section");
  sec.id = "box"; sec.className = "glass thick boxcard rise";
  sec.innerHTML = `
    <p class="muted">Describe a mood or occasion, then add genre, tempo, instruments, vocals, era or artists. Sonomill combines your words with sound analysis and the tags in your library. Nothing is saved until you press Save.</p>
    <form id="boxForm">
      <textarea id="boxQ" maxlength="400" rows="3" placeholder="For example: high-energy music for a 30-minute run, fast drums, punchy bass, no lyrics" aria-label="Describe the playlist you want"></textarea>
      <div class="row boxopts">
        <label class="radio"><input type="radio" name="boxScope" value="server" checked> Everything I can play</label>
        <label class="radio"><input type="radio" name="boxScope" value="mine"> Only my likes and playlists</label>
        <label class="num">Songs <input id="boxN" type="number" min="5" max="100" value="30"></label>
        <button type="submit" class="primary" id="boxGo">Find songs</button>
      </div>
    </form>
    <p class="muted small" id="boxSound"></p>
    <div id="boxOut" aria-live="polite"></div>`;
  host.appendChild(sec);

  let job = null, timer = 0, dropped = new Set(), loaded = false, enabled = false;

  // probe once the page knows who is signed in (app.js shows #nav then); load whenever the Library page opens
  new MutationObserver(() => { if (!nav.hidden && !loaded) { loaded = true; probe(); } }).observe(nav, { attributes: true, attributeFilter: ["hidden"] });
  new MutationObserver(() => { if (!host.hidden && enabled) load(); }).observe(host, { attributes: true, attributeFilter: ["hidden"] });

  async function probe() {
    try { const d = await call("/api/box"); enabled = !!d.enabled; window.SonoBox.on = enabled; if (d.length) q("#boxN").value = d.length; if (enabled && !host.hidden) load(); }
    catch (e) { /* Add music leaves it out */ }
  }

  async function load() {
    let d;
    try { d = await call("/api/box"); } catch (e) { q("#boxOut").innerHTML = `<p class="err">${h(e.message)}</p>`; return; }
    if (!d.enabled) { q("#boxOut").innerHTML = '<p class="muted">The playlist box is switched off on this server.</p>'; return; }
    const s = d.sound || {}, st = String(s.status || "").toUpperCase();
    q("#boxSound").textContent = !s.up ? "Sound matching is offline right now, so lists use genres and words only."
      : /RUNNING|PROGRESS|STARTED|QUEUED|PENDING/.test(st) ? `The server is still listening to its songs (${Math.round(s.progress || 0)}%). Lists get better as it goes.`
      : /SUCCESS|FINISHED/.test(st) ? "" : "Sound matching isn't ready yet, so lists use genres and words only.";
    if (!job && d.jobs && d.jobs.length) { job = d.jobs[0]; draw(); if (job.state === "running") poll(); }
  }

  // A list made here is deleted from its own page, with a few seconds of Undo (11 Dec 2026)
  window.SonoBox = { on: false, remove: (id) => call("/api/box/delete", { id }, true) };

  q("#boxForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const request = q("#boxQ").value.trim();
    if (request.length < 3) { say("Describe the playlist you want first."); return; }
    const scope = (q('input[name="boxScope"]:checked') || {}).value || "server";
    q("#boxGo").disabled = true; dropped = new Set();
    try { const r = await call("/api/box/plan", { request, scope, n: +q("#boxN").value || undefined }); job = { id: r.job, state: "running", log: [], seconds: 0 }; draw(); poll(); }
    catch (err) { say(err.message); q("#boxGo").disabled = false; }
  });

  async function poll() {
    clearTimeout(timer);
    try { job = await call("/api/box/job", { job: job.id }); } catch (e) { job = { state: "failed", error: e.message }; }
    draw();
    if (job.state === "running") timer = setTimeout(poll, 1500); else q("#boxGo").disabled = false;
  }

  function draw() {
    const out = q("#boxOut");
    if (!job) { out.innerHTML = ""; return; }
    if (job.state === "running") { out.innerHTML = `<p class="muted">Finding songs… ${h(Math.round(job.seconds || 0))} s</p>`; return; }
    if (job.state === "failed") { out.innerHTML = `<p class="err">${h(job.error || "That didn't work. Try again.")}</p>`; return; }
    const r = job.result, it = r.intent;
    out.innerHTML = `<h3>${h(r.name)}</h3><p>${h(it.interpretation)}</p>
      <p class="muted small">${h([...(it.genres || []), ...(it.moods || [])].join(" · "))}</p>
      ${(r.notes || []).map((n) => `<p class="muted small">${h(n)}</p>`).join("")}
      <ol class="list" id="boxList">${r.songs.map((s) => `<li><label><input type="checkbox" data-id="${h(s.id)}" ${dropped.has(s.id) ? "" : "checked"}> ${h(s.artist)} – ${h(s.title)}</label></li>`).join("")}</ol>
      ${job.saved ? `<p>Saved as <b>${h(job.saved.name)}</b> (${h(job.saved.count)} songs). It's in your playlists now.</p>${job.saved.id ? `<div class="row"><button type="button" data-mix="${h(job.saved.id)}" data-name="${h(r.name)}">Open it</button></div>` : ""}`
        : r.songs.length ? '<div class="row"><button id="boxSave">Save to my playlists</button></div>' : ""}`;
    out.querySelectorAll("input[data-id]").forEach((cb) => cb.addEventListener("change", () => { if (cb.checked) dropped.delete(cb.dataset.id); else dropped.add(cb.dataset.id); }));
    const b = q("#boxSave"); if (b) b.addEventListener("click", save);
  }

  async function save() {
    const b = q("#boxSave"); b.disabled = true;
    try { job.saved = await call("/api/box/save", { job: job.id, drop: [...dropped] }); draw(); say("Saved " + job.saved.name); if (window.loadHome) { window.loadHome.stale(); window.loadHome(); } }
    catch (e) { say(e.message); b.disabled = false; }
  }
})();
