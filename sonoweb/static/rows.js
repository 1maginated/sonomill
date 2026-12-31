// rows.js - Home's rows on a page that plays music (31 Dec 2026, roadmap 79e). Fetched with the player (playing.js), so a page that is
// only for the library keeps the Home it has (home.js). Server side: sonoweb/homerows.py; Made for you, Your playlists and Release Radar
// are drawn from what /api/home sent already.
//
// Two kinds of rows. Songs: mixes.js's own rows (<ol class="songs">), so hearts, the menu and what a press plays are the same everywhere: a song
// pressed here plays, and songs like it follow. Play in the row's head plays the row itself, in its order. Things (playlists, artists,
// albums): a press opens the page, the round button plays it. A row can be hidden, and its place in a scrolled row is kept when Home is drawn again.
"use strict";
(() => {
  const H = window.SonoHome, P = window.SonoPlayer, M = window.SonoMixes, L = window.SonoLibrary, { q, qa, h, nf } = H;
  const icon = (n) => window.SonoMenu.icon(n);
  const ORDER = ["jump", "today", "made", "radar", "like1", "stations", "lately", "new", "artists", "again", "albums", "like2", "yours", "top"];
  const whole = (all, of) => P.playList(all, P.setShuffle ? null : 0, of);
  const FRESH = 5 * 60e3, AGAIN = 4000, TRIES = 20, JUMP = 8;
  const el = document.createElement("div"); el.id = "homeRows"; el.className = "hrows";
  let got = null, at = 0, busy = false, bad = "", tries = 0, drawn = "", lists = new Map(), radar = null, radarOf = "";

  // ------------------------------------------------------------------------------------------ one thing in a row
  const songs = (n) => `${nf(n)} ${n === 1 ? "song" : "songs"}`;
  const playButton = (kind, id, name) => `<button type="button" class="hplay" data-hplay="${kind}/${h(id)}" data-name="${h(name)}" tabindex="-1" aria-label="Play ${h(name)}">${icon("play")}</button>`;
  // {type: list | artist | album, id, name, sub, cover}. The keyboard stops once at each: Enter opens the page, and Play is the first button there
  const tile = (t, cls = "htile") => `<li class="${cls} is-${t.type}"><button type="button" class="hopen" data-${t.type === "list" ? "mix" : t.type}="${h(t.id)}" data-name="${h(t.name)}">${L.cover(t.cover)}<span class="what"><b>${h(t.name)}</b>${t.sub ? `<span>${h(t.sub)}</span>` : ""}</span></button>${playButton(t.type, t.id, t.name)}</li>`;
  function named(t, alone) {                                        // a playlist comes as its id: the name is Home's. null = it is gone
    if (t.type === "artist") return Object.assign({ sub: alone ? "" : "Artist" }, t);       // a row of artists only needn't say so twelve times
    if (t.type === "album") return Object.assign({ sub: t.note || t.artist }, t);
    const p = mixes().find((m) => m.id === t.id);
    return p ? { type: "list", id: p.id, name: L.nameOf(p), sub: songs(p.songs), cover: p.cover } : null;
  }
  const names = (all) => all.length < 2 ? all.join("") : all.slice(0, -1).join(", ") + " and " + all[all.length - 1];
  // the artists of a station stand on the ring of Sonomill's mark, like the songs around the cover in the full view
  const station = (s, i) => { const who = names(s.artists.map((a) => a.name)); return `<li><button type="button" class="hstation glass" data-hstation="${i}" aria-label="Play a station of ${h(who)}"><span class="hring n${s.artists.length}" aria-hidden="true">${s.artists.map((a) => L.cover(a.cover)).join("")}<i>${icon("play")}</i></span><b>${h(who)}</b></button></li>`; };

  // ------------------------------------------------------------------------------------------ a row
  const mixes = () => { const d = H.data(); return d && Array.isArray(d.mixes) ? d.mixes : []; };
  const head = (r, on) => `<div class="${on ? "sect" : "hhead"} hrhead"><h2 id="hr-${r.id}">${h(r.title)}</h2><span class="hracts">
      ${r.kind === "songs" ? `<button type="button" class="small-btn" data-hall="${r.id}" aria-label="Play ${h(r.title)}">${icon("play")}<span>Play</span></button>` : ""}
      <button type="button" class="hgo" data-hgo="-1" aria-label="Back in ${h(r.title)}" tabindex="-1" disabled>${icon("back")}</button><button type="button" class="hgo" data-hgo="1" aria-label="On in ${h(r.title)}" tabindex="-1">${icon("next")}</button>
      <button type="button" class="dots" data-hmenu="${r.id}" aria-haspopup="menu" aria-expanded="false" aria-label="More for ${h(r.title)}">${icon("dots")}</button></span></div>`;
  const wall = new Set(["jump", "made", "stations"]);       // these stand on the wallpaper by themselves; the others are cards
  const covers = new Set(["like1", "like2", "again"]);      // songs as pictures; the other rows of songs are lists, so the page isn't one shape
  function section(r) {
    const on = wall.has(r.id), body = r.kind === "songs" ? `<ol class="songs nonum hscroll hsongs${covers.has(r.id) ? " hpics" : ""}">${r.items.map((s, i) => M.row(s, i, s.note || "", "")).join("")}</ol>`
      : r.kind === "stations" ? `<ul class="hscroll hstations">${r.items.map(station).join("")}</ul>`
      : r.id === "jump" ? `<ul class="hjump">${r.items.map((t) => tile(t, "hchip glass")).join("")}</ul>`
      : `<ul class="hscroll htiles${r.id === "made" ? " oncards" : ""}">${r.items.map((t) => tile(t)).join("")}</ul>`;
    return `<section class="hrow${on ? "" : " glass thick panel"}" data-row="${r.id}" aria-labelledby="hr-${r.id}">${head(r, on)}${body}</section>`;
  }
  const listTile = (p) => ({ type: "list", id: p.id, name: L.nameOf(p), sub: songs(p.songs), cover: p.cover });
  function rows() {
    const by = new Map(), all = mixes(), d = H.data() || {};
    for (const r of got ? got.rows : []) {
      const items = r.kind === "songs" || r.kind === "stations" ? r.items : r.items.map((t) => named(t, r.id === "artists")).filter(Boolean).slice(0, r.id === "jump" ? JUMP : 99);
      if (items.length >= (r.id === "stations" ? 2 : 4)) by.set(r.id, Object.assign({}, r, { items }));
    }
    const own = (p) => p.kind === "other" || p.kind === "box" || /^requested$/i.test(p.name), made = all.filter((p) => p.id && !own(p)), yours = all.filter((p) => p.id && own(p));
    if (made.length) by.set("made", { id: "made", title: "Made for you", kind: "lists", items: made.map(listTile) });
    if (yours.length > 2) by.set("yours", { id: "yours", title: "Your playlists", kind: "lists", items: yours.map(listTile) });
    if (radar && radar.length > 3 && d.radar && d.radar.allowed && d.radar.on) by.set("radar", { id: "radar", title: "New from artists you play", kind: "songs", items: radar });
    return by;
  }
  const wait = (n) => `<section class="hrow glass thick panel hwait" aria-busy="true"><span class="sr">Loading</span>${typeof skel === "function" ? skel(n) : ""}</section>`;

  function html() {
    const by = rows(), hidden = got ? got.hidden : [], part = (id) => (by.has(id) && !hidden.includes(id) ? section(by.get(id)) : "");
    const out = [];
    for (const id of ORDER) {
      if (id === "new") continue;
      if (id === "lately") { const two = part("lately") + part("new"); if (two) out.push(`<div class="hpair">${two}</div>`); }
      else if (part(id)) out.push(part(id));
      if (id === "today" && !got && !bad) out.push(wait(4));
    }
    if (bad) out.push(`<div class="calm glass thick panel hbad"><p>${h(bad)}</p><button type="button" data-hretry>Try again</button></div>`);
    const off = hidden.filter((id) => by.has(id));
    if (got && !got.rows.length && !by.size) out.push(`<p class="calm glass thick panel">Play a few songs and this page becomes yours.</p>`);
    if (off.length) out.push(`<p class="hfoot"><button type="button" class="linkbtn onwall" data-hshow>${off.length === 1 ? "Show the hidden row" : `Show ${off.length} hidden rows`}</button></p>`);
    return { words: out.join(""), by };
  }

  const left = new Map();                                    // how far each row was scrolled: taken off the page, an element forgets it
  // Home was drawn again, or an answer came: what is the same stays as it is, scrolled and all
  function draw() {
    const slot = q("#homeBody #homeRows"); if (!slot || !P.get().live) return;
    const next = html(), focus = el.contains(document.activeElement) && mark(document.activeElement);
    if (next.words !== drawn) {
      el.innerHTML = drawn = next.words; lists = next.by;
      for (const ol of qa(".hsongs", el)) { const r = lists.get(ol.closest("[data-row]").dataset.row); ol.songsOf = { id: "row/" + r.id, name: r.title, kind: "library", songs: r.items }; }
    }
    if (slot !== el) slot.replaceWith(el);
    for (const r of qa(".hrow", el)) { const s = q(".hscroll", r); if (s && left.get(r.dataset.row)) s.scrollLeft = left.get(r.dataset.row); if (s) ends(s); }
    if (focus) { const to = q(focus, el); if (to) to.focus({ preventScroll: true }); }
    M.playing(); playing();
    if (Date.now() - at > FRESH) load();
    news();
  }
  // where the keyboard was, in words that still fit after the page was drawn again
  const mark = (b) => ["data-hall", "data-hmenu"].filter((a) => b.hasAttribute(a)).map((a) => `[${a}="${b.getAttribute(a)}"]`)[0] || "";

  async function load() {
    if (busy) return; busy = true;
    try { got = await H.call("/api/home/rows"); at = Date.now(); bad = ""; }
    catch (e) { bad = got ? "" : e.message; at = Date.now(); }
    busy = false; draw();
    if (got && got.loading && tries++ < TRIES) setTimeout(() => { at = 0; if (el.isConnected) load(); }, AGAIN); else tries = 0;
  }
  // Release Radar is a playlist like any other: its songs come from there, once
  async function news() {
    const d = H.data(), p = d && d.radar && d.radar.on && mixes().find((m) => /^release radar$/i.test(m.name)); if (!p || radarOf === p.id + p.at) return;
    radarOf = p.id + p.at;
    try { radar = (await M.call("/api/playlists/tracks?id=" + encodeURIComponent(p.id))).songs.slice(0, 24); draw(); } catch (e) { /* it is still among the mixes */ }
  }

  // ------------------------------------------------------------------------------------------ playing
  // what plays from here: the round button of that playlist, artist or album says Pause, and the station's card is lit
  const ofTile = (b) => { const i = b.dataset.hplay.indexOf("/"), kind = b.dataset.hplay.slice(0, i), id = b.dataset.hplay.slice(i + 1); return kind === "list" ? id : kind + "/" + id; };
  function playing() {
    const st = P.get(), of = st.now && st.of ? st.of.id : "", start = st.start && st.start.artists ? st.start.artists.join("\n") : "";
    for (const b of qa("[data-hplay]", el)) {
      const on = ofTile(b) === of, words = `${on && st.playing ? "Pause" : "Play"} ${b.dataset.name}`;
      b.closest("li").toggleAttribute("data-on", on);
      if (b.getAttribute("aria-label") !== words) { b.setAttribute("aria-label", words); b.innerHTML = icon(on && st.playing ? "pause" : "play"); }
    }
    for (const b of qa("[data-hstation]", el)) b.toggleAttribute("data-on", !!start && who(b).join("\n") === start);
    for (const b of qa("[data-hall]", el)) { const on = of === "row/" + b.dataset.hall && st.playing, words = on ? "Pause" : "Play"; if (q("span", b).textContent !== words) b.innerHTML = `${icon(on ? "pause" : "play")}<span>${words}</span>`; }
  }
  const who = (b) => { const r = lists.get("stations"); return r ? r.items[+b.dataset.hstation].artists.map((a) => a.name) : []; };
  async function playThing(b) {
    const id = ofTile(b), st = P.get(), name = b.dataset.name;
    if (st.now && st.of && st.of.id === id) return P.toggle();
    if (!st.playing) P._audio.load();                          // touched by this press, so it may sound when the songs have come
    b.disabled = true;
    const [kind, one] = id.includes("/") ? id.split("/") : ["", id];
    try {
      const d = await M.call((kind ? `/api/library/${kind}?id=` : "/api/playlists/tracks?id=") + encodeURIComponent(one));
      if (d.songs && d.songs.length) whole(d.songs, { id, name }); else H.say(`There are no songs in ${name} right now.`);
    } catch (e) { H.say(e.message); }
    b.disabled = false;
  }
  function playRow(id) {
    const r = lists.get(id), st = P.get(), of = "row/" + id; if (!r) return;
    if (st.now && st.of && st.of.id === of) P.toggle(); else whole(r.items, { id: of, name: r.title });
  }

  // ------------------------------------------------------------------------------------------ hiding a row, and going along one
  async function hide(ids) {
    const was = got.hidden; got.hidden = ids; draw();
    try { got.hidden = (await H.call("/api/home/rows", { hidden: ids })).hidden; } catch (e) { got.hidden = was; draw(); H.say(e.message); }
  }
  function menu(b) {
    const r = lists.get(b.dataset.hmenu); if (!r || !got) return;
    const items = r.kind === "songs" ? [{ icon: "play", label: "Play all", run: () => playRow(r.id) }, ...(P.setShuffle ? [{ icon: "shuffle", label: "Shuffle", run: () => { P.setShuffle(true); whole(r.items, { id: "row/" + r.id, name: r.title }); } }] : []), null] : [];
    if (r.kind === "lists") items.push({ icon: "words", label: "All playlists and mixes", run: () => show("library") }, null);
    items.push({ icon: "out", label: "Hide this row", run: () => {
      hide(got.hidden.concat(r.id));
      const to = q("[data-hshow]", el); if (to) to.focus({ preventScroll: true });
      if (typeof undoable === "function") undoable(`${r.title} is off your Home.`, () => {}, () => hide(got.hidden.filter((x) => x !== r.id)));
    } });
    window.SonoMenu.open(b, { title: r.title, sub: "", items });
  }
  function ends(s) {
    const bs = qa("[data-hgo]", s.closest(".hrow")); if (bs.length < 2) return;
    const room = s.scrollWidth - s.clientWidth;
    bs[0].disabled = s.scrollLeft < 8; bs[1].disabled = s.scrollLeft > room - 8;
    s.closest(".hrow").toggleAttribute("data-fits", room < 8);
  }
  el.addEventListener("scroll", (e) => { if (e.target.classList && e.target.classList.contains("hscroll") && el.isConnected) { left.set(e.target.closest(".hrow").dataset.row, e.target.scrollLeft); ends(e.target); } }, { capture: true, passive: true });
  addEventListener("resize", () => { if (el.isConnected) qa(".hscroll", el).forEach(ends); }, { passive: true });
  el.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
    if (d.hplay) playThing(b);
    else if (d.hall) playRow(d.hall);
    else if (d.hstation != null) { if (b.hasAttribute("data-on") && P.get().now) P.toggle(); else { const a = who(b); P.playStation({ artists: a, label: names(a) }); } }
    else if (d.hgo) { const s = q(".hscroll", b.closest(".hrow")); s.scrollBy({ left: d.hgo * s.clientWidth * .85, behavior: typeof calm === "function" && calm() ? "instant" : "smooth" }); }
    else if (d.hmenu) menu(b);
    else if (d.hshow != null) hide([]);
    else if (d.hretry != null) { bad = ""; draw(); load(); }
  });

  // ------------------------------------------------------------------------------------------ what was started, for Jump back in and Your top mixes
  let last = "";
  P.on((what) => {
    if (what === "start") { const of = P.get().of; last = of ? of.id : ""; draw(); return; }        // brought back after a reload: that isn't a new start
    if (what === "stop") { el.remove(); return; }
    if (what === "song" || what === "state") playing();
    if (what !== "song") return;
    const of = P.get().of, id = of ? of.id : "";
    if (id === last) return;
    last = id;
    if (/^[\w-]+$|^(artist|album)\/[\w-]+$/.test(id)) H.call("/api/home/rows", { played: id }).then(() => { at = 0; }).catch(() => {});
  });
  // Home is opened again: what was started meanwhile comes to the front then, not under the pointer of somebody looking at it
  const app = document.getElementById("app");
  new MutationObserver(() => { if (app.dataset.view === "home" && el.isConnected && P.get().live && Date.now() - at > FRESH) load(); }).observe(app, { attributes: true, attributeFilter: ["data-view"] });
  window.SonoRows = { draw, _html: html, _set: (g) => { got = g; } };
})();
