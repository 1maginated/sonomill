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
  // 22 Dec 2026 (roadmap 69): a part the server is still reading comes as {loading: true}; its card shows bars until it is there
  const loading = (part) => !!(part && part.loading);
  const unavailable = (part) => loading(part) ? (typeof skel === "function" ? skel(2) : "") : `<p class="muted">${h((part && part.error) || "Unavailable right now.")}</p>`;
  const card = (id, title, sub, body, cls = "") => `<section class="hcard glass thick rise ${cls}" id="${id}" aria-labelledby="${id}-t">
      <div class="hhead"><h2 id="${id}-t">${h(title)}</h2>${sub ? `<span class="muted small">${sub}</span>` : ""}</div>${body}</section>`;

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
    qa("[data-v]", root).forEach((el, i) => { el.style.height = Math.max(2, Math.round(+el.dataset.v * 100)) + "%"; el.style.setProperty("--n", [...el.parentNode.children].indexOf(el)); });
    qa("[data-w]", root).forEach((el) => { el.style.width = Math.max(2, Math.round(+el.dataset.w * 100)) + "%"; });
    qa("[data-a]", root).forEach((el) => { el.style.setProperty("--a", el.dataset.a); });            // heatmap shade
    qa("[data-col]", root).forEach((el) => { el.style.gridColumn = el.dataset.col + " / span 6"; });  // heatmap hour labels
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

  // 20 Dec 2026 (roadmap 68): each pick can be played here, kept for good, or dropped ("Not for me") with Undo on the
  // toast. A dropped pick leaves the card and the listener's lists now; the weekly judge settles both choices, and the
  // next week's picks take them into account (sonomill/discovery/choices.py). Until then the card lists the dropped ones
  // with Take back (22 Dec 2026), and a choice leaves the open lists and the page's place as they are.
  const daysLeft = (n) => (n == null ? "" : n <= 0 ? "decided on the next weekly run" : n === 1 ? "1 day left on trial" : `${n} days left on trial`);
  function discRow(p) {
    const name = h(p.title);
    const state = p.kept ? `Kept · joins your library at the next weekly run` : daysLeft(p.days_left);
    const acts = p.kept
      ? `<button type="button" class="small-btn" data-dchoice="none" aria-label="Take back Keep on ${name}">Take back</button>`
      : `<button type="button" class="small-btn" data-dchoice="keep" aria-label="Keep ${name}">Keep</button>
         <button type="button" class="small-btn" data-dchoice="drop" aria-label="Not for me: ${name}">Not for me</button>`;
    return `<li data-dpick="${h(p.id)}" data-title="${name}"${p.kept ? ' class="kept"' : ""}>
      <button type="button" class="small-btn dplay" data-dplay aria-label="Play ${name}" aria-pressed="false">Play</button>
      <div class="what"><b>${name}</b><span>${h(p.artist)}${state ? " · " + h(state) : ""}</span></div>
      <span class="dacts">${acts}</span></li>`;
  }
  function goneRow(p) {
    const name = h(p.title);
    return `<li data-dpick="${h(p.id)}" data-title="${name}"><div class="what"><b>${name}</b><span>${h(p.artist)}</span></div>
      <span class="dacts"><button type="button" class="small-btn" data-dchoice="none" aria-label="Take back Not for me on ${name}">Take back</button></span></li>`;
  }
  const checkDay = (t) => (t ? " on " + new Date(t * 1000).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }) : "");
  const allPicks = (d) => (d.picks || []).concat(d.dropped || []);
  function discoveryCard(d) {
    if (!d || d.error) return card("hDisc", "Discovery", "", unavailable(d));
    if (!d.on) return card("hDisc", "Discovery", "", `<p class="calm">Discovery is off. Turn it on under You, in What Sonomill picks for you, to get new songs to try each week.</p>`);
    const o = d.outcomes || {};
    const counts = [["trial", "on trial"], ["kept", "kept"], ["removed", "dropped"]].filter(([k]) => o[k]).map(([k, l]) => `${nf(o[k])} ${l}`).join(" · ");
    const picks = allPicks(d).filter((p) => !p.hidden), gone = allPicks(d).filter((p) => p.hidden);
    return card("hDisc", "Discovery", `${nf(d.per_week)} new songs a week`,
      `<p class="small muted">New songs to try, also in your Discovery list. Keep one to hold on to it, or choose Not for me and it leaves now. Songs you leave alone stay if you play them during their ${nf(d.trial_days || 14)}-day trial.</p>
       ${picks.length ? `<ul class="list compact dpicks">${picks.slice(0, 8).map(discRow).join("")}</ul>${picks.length > 8 ? `<details data-dmore><summary>Show all ${picks.length}</summary><ul class="list compact dpicks">${picks.slice(8).map(discRow).join("")}</ul></details>` : ""}`
        : `<p class="calm">New picks arrive on Monday.</p>`}
       ${gone.length ? `<details data-dgone><summary>Not for me (${gone.length})</summary>
         <p class="small muted">You can take these back until the weekly check${h(checkDay(d.settles_at))}. After that a song is removed and isn't picked again for a year.</p>
         <ul class="list compact dpicks">${gone.map(goneRow).join("")}</ul></details>` : ""}
       ${counts ? `<p class="small muted">So far: ${counts}.</p>` : ""}`, "wide");
  }

  // 25 Dec 2026 (roadmap 82): Release Radar, new songs by the artists this listener plays (sonoweb/radar.py). The songs play
  // from their app; here they see what is on it and why, and can leave an artist out. The change counts from the next night.
  function radarRow(s) {
    return `<li><div class="what"><b>${h(s.title)}</b><span>${s.here ? h(day(s.date)) : "On its way"} · ${h(s.artist)}${s.album && s.album !== s.title ? " · " + h(s.album) : ""}</span></div>
      <button type="button" class="small-btn" data-rmute="${h(s.by)}" aria-label="Leave out ${h(s.by)}" title="No more new songs by ${h(s.by)}">Leave out</button></li>`;
  }
  // Home's short card: the picks that still wait for an answer, with the same buttons. The rest is on the page New songs to try
  function tryMini(d) {
    const left = d && d.on ? (d.picks || []).filter((p) => !p.kept && !p.hidden) : [];
    if (!d || d.error || !d.on) return "";
    return `<article class="glass thick panel rise" id="hTry" aria-labelledby="hTryT"><div class="hhead"><h2 id="hTryT">New songs to try</h2><span class="muted small">${left.length ? `${nf(left.length)} to keep or drop` : ""}</span><button type="button" class="linkbtn" data-go="tryout">See all ${ICON.arrow}</button></div>
      ${left.length ? `<ul class="list compact dpicks">${left.slice(0, 3).map(discRow).join("")}</ul>` : `<p class="calm">${(d.picks || []).length ? "You've answered every pick. " : ""}New picks arrive on Monday.</p>`}</article>`;
  }
  function radarCard(r) {
    if (!r || r.error) return card("hRadar", "Release Radar", "", unavailable(r));
    if (!r.allowed) return "";
    if (!r.on) return card("hRadar", "Release Radar", "", `<p class="calm">Release Radar is off. Turn it on under You, in What Sonomill picks for you, to get new songs by the artists you play.</p>`);
    const muted = new Set(r.muted.map((a) => a.toLowerCase())), songs = r.songs.filter((s) => !muted.has(String(s.by).toLowerCase()));
    const weeks = r.weeks === 1 ? "a week" : `${nf(r.weeks)} weeks`;
    return card("hRadar", "Release Radar", r.artists ? `new from ${nf(r.artists)} artist${r.artists === 1 ? "" : "s"} you play` : "",
      `<p class="small muted">New songs by the artists you play most, also a playlist in your app. A song stays ${weeks}. Give it a heart, play it twice or add it to a playlist of yours, and it's yours to keep.</p>
       ${songs.length ? `<ul class="list compact">${songs.slice(0, 8).map(radarRow).join("")}</ul>${songs.length > 8 ? `<details><summary>Show all ${songs.length}</summary><ul class="list compact">${songs.slice(8).map(radarRow).join("")}</ul></details>` : ""}`
        : `<p class="calm">${!r.ready ? "Your first new songs arrive overnight." : r.artists ? "Nothing new right now. Sonomill looks again every night." : "Play a few songs by the same artist and their new ones show up here."}</p>`}
       ${r.muted.length ? `<details data-rgone><summary>Left out (${r.muted.length})</summary><ul class="list compact">${r.muted.map((a) => `<li><div class="what"><b>${h(a)}</b></div><button type="button" class="small-btn" data-runmute="${h(a)}" aria-label="Take back ${h(a)}">Take back</button></li>`).join("")}</ul></details>` : ""}
       ${r.unknown.length ? `<details><summary>Not followed (${r.unknown.length})</summary><p class="small muted">Sonomill couldn't tell which artist these are, so it leaves them out and doesn't guess.</p><p>${r.unknown.map(h).join(", ")}</p></details>` : ""}`, "wide");
  }
  window.SonoRadar = { _card: radarCard };                 // tests read the card without a browser

  function wireRadar(root, d) {
    const box = q("#hRadar", root); if (!box) return;
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-rmute], [data-runmute]"); if (!b) return;
      const out = b.hasAttribute("data-rmute"), name = out ? b.dataset.rmute : b.dataset.runmute;
      b.disabled = true;
      try { await call("/api/home/prefs", out ? { radar_mute: name } : { radar_unmute: name }); }
      catch (err) { b.disabled = false; say(err.message); return; }
      d.radar.muted = d.radar.muted.filter((a) => a.toLowerCase() !== name.toLowerCase()).concat(out ? [name] : []);
      say(out ? `No new songs by ${name} from now on. The ones already in the playlist leave when their time is over.` : `${name} is back from tonight.`);
      const x = window.scrollX, y = window.scrollY, gone = q("#hRadar details[data-rgone]"), open = gone && gone.open;
      q("#hRadar").outerHTML = radarCard(d.radar);
      const now = q("#hRadar details[data-rgone]"); if (now && open) now.open = true;
      window.scrollTo(x, y);
      wireRadar(document, d);
      const to = q("#hRadar button") || q("#hRadar summary"); if (to) to.focus({ preventScroll: true });
    });
  }

  window.SonoDiscovery = { _card: discoveryCard };        // tests read the card without a browser
  // Play uses the page's own player; one pick plays at a time, and the card can be redrawn while it plays.
  const DPLAY = { id: null };
  const dplayer = () => document.getElementById("player");
  // A pick heard here counts as a listen, like in any player: half of it, or 4 minutes. Only time really played counts, not a jump ahead.
  function heard(d, at, length) {
    const step = at - d.at; d.at = at;
    if (step > 0 && step < 2) d.s += step;
    return !d.told && d.s >= d.wait && length > 0 && d.s >= Math.min(240, length / 2);
  }
  async function tellHeard(d) {
    d.told = true;
    try { const r = await call("/api/home/discovery/played", { preview: d.key }); if (r.counted === false) throw 0; }
    catch (e) { d.told = false; d.wait = d.s + 30; if (++d.tries > 5) d.told = true; }      // Navidrome busy, or it hasn't seen the song yet
  }
  if (dplayer()) dplayer().addEventListener("timeupdate", () => {
    const pl = dplayer(), d = DPLAY.heard;
    if (DPLAY.id && d && heard(d, pl.currentTime, pl.duration)) tellHeard(d);
  });
  window.SonoDiscovery._heard = heard;
  function markPlaying() {
    qa("[data-dplay]").forEach((b) => {
      const on = b.closest("[data-dpick]").dataset.dpick === DPLAY.id;
      b.textContent = on ? "Pause" : "Play"; b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  function stopPlay() { const pl = dplayer(); if (pl && DPLAY.id) pl.pause(); DPLAY.id = null; markPlaying(); }
  if (dplayer()) dplayer().addEventListener("ended", () => { DPLAY.id = null; markPlaying(); });

  function wireDiscovery(root, d) { for (const id of ["hDisc", "hTry"]) wirePicks(root, d, id); }
  function wirePicks(root, d, where) {
    const box = q("#" + where, root); if (!box) return;
    markPlaying();
    const redraw = (focusId) => {
      const x = window.scrollX, y = window.scrollY;
      for (const [id, draw] of [["hDisc", discoveryCard], ["hTry", tryMini]]) {
        const old = q("#" + id); if (!old) continue;
        const open = ["data-dmore", "data-dgone"].filter((k) => { const el = q(`details[${k}]`, old); return el && el.open; });
        old.outerHTML = draw(d.discovery);
        open.forEach((k) => { const el = q(`#${id} details[${k}]`); if (el) el.open = true; });
      }
      window.scrollTo(x, y);
      qa("#hDisc, #hTry").forEach((el) => el.classList.remove("rise"));
      wireDiscovery(document, d); topOfLibrary(d);
      const row = focusId && q(`#${where} [data-dpick="${CSS.escape(focusId)}"] .dacts button`);
      const to = row || q(`#${where} button`); if (to) to.focus({ preventScroll: true });
    };
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("button"); const li = b && b.closest("[data-dpick]");
      if (!li) return;
      const id = li.dataset.dpick, title = li.dataset.title;
      if (b.hasAttribute("data-dplay")) {
        const pl = dplayer(); if (!pl) return;
        if (DPLAY.id === id) { stopPlay(); return; }
        b.disabled = true;
        try {
          const r = await call("/api/home/discovery/play", { id });
          pl.src = (typeof U === "function" ? U("/api/preview/") : "api/preview/") + encodeURIComponent(r.preview);
          DPLAY.heard = { key: r.preview, at: 0, s: 0, wait: 0, tries: 0, told: false };
          await pl.play(); DPLAY.id = id; markPlaying();
        } catch (err) { say(err.message || "That song can't play right now."); }
        finally { b.disabled = false; }
        return;
      }
      const choice = b.dataset.dchoice; if (!choice) return;
      const pick = allPicks(d.discovery).find((p) => p.id === id); if (!pick) return;
      const before = { kept: !!pick.kept, hidden: !!pick.hidden };
      const rows = [...li.parentElement.children], next = rows[rows.indexOf(li) + 1] || rows[rows.indexOf(li) - 1];
      if (DPLAY.id === id && choice === "drop") stopPlay();
      pick.hidden = choice === "drop"; pick.kept = choice === "keep";
      const undo = () => { Object.assign(pick, before); redraw(id); };
      const send = async () => {
        try { await call("/api/home/discovery/choose", { id, choice }); }
        catch (err) { say(err.message); undo(); }
      };
      const msg = choice === "drop" ? `${title} leaves your lists. You can take it back under Not for me` : choice === "keep" ? `Keeping ${title}` : `${title} is back on trial`;
      if (typeof undoable === "function") undoable(msg, send, undo); else { say(msg); send(); }
      redraw(pick.hidden !== before.hidden ? next && next.dataset.dpick : id);      // the row moved: go on from the next one
    });
  }

  function sourcesBody(list) {
    const body = Array.isArray(list) ? (list.length ? `<ul class="list compact wrap" id="srcList">${list.map((s) => `<li>
        <span class="dot ${s.state}" aria-hidden="true"></span>
        <div class="what"><b>${h(s.name)}</b><span>${h(s.platform_name)} · ${h(s.text)}${s.downloaded != null ? ` · ${nf(s.downloaded)} of ${nf(s.songs)} downloaded` : ""}</span></div>
        ${s.removable ? `<button class="small-btn" data-rm="${h(s.id)}" data-name="${h(s.name)}">Remove</button>` : ""}</li>`).join("")}</ul>`
      : `<p class="calm">No playlists yet. Add one and its songs arrive in your library.</p>`) : unavailable(list);
    // 20 Dec 2026 (roadmap 67): admin pages show every song on the server unless the owner hides listeners' titles
    const seen = typeof ME !== "undefined" && ME && ME.admins_see_titles ? `<p class="small muted">The server's admins can see the titles of the songs in your library.</p>` : "";
    return body + saveTip(list) + seen;
  }
  // 26 Dec 2026 (roadmap 84a): any YouTube playlist of yours is an inbox. The tip names the one you have; without one, the
  // steps in the form say how to make it.
  const onYouTube = (list) => (Array.isArray(list) ? list : []).filter((s) => s.platform === "youtube" && s.platform_name === "YouTube" && s.state !== "bad");
  function saveTip(list) {
    const yt = onYouTube(list); if (!yt.length) return "";
    return `<p class="small muted">Save a song to ${yt.length === 1 ? `<b>${h(yt[0].name)}</b>` : "one of your YouTube playlists"} in the YouTube or YouTube Music app, and it arrives here by itself.</p>`;
  }
  const youtubeSteps = (list) => `<details class="srcsteps tsteps" id="srcYouTube"${onYouTube(list).length ? "" : " open"}>
        <summary>Save songs from the YouTube app</summary>
        <p>Make one playlist for it. After that, every song you save to it arrives here by itself.</p>
        <ol>
          <li>In YouTube, open a song and press Save. In YouTube Music, press the three dots, then Save to playlist.</li>
          <li>Press New playlist, give it a name and set it to Unlisted, so Sonomill can read it.</li>
          <li>Open the playlist, which is under You in YouTube and under Library in YouTube Music. Press Share, copy the link and paste it below.</li>
        </ol>
        <p class="small muted">Unlisted means that only people with the link can see it. To change it later, open the playlist in YouTube Music, press Edit, then the arrow under its name.</p>
        <p class="small muted">Take a song out of the playlist and it leaves that list here too.</p>
      </details>`;
  // 23 Dec 2026 (roadmap 52 step 2): a Spotify playlist comes in as a copy on YouTube Music. The steps show when Spotify is
  // picked; the two service links open in a new tab and nothing about the listener is in them.
  const SPOTIFY_STEPS = `<div class="srcsteps" id="srcSpotify" hidden>
        <p><b>Keep a Spotify playlist in step, without Premium</b></p>
        <ol>
          <li>Make a free account at <a href="https://soundiiz.com/" target="_blank" rel="noopener noreferrer">Soundiiz</a> and connect Spotify and YouTube Music there.</li>
          <li>In Soundiiz, choose Sync. Pick your Spotify playlist, a new YouTube Music playlist, "replace" and daily.</li>
          <li>In YouTube Music, edit the new playlist and set it to Unlisted.</li>
          <li>Copy its link with Share and paste it below.</li>
        </ol>
        <p class="small muted">Soundiiz's free plan keeps one playlist of up to 200 songs in step. For more playlists, its paid plan or <a href="https://www.tunemymusic.com/features/sync" target="_blank" rel="noopener noreferrer">TuneMyMusic's</a> does up to 20. Changes on Spotify arrive the next time the copy is updated.</p>
        <p class="small muted">Playlists Spotify makes, like Discover Weekly and Daily Mix, can't be copied: Spotify closed them to other apps. For Liked Songs, add them to a playlist of your own first.</p>
      </div>`;
  function sourcesCard(list, d) {
    const form = d.self_sources ? `<form id="srcForm" class="srcform">
        <label>Where from <select name="platform">${(d.platforms || []).map((p) => `<option value="${h(p.id)}">${h(p.name)}</option>`).join("")}</select></label>
        ${youtubeSteps(list)}${SPOTIFY_STEPS}
        <label><span id="srcLinkL">Playlist link</span> <input name="link" type="url" inputmode="url" required placeholder="https://..." autocomplete="off" aria-describedby="srcErr"></label>
        <p class="err small" id="srcErr" role="alert"></p>
        <label>Name in your app <input name="name" maxlength="60" placeholder="e.g. Gym" autocomplete="off"></label>
        <button class="primary" type="submit">Add playlist</button>
        <p class="small muted">Sonomill reads your playlists every few minutes and downloads a few new songs each time.</p>
      </form>` : `<p class="small muted">Ask the admin to add or remove playlists for you.</p>`;
    return card("hSrc", "Your source playlists", "", `<div class="srcgrid"><div id="srcBody">${sourcesBody(list)}</div>${form}</div><div id="srcFile"></div>`, "wide");
  }

  const TEMPO_LABEL = { mixed: "Mixed in", fewer: "Fewer", none: "None" };
  function tempoOpts(p) {
    return [["default", `Server default (${(TEMPO_LABEL[p.tempo_default] || "Mixed in").toLowerCase()})`], ["mixed", "Mixed in like any song"],
      ["fewer", `Fewer (about ${Math.round((p.tempo_share || 0.25) * 100)}% of a mix)`], ["none", "None"]];
  }

  // 18 Dec 2026 (roadmap 48i step 2): long YouTube mixes (one video, many songs). Each listener picks once; Home asks
  // until they do, and Preferences can change it any time. daily-mixes.py reads the choice at the next daily update.
  const VIDEO_OPTS = [["list", "In a YouTube mixes list", "Your Daily mixes stay single songs."],
    ["mixed", "In that list and in my Daily mixes", "An hour-long mix can play between songs."],
    ["never", "Nowhere", "No list, and none in your Daily mixes. They stay in your library."]];
  function videoAsk(p) {
    if (!p || p.error || p.video_asked) return "";
    return card("hVideo", "Long YouTube mixes", "one video with many songs in it", `<p>Where should mixes like these go? Either way, the songs you hear in one count toward your taste.</p>
      <div class="vchoice">${VIDEO_OPTS.map(([v, l, why]) => `<button type="button" class="${v === p.video_default ? "primary" : "small-btn"}" data-video="${v}">${h(l)}<span class="small muted">${h(why)}</span></button>`).join("")}</div>
      <p class="small muted">You can change this later under You, in What Sonomill picks for you.</p>`, "wide");
  }

  // 31 Dec 2026 (roadmap 79): whoever is past the first steps is asked here, once, whether this page plays music too (app.js useChoice)
  function useAsk() {
    const p = typeof playerChoice === "function" && playerChoice();
    return p && !p.asked ? card("hUse", "How do you want to use this page?", "", `${useChoice(null)}<p class="small muted">You can change this any time, under You.</p>`, "wide") : "";
  }

  function prefsCard(p) {
    if (!p || p.error) return card("hPrefs", "Preferences", "", unavailable(p));
    const pools = [["default", `Server default (${p.pool_default === "own" ? "only my library" : "the whole server"})`], ["shared", "The whole server"], ["own", "Only my own library"]];
    return card("hPrefs", "Preferences", "", `<form id="prefForm" class="kv">
        <label>Discovery (new songs to try each week) <input class="check" type="checkbox" name="discovery" ${p.discovery ? "checked" : ""} ${p.discovery_locked ? "disabled" : ""}></label>
        <label>Discovery songs a week <input type="number" name="discovery_per_week" min="0" max="${p.discovery_max}" value="${p.discovery_per_week}" ${p.discovery_locked ? "disabled" : ""}></label>
        ${p.radar_allowed ? `<label>Release Radar (new songs by the artists I play) <input class="check" type="checkbox" name="radar" ${p.radar ? "checked" : ""}></label>
        <label>Songs in Release Radar <input type="number" name="radar_songs" min="5" max="100" value="${p.radar_songs}"></label>` : ""}
        <label>Starting picks come from <select name="onboarding_pool">${pools.map(([v, l]) => `<option value="${v}" ${p.onboarding_pool === v ? "selected" : ""}>${h(l)}</option>`).join("")}</select></label>
        ${p.tempo_on === false ? "" : `<label>Slowed and sped-up songs in mixes <select name="tempo_in_mixes">${tempoOpts(p).map(([v, l]) => `<option value="${v}" ${p.tempo_in_mixes === v ? "selected" : ""}>${h(l)}</option>`).join("")}</select></label>`}
        <label>Long YouTube mixes <select name="video_mixes">${VIDEO_OPTS.map(([v, l]) => `<option value="${v}" ${(p.video_mixes || p.video_default) === v ? "selected" : ""}>${h(l)}${v === p.video_default ? " (default)" : ""}</option>`).join("")}</select></label>
        ${p.lookback_on ? `<fieldset class="lbprefs"><legend>Look back at</legend>${[["year", "Your year"], ["half", "Every six months"], ["month", "Every month"]].map(([v, l]) =>
          `<label><input class="check" type="checkbox" name="lookback" value="${v}" ${(p.lookback || []).includes(v) ? "checked" : ""}> ${l}</label>`).join("")}</fieldset>` : ""}
        ${p.discovery_locked ? `<p class="small muted">Your own Discovery settings are kept in the server's settings file.</p>` : ""}
        <p class="small muted">Notifications: none yet. Requests show their progress in Library, under On the way.</p>
        <div class="row end"><button class="primary" type="submit">Save preferences</button></div>
      </form>`);
  }

  const STATE = { waiting: "Waiting for an admin", queued: "In the queue", downloading: "Downloading", ready: "Ready", failed: "Couldn't get it", denied: "Not approved" };
  const SHORT = { waiting: "waiting for the admin", queued: "in the queue", downloading: "downloading", ready: "ready", failed: "couldn't get it", denied: "not approved" };
  async function requestsCard() {
    const el = q("#hReqBody");
    try {
      const d = await call("/api/requests");
      const mine = d.mine || [];
      const live = mine.filter((r) => ["waiting", "queued", "downloading"].includes(r.state));
      if (DATA) { DATA.way = live.length; topOfLibrary(DATA); }
      if (!el) return;
      const shown = (live.length ? live : mine).slice(0, 4);
      const meta = q("#hReqMeta"); if (meta) meta.textContent = live.length ? `${live.length} on the way` : (mine.length ? "nothing waiting" : "");
      el.innerHTML = shown.length ? `<ul class="rows">${shown.map((r) => `<li><span class="glyph" aria-hidden="true">${ICON.down}</span>
          <div class="what"><b>${h(r.title)}</b><span>${h(r.artist)}${r.note ? " · " + h(r.note) : ""}</span>${r.state === "downloading" ? '<span class="bar indet"><i></i></span>' : ""}</div>
          <span class="status ${h(r.state)}">${h(SHORT[r.state] || r.state)}</span></li>`).join("")}</ul>`
        : `<p class="calm">Nothing on the way. Find a song and tap Request.</p>`;
    } catch (e) { if (el) el.innerHTML = unavailable({ error: e.message }); }
  }

  // ---------------------------------------------------------------------------------------------- Front room (8 Dec 2026)
  const ICON = {
    down: '<svg class="ic" viewBox="0 0 24 24"><path d="M12 3v12m0 0 5-5m-5 5-5-5M4 21h16"/></svg>',
    heart: '<svg class="ic" viewBox="0 0 24 24"><path d="M12 20s-7-4.5-9-9a4.8 4.8 0 0 1 9-3 4.8 4.8 0 0 1 9 3c-2 4.5-9 9-9 9z"/></svg>',
    search: '<svg class="ic" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    arrow: '<svg class="ic" viewBox="0 0 24 24"><path d="M5 12h14m-5-5 5 5-5 5"/></svg>',
    disc: '<svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/></svg>',
    yt: '<svg class="ic" viewBox="0 0 24 24"><rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="m10 9.5 5 2.5-5 2.5z"/></svg>',
    cloud: '<svg class="ic" viewBox="0 0 24 24"><path d="M7 18a4.5 4.5 0 0 1-.5-9 6 6 0 0 1 11.5 1.5A3.75 3.75 0 0 1 17.5 18z"/></svg>',
    list: '<svg class="ic" viewBox="0 0 24 24"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
  };
  const day = (iso) => { const d = new Date(iso + "T12:00"); return isNaN(d) ? iso : d.toLocaleDateString(undefined, { day: "numeric", month: "short" }); };
  const coverUrl = (id) => (typeof U === "function" ? U("/api/cover/") : "api/cover/") + encodeURIComponent(id);
  const art = (id, cls, alt = "") => id ? `<img class="${cls}" src="${coverUrl(id)}" alt="${h(alt)}" loading="lazy" decoding="async">` : `<span class="${cls} blank" aria-hidden="true">${ICON.disc}</span>`;

  function heroCard(n) {
    if (!n || n.error) return `<article class="nowcard glass rise" aria-label="Playing now">${unavailable(n)}</article>`;
    if (n.playing) {
      return `<article class="nowcard glass rise" aria-label="Playing now">
        ${art(n.cover, "nowart", "Cover of " + n.title)}
        <div class="nowtxt">
          <span class="live"><span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>Playing now${n.player ? " on " + h(n.player) : ""}</span>
          <h2 class="nowtitle">${h(n.title)}</h2>
          <p class="nowwho">${h(n.artist)}${n.album ? `, from ${h(n.album)}` : ""}</p>
          <div class="acts">${n.id ? `<button class="primary" id="hLove" data-id="${h(n.id)}">${ICON.heart}<span>Love</span></button>` : ""}
            <button${n.id ? "" : ' class="primary"'} id="hMore" data-q="${h(n.artist || n.title)}">${ICON.search}<span>More like this</span></button></div>
        </div></article>`;
    }
    if (n.song) {
      return `<article class="nowcard glass rise" aria-label="Last played">
        ${art(n.cover, "nowart", "")}
        <div class="nowtxt"><span class="live">You played this last${n.where ? " " + h(n.where) : ""}</span>
          <h2 class="nowtitle">${h(n.song)}</h2><p class="nowwho">${h(n.artist)}</p>
          <div class="acts"><button class="primary" id="hMore" data-q="${h(n.artist || n.song)}">${ICON.search}<span>More like this</span></button></div>
        </div></article>`;
    }
    if (n.album) {
      return `<article class="nowcard glass rise" aria-label="Last played">
        ${art(n.cover, "nowart", "Cover of " + n.album)}
        <div class="nowtxt"><span class="live">You played this last</span>
          <h2 class="nowtitle">${h(n.album)}</h2><p class="nowwho">${h(n.artist)}</p>
          <div class="acts"><button class="primary" id="hMore" data-q="${h(n.artist || n.album)}">${ICON.search}<span>More like this</span></button></div>
        </div></article>`;
    }
    return `<article class="nowcard glass rise" aria-label="Welcome">
      <span class="nowart blank" aria-hidden="true">${ICON.disc}</span>
      <div class="nowtxt"><span class="live">Nothing played yet</span><h2 class="nowtitle">Your music lands here</h2>
        <p class="nowwho">Play something in your music app, or find a song to ask for.</p>
        <div class="acts"><button class="primary" data-go="find">${ICON.search}<span>Find a song</span></button></div></div></article>`;
  }

  // With a player on the page the bar shows what plays here, so Home keeps one line for a song in another app
  function elsewhereLine(n) {
    if (!n || !n.playing || /^sonomill/i.test(n.player || "")) return `<p class="nowcard nowline" hidden></p>`;
    return `<article class="nowcard nowline glass" aria-label="Playing now">${art(n.cover, "nowsmall")}<div class="what"><b>${h(n.title)}</b><span class="muted">${h(n.artist)}. Playing now${n.player ? " on " + h(n.player) : ""}</span></div>
      ${n.id ? `<button type="button" id="hLove" data-id="${h(n.id)}">${ICON.heart}<span>Love</span></button>` : ""}<button type="button" id="hMore" data-q="${h(n.artist || n.title)}">${ICON.search}<span>More like this</span></button></article>`;
  }
  const plays = () => { const p = window.SonoPlaying && window.SonoPlaying.get(); return !!(p && p.on); };
  const nowPart = (d) => (plays() ? elsewhereLine(d.now) : heroCard(d.now));

  function weekCard(n, s) {
    const ok = n && !n.error && !loading(n), sr = s && !s.error && s.ready ? s : null;
    const p7 = ok ? +n.plays_7d || 0 : null, prev = ok && n.plays_14d != null ? Math.max(0, (+n.plays_14d || 0) - p7) : null;
    const away = ok && n.elsewhere;     // 25 Dec 2026 (roadmap 83c): plays on Spotify, YouTube and so on, one listen counted once
    const all = away ? away.last7 : p7, was = away ? away.prev7 : prev;
    const diff = all != null && was != null ? all - was : null;
    const cmp = diff == null ? "in your music apps" : diff === 0 ? "the same as the week before" : `${nf(Math.abs(diff))} ${diff > 0 ? "more" : "fewer"} than the week before`;
    const days = away ? away.days : sr ? (sr.days || []).slice(-14) : [];
    const max = Math.max(1, ...days.map((d) => d[1]));
    const spark = days.length ? `<div class="spark" role="img" aria-label="Plays per day, last 14 days: ${days.map((d) => d[1]).join(", ")}">${days.map((d) =>
      `<i data-v="${d[1] / max}" class="${d[1] < max * .35 ? "lo" : ""}" data-tip="${h(new Date(d[0] + "T12:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }))}: ${nf(d[1])} plays"></i>`).join("")}</div>` : "";
    const mins = ok && n.age_s != null ? Math.round(n.age_s / 60) : null;      // 23 Dec 2026: it always said "a minute ago"
    const counted = mins == null ? "" : mins < 1 ? "counted just now" : `counted ${nf(mins)} min ago`;
    const rows = [];
    if (ok && n.library_songs != null) {
      const left = n.in_sources != null && n.on_disk != null ? Math.max(0, n.in_sources - n.on_disk) : 0;
      rows.push([nf(n.library_songs), `songs in your library${left ? `, ${nf(left)} still downloading` : ""}`]);
    }
    const st = sr && sr.streak;   // 10 Dec 2026 (idea from navidrome-stat): days in a row with music
    if (st && st.longest) rows.push([st.current === 1 ? "1 day" : `${nf(st.current)} days`, st.current
      ? `in a row with music${st.longest > st.current ? `, your best is ${nf(st.longest)}` : ", your best yet"}`
      : `in a row with music, as of last night; your best is ${nf(st.longest)}`]);
    if (sr && sr.skip_rate != null) rows.push([pct(sr.skip_rate), "of songs skipped, as of last night"]);
    if (sr && (sr.artists || []).length) rows.push([sr.artists[0].artist, `your most played artist, ${nf(sr.artists[0].plays)} plays`]);
    return `<article class="weekcard glass rise" aria-labelledby="hWeekT">
      <div class="hhead"><h2 id="hWeekT">Your week</h2><span class="muted small">${counted}</span></div>
      <div class="weekbig"><b class="big" data-count="${all ?? ""}">${all == null ? "–" : nf(all)}</b><span class="muted">${away ? "plays everywhere, last 7 days" : "plays in your music apps, last 7 days"},<br>${h(cmp)}</span></div>${loading(n) ? `<span class="sr" aria-busy="true">Loading</span>` : ""}
      ${away && away.places.length ? `<p class="wkplaces">${away.places.map(([where, k]) => `<span><b>${nf(k)}</b> ${where === "Sonomill" ? "in your music apps" : where === "Other apps" ? "in other apps" : `on ${h(where)}`}</span>`).join("")}</p>` : ""}
      ${away && away.quiet ? `<button type="button" class="linkbtn wkadd" data-elsewhere>No Spotify plays since ${h(day(new Date(away.quiet * 1000).toISOString().slice(0, 10)))}. See how to link it again ${ICON.arrow}</button>` : ""}
      ${spark}${spark ? `<p class="small muted">Bars: plays per day${away ? "" : ", counted last night, browser plays included"}.</p>` : ""}
      ${rows.length ? `<dl class="facts">${rows.map(([k, v]) => `<dt>${h(k)}</dt><dd>${h(v)}</dd>`).join("")}</dl>` : ""}
      ${ok && !away && window.SonoTaste ? `<button type="button" class="linkbtn wkadd" data-elsewhere>Play on Spotify or YouTube too? Count it here ${ICON.arrow}</button>` : ""}
    </article>`;
  }

  // 14 Dec 2026 (item 28a): a mix with an id opens its songs (static/mixes.js); without one it stays a plain card
  function mixCard(p, cls, meta) {
    const name = window.SonoLibrary && window.SonoLibrary.nameOf ? window.SonoLibrary.nameOf(p) : p.name;
    const inner = `${art(p.cover, "mixart")}<b>${h(name)}</b><span class="muted small">${meta}</span>`;
    return p.id ? `<button type="button" class="${cls}" data-mix="${h(p.id)}" data-name="${h(name)}" aria-label="${h(name)}: see its songs">${inner}</button>`
                : `<article class="${cls}">${inner}</article>`;
  }

  function shelf(m) {
    if (!m || m.error) return `<section class="shelfwrap rise">${unavailable(m)}</section>`;
    if (!m.length) return `<section class="shelfwrap rise"><div class="sect"><h2>Made for you</h2></div><p class="calm onwall">Your Daily mixes appear after your first few days of listening.</p></section>`;
    const pick = m.filter((p) => p.kind !== "other").concat(m.filter((p) => p.kind === "other")).slice(0, 10);
    return `<section class="shelfwrap rise" aria-labelledby="hShelfT">
      <div class="sect"><h2 id="hShelfT">Made for you</h2><span class="muted small">tap one to see its songs</span><button class="linkbtn" data-go="library">All playlists and mixes ${ICON.arrow}</button></div>
      <div class="shelf" tabindex="0" aria-label="Your mixes">${pick.map((p) => mixCard(p, "mix glass", `${nf(p.songs)} songs`)).join("")}</div>
    </section>`;
  }

  // 30 Dec 2026 (roadmap 79): Library is everything that is yours: what to look after on top, then every playlist and mix (library.js)
  const listsPanel = (d) => (window.SonoLibrary ? window.SonoLibrary.panel(d.mixes, d.sources) : "");
  const libraryPage = (d) => (window.SonoLibrary && window.SonoLibrary.todo ? window.SonoLibrary.todo(d) : "") + listsPanel(d);
  // the three cards and the number on Library, after a pick was answered or a late part came in
  function topOfLibrary(d) {
    const lib = window.SonoLibrary; if (!lib || !lib.todo) return;
    if (window.SonoShell) window.SonoShell.count(lib.toTry(d.discovery));
    const old = q("#libTodo"); if (!old) return;
    const at = old.contains(document.activeElement) && document.activeElement.dataset.go;
    old.outerHTML = lib.todo(d);
    if (at) q(`#libTodo [data-go="${at}"]`).focus({ preventScroll: true });
  }

  // numbers count up once when they first appear
  function countUp(root) {
    const reduce = document.documentElement.hasAttribute("data-calm") || matchMedia("(prefers-reduced-motion: reduce)").matches;
    qa("[data-count]", root).forEach((el) => {
      const to = +el.dataset.count; if (!el.dataset.count || !isFinite(to) || reduce || to < 2) return;
      const t0 = performance.now(), dur = 700;
      const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = nf(Math.round(to * e)); if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }

  // ---------------------------------------------------------------------------------------------- wiring
  function wireRemove(root, d) {
    qa("[data-rm]", root).forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try { const r = await ask("/api/home/source/remove", { id: b.dataset.rm }); if (r) { say(r.message); d.sources = r.sources; render(d); } }
      catch (err) { say(err.message); } finally { b.disabled = false; }
    }));
  }
  function wireCard(root) {
    const more = q("#hMore", root);
    if (more) more.addEventListener("click", () => { const t = q('.tab[data-view="find"]'); if (t) t.click(); const i = q("#q"); if (i) { i.value = more.dataset.q; i.dispatchEvent(new Event("input")); } });
    const love = q("#hLove", root);
    if (love) love.addEventListener("click", async () => {
      const on = love.getAttribute("aria-pressed") !== "true";
      love.disabled = true;
      try { const r = await call("/api/home/love", { id: love.dataset.id, on }); love.setAttribute("aria-pressed", on); love.querySelector("span").textContent = on ? "Loved" : "Love"; say(r.message); }
      catch (e) { say(e.message); } finally { love.disabled = false; }
    });
  }
  document.addEventListener("click", (e) => { const b = e.target.closest && e.target.closest("[data-go]"); if (b && b.dataset.go) show(b.dataset.go); });
  function wireSpotify(sf) {
    const steps = q("#srcSpotify", sf), yt = q("#srcYouTube", sf), label = q("#srcLinkL", sf);
    const paint = () => {
      const on = sf.platform.value === "spotify";
      steps.hidden = !on; yt.hidden = sf.platform.value !== "youtube";
      label.textContent = on ? "Link of the YouTube Music copy" : "Playlist link";
    };
    sf.platform.addEventListener("change", paint);
    sf.link.addEventListener("input", () => {          // a Spotify link pasted under another choice: show the steps at once
      if (sf.platform.value !== "spotify" && /^https:\/\/open\.spotify\.com\//.test(sf.link.value.trim())) { sf.platform.value = "spotify"; paint(); }
    });
    paint();
  }
  function wire(root, d) {
    applySizes(root); wireTips(root);
    wireDiscovery(root, d);
    wireRadar(root, d);
    const sf = q("#srcForm", root);
    if (sf) wireSpotify(sf);
    if (sf) sf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const no = q("#srcErr", sf), b = sf.querySelector("button"), was = b.textContent; b.disabled = true; b.textContent = "Checking the link"; no.textContent = "";     // YouTube is asked first, a few seconds
      try {
        const r = await ask("/api/home/source/add", { platform: sf.platform.value, link: sf.link.value, name: sf.name.value });
        if (r) { say(r.message); d.sources = r.sources; render(d); }
      } catch (err) { no.textContent = err.message; } finally { b.disabled = false; b.textContent = was; }       // it stays, as it says what to do
    });
    wireRemove(root, d);
    qa("[data-use]", root).forEach((b) => b.addEventListener("click", async () => {      // set() draws Home again at once, without the card
      const on = b.dataset.use === "1"; if (!await useAs(on)) return;
      say(on ? "Songs play here now. Press one, or start your station." : "This page stays for your library.");
      const t = q("#homeHello"); if (t) { t.tabIndex = -1; t.focus({ preventScroll: true }); }
    }));
    qa("[data-video]", root).forEach((b) => b.addEventListener("click", async () => {
      qa("[data-video]", root).forEach((x) => { x.disabled = true; });
      try { const r = await call("/api/home/prefs", { video_mixes: b.dataset.video }); d.prefs = r.prefs; say("Saved. Your lists follow it from the next daily update."); render(d); }
      catch (err) { say(err.message); qa("[data-video]", root).forEach((x) => { x.disabled = false; }); }
    }));
    const redo = q("#hRedo", root);
    if (redo) redo.addEventListener("click", () => { const b = q("#redo"); if (b) b.click(); });
    const pf = q("#prefForm", root);
    if (pf) pf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = { onboarding_pool: pf.onboarding_pool.value };
      if (pf.tempo_in_mixes) body.tempo_in_mixes = pf.tempo_in_mixes.value;
      if (pf.radar) { body.radar = pf.radar.checked; body.radar_songs = +pf.radar_songs.value; }
      if (pf.video_mixes) body.video_mixes = pf.video_mixes.value;
      const lb = qa("[name=lookback]", pf); if (lb.length) body.lookback = lb.filter((x) => x.checked).map((x) => x.value);
      if (!d.prefs.discovery_locked) { body.discovery = pf.discovery.checked; body.discovery_per_week = +pf.discovery_per_week.value; }
      try { const r = await call("/api/home/prefs", body); say(r.message); d.prefs = r.prefs; window.loadHome.stale(); }       // Discovery and Release Radar are asked for again when they are opened
      catch (err) { say(err.message); }
    });
  }

  // 10 Dec 2026 (ideas from navidrome-stat): weekday x hour heatmap and this month against last month
  const WEEKDAYS = [1, 2, 3, 4, 5, 6, 7].map((i) => new Date(2024, 0, i).toLocaleDateString(undefined, { weekday: "short" }));   // 1 Jan 2024 was a Monday
  const WEEKDAYS_LONG = [1, 2, 3, 4, 5, 6, 7].map((i) => new Date(2024, 0, i).toLocaleDateString(undefined, { weekday: "long" }));
  const hourName = (hr) => new Date(2024, 0, 1, hr).toLocaleTimeString(undefined, { hour: "numeric" });
  function heatmap(g) {
    const max = Math.max(1, ...g.flat());
    let best = [0, 0];
    g.forEach((r, d) => r.forEach((v, hr) => { if (v > g[best[0]][best[1]]) best = [d, hr]; }));
    const peak = g[best[0]][best[1]] ? `Most plays on ${WEEKDAYS_LONG[best[0]]}s around ${hourName(best[1])}` : "No plays yet";
    const rows = g.map((r, d) => `<span class="hm-day" aria-hidden="true">${h(WEEKDAYS[d])}</span>${r.map((v, hr) =>
      `<i class="hm-c${v ? "" : " zero"}" data-a="${(0.12 + 0.88 * v / max).toFixed(2)}" data-tip="${h(WEEKDAYS[d])} ${h(hourName(hr))}: ${nf(v)} plays"></i>`).join("")}`).join("");
    const table = `<details class="tableview"><summary>Show as a table</summary><div class="hm-tw"><table><tr><th>Day</th>${[0, 6, 12, 18].map((hr) => `<th>${h(hourName(hr))} to ${h(hourName((hr + 6) % 24))}</th>`).join("")}</tr>
      ${g.map((r, d) => `<tr><td>${h(WEEKDAYS[d])}</td>${[0, 6, 12, 18].map((a) => `<td class="num">${nf(r.slice(a, a + 6).reduce((x, y) => x + y, 0))}</td>`).join("")}</tr>`).join("")}</table></div></details>`;
    return `<p class="hm-peak">${h(peak)}</p>
      <div class="hm" role="img" aria-label="${h(peak)}">${rows}</div>
      <div class="hm-axis" aria-hidden="true"><span></span>${[0, 6, 12, 18].map((hr) => `<span data-col="${hr + 2}">${h(hourName(hr))}</span>`).join("")}</div>${table}`;
  }
  function monthCard(r) {
    if (!r) return "";
    const name = (ym) => new Date(ym + "-15T12:00").toLocaleDateString(undefined, { month: "long" });
    const diff = r.plays - r.prev_plays;
    const cmp = !r.prev_plays ? `no plays in ${name(r.prev_month)}` : diff === 0 ? `the same as all of ${name(r.prev_month)}` : `${nf(Math.abs(diff))} ${diff > 0 ? "more" : "fewer"} than all of ${name(r.prev_month)}`;
    const hrs = (m) => (m >= 90 ? `${nf(Math.round(m / 60))} hours` : `${nf(m)} minutes`);
    const facts = [[hrs(r.minutes || 0), "of music so far"]];
    if (r.new_songs) facts.push([nf(r.new_songs), r.new_songs === 1 ? "song you played for the first time" : "songs you played for the first time"]);
    if (r.comebacks) facts.push([nf(r.comebacks), r.comebacks === 1 ? "song back after 3 months or more" : "songs back after 3 months or more"]);
    if (r.climber) facts.push([r.climber.artist, `climbed most: ${nf(r.climber.plays)} plays, up from ${nf(r.climber.before)} by this day last month`]);
    const list = (title, items) => items.length ? `<h3 class="mo-h">${h(title)}</h3><ol class="ranked">${items.map((x) => `<li><span>${h(x.title)}</span><span class="muted small">${h(x.artist)}</span></li>`).join("")}</ol>` : "";
    return card("hMonth", `${name(r.month)} so far`, `${nf(r.day)} ${r.day === 1 ? "day" : "days"} in · as of last night`,
      `<div class="weekbig"><b class="big" data-count="${r.plays}">${nf(r.plays)}</b><span class="muted">plays,<br>${h(cmp)}</span></div>
      <dl class="facts">${facts.map(([k, v]) => `<dt>${h(k)}</dt><dd>${h(v)}</dd>`).join("")}</dl>
      ${list("New to you", r.new_top || [])}${list("Back in rotation", r.comeback_top || [])}`);
  }

  // 25 Dec 2026 (roadmap 83): the look back at a month, half year or year that just ended, or the year so far in December (lookback.js)
  // What a period is called: 2026, 2026-H2, 2026-12 or all, alone and in a sentence
  function periodName(id) {
    if (id === "all") return "All time";
    const y = id.slice(0, 4);
    if (id.length === 4) return y;
    return id[5] === "H" ? `${id[6] === "1" ? "January to June" : "July to December"} ${y}` : `${new Date(id + "-15T12:00").toLocaleDateString(undefined, { month: "long" })} ${y}`;
  }
  const periodTitle = (p) => (p.id === "all" ? "All your music" : (p.id[5] === "H" ? "" : "Your ") + periodName(p.id) + (p.done ? "" : " so far"));
  function lookCard(l) {
    const c = l && l.card; if (!c) return "";
    const name = periodTitle(c);
    return `<section class="glass rise lbcard" id="hLook" data-period="${h(c.id)}" aria-labelledby="hLookT">
      ${c.story && c.covers.length > 2 ? `<div class="stfan" aria-hidden="true">${c.covers.map((x) => art(x, "lbart")).join("")}</div>` : ""}
      <div class="lbtext"><h2 id="hLookT">${h(name)}${c.done ? " is ready" : ""}</h2><p class="muted">Your top songs and artists, what changed, and the days worth remembering, from ${nf(c.plays)} plays. Only you see it.</p></div>
      <div class="acts">${c.story ? `<button type="button" class="primary" data-story="${h(c.id)}">Play it</button>` : ""}<button type="button" ${c.story ? "" : 'class="primary" '}data-lookback="${h(c.id)}">Look back</button><button type="button" data-lbaway="${h(c.id)}">Not now</button></div></section>`;
  }

  function detailCards(s, look) {
    if (!s || s.error || !s.ready) return "";
    const days = s.days || [];
    const dayLabels = days.map((d) => new Date(d[0] + "T12:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }));
    const perDay = card("hDays", "Plays per day", "last 30 days · as of last night, browser plays included",
      columns("cDays", dayLabels, days.map((d) => d[1]), "plays", [dayLabels[0] || "", dayLabels[15] || "", "today"]), "wide");
    const hrs = s.by_hour || [];
    const perHour = s.week_hours ? card("hHours", "When you listen", "plays by weekday and hour · all time", heatmap(s.week_hours), "wide")
      : hrs.length ? card("hHours", "When you listen", "plays by hour of day · all time",
        columns("cHours", hrs.map((_, i) => String(i).padStart(2, "0") + ":00"), hrs, "plays", ["0h", "6h", "12h", "18h", "23h"])) : "";
    const genres = (s.genres || []).length ? card("hGenres", "Top genres", "plays, all time; × = compared with your library",
      hbars(s.genres, (g) => g.genre, (g) => g.plays, (g) => `${nf(g.plays)}${g.lift ? "  ×" + g.lift : ""}`), !!s.review === !!(s.artists || []).length ? "wide" : "") : "";    // alone in its row it takes all of it
    const arts = (s.artists || []).length ? card("hArtists", "Top artists", "plays, all time",
      `<ol class="ranked">${s.artists.map((a) => `<li><span>${h(a.artist)}</span><span class="muted small">${nf(a.plays)} plays</span></li>`).join("")}</ol>`) : "";
    return `<div class="sect rise"><span class="muted small">Charts updated ${s.age_s != null ? ago(s.age_s) : "nightly"}</span>${look && look.any ? `<button type="button" class="linkbtn" data-lookback="">Look back ${ICON.arrow}</button>` : ""}</div>
      <div class="detail">${perDay}${monthCard(s.review)}${arts}${perHour}${genres}</div>`;
  }

  // You, in groups with a way to jump to each: your numbers first, then the settings (the table in docs/designs/browser-player-79.md)
  const GROUPS = [["listening", "Your listening"], ["picks", "What Sonomill picks for you"], ["elsewhere", "Music you play elsewhere"], ["look", "Appearance"], ["signin", "Sign-in and password"], ["apps", "Your music apps"]];
  const group = (id, body) => {        // a group whose card already says its name doesn't say it twice
    const name = GROUPS.find((g) => g[0] === id)[1], own = ["elsewhere", "look", "apps"].includes(id);
    return `<section class="yougroup" id="you-${id}" aria-label="${name}" tabindex="-1">${own ? "" : `<h2 class="grouph onwall">${name}</h2>`}<div class="yg">${body}</div></section>`;
  };
  function youPage(d) {
    const week = plays() ? weekCard(d.numbers, d.stats) : "";
    return `<nav class="youjump" aria-label="On this page">${GROUPS.map(([id, l]) => `<button type="button" class="chip" data-group="${id}">${l}</button>`).join("")}</nav>
      ${group("listening", week + detailCards(d.stats, d.lookback) + tasteCard(d.taste))}${group("picks", prefsCard(d.prefs))}${group("elsewhere", '<section id="tasteCard"></section><section id="listensCard"></section>')}
      ${group("look", '<section class="glass thick panel rise" id="lookCard"></section>')}${group("signin", '<section id="pwCard"></section>')}${group("apps", '<span id="appsSlot" hidden></span>')}`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-group]"), to = b && q("#you-" + b.dataset.group); if (!to) return;
    to.scrollIntoView({ block: "start", behavior: typeof calm === "function" && calm() ? "instant" : "smooth" }); to.focus({ preventScroll: true });
  });
  function homePage(d) {
    const top = `${window.SonoStory && d.lookback ? window.SonoStory.banner(d.lookback.story) : ""}${useAsk() || videoAsk(d.prefs)}`;                  // one question at a time
    if (plays()) return `${top}${nowPart(d)}${lookCard(d.lookback)}<div id="homeRows">${shelf(d.mixes)}</div>`;             // rows.js takes the place of the one row
    const mini = tryMini(d.discovery);
    return `${top}<div class="hero">${nowPart(d)}${weekCard(d.numbers, d.stats)}</div>${lookCard(d.lookback)}${shelf(d.mixes)}
      <div class="pair${mini ? "" : " alone"}"><article class="glass thick panel rise" aria-labelledby="hReqT"><div class="hhead"><h2 id="hReqT">On the way</h2><span class="muted small" id="hReqMeta"></span><button type="button" class="linkbtn" data-go="find">Find a song ${ICON.arrow}</button></div><div id="hReqBody">${typeof skel === "function" ? skel(2) : ""}</div></article>${mini}</div>`;
  }

  // The listener switched the player on or off: Home, Library and "Your listening" hold other cards then. Everything else on You stays, as
  // somebody may be typing there.
  function renderPlayer(d) {
    const home = q("#homeBody"), lib = q("#libraryBody"), old = q("#you-listening");
    const held = document.activeElement && document.activeElement.dataset.libpart;
    home.innerHTML = homePage(d);
    if (window.SonoRows) window.SonoRows.draw();
    lib.innerHTML = libraryPage(d);
    let mine = null;
    if (old) { const box = document.createElement("template"); box.innerHTML = youPage(d); mine = q("#you-listening", box.content); old.replaceWith(mine); }
    if (window.SonoShell) window.SonoShell.lists(d);
    for (const root of [home, lib, mine]) if (root) { wire(root, d); wireCard(root); }
    if (window.SonoLibrary) window.SonoLibrary.wire(lib, d);
    if (held != null && q(`#library [data-libpart="${held}"]`)) q(`#library [data-libpart="${held}"]`).focus({ preventScroll: true });
    countUp(home);
    topOfLibrary(d);
    requestsCard();
  }

  function render(d) {
    const held = document.activeElement && document.activeElement.dataset.libpart;          // Songs was pressed, and the page is drawn again under it
    const home = q("#homeBody"), lib = q("#libraryBody"), you = q("#youBody"), tryout = q("#tryoutBody"), src = q("#sourcesBody"), picks = q("#startPicks");
    home.innerHTML = homePage(d);
    if (window.SonoRows) window.SonoRows.draw();
    lib.innerHTML = libraryPage(d);
    if (tryout) tryout.innerHTML = discoveryCard(d.discovery) + radarCard(d.radar);
    if (src) src.innerHTML = sourcesCard(d.sources, d);
    if (picks) you.before(picks);                          // its buttons are wired once (app.js): it is moved, never drawn again
    you.innerHTML = youPage(d);
    if (picks && q("#you-picks .yg")) q("#you-picks .yg").append(picks);
    if (window.SonoShell) window.SonoShell.lists(d);
    if (window.SonoLook) window.SonoLook.render(q("#lookCard"));
    if (window.SonoAccount && typeof ME !== "undefined") window.SonoAccount.render(q("#pwCard"), ME);   // 10 Dec 2026: Password card
    if (d.playlist_files && window.SonoPlaylistFile) window.SonoPlaylistFile.render(q("#srcFile"), (r) => { d.sources = r.sources; render(d); });
    if (window.SonoTaste) window.SonoTaste.render(q("#tasteCard"));   // 15 Dec 2026 (item 42a): Music you play elsewhere
    if (window.SonoListens) window.SonoListens.render(q("#listensCard"));   // 23 Dec 2026 (roadmap 81): count YouTube plays
    for (const root of [home, lib, you, tryout, src]) if (root) wire(root, d);
    if (window.SonoLibrary) window.SonoLibrary.wire(lib, d);
    if (held != null && q(`#library [data-libpart="${held}"]`)) q(`#library [data-libpart="${held}"]`).focus({ preventScroll: true });
    wireCard(document);
    countUp(home);
    topOfLibrary(d);
    requestsCard();
    const view = q("#app").dataset.view;
    if (window.replay && !d._replayed) { d._replayed = true; window.replay(q("#" + view)); }
  }

  // 22 Dec 2026 (roadmap 69): the first answer never waits for a slow part; each late one is asked for on its own and only its
  // own cards are drawn again, so nothing somebody is typing or reading on the page is touched.
  function swap(sel, html) {
    const old = q(sel); if (!old) return;
    const box = document.createElement("template"); box.innerHTML = html.trim();
    const el = box.content.firstElementChild; el.classList.remove("rise");
    old.replaceWith(el);
    applySizes(el); wireTips(el); wireCard(el); countUp(el);
  }
  // Songs, Artists and Albums have nothing in them that came late, so they stay as they are
  const lists = (d) => { if (!(window.SonoShelf && window.SonoShelf.now())) swap("#hMixes", listsPanel(d)); topOfLibrary(d); if (window.SonoShell) window.SonoShell.lists(d); if (window.SonoLibrary && q("#libraryBody")) window.SonoLibrary.wire(q("#libraryBody"), d); };
  const REDRAW = {
    now: (d) => swap(".nowcard", nowPart(d)),
    numbers: (d) => swap(".weekcard", weekCard(d.numbers, d.stats)),
    mixes: (d) => { swap(".shelfwrap", shelf(d.mixes)); if (window.SonoRows) window.SonoRows.draw(); lists(d); },
    sources: (d) => {
      lists(d);
      const el = q("#srcBody"); if (el) { el.innerHTML = sourcesBody(d.sources); wireRemove(el, d); }
    },
  };
  function fetchLate(d) {
    const parts = (d.late || []).filter((k) => REDRAW[k]); d.late = [];
    return Promise.all(parts.map(async (k) => {
      const had = d[k];
      let got; try { got = (await call("/api/home?late=" + k))[k]; } catch (e) { got = loading(had) ? { error: e.message } : had; }
      if (d !== DATA || d[k] !== had) return;              // loaded again, or changed on the page, while this was on its way
      d[k] = got || { error: "Unavailable right now." };
      if (JSON.stringify(got) !== JSON.stringify(had)) REDRAW[k](d);      // the copy that was shown was right
    }));
  }

  window.SonoHome = { q, qa, h, nf, pct, call, say, art, coverUrl, columns, hbars, heatmap, applySizes, wireTips, countUp, periodName, periodTitle, data: () => DATA };      // lookback.js and rows.js draw with these
  let DATA = null, at = 0, busy = null;
  window.loadHome = async function (view) {
    const root = q("#homeBody"); if (!root) return;
    if (DATA && Date.now() - at < 60000) return;          // switching between Home, Library and You within a minute reuses the data
    if (!root.dataset.drawn) {
      const wait = typeof skel === "function" ? skel(4) : "";
      for (const id of ["#homeBody", "#youBody", "#tryoutBody", "#sourcesBody"]) { const el = q(id); if (el) el.innerHTML = `<div class="glass thick panel">${wait}</div>`; }
      q("#libraryBody").innerHTML = wait;
    }
    if (busy) return busy;
    busy = (async () => {
      try {
        const d = await call("/api/home");
        if (!d.enabled) { root.innerHTML = "<p class='calm glass thick panel'>The Home page is switched off on this server.</p>"; return; }
        q("#homeHello").innerHTML = `Home<span class="sr"> for ${h(d.name || "")}</span>`;
        DATA = d; at = Date.now(); render(d); root.dataset.drawn = "1"; fetchLate(d);
      } catch (e) { root.innerHTML = `<p class="err glass thick panel">${h(e.message)}</p>`; }
      finally { busy = null; }
    })();
    return busy;
  };
  window.loadHome.redraw = () => { if (DATA) renderPlayer(DATA); };       // the listener switched the player on or off (playing.js)
  // A list that was deleted here (mixes.js) and may still come back with Undo
  window.loadHome.gone = (id, out) => { if (!DATA || !Array.isArray(DATA.mixes)) return; const all = DATA.all || DATA.mixes; DATA.all = out ? all : null; DATA.mixes = out ? all.filter((p) => p.id !== id) : all; render(DATA); };
  window.loadHome.stale = () => { at = 0; };             // the plays that count changed (taste.js): Home asks again when it is opened next
  // app.js may have opened Home before this file finished loading: draw it now in that case
  for (const id of ["#home", "#library", "#you", "#tryout", "#sources", "#find", "#list", "#artist", "#album"]) { const sec = q(id); if (sec && !sec.hidden && typeof ME !== "undefined" && ME && ME.user.listener) { window.loadHome(); break; } }
})();
