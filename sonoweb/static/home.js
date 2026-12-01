// home.js - the listener's own dashboard ("Home" tab) on the listener page (30 Nov 2026, roadmap #17).
// Server side: sonoweb/mydash.py via GET /api/home and POST /api/home/*. Everything shown is the signed-in listener's own.
// No inline styles (the page's CSP allows only style-src 'self'): bar sizes are set through element.style after drawing.
"use strict";
(function () {
  const q = (s, el = document) => el.querySelector(s);
  const qa = (s, el = document) => [...el.querySelectorAll(s)];
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf = (n) => (n == null || n === "" ? "–" : Number(n).toLocaleString());
  const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
  async function call(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) };
    const r = await fetch(typeof U === "function" ? U(path) : path, Object.assign({ credentials: "same-origin" }, opt));
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  // 30 Nov 2026: source adds and removes come back first with a question; ask it, then send again with confirmed: true
  async function ask(path, body) {
    const r = await call(path, body);
    if (!r.confirm) return r;
    if (!window.confirm(r.confirm)) return null;
    return call(path, Object.assign({}, body, { confirmed: true }));
  }
  function ago(s) {
    if (s == null) return "";
    if (s < 3600) return Math.max(1, Math.round(s / 60)) + " min ago";
    if (s < 172800) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " days ago";
  }
  const unavailable = (part) => `<p class="muted">${h((part && part.error) || "Unavailable right now.")}</p>`;
  const card = (id, title, sub, body, cls = "") => `<section class="hcard ${cls}" id="${id}" aria-labelledby="${id}-t">
      <div class="hhead"><h3 id="${id}-t">${h(title)}</h3>${sub ? `<span class="muted small">${sub}</span>` : ""}</div>${body}</section>`;

  // ---------------------------------------------------------------------------------------------- charts
  // Single-series bars in the accent colour (no legend: the title names the series), a hover/focus tooltip, an
  // aria-label summary and a table view, per the dataviz rules. Heights go in data-v and are applied after drawing.
  function columns(id, labels, values, unit, axis) {
    const max = Math.max(1, ...values);
    const total = values.reduce((a, b) => a + b, 0);
    const bars = values.map((v, i) => `<i class="col${v ? "" : " zero"}" data-v="${v / max}" data-tip="${h(labels[i])}: ${nf(v)} ${unit}"></i>`).join("");
    const rows = labels.map((l, i) => `<tr><td>${h(l)}</td><td>${nf(values[i])}</td></tr>`).join("");
    return `<div class="cols" id="${id}" role="img" aria-label="${h(total + " " + unit + " in all; most in one bar: " + max)}">${bars}</div>
      ${axis ? `<div class="axis">${axis.map((a) => `<span>${h(a)}</span>`).join("")}</div>` : ""}
      <details class="tableview"><summary>Show as a table</summary><table><tr><th>When</th><th>${h(unit)}</th></tr>${rows}</table></details>`;
  }
  function hbars(items, label, value, text) {
    const max = Math.max(1e-9, ...items.map(value));
    return `<ul class="hbars">${items.map((it) => `<li><span class="hl">${h(label(it))}</span><span class="track"><i data-w="${value(it) / max}"></i></span><span class="hv">${h(text(it))}</span></li>`).join("")}</ul>`;
  }
  function applySizes(root) {
    qa("[data-v]", root).forEach((el) => { el.style.height = Math.max(2, Math.round(+el.dataset.v * 100)) + "%"; });
    qa("[data-w]", root).forEach((el) => { el.style.width = Math.max(2, Math.round(+el.dataset.w * 100)) + "%"; });
  }
  const tip = document.createElement("div");
  tip.id = "htip"; tip.setAttribute("role", "tooltip"); tip.hidden = true;
  document.body.append(tip);
  function wireTips(root) {
    const showTip = (el) => {
      tip.textContent = el.dataset.tip; tip.hidden = false;
      const r = el.getBoundingClientRect(), t = tip.getBoundingClientRect();
      const x = Math.min(window.innerWidth - t.width - 8, Math.max(8, r.left + r.width / 2 - t.width / 2));
      tip.style.left = x + "px"; tip.style.top = Math.max(8, r.top - t.height - 8 + window.scrollY) + "px";
    };
    qa("[data-tip]", root).forEach((el) => {
      el.addEventListener("pointerenter", () => showTip(el));
      el.addEventListener("pointerleave", () => { tip.hidden = true; });
      el.addEventListener("click", () => showTip(el));        // touch: tap a bar to read it
    });
  }

  // ---------------------------------------------------------------------------------------------- sections
  // 30 Nov 2026: the headline tiles come from d.numbers (listenstats.py), the same counts as the admin Listeners page, and
  // every number says its window. Charts, genres and artists still come from last night's summary (they include browser plays).
  function numberTiles(n, s) {
    const ok = n && !n.error;
    const sr = s && !s.error && s.ready ? s : null;
    const tiles = [
      ["Plays · last 7 days", ok ? nf(n.plays_7d) : "–", "in your music apps"],
      ["Plays · last 14 days", ok ? nf(n.plays_14d) : "–", "in your music apps"],
      ["Plays · all time", ok ? nf(n.plays_all) : "–", sr && sr.plays_browser ? `plus ${nf(sr.plays_browser)} in the browser` : "in your music apps"],
      ["Songs · in your library", ok ? nf(n.library_songs) : "–", ok && n.in_sources != null ? `${nf(n.on_disk)} of ${nf(n.in_sources)} from your playlists downloaded` : "everything you can play"],
      ["Skipped · all time", sr ? pct(sr.skip_rate) : "–", sr && sr.starts ? `${nf(sr.skipped)} of ${nf(sr.starts)} starts, as of last night` : ""],
    ];
    return `<div class="tiles">${tiles.map(([k, v, sub]) => `<div class="tile2"><span class="k">${h(k)}</span><b>${v}</b><span class="muted small">${sub}</span></div>`).join("")}</div>`;
  }

  function statsCards(s, n) {
    const head = numberTiles(n, s);
    if (!s || s.error) return card("hStats", "Your listening", "live counts", head + unavailable(s), "wide");
    if (!s.ready) return card("hStats", "Your listening", "live counts", head + `<p class="calm">${h(s.note || "No plays counted yet. Play a few songs and check back tomorrow.")}</p>`, "wide");
    const days = s.days || [];
    const dayLabels = days.map((d) => new Date(d[0] + "T12:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }));
    const perDay = card("hDays", "Plays per day", "last 30 days · as of last night, browser plays included",
      columns("cDays", dayLabels, days.map((d) => d[1]), "plays", [dayLabels[0] || "", dayLabels[15] || "", "today"]));
    const hrs = s.by_hour || [];
    const perHour = hrs.length ? card("hHours", "When you listen", "plays by hour of day · all time",
      columns("cHours", hrs.map((_, i) => String(i).padStart(2, "0") + ":00"), hrs, "plays", ["0h", "6h", "12h", "18h", "23h"])) : "";
    const genres = (s.genres || []).length ? card("hGenres", "Top genres", "plays, all time; × = compared with your library",
      hbars(s.genres, (g) => g.genre, (g) => g.plays, (g) => `${nf(g.plays)}${g.lift ? "  ×" + g.lift : ""}`)) : "";
    const arts = (s.artists || []).length ? card("hArtists", "Top artists", "plays, all time",
      `<ol class="ranked">${s.artists.map((a) => `<li><span>${h(a.artist)}</span><span class="muted small">${nf(a.plays)} plays</span></li>`).join("")}</ol>`) : "";
    return card("hStats", "Your listening", "live counts · charts below updated " + (s.age_s != null ? ago(s.age_s) : "nightly"), head, "wide") + perDay + perHour + genres + arts;
  }

  function tasteCard(t) {
    if (!t || t.error) return card("hTaste", "Your taste", "", unavailable(t));
    if (!t.ready) return card("hTaste", "Your taste", "", `<p class="calm">${h(t.note)}</p>`);
    const rot = (t.rotation || []).length
      ? `<p class="callout"><b>New in your rotation:</b> ${t.rotation.map(h).join(", ")}. You'll find a "New in your rotation" list in your app.</p>` : "";
    const trendWord = { rising: "↑ more lately", cooling: "↓ less lately", steady: "steady" };
    const groups = `<ul class="groups">${(t.groups || []).map((g) => `<li><span class="gl">${h(g.label)}</span>
        <span class="track"><i data-w="${g.share / Math.max(1e-9, t.groups[0].share)}"></i></span>
        <span class="hv">${pct(g.share)}</span><span class="trend ${g.trend}">${trendWord[g.trend]}</span></li>`).join("")}</ul>`;
    const genres = (t.genres || []).length ? `<p class="small muted">Genres in your taste: ${t.genres.map((g) => `${h(g.genre)} ${pct(g.weight)}`).join(" · ")}</p>` : "";
    const ev = t.evidence || {};
    return card("hTaste", "Your taste", t.age_s != null ? "updated " + ago(t.age_s) : "",
      `${rot}<p class="small muted">Sound groups Sonomill hears in what you play. Recent plays count more, but your long-term favourites stay.</p>${groups}${genres}
       <p class="small muted">Based on ${nf(ev.plays)} plays, ${nf(ev.likes)} hearts and ${nf(ev.skips)} skips.</p>`, "wide");
  }

  const KIND = { rotation: "New in your rotation", daily: "Daily mixes", discovery: "Discovery", sonomill: "From Sonomill", box: "Playlist box", other: "Your other playlists" };
  function mixesCard(m) {
    if (!m || m.error) return card("hMixes", "Your mixes", "", unavailable(m));
    if (!m.length) return card("hMixes", "Your mixes", "", `<p class="calm">No playlists yet. Your Daily mixes appear after your first few days of listening.</p>`);
    let out = "", last = "";
    for (const p of m) {
      if (p.kind !== last) { out += `<li class="grp">${h(KIND[p.kind])}</li>`; last = p.kind; }
      out += `<li><div class="what"><b>${h(p.name)}</b><span>${nf(p.songs)} songs${p.changed ? " · updated " + h(p.changed) : ""}</span></div></li>`;
    }
    return card("hMixes", "Your mixes", "open them in your music app", `<ul class="list compact">${out}</ul>`);
  }

  function discoveryCard(d) {
    if (!d || d.error) return card("hDisc", "Discovery", "", unavailable(d));
    if (!d.on) return card("hDisc", "Discovery", "", `<p class="calm">Discovery is off. Turn it on under Preferences to get new songs to try each week.</p>`);
    const o = d.outcomes || {};
    const counts = [["trial", "on trial"], ["kept", "kept"], ["dropped", "dropped"]].filter(([k]) => o[k]).map(([k, l]) => `${o[k]} ${l}`).join(" · ");
    const picks = d.picks || [];
    const li = (p) => `<li><div class="what"><b>${h(p.title)}</b><span>${h(p.artist)}</span></div></li>`;
    return card("hDisc", "Discovery", `${nf(d.per_week)} new songs a week${d.age_s != null ? " · updated " + ago(d.age_s) : ""}`,
      `<p class="small muted">New songs to try, in your Discovery list. Songs you play stay; songs you skip leave after their trial. ${counts}</p>
       ${picks.length ? `<ul class="list compact">${picks.slice(0, 8).map(li).join("")}</ul>${picks.length > 8 ? `<details><summary>Show all ${picks.length}</summary><ul class="list compact">${picks.slice(8).map(li).join("")}</ul></details>` : ""}`
        : `<p class="calm">This week's picks arrive on Monday.</p>`}`);
  }

  function sourcesCard(list, d) {
    const body = Array.isArray(list) ? (list.length ? `<ul class="list compact wrap" id="srcList">${list.map((s) => `<li>
        <span class="dot ${s.state}" aria-hidden="true"></span>
        <div class="what"><b>${h(s.name)}</b><span>${h(s.platform_name)} · ${h(s.text)}${s.downloaded != null ? ` · ${nf(s.downloaded)} of ${nf(s.songs)} downloaded` : ""}</span></div>
        ${s.removable ? `<button class="small-btn" data-rm="${h(s.id)}" data-name="${h(s.name)}">Remove</button>` : ""}</li>`).join("")}</ul>`
      : `<p class="calm">No playlists yet. Add one below and its songs arrive in your library.</p>`) : unavailable(list);
    const form = d.self_sources ? `<form id="srcForm" class="srcform">
        <label>Where from <select name="platform">${(d.platforms || []).map((p) => `<option value="${h(p.id)}">${h(p.name)}</option>`).join("")}</select></label>
        <label>Playlist link <input name="link" type="url" inputmode="url" required placeholder="https://..." autocomplete="off"></label>
        <label>Name in your app <input name="name" maxlength="60" placeholder="e.g. Gym" autocomplete="off"></label>
        <button class="primary" type="submit">Add playlist</button>
        <p class="small muted">YouTube playlists must be public or unlisted. Sonomill reads them every few minutes and downloads a few new songs each time.</p>
      </form>` : `<p class="small muted">Ask the admin to add or remove playlists for you.</p>`;
    return card("hSrc", "Your source playlists", "where your music comes from", `<div class="srcgrid"><div>${body}</div>${form}</div>`, "wide");
  }

  function prefsCard(p) {
    if (!p || p.error) return card("hPrefs", "Preferences", "", unavailable(p));
    const pools = [["default", `Server default (${p.pool_default === "own" ? "only my library" : "the whole server"})`], ["shared", "The whole server"], ["own", "Only my own library"]];
    return card("hPrefs", "Preferences", "", `<form id="prefForm" class="kv">
        <label>Discovery (new songs to try each week) <input class="check" type="checkbox" name="discovery" ${p.discovery ? "checked" : ""} ${p.discovery_locked ? "disabled" : ""}></label>
        <label>Discovery songs a week <input type="number" name="discovery_per_week" min="0" max="${p.discovery_max}" value="${p.discovery_per_week}" ${p.discovery_locked ? "disabled" : ""}></label>
        <label>Starting picks come from <select name="onboarding_pool">${pools.map(([v, l]) => `<option value="${v}" ${p.onboarding_pool === v ? "selected" : ""}>${h(l)}</option>`).join("")}</select></label>
        ${p.discovery_locked ? `<p class="small muted">Your own Discovery settings are kept in the server's settings file.</p>` : ""}
        <p class="small muted">Want to pick genres and artists again? <button type="button" class="small-btn" id="hRedo">Redo my starting picks</button></p>
        <p class="small muted">Notifications: none yet. Requests show their progress on the On the way tab.</p>
        <div class="row end"><button class="primary" type="submit">Save preferences</button></div>
      </form>`);
  }

  const STATE = { waiting: "Waiting for an admin", queued: "In the queue", downloading: "Downloading", ready: "Ready", failed: "Couldn't get it", denied: "Not approved" };
  async function requestsCard() {
    const el = q("#hReqBody"); if (!el) return;
    try {
      const d = await call("/api/requests");
      const mine = d.mine || [];
      const n = (s) => mine.filter((r) => r.state === s).length;
      const qd = d.quota || {};
      el.innerHTML = `<p class="small muted">${mine.length ? `${n("ready")} ready, ${n("waiting") + n("queued") + n("downloading")} on the way, ${n("failed") + n("denied")} not got` : "You haven't asked for any songs yet."}${qd.day != null ? ` · ${qd.day} requests left today` : ""}</p>
        ${mine.length ? `<ul class="list compact">${mine.slice(0, 6).map((r) => `<li><div class="what"><b>${h(r.title)}</b><span>${h(r.artist)}</span></div><span class="status ${h(r.state)}">${h(STATE[r.state] || r.state)}</span></li>`).join("")}</ul>` : ""}
        <div class="row"><button class="small-btn" id="hGoOnway">See all requests</button><button class="small-btn" id="hGoSearch">Find a song</button></div>`;
      q("#hGoOnway").onclick = () => q('.tab[data-view="onway"]').click();
      q("#hGoSearch").onclick = () => q('.tab[data-view="search"]').click();
    } catch (e) { el.innerHTML = unavailable({ error: e.message }); }
  }

  // ---------------------------------------------------------------------------------------------- wiring
  function wire(root, d) {
    applySizes(root); wireTips(root);
    const sf = q("#srcForm", root);
    if (sf) sf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const b = sf.querySelector("button"); b.disabled = true;
      try {
        const r = await ask("/api/home/source/add", { platform: sf.platform.value, link: sf.link.value, name: sf.name.value });
        if (r) { say(r.message); d.sources = r.sources; render(d); }
      } catch (err) { say(err.message); } finally { b.disabled = false; }
    });
    qa("[data-rm]", root).forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try { const r = await ask("/api/home/source/remove", { id: b.dataset.rm }); if (r) { say(r.message); d.sources = r.sources; render(d); } }
      catch (err) { say(err.message); } finally { b.disabled = false; }
    }));
    const redo = q("#hRedo", root);
    if (redo) redo.addEventListener("click", () => { const b = q("#redo"); if (b) b.click(); });
    const pf = q("#prefForm", root);
    if (pf) pf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = { onboarding_pool: pf.onboarding_pool.value };
      if (!d.prefs.discovery_locked) { body.discovery = pf.discovery.checked; body.discovery_per_week = +pf.discovery_per_week.value; }
      try { const r = await call("/api/home/prefs", body); say(r.message); d.prefs = r.prefs; }
      catch (err) { say(err.message); }
    });
  }

  function render(d) {
    const root = q("#homeBody");
    root.innerHTML = statsCards(d.stats, d.numbers) + tasteCard(d.taste) + mixesCard(d.mixes) + discoveryCard(d.discovery)
      + card("hReq", "Your requests", "", `<div id="hReqBody"><p class="muted">Loading...</p></div>`) + prefsCard(d.prefs) + sourcesCard(d.sources, d);
    wire(root, d);
    requestsCard();
  }

  window.loadHome = async function () {
    const root = q("#homeBody"); if (!root) return;
    if (!root.dataset.drawn) root.innerHTML = "<p class='muted'>Loading your dashboard...</p>";
    try {
      const d = await call("/api/home");
      if (!d.enabled) { root.innerHTML = "<p class='calm'>The Home tab is switched off on this server.</p>"; return; }
      q("#homeHello").textContent = "Hi, " + (d.name || "");
      render(d); root.dataset.drawn = "1";
    } catch (e) { root.innerHTML = `<p class="err">${h(e.message)}</p>`; }
  };
  // app.js may have opened Home before this file finished loading: draw it now in that case
  const sec = q("#home");
  if (sec && !sec.hidden) window.loadHome();
})();
