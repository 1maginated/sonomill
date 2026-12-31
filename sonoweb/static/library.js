// library.js - Library > Lists: every playlist and mix the listener has, one row each (30 Dec 2026, roadmap 79). home.js draws it into the
// Library page and hands over the lists and the source playlists; a row opens the list's own page (mixes.js).
"use strict";
(() => {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf = (n) => Number(n || 0).toLocaleString();
  const songs = (n) => `${nf(n)} ${n === 1 ? "song" : "songs"}`;
  const url = (p) => (typeof U === "function" ? U(p) : p.replace(/^\//, ""));
  const cover = (id, cls = "cover") => (id ? `<img class="${cls}" src="${url("/api/cover/")}${encodeURIComponent(id)}" alt="" loading="lazy" decoding="async">`
    : `<span class="${cls} blank" aria-hidden="true">${window.SonoMenu ? window.SonoMenu.icon("disc") : ""}</span>`);
  // Requested and New for you are the listener's own songs in a list Sonomill keeps, so they aren't called a mix
  const what = (p) => (p.kind === "box" || p.kind === "other" || /^(requested|new for you)$/i.test(p.name) ? "Your playlist" : "Mix");

  // Lists from Describe a playlist carry "[Box] " in the music app, so Sonomill knows them again; the page has its own words for that
  const nameOf = (p) => (p.kind === "box" ? String(p.name).replace(/^\[box\]\s*/i, "") || p.name : p.name);

  // Days are counted on the listener's own calendar: a list changed at 11 PM was changed that day.
  const dayOf = (t) => new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime();
  function when(iso, now = new Date()) {
    const t = new Date(iso); if (!iso || isNaN(t)) return "";
    const n = Math.round((dayOf(now) - dayOf(t)) / 864e5);
    if (n <= 0) return "Today";
    if (n === 1) return "Yesterday";
    if (n < 7) return `${n} days ago`;
    if (n < 14) return "Last week";
    if (n < 28) return `${Math.floor(n / 7)} weeks ago`;
    return t.toLocaleDateString(undefined, Object.assign({ day: "numeric", month: "short" }, t.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }));
  }

  // A playlist Sonomill keeps in step arrives as "Gym" or "YouTube - Gym": the row says how that is going, in words beside the dot
  function sourceOf(p, sources) {
    if (p.kind !== "other" || !Array.isArray(sources)) return null;
    const name = p.name.toLowerCase();
    return sources.find((s) => { const n = String(s.name || "").toLowerCase(); return n && (name === n || name.endsWith(" - " + n)); }) || null;
  }
  function stateOf(s) {
    if (!s) return "";
    const left = s.songs != null && s.downloaded != null ? Math.max(0, s.songs - s.downloaded) : 0;
    const say = s.state === "ok" ? (left ? `${nf(left)} on the way` : "up to date") : s.state === "waiting" ? "not read yet" : "needs a look";
    return `<span class="lstate"><span class="dot ${s.state === "ok" && left ? "warn" : h(s.state)}" aria-hidden="true"></span>${h(s.platform_name)}, ${say}</span>`;
  }

  const SORTS = [["new", "Newest first"], ["name", "By name"], ["mixes", "Mixes first"]];
  const key = () => "sono.lists." + (typeof ME !== "undefined" && ME ? ME.user.username : "");
  function sortBy() { try { const v = localStorage.getItem(key()); return SORTS.some(([k]) => k === v) ? v : "new"; } catch (e) { return "new"; } }
  const byName = (a, b) => nameOf(a).localeCompare(nameOf(b), undefined, { numeric: true, sensitivity: "base" });
  function sorted(lists, how) {
    if (how === "mixes") return lists;                               // the order the server sends: new rotation, daily mixes, and so on
    if (how === "name") return [...lists].sort(byName);
    return [...lists].sort((a, b) => (Date.parse(b.at || b.changed) || 0) - (Date.parse(a.at || a.changed) || 0) || byName(a, b));
  }

  function row(p, sources) {
    const at = when(p.at || p.changed);
    const inner = `${cover(p.cover)}<span class="what"><b>${h(nameOf(p))}</b><span>${what(p)}, ${songs(p.songs)}</span></span>${stateOf(sourceOf(p, sources))}
        <span class="lwhen">${at ? `<span class="sr">Changed </span>${h(at)}` : ""}</span>`;
    return `<li>${p.id ? `<button type="button" class="lrow" data-mix="${h(p.id)}" data-name="${h(nameOf(p))}">${inner}${window.SonoMenu ? window.SonoMenu.icon("next") : ""}</button>` : `<div class="lrow">${inner}</div>`}</li>`;
  }
  const waiting = () => (typeof skel === "function" ? skel(5) : "");
  function body(m, sources) {
    if (!m || m.loading) return waiting();
    if (m.error) return `<p class="muted">${h(m.error)}</p>`;
    if (!m.length) return `<p class="calm">No playlists yet. Your Daily mixes appear after your first few days of listening.</p>`;
    return `<ul class="lrows">${sorted(m, sortBy()).map((p) => row(p, sources)).join("")}</ul>`;
  }
  // Lists, Songs, Artists and Albums: the first is drawn here, the others are shelf.js, which puts its rows in #lBody
  const shelf = () => window.SonoShelf, part = () => (shelf() ? shelf().now() : "");
  function panel(m, sources) {
    const at = part(), many = at || (Array.isArray(m) && m.length > 1), now = at ? shelf().order(at) : sortBy(), title = at ? shelf().PARTS[at].title : "Playlists and mixes";
    const seg = shelf() ? `<div class="seg libseg" role="group" aria-label="Show">${[["", "Lists"], ...Object.entries(shelf().PARTS).map(([k, p]) => [k, p.title])].map(([k, l]) => `<button type="button" data-libpart="${k}" aria-pressed="${k === at}">${l}</button>`).join("")}</div>` : "";
    return `<section class="lists" id="hMixes" aria-labelledby="hMixT"><h2 class="sr" id="hMixT">${title}</h2>${seg}
      <div class="lcard"><div class="lsub"><span class="muted small" id="lCount" role="status">${!at && many ? `${nf(m.length)} lists` : ""}</span>${at === "songs" ? '<button type="button" class="linkbtn playonly lshuffle" data-shuffle="#lBody .songs">Shuffle all</button>' : ""}${many
      ? `<label class="lsort"><span class="sr">Order</span><select id="lSort">${(at ? shelf().PARTS[at].orders : SORTS).map(([k, l]) => `<option value="${k}"${k === now ? " selected" : ""}>${l}</option>`).join("")}</select></label>` : ""}</div>
      <div id="lBody">${at ? "" : body(m, sources)}</div></div></section>`;
  }
  let data = null;                                                       // what home.js drew last, for another part of the same page
  // another part of Library was chosen: its head and its rows, the rest of the page stays
  function redraw() {
    const old = document.getElementById("hMixes"); if (!old || !data) return;
    const held = old.contains(document.activeElement) && document.activeElement.dataset.libpart != null;
    old.outerHTML = panel(data.mixes, data.sources);
    const root = document.getElementById("libraryBody"); wire(root, data);
    if (held) root.querySelector('[data-libpart][aria-pressed="true"]').focus({ preventScroll: true });
  }
  function wire(root, d) {
    data = d;
    if (part()) shelf().mount(root);
    const s = root.querySelector("#lSort"); if (!s) return;
    s.addEventListener("change", () => {
      if (part()) return shelf().sort(s.value);
      try { localStorage.setItem(key(), s.value); } catch (e) { /* the order lasts until the page is closed */ }
      if (window.SonoShell) window.SonoShell.lists(d);                  // the side list keeps the same order
      root.querySelector("#lBody").innerHTML = `<ul class="lrows">${sorted(d.mixes, s.value).map((p) => row(p, d.sources)).join("")}</ul>`;
    });
  }
  // The three things to look after, on top of the Library page. way: how many songs are on their way, null = not known yet
  const card = (go, ic, name, sub, look) => `<button type="button" class="tdo" data-go="${go}"><span class="glyph" aria-hidden="true">${window.SonoMenu ? window.SonoMenu.icon(ic) : ""}</span>
      <span class="what"><b>${name}</b><span${look ? ' class="look"' : ""}>${h(sub)}</span></span>${window.SonoMenu ? window.SonoMenu.icon("next") : ""}</button>`;
  const toTry = (x) => (x && Array.isArray(x.picks) ? x.picks.filter((p) => !p.kept && !p.hidden).length : 0);
  function tryWords(d) {
    const x = d.discovery || {}, r = d.radar || {}, n = toTry(x), out = new Set((r.muted || []).map((a) => String(a).toLowerCase()));
    const fresh = r.allowed && r.on && r.songs ? r.songs.filter((s) => !out.has(String(s.by).toLowerCase())).length : 0;
    if (n) return `${nf(n)} ${n === 1 ? "pick" : "picks"} to keep or drop`;
    if (fresh) return `${songs(fresh)} by artists you play`;
    if (x.error) return "Unavailable right now";
    return x.on ? "New picks arrive on Monday" : r.allowed && r.on ? "Nothing new right now" : "Off. You can switch it on under You";
  }
  function fromWords(s) {
    if (!Array.isArray(s)) return s && s.loading ? "Loading..." : "Unavailable right now";
    const bad = s.filter((x) => x.state === "bad").length, n = s.length;
    return !n ? "No playlists yet" : bad ? `${nf(bad)} of ${nf(n)} ${bad === 1 ? "needs" : "need"} a look` : `${nf(n)} ${n === 1 ? "playlist" : "playlists"} kept in step`;
  }
  const wayWords = (n) => (n == null ? "Songs you asked for" : n ? `${songs(n)} you asked for` : "Nothing waiting");
  const todo = (d) => `<div class="todo" id="libTodo">${card("coming", "down", "On the way", wayWords(d.way))}${card("tryout", "spark", "New songs to try", tryWords(d))}${card("sources", "again", "Where your music comes from", fromWords(d.sources), Array.isArray(d.sources) && d.sources.some((x) => x.state === "bad"))}</div>`;

  window.SonoLibrary = { redraw, todo, toTry, sorted: (m) => sorted(m, sortBy()), sourceOf, stateOf, panel, wire, what, nameOf, when, songs, cover, _sorted: sorted, _sourceOf: sourceOf, _stateOf: stateOf };
})();
