// shelf.js - Songs, Artists and Albums in Library, and the page of one artist and of one album (30 Dec 2026, roadmap 79).
// Server side: sonoweb/shelf.py. library.js draws the head of Library, with the four parts and the order; the part that is open is an
// element of its own here, so it stays as it was, scrolled and all, when home.js draws the page around it again. More rows arrive as
// the end comes near. A row of songs, its menu and what a press on it plays are mixes.js; a song in a tile's place opens a page.
"use strict";
(() => {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const L = () => window.SonoLibrary, M = () => window.SonoMixes, icon = (n) => window.SonoMenu.icon(n), nf = (n) => Number(n || 0).toLocaleString();
  const count = (n, one, many) => `${nf(n)} ${n === 1 ? one : many}`;
  const songs = (n) => count(n, "song", "songs");
  const OLD = 5 * 60e3;                                     // a part that was read longer ago is read again when it is opened anew

  // ------------------------------------------------------------------------------------------ the parts of Library
  const PARTS = {
    songs: { title: "Songs", count: songs, none: "No songs yet. Press Add music to ask for one, or to bring in a playlist.", orders: [["new", "Newest first"], ["name", "By name"], ["artist", "By artist"], ["plays", "Most played"]] },
    artists: { title: "Artists", count: (n) => count(n, "artist", "artists"), none: "No artists yet. They appear with your first songs.", orders: [["name", "By name"], ["songs", "Most songs"], ["plays", "Most played"]] },
    albums: { title: "Albums", count: (n) => count(n, "album", "albums"), none: "No albums yet. Songs that belong to one show up here.", orders: [["new", "Newest first"], ["name", "By name"], ["artist", "By artist"]] },
  };
  let open = "";                                            // the part on the page, "" = Lists
  const state = new Map();                                  // part: {el, how, items, total, at, busy}
  const key = (part) => `sono.${part}.` + (typeof ME !== "undefined" && ME ? ME.user.username : "");
  function order(part) {
    const all = PARTS[part].orders;
    try { const v = localStorage.getItem(key(part)); if (all.some(([k]) => k === v)) return v; } catch (e) { /* the first one */ }
    return all[0][0];
  }

  const added = (s) => { const w = L().when(s.added); return w ? "Added " + (/^(Today|Yesterday|Last)/.test(w) ? w.toLowerCase() : w) : ""; };
  const tile = (what, a, sub) => `<li><button type="button" class="shtile" data-${what}="${h(a.id)}" data-name="${h(a.name)}">${L().cover(a.cover)}<span class="what"><b>${h(a.name)}</b><span>${h(sub)}</span></span></button></li>`;
  const artistTile = (a) => tile("artist", a, songs(a.songs)), albumTile = (a) => tile("album", a, a.artist);
  const drawn = (part, items, from, how) => (part === "songs" ? items.map((s, i) => M().row(s, from + i, how === "new" ? added(s) : s.album, "")).join("") : items.map(part === "artists" ? artistTile : albumTile).join(""));
  const box = (part) => (part === "songs" ? '<ol class="songs nonum"></ol>' : `<ul class="shtiles${part === "artists" ? " round" : ""}"></ul>`);

  // the end of the list comes near: the next page. The button is there for whoever gets to it first
  const near = window.IntersectionObserver ? new IntersectionObserver((all) => { for (const e of all) if (e.isIntersecting) more(e.target.closest("[data-part]").dataset.part); }, { rootMargin: "900px" }) : null;
  const waiting = () => (typeof skel === "function" ? skel(6) : "");

  function fresh(part) {
    const el = document.createElement("div"); el.dataset.part = part; el.className = "shpart";
    const s = { el, how: order(part), items: [], total: null, at: Date.now(), busy: false };
    state.set(part, s); return s;
  }
  async function more(part) {
    const s = state.get(part); if (!s || s.busy || (s.total != null && s.from >= s.total)) return;
    s.busy = true;
    const first = s.total == null, from = s.from || 0; let d;
    if (first) s.el.innerHTML = waiting();
    try { d = await M().call(`/api/library/${part}?sort=${s.how}&from=${from}`); }
    catch (e) {
      if (state.get(part) !== s) return;
      s.busy = false; s.el.querySelectorAll(".shmore, .shbad").forEach((x) => x.remove());
      if (first) s.el.innerHTML = "";
      s.el.insertAdjacentHTML("beforeend", `<div class="shbad"><p class="err" role="alert">${h(e.message)}</p><button type="button" data-shmore>Try again</button></div>`);
      return;
    }
    if (state.get(part) !== s) return;                          // another order was picked meanwhile
    s.busy = false;
    if (first) s.el.innerHTML = d.total ? box(part) : `<p class="calm">${h(PARTS[part].none)}</p>`;
    s.el.querySelectorAll(".shmore, .shbad").forEach((x) => x.remove());
    // the library may have been read again between two pages: nothing is shown twice
    const have = new Set(s.items.map((x) => x.id)), got = d[part].filter((x) => !have.has(x.id)), list = s.el.firstElementChild;
    s.total = d.total; s.from = from + d[part].length;
    if (!d[part].length) s.total = s.from;                  // the library became smaller meanwhile
    if (got.length) list.insertAdjacentHTML("beforeend", drawn(part, got, s.items.length, s.how));
    s.items.push(...got);
    if (part === "songs" && first && d.total) { list.songsOf = { id: "library/songs", name: "your library", kind: "library", songs: s.items, rest: (to) => rest(s, to) }; }
    if (part === "songs") M().playing();
    if (s.from < s.total) { s.el.insertAdjacentHTML("beforeend", `<div class="shmore"><button type="button" data-shmore>Show more</button></div>`); if (near) near.observe(s.el.querySelector(".shmore")); }
    head();
  }

  // Shuffle all was pressed in Songs: the player gets the rest of the library too. to() says no when it plays something else by now
  const MOST = 5000;                                        // songs in the queue
  async function rest(s, to) {
    const have = new Set(s.items.map((x) => x.id));         // what the player has already; the page may show more rows meanwhile
    try {
      for (let at = s.from; at < s.total && at < MOST;) {
        const d = await M().call(`/api/library/songs?sort=${s.how}&from=${at}&all=1`);
        if (!d.songs.length || !to(d.songs.filter((x) => !have.has(x.id)))) return;
        at += d.songs.length;
      }
    } catch (e) { /* what is there plays; the next press asks again */ }
  }
  // a heart given or taken on one page shows on the others that are kept
  function loved(id, on) {
    const songs = state.get("songs"); for (const x of [...(songs ? songs.items : []), ...[...KEPT.values()].flatMap((k) => k.d.songs)]) if (x.id === id) x.loved = on;
    if (songs) songs.el.querySelectorAll(`[data-song="${CSS.escape(id)}"] .heart`).forEach((b) => b.setAttribute("aria-pressed", String(on)));
  }

  // what stands above the part: how many there are
  function head() {
    const n = document.getElementById("lCount"), s = state.get(open);
    if (n && open) n.textContent = s && s.total != null ? PARTS[open].count(s.total) : "";
  }
  // library.js has drawn the head for the part that is open: its rows go under it
  function mount(root) {
    const to = root && root.querySelector("#lBody"); if (!to || !open) return;
    const s = state.get(open) || fresh(open);
    if (s.el.parentNode !== to) to.replaceChildren(s.el);
    if (s.total == null && !s.busy && !s.el.firstChild) more(open);
    head();
  }
  // app.js, when Library is opened or another part is chosen. back: it was left a moment ago, so it stays as it was
  function part(name, back) {
    const other = open !== name; open = Object.hasOwn(PARTS, name) ? name : "";
    if (open && !back && state.get(open) && Date.now() - state.get(open).at > OLD) fresh(open);
    if (other || !back) L().redraw(open);
  }
  function sort(how) {
    try { localStorage.setItem(key(open), how); } catch (e) { /* the order lasts until the page is closed */ }
    fresh(open).how = how; mount(document.getElementById("library"));
  }

  // ------------------------------------------------------------------------------------------ the page of an artist or an album
  const KEPT = new Map();                                   // the last few pages, so Back has them at once
  let asked = 0;
  const top = (name, sub, cover, round, acts) => `<div class="glass thick panel listpage rise">
      <button type="button" class="linkbtn backbtn" data-shback>${icon("back")}Back</button>
      <div class="listtop${round ? " round" : ""}">${L().cover(cover, "listart")}<div class="listname"><h1 class="ptitle" id="shTitle" tabindex="-1">${h(name)}</h1><p class="muted">${sub}</p>${acts}</div></div>`;
  const title = (el) => { const t = el.querySelector("h1"); if (t) t.focus({ preventScroll: true }); };
  const playButton = `<button type="button" class="primary playonly" data-playlist><span></span></button>`;            // mixes.js writes Play or Pause in it

  const mixButton = `<button type="button" class="dots playonly" data-shuffle aria-label="Shuffle" title="Shuffle">${icon("shuffle")}</button>`;

  async function load(what, id, name) {
    const el = document.getElementById(what), mark = ++asked, at = `${what}/${id}`, kept = KEPT.get(at); if (!el) return;
    for (const w of ["artist", "album"]) if (w !== what) document.getElementById(w).innerHTML = "";      // one of these pages at a time, so nothing on it is there twice
    if (kept && Date.now() - kept.at < OLD) return draw(el, what, kept.d);
    el.innerHTML = top(name || (what === "artist" ? "Artist" : "Album"), "Loading the songs...", null, what === "artist", "") + waiting() + "</div>"; title(el);
    let d;
    try { d = await M().call(`/api/library/${what}?id=${encodeURIComponent(id)}`); }
    catch (e) {
      if (mark !== asked) return;
      el.innerHTML = top(name || "Not found", "", null, what === "artist", "") + `<p class="err" role="alert">${h(e.message)}</p><div class="row"><button type="button" data-shagain>Try again</button></div></div>`;
      el.querySelector("[data-shagain]").onclick = () => load(what, id, name);
      return title(el);
    }
    if (mark !== asked) return;
    KEPT.delete(at); KEPT.set(at, { d, at: Date.now() }); if (KEPT.size > 12) KEPT.delete(KEPT.keys().next().value);
    draw(el, what, d);
  }

  const FEW = 8;
  function draw(el, what, d) {
    const len = M().long(d.songs.reduce((t, s) => t + (s.duration || 0), 0));
    if (what === "album") {
      const who = d.artist_id ? `<button type="button" class="linkbtn shwho" data-artist="${h(d.artist_id)}" data-name="${h(d.artist)}">${h(d.artist)}</button>` : h(d.artist);
      el.innerHTML = top(d.name, `${who ? `<span class="shby">${who}</span>` : ""}<span>${[d.year, songs(d.songs.length) + (len ? `, ${len}` : "")].filter(Boolean).join(". ")}.</span>`, d.cover, false, `<div class="row listacts">${playButton}${mixButton}</div>`)
        + `<ol class="songs">${d.songs.map((s, i) => M().row(s, i, undefined, s.track || i + 1)).join("")}</ol></div>`;
    } else {
      const all = d.songs.length <= FEW + 2, few = all ? d.songs : d.songs.slice(0, FEW);
      el.innerHTML = top(d.name, `${songs(d.songs.length)}${len ? `, ${len}` : ""}.`, d.cover, true,
        `<div class="row listacts">${playButton}<button type="button" class="playonly" data-shstation>${icon("orbit")}<span class="wideonly">Start a station</span><span class="phoneonly">Station</span></button><button type="button" data-shfind>${icon("search")}Find more</button></div>`)
        + `<h2 class="shh">Songs</h2><ol class="songs nonum">${few.map((s, i) => M().row(s, i, s.album, "")).join("")}</ol>${all ? "" : `<div class="shmore"><button type="button" data-shall>Show all ${nf(d.songs.length)} songs</button></div>`}
        ${d.albums.length ? `<h2 class="shh">Albums</h2><ul class="shtiles">${d.albums.map((a) => tile("album", a, `${a.year ? a.year + ". " : ""}${songs(a.songs)}`)).join("")}</ul>` : ""}</div>`;
      const q = (s) => el.querySelector(s), more_ = q("[data-shall]");
      if (more_) more_.onclick = () => {
        const ol = q(".songs"); ol.insertAdjacentHTML("beforeend", d.songs.slice(FEW).map((s, i) => M().row(s, FEW + i, s.album, "")).join(""));
        more_.parentNode.remove(); M().playing(); const b = ol.children[FEW].querySelector(".srow, .dots"); (b && b.offsetParent ? b : ol.children[FEW].querySelector(".dots")).focus({ preventScroll: true });
      };
      q("[data-shstation]").onclick = () => window.SonoPlayer.playStation({ artist: d.name, label: d.name });
      q("[data-shfind]").onclick = () => M().findMore(d.name);
    }
    M().own(el, { id: `${what}/${d.id}`, name: d.name, kind: what, songs: d.songs });
    M().playing(); title(el);
    if (window.replay) window.replay(el);
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("button"); if (!b) return;
    if (b.dataset.libpart != null) show("library", { id: b.dataset.libpart, focus: false });
    else if (b.hasAttribute("data-shmore")) more(b.closest("[data-part]").dataset.part);
    else if (b.dataset.artist) show("artist", { id: b.dataset.artist, name: b.dataset.name });
    else if (b.dataset.album) show("album", { id: b.dataset.album, name: b.dataset.name });
    else if (b.hasAttribute("data-shback")) goBack();
  });

  window.SonoShelf = { part, mount, sort, load, order, loved, PARTS, now: () => open, _tile: artistTile, _album: albumTile, _drawn: drawn };
  // app.js may have opened one of these pages from its address before this file was there
  if (typeof VIEW === "string" && VIEW === "library" && AT) part(AT, true);
  if (typeof VIEW === "string" && (VIEW === "artist" || VIEW === "album") && AT) load(VIEW, AT);
})();
