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

  // 8 Dec 2026 (Front room): the box is a card on the Library page (Mixes until 30 Dec 2026) instead of a tab of its own
  const nav = q("#nav"), host = q("#library");
  if (!nav || !host) return;
  const sec = document.createElement("section");
  sec.id = "box"; sec.className = "glass thick boxcard rise"; sec.hidden = true;
  sec.innerHTML = `
    <div class="hhead"><h2>Describe a playlist</h2><span class="muted small">nothing is saved until you press Save</span></div>
    <p class="muted small">Describe a mood or occasion, then add genre, tempo, instruments, vocals, era or artists. Sonomill combines your words with sound analysis and the tags in your library.</p>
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
    <div id="boxOut" aria-live="polite"></div>
    <div id="boxHist"></div>`;
  host.appendChild(sec);

  let job = null, timer = 0, dropped = new Set(), loaded = false, enabled = false;

  // probe once the page knows who is signed in (app.js shows #nav then); load whenever the Library page opens
  new MutationObserver(() => { if (!nav.hidden && !loaded) { loaded = true; probe(); } }).observe(nav, { attributes: true, attributeFilter: ["hidden"] });
  new MutationObserver(() => { if (!host.hidden && enabled) load(); }).observe(host, { attributes: true, attributeFilter: ["hidden"] });

  async function probe() {
    try { const d = await call("/api/box"); enabled = !!d.enabled; sec.hidden = !enabled; if (d.length) q("#boxN").value = d.length; if (enabled && !host.hidden) load(); }
    catch (e) { sec.hidden = true; }
  }

  async function load() {
    let d;
    try { d = await call("/api/box"); } catch (e) { q("#boxOut").innerHTML = `<p class="err">${h(e.message)}</p>`; return; }
    if (!d.enabled) { q("#boxOut").innerHTML = '<p class="muted">The playlist box is switched off on this server.</p>'; return; }
    const s = d.sound || {}, st = String(s.status || "").toUpperCase();
    q("#boxSound").textContent = !s.up ? "Sound matching is offline right now, so lists use genres and words only."
      : /RUNNING|PROGRESS|STARTED|QUEUED|PENDING/.test(st) ? `The server is still listening to its songs (${Math.round(s.progress || 0)}%). Lists get better as it goes.`
      : /SUCCESS|FINISHED/.test(st) ? "" : "Sound matching isn't ready yet, so lists use genres and words only.";
    // 30 Nov 2026: the box playlists that exist in Navidrome now (not just the save history), each with Delete (Undo on the toast for a few seconds, 11 Dec 2026)
    const lists = d.lists || (d.history || []).map((x) => ({ name: x.name, count: x.count }));
    drawLists(lists);
    if (!job && d.jobs && d.jobs.length) { job = d.jobs[0]; draw(); if (job.state === "running") poll(); }
  }

  function drawLists(lists) {
    const el = q("#boxHist");
    el.innerHTML = lists.length ? `<h3 class="section-title">Your box playlists</h3><ul class="list">${lists.map((x) => `<li><div class="what"><b>${h(x.name)}</b><span>${h(x.count)} songs${x.changed ? " · " + h(x.changed) : ""}</span></div>
      ${x.id ? `<button data-del="${h(x.id)}">Delete</button>` : ""}</li>`).join("")}</ul>` : "";
    el.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", () => {
      const row = b.closest("li"), name = row.querySelector("b").textContent, id = b.dataset.del;
      const send = async () => {
        try { const r = await call("/api/box/delete", { id }, true); drawLists(r.lists || []); }
        catch (err) { row.hidden = false; say(err.message); }
      };
      if (typeof undoable !== "function") { b.disabled = true; send(); return; }
      row.hidden = true;
      undoable("Deleted " + name, send, () => { row.hidden = false; b.focus(); });
    }));
  }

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
      ${job.saved ? `<p>Saved as <b>${h(job.saved.name)}</b> (${h(job.saved.count)} songs). It's in your playlists now.</p>`
        : r.songs.length ? '<div class="row"><button id="boxSave">Save to my playlists</button></div>' : ""}`;
    out.querySelectorAll("input[data-id]").forEach((cb) => cb.addEventListener("change", () => { if (cb.checked) dropped.delete(cb.dataset.id); else dropped.add(cb.dataset.id); }));
    const b = q("#boxSave"); if (b) b.addEventListener("click", save);
  }

  async function save() {
    const b = q("#boxSave"); b.disabled = true;
    try { job.saved = await call("/api/box/save", { job: job.id, drop: [...dropped] }); draw(); say("Saved " + job.saved.name); load(); }
    catch (e) { say(e.message); b.disabled = false; }
  }
})();
