// mixes.js - a list's own page, #/list/<id> (30 Dec 2026, roadmap 79; before that a small window, 14 Dec 2026, roadmap item 28a).
// Server side: sonoweb/playlistweb.py. Anything with data-mix="<playlist id>" opens it: the songs with a heart and a menu each, "Keep a
// copy" (a playlist of your own that Sonomill's next run won't replace) and, where Navidrome shares this page's host name, a way to
// open the list there. On Sonomill's own mixes, "More like this" / "Less like this" steer the next mixes (item 28b,
// sonoweb/mixfeedback.py), and "Refresh now" asks for a new draw of a Daily mix today (item 28c, mixrefresh.py). On a playlist of
// your own a song can be taken out. Everything runs with your own login.
// The rows of songs are drawn here for Library's songs, artists and albums too (shelf.js): <ol class="songs">, whose songsOf says what list it is.
// With the player on (playing.js), a song pressed plays, and the rest of the list after it. html[data-plays] shows what only makes sense then.
"use strict";
(() => {
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));
  const e2 = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : undefined);
  // keepalive lets a song taken out as the page closes still reach the server
  async function call(path, body, keepalive = false) {
    const opt = body === undefined ? {} : { method: "POST", keepalive, headers: { "Content-Type": "application/json", "X-Sonomill": "1" },
                                            body: JSON.stringify(body) };
    const r = await fetch(url(path), Object.assign({ credentials: "same-origin" }, opt));
    let d = {};
    try { d = await r.json(); } catch (x) { /* empty */ }
    // the sign-in is over: the form, as everywhere else on the page. The address stays, so the same list opens after it
    if (r.status === 401 && typeof show === "function") { if (window.SonoDevices && ME) window.SonoDevices.offer(ME.keep_days); show("login"); }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }
  const $l = (sel, root = document) => root.querySelector(sel);
  const body = () => document.getElementById("listBody");
  const L = () => window.SonoLibrary, icon = (n) => window.SonoMenu.icon(n);
  const mmss = (s) => (s > 0 ? Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0") : "");
  function long(s) {
    const m = Math.round(s / 60); if (m < 1) return "";
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
  }

  // Navidrome sits at the root of the same host when this page is published under a sub-path behind a proxy
  // (web.base_path "/sonomill", the default). Served straight from its own port, or at "/", there's no safe guess.
  function navidromeLink(id) {
    const base = typeof BASE === "string" ? BASE : "/";
    if (base === "/" || location.port) return "";
    return `${location.origin}/app/#/playlist/${encodeURIComponent(id)}/show`;
  }

  // The last time it was played in one of the listener's music apps. No date from Navidrome says nothing about other places, so nothing is said.
  function lastPlayed(iso, now = new Date()) {
    const t = new Date(iso); if (!iso || isNaN(t)) return "";
    if ((now - t) / 864e5 < 28) { const w = L().when(iso, now); return "Played " + w.charAt(0).toLowerCase() + w.slice(1); }
    return "Not since " + t.toLocaleDateString(undefined, Object.assign({ month: "long" }, t.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }));
  }
  function about(m) {
    const n = m.songs.length, len = long(m.songs.reduce((t, s) => t + (s.duration || 0), 0));
    const who = m.kind === "other" || m.kind === "box" || /^(requested|new for you)$/i.test(m.name) ? "Your playlist" : "A mix by Sonomill";
    // a very long list isn't sent whole (playlistweb.MAX_SONGS), and the page says so
    if (m.total > n) return `${who}. The first ${L().songs(n)} of ${m.total.toLocaleString()}.`;
    return `${who}. ${L().songs(n)}${len ? `, ${len}` : ""}.${m.kind === "daily" ? " New songs every morning." : ""}`;
  }

  let NOW = null, asked = 0;                       // the list on the page, and the last one asked for
  const top = (name, sub, cover, acts) => `<div class="glass thick panel listpage rise">
      <button type="button" class="linkbtn backbtn" data-listback>${icon("back")}Library</button>
      <div class="listtop">${L().cover(cover, "listart")}<div class="listname"><h1 class="ptitle" id="listTitle" tabindex="-1">${e2(name)}</h1><p class="muted">${sub}</p>${acts}</div></div>`;

  async function load(id, name) {
    const el = body(), mark = ++asked; if (!el || !L()) return;
    NOW = null;
    el.innerHTML = top(name || "Playlist", "Loading the songs...", null, "") + `${typeof skel === "function" ? skel(6) : ""}</div>`;
    focusTitle();
    let m;
    try { m = await call("/api/playlists/tracks?id=" + encodeURIComponent(id)); }
    catch (x) {
      if (mark !== asked) return;
      el.innerHTML = top(name || "Playlist", "", null, "") + `<p class="err" role="alert">${e2(x.message)}</p><div class="row"><button type="button" data-again>Try again</button></div></div>`;
      $l("[data-again]", el).addEventListener("click", () => load(id, name));
      focusTitle(); return;
    }
    if (mark !== asked) return;
    m.songs = m.songs || [];
    NOW = m; draw(m);
  }
  function focusTitle() { const t = $l("#listTitle"); if (t) t.focus({ preventScroll: true }); }

  function draw(m) {
    const el = body(), mix = m.kind !== "other" && m.kind !== "box", nav = navidromeLink(m.id);
    const acts = `<div class="row listacts">
        <button type="button" class="primary playonly" data-playlist${m.songs.length ? "" : " disabled"}>${icon("play")}<span>Play</span></button>
        <button type="button" class="dots playonly" data-shuffle${m.songs.length ? "" : " disabled"} aria-label="Shuffle" title="Shuffle">${icon("shuffle")}</button>
        <button type="button" data-keep aria-expanded="false" aria-controls="mixKeep"${m.songs.length ? "" : " disabled"}>${icon("copy")}Keep a copy</button>
        ${m.refresh ? `<button type="button" data-refresh ${m.refresh.pending || !m.refresh.left ? "disabled" : ""}>${icon("again")}<span>${m.refresh.pending ? "Refreshing..." : "Refresh now"}</span></button>` : ""}
        ${mix ? `<div class="seg listvote" role="group" aria-label="Steer your next mixes">
          <button type="button" data-vote="more" aria-pressed="${m.vote === "more"}">More like this</button>
          <button type="button" data-vote="less" aria-pressed="${m.vote === "less"}">Less like this</button></div>` : ""}
        ${nav ? `<a class="as-btn wideonly" href="${e2(nav)}" target="_blank" rel="noopener">Open in Navidrome</a>` : ""}
        ${mix || nav || m.kind === "box" ? `<button type="button" class="dots${m.kind === "box" ? "" : " phoneonly"}" data-listmenu aria-haspopup="menu" aria-expanded="false" aria-label="More for ${e2(L().nameOf(m))}">${icon("dots")}</button>` : ""}</div>`;
    el.innerHTML = top(L().nameOf(m), e2(about(m)), m.cover, acts) + `
      ${m.refresh ? `<p class="muted small" data-refresh-note>${e2(refreshNote(m.refresh))}</p>` : ""}
      ${m.synced && m.kind === "other" ? `<p class="muted small">This list follows a playlist somewhere else. Take a song out there and it leaves here too.</p>` : ""}
      <form id="mixKeep" class="mixkeep" hidden>
        <label>Name of your copy <input name="name" maxlength="60" autocomplete="off" required value="${e2(m.copy_name)}"></label>
        <p class="muted small">${mix ? "Sonomill rebuilds this mix on its next run. Your copy is a playlist of your own, so it stays as it is." : "The copy is a playlist of its own. Changes here don't change it."}</p>
        <div class="row end"><button class="primary" type="submit">Save my copy</button></div>
        <p class="err" role="alert"></p>
      </form>
      <div id="listSongs">${songList(m)}</div></div>`;
    wireKeep(el, m);
    if (mix) wireVote(el, m);
    wireRefresh(el, m);
    own(el, m); playing();
    focusTitle();
    if (window.replay) window.replay(el);
  }
  function songList(m) {
    if (!m.songs.length) return `<p class="calm">${m.kind === "other" || m.kind === "box" ? "No songs in here yet. Press Add to on a song and pick this playlist." : "This mix is empty right now. It fills again on Sonomill's next run."}</p>`;
    return `<ol class="songs">${m.songs.map((s, i) => songRow(s, i)).join("")}</ol>`;
  }
  // fact: the quiet words in the middle; n: the number in front, "" for none
  function songRow(s, i, fact = lastPlayed(s.played), n = i + 1) {
    return `<li data-menu data-at="${i}"${s.out ? " hidden" : ""} data-song="${e2(s.id)}">
        <button type="button" class="srow playonly" data-playsong aria-label="${e2(playWords(s))}"></button>
        <span class="snum" aria-hidden="true">${n}</span><span class="sart">${L().cover(s.cover)}<span class="smark" aria-hidden="true">${icon("play")}${icon("pause")}</span></span>
        <span class="what"><b>${e2(s.title)}</b><span>${e2(s.artist)}</span></span>
        <span class="splayed">${e2(fact)}</span><span class="stime">${mmss(s.duration)}</span>
        <button type="button" class="heart" aria-pressed="${!!s.loved}" aria-label="Love ${e2(s.title)}">${icon("heart")}</button>
        <button type="button" class="dots" aria-haspopup="menu" aria-expanded="false" aria-label="More for ${e2(s.title)}">${icon("dots")}</button></li>`;
  }
  // The list a row or a page's button belongs to: {id, name, kind, songs}. It hangs on the <ol>, so rows that are kept or moved keep it
  const own = (root, m) => { const ol = $l(".songs", root); if (ol) ol.songsOf = m; };
  const listOf = (node) => { const ol = node.closest(".songs") || $l(".songs", node.closest(".listpage") || document); return ol && ol.songsOf; };

  // ------------------------------------------------------------------------------------------ playing it (player.js)
  const player = () => { const p = window.SonoPlayer; return p && p.get().live ? p : null; };
  const playWords = (s, on) => `${on ? "Pause" : "Play"} ${s.title}${s.artist ? " by " + s.artist : ""}`;
  // is it this list that plays? Songs in Library is no playlist: whatever plays, plays from there
  const here = (st, m) => !!(st && st.now && (m.kind === "library" || (st.of && st.of.id === m.id)));
  // at: the song that was pressed, null = the whole list. mixed: in any order. A press on what plays from here pauses it
  function play(m, at, mixed) {
    if (!m || !window.SonoPlaying) return;
    window.SonoPlaying.press(() => {
      const p = player(), st = p && p.get(); if (!p) return;
      if (mixed) p.setShuffle(true);
      else if (here(st, m) && (at == null || m.songs[at].id === st.now.id)) return p.toggle();
      if (m.kind === "library" && at != null) return p.play(m.songs[at]);              // one song: what comes after it is picked for the listener
      const songs = m.songs.filter((s) => !s.out), i = at == null ? null : songs.indexOf(m.songs[at]);
      if (!songs[i || 0]) return;
      const mark = p.playList(songs, i, { id: m.id, name: L().nameOf(m) });
      if (m.rest) m.rest((more) => p.listMore(mark, more));          // Songs in Library: the page holds only the rows it has shown
    });
  }
  // playerview.js, when another song plays, or it stopped or went on: the row that sounds, and the button on top
  function playing() {
    document.querySelectorAll(".songs").forEach((ol) => { if (ol.songsOf) mark1(ol, ol.songsOf); });
  }
  function mark1(ol, m) {
    const el = ol.closest(".listpage") || ol;
    const p = player(), st = p && p.get(), on = here(st, m), now = st && st.now ? st.now.id : "";
    const mark = (li, yes, sound) => {
      const s = m.songs[+li.dataset.at], b = $l("[data-playsong]", li);
      li.toggleAttribute("data-on", yes); li.toggleAttribute("data-sound", sound);
      if (s && b) b.setAttribute("aria-label", playWords(s, sound));
    };
    ol.querySelectorAll("[data-on]").forEach((li) => { if (li.dataset.song !== now) mark(li, false, false); });
    if (now) ol.querySelectorAll(`[data-song="${CSS.escape(now)}"]`).forEach((li) => mark(li, true, on && st.playing));
    const b = $l("[data-playlist]", el), k = $l("[data-keep]", el), words = on && st.playing ? "Pause" : "Play";
    if (k) k.classList.toggle("primary", !p);
    if (b && $l("span", b).textContent !== words) b.innerHTML = `${icon(words.toLowerCase())}<span>${words}</span>`;
  }

  // ------------------------------------------------------------------------------------------ a song: heart, menu, out of the list
  async function love(s, li) {
    const b = $l(".heart", li);
    const show1 = (yes) => { s.loved = yes; if (b) b.setAttribute("aria-pressed", String(yes)); if (window.SonoShelf) window.SonoShelf.loved(s.id, yes); };
    // at once; the server hears the last press, one at a time, and a "no" goes back to what it has
    s.loved = !!s.loved;
    if (!s.sending) s.sent = s.loved;
    show1(!s.loved);
    if (s.sending) return;
    s.sending = true;
    try { while (s.loved !== s.sent) { const on = s.loved; await call("/api/home/love", { id: s.id, on }); s.sent = on; } }
    catch (x) { show1(s.sent); say(x.message); }
    finally { s.sending = false; }
  }
  function takeOut(m, s, at) {
    const paint = (out) => { s.out = out; if (NOW !== m) return; const li = $l(`#listSongs [data-at="${at}"]`); if (li) li.hidden = out; count(m); return li; };
    // where it stands now: songs before it that are already out don't count any more
    const send = async () => {
      const place = m.songs.slice(0, at).filter((x) => !x.gone).length;
      s.gone = true;
      try { await call("/api/playlists/takeout", { playlist: m.id, song: s.id, at: place }, true); if (window.SonoAddTo) window.SonoAddTo.forget(); if (window.loadHome) window.loadHome.stale(); }
      catch (x) { s.gone = false; paint(false); say(x.message); }
    };
    const li = paint(true);
    const next = li && (nextShown(li, "nextElementSibling") || nextShown(li, "previousElementSibling"));
    if (next) $l(".dots", next).focus({ preventScroll: true }); else focusTitle();
    if (typeof undoable !== "function") { send(); return; }
    undoable(`${s.title} is out of ${L().nameOf(m)}`, send, () => { const back = paint(false); if (back) $l(".dots", back).focus({ preventScroll: true }); });
  }
  function nextShown(li, dir) { let x = li[dir]; while (x && x.hidden) x = x[dir]; return x; }
  function count(m) {
    const p = $l("#listBody .listname p"), left = m.songs.filter((x) => !x.out);
    if (p) p.textContent = about(Object.assign({}, m, { songs: left, total: m.total - (m.songs.length - left.length) }));
  }

  function songMenu(li) {
    const m = listOf(li), at = +li.dataset.at, s = m && m.songs[at]; if (!s) return null;
    const p = player(), items = p ? [{ icon: "play", label: "Play", run: () => { const st = p.get(); if (here(st, m) && st.now.id === s.id && st.playing) return; play(m, at); } },
      { icon: "after", label: "Play next", run: () => { const first = !p.get().now; p.playNext({ id: s.id, title: s.title, artist: s.artist, duration: s.duration, cover: s.cover }); if (!first) say(`${s.title} plays next.`); } }] : [];
    items.push({ icon: "add", label: "Add to a playlist", run: () => window.SonoAddTo.open(s.id, s.title + (s.artist ? " - " + s.artist : ""), $l(".dots", li)) },
      { icon: "heart", label: s.loved ? "Take the heart away" : "Love", run: () => love(s, li) });
    if (p) items.push({ icon: "orbit", label: "Start a station from this", run: () => p.playStation({ song: s.id, label: s.title }, s) });
    const who = (s.people || []).slice(0, 3).filter((a) => m.id !== "artist/" + a.id), album = s.album_id && m.id !== "album/" + s.album_id;
    if (who.length || album || s.artist) items.push(null);
    for (const a of who) items.push({ icon: "person", label: `Go to ${a.name}`, run: () => show("artist", { id: a.id, name: a.name }) });
    if (album) items.push({ icon: "disc", label: "Go to the album", run: () => show("album", { id: s.album_id, name: s.album }) });
    if (!(s.people || []).length && s.artist) items.push({ icon: "person", label: `Find more by ${s.artist}`, run: () => findMore(s.artist) });
    if (m.editable) items.push(null, { icon: "out", label: "Take out of this list", run: () => takeOut(m, s, at) });
    return { title: s.title, sub: s.artist, cover: s.cover ? url("/api/cover/") + encodeURIComponent(s.cover) : "", items };
  }
  function findMore(words) {
    if (typeof show !== "function") return;
    show("find", { focus: false }); const i = document.getElementById("q"); i.value = words; if (typeof runSearch === "function") runSearch(words, true);
  }
  // a phone's row of buttons has no room for these; on a computer they stand beside the others
  function listMenu(opener) {
    const m = NOW; if (!m) return;
    const nav = navidromeLink(m.id), mix = m.kind !== "other" && m.kind !== "box", items = [];
    if (mix) for (const v of ["more", "less"]) items.push({ icon: v, label: v === "more" ? "More like this" : "Less like this", on: m.vote === v, run: () => vote(m, v) });
    const r = $l("[data-refresh]", body());
    if (m.refresh && r && !r.disabled) items.push(null, { icon: "again", label: "Refresh now", run: () => r.click() });
    if (nav) items.push(null, { icon: "link", label: "Open in Navidrome", run: () => window.open(nav, "_blank", "noopener") });
    if (m.kind === "box" && window.SonoBox) items.push(null, { icon: "bin", label: "Delete this playlist", run: () => binned(m) });
    window.SonoMenu.open(opener, { title: L().nameOf(m), sub: about(m), cover: m.cover ? url("/api/cover/") + encodeURIComponent(m.cover) : "", items });
  }

  // A list made with Describe a playlist. It goes when Undo has gone; meanwhile Library doesn't show it
  function binned(m) {
    const name = L().nameOf(m), home = window.loadHome;
    const send = async () => { try { await window.SonoBox.remove(m.id); if (home) home.stale(); } catch (x) { say(x.message); if (home) home.gone(m.id, false); } };
    if (home) home.gone(m.id, true);
    goBack("library");
    if (typeof undoable === "function") undoable(`Deleted ${name}`, send, () => { if (home) home.gone(m.id, false); }); else send();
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
        f.hidden = true; toggle.setAttribute("aria-expanded", "false"); toggle.focus(); say(r.message);
        if (window.loadHome) window.loadHome.stale();         // and in Library
      } catch (x) { err.textContent = x.message; }
      finally { btn.disabled = false; }
    });
  }

  // 28b: one vote per mix; choosing the pressed one again takes the vote back
  async function vote(m, v) {
    const bs = [...body().querySelectorAll("[data-vote]")];
    bs.forEach((x) => { x.disabled = true; });
    try {
      const r = await call("/api/playlists/feedback", { playlist: m.id, vote: m.vote === v ? "none" : v });
      m.vote = r.vote || "";
      bs.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.vote === m.vote)));
      say(r.message);
    } catch (x) { say(x.message); }
    finally { bs.forEach((x) => { x.disabled = false; }); }
  }
  function wireVote(d, m) { d.querySelectorAll("[data-vote]").forEach((b) => b.addEventListener("click", () => vote(m, b.dataset.vote))); }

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
        b.querySelector("span").textContent = "Refreshing...";
        say(r.message);
      } catch (x) { b.disabled = false; say(x.message); }
      if (note) note.textContent = refreshNote(m.refresh);
    });
  }

  document.addEventListener("click", (ev) => {
    const b = ev.target.closest && ev.target.closest("button"); if (!b) return;
    if (b.hasAttribute("data-mix")) { ev.preventDefault(); show("list", { id: b.dataset.mix, name: b.dataset.name || "" }); }
    else if (b.hasAttribute("data-listback")) { if (typeof goBack === "function") goBack("library"); }
    else if (b.hasAttribute("data-listmenu")) listMenu(b);
    else if (b.hasAttribute("data-playlist")) play(listOf(b), null);
    else if (b.hasAttribute("data-shuffle")) play(b.dataset.shuffle ? $l(b.dataset.shuffle, document).songsOf : listOf(b), null, true);
    else if (b.hasAttribute("data-playsong")) play(listOf(b), +b.closest("[data-at]").dataset.at);
    else if (b.classList.contains("heart")) { const li = b.closest("[data-at]"); const m = li && listOf(li); if (m) love(m.songs[+li.dataset.at], li); }
  });
  for (const root of ["listBody", "library", "artist", "album", "home"].map((id) => document.getElementById(id))) {
    if (!root) continue;
    window.SonoMenu.rows(root, songMenu);
    // Without the player a row has no button, so the keyboard isn't led past 2,000 of them, but a press still says how to play here
    root.addEventListener("click", (ev) => {
      const li = !player() && !ev.target.closest("button, a") && ev.target.closest(".songs [data-at]");
      if (li && !String(getSelection())) play(listOf(li), +li.dataset.at);
    });
    // the arrows go from song to song, on whatever button of the row the keyboard is
    root.addEventListener("keydown", (ev) => {
      const dir = { ArrowDown: "nextElementSibling", ArrowUp: "previousElementSibling" }[ev.key], b = ev.target.closest(".songs button"); if (!dir || !b) return;
      const li = nextShown(b.closest("li"), dir), to = li && $l("." + b.classList[0], li); ev.preventDefault();
      if (to) { to.focus({ preventScroll: true }); li.scrollIntoView({ block: "nearest" }); }
    });
  }
  window.SonoMixes = { load, playing, row: songRow, own, call, findMore, long, _call: call, _lastPlayed: lastPlayed, _long: long, _songs: songList, _about: about };
  // app.js may have opened a list from the address before this file was there
  const sec = document.getElementById("list");
  if (sec && !sec.hidden && typeof AT === "string" && AT) load(AT);
})();
