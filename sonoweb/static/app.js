// Sonomill listener page (30 Nov 2026). Plain JavaScript, no build step, no outside requests.
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const STATUS = { waiting: "Waiting for an admin", queued: "In the queue", downloading: "Downloading", ready: "Ready",
                 failed: "Couldn't get it", denied: "Not approved" };
let ME = null;
// Works at / and behind a path prefix such as /sonomill/ (Tailscale Funnel or Caddy): every address is relative to the page.
// The server writes <base href="/sonomill/"> into the page (1 Dec 2026), so this is right even at /sonomill without a slash.
const BASE = new URL(".", document.baseURI).pathname;
const U = (p) => BASE + p.replace(/^\//, "");

// 22 Dec 2026 (roadmap 65b): ?preview=welcome walks through the first sign-in with sample data; static/preview.js answers
// every api() call then, so nothing reaches the server.
async function api(path, body) {
  if (window.SonoPreview) return window.SonoPreview.answer(path, body);
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Sonomill": "1" },
                                          body: JSON.stringify(body) };
  const r = await fetch(U(path), Object.assign({ credentials: "same-origin" }, opt));
  let d = {};
  try { d = await r.json(); } catch (e) { /* empty body */ }
  if (r.status === 401 && !path.startsWith("/api/login")) { if (window.SonoDevices) window.SonoDevices.offer(d.keep_days); show("login"); throw new Error(d.error || "Please sign in."); }
  if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
  return d;
}
// 11 Dec 2026: toast(msg, {action, onAction, ms}) can carry one button, such as Undo. The button only takes clicks while shown.
function toast(msg, opt = {}) {
  const t = $("#toast"); t.textContent = msg;
  if (opt.action) {
    const b = document.createElement("button"); b.type = "button"; b.className = "toast-act"; b.textContent = opt.action;
    b.addEventListener("click", () => { t.classList.remove("show"); clearTimeout(toast._t); if (opt.onAction) opt.onAction(); });
    t.append(" ", b);
  }
  t.classList.add("show"); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), opt.ms || 3500);
}
// undo:start
// 11 Dec 2026: a delete waits a few seconds with Undo on the toast, then goes to the server. Only one waits at a time:
// a second delete sends the first at once, and leaving the page (pagehide) sends whatever is waiting.
let PENDING = null;
function undoable(msg, doIt, onUndo, ms = 6000) {
  if (PENDING) PENDING.send();
  const p = { done: false };
  p.send = () => { if (p.done) return; p.done = true; clearTimeout(p.t); if (PENDING === p) PENDING = null; doIt(); };
  p.t = setTimeout(p.send, ms);
  PENDING = p;
  toast(msg, { action: "Undo", ms, onAction: () => { if (p.done) return; p.done = true; clearTimeout(p.t); if (PENDING === p) PENDING = null; onUndo(); } });
}
addEventListener("pagehide", () => { if (PENDING) PENDING.send(); });
// undo:end
// 11 Dec 2026: grey placeholder bars while a card loads, read out once as "Loading"
function skel(lines = 3, tag = "div") {
  const bars = Array.from({ length: lines }, () => "<i></i>").join("");
  return `<${tag} class="skel" aria-busy="true"><span class="sr">Loading</span><span class="skel-bars" aria-hidden="true">${bars}</span></${tag}>`;
}
function fmtTime(s) { s = Math.round(+s || 0); return s ? Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0") : ""; }

// 8 Dec 2026 (Front room): four places. Old view names still work: search and onway open Find, me opens You, box and mixes open Library.
const VIEWS = ["login", "onb", "home", "lookback", "find", "library", "list", "artist", "album", "coming", "tryout", "sources", "describe", "admin", "you"];
const ALIAS = { search: "find", onway: "find", me: "you", box: "library", mixes: "library" };
const UNDER = { lookback: "home", list: "library", artist: "library", album: "library", coming: "library", tryout: "library", sources: "library", describe: "library" };      // the tab that is lit on a page without one of its own
let VIEW = "", AT = "";                                       // the page on screen, and which list when it is a list
// places:start
// 30 Dec 2026 (roadmap 79): every page has an address (#/library, #/list/<id>), so a phone's Back goes one page back instead of
// leaving Sonomill, and a reload stays where it was. The address says where, never who: a list opens only for its owner.
const PLACES = ["home", "find", "library", "list", "artist", "album", "coming", "tryout", "sources", "describe", "lookback", "admin", "you"];
const OF_ONE = ["list", "artist", "album"], LIB_PARTS = ["songs", "artists", "albums"];      // pages of one thing; #/library is Lists, #/library/songs another part
function placeOf(hash) {
  const m = /^#\/([a-z]+)(?:\/([A-Za-z0-9_-]{1,80}))?$/.exec(hash || ""), v = m && (ALIAS[m[1]] || m[1]);
  if (!v || !PLACES.includes(v) || (OF_ONE.includes(v) && !m[2])) return null;
  return { view: v, id: OF_ONE.includes(v) || (v === "library" && LIB_PARTS.includes(m[2])) ? m[2] : "" };
}
let STEPS = (history.state && history.state.step) || 0;       // pages opened here before this one: is there one to go back to? It outlasts a reload
function putPlace(view, id, turn) {
  if (!PLACES.includes(view)) return;
  const to = "#/" + view + (id ? "/" + id : ""), now = placeOf(location.hash);
  if (location.hash === to) return;
  if (now && !turn) STEPS++;
  history[now && !turn ? "pushState" : "replaceState"]({ step: STEPS }, "", location.pathname + location.search + to);
}
// The button at the top of a page under another: the same as Back when that is where it came from, so Back never goes round in circles
// Without a view it is just one page back, or Library
function goBack(view) { if (STEPS > 0) { goBack.to = view || ""; history.back(); } else show(view || "library"); }
// Where an address may lead for the one signed in; false = open the usual first page
function openPlace(p) {
  if (!p) return false;
  if ((["home", "library"].includes(p.view) || UNDER[p.view]) && !ME.user.listener) return false;
  if (p.view === "admin" && $("#adminTab").hidden) return false;
  if (p.view === "lookback") { if (!window.SonoLookback) return false; window.SonoLookback.open(""); return true; }
  show(p.view, { id: p.id, back: true, focus: false });
  return true;
}
addEventListener("popstate", (e) => {
  STEPS = (e.state && e.state.step) || 0;
  if (!ME || VIEW === "login" || VIEW === "onb") return;
  $$("dialog[open]").forEach((d) => d.close());               // a sheet belongs to the page it was opened on
  const p = placeOf(location.hash), want = goBack.to; goBack.to = "";
  if (want && !(p && p.view === want)) return show(want);     // it was opened from somewhere else, such as Home
  if (p && p.view === VIEW && p.id === AT) return;
  openPlace(p) || show(ME.user.listener ? "home" : "find", { focus: false });
});
if ("scrollRestoration" in history) history.scrollRestoration = "manual";      // the pages are drawn after the browser would have scrolled
const SCROLLED = {};                                          // where each page was left, for Back
// places:end
const calm = () => document.documentElement.hasAttribute("data-calm") || matchMedia("(prefers-reduced-motion: reduce)").matches;
// opts: id and name of a list; back: opened from its address, so the address stays and the page is where it was left; focus: false = leave the keyboard alone
function show(view, opts = {}) {
  view = ALIAS[view] || view;
  if (window.SonoPreview && view !== "onb") return window.SonoPreview.end();
  const id = opts.id || "", first = VIEW !== view || AT !== id, from = AT, left = VIEW;
  const turn = first && view === "library" && left === view, spot = (v, i) => v + i;       // another part of Library: the same page, so nothing moves but the rows
  const go = () => {
    for (const v of VIEWS) $("#" + v).hidden = v !== view;
    $("#app").dataset.view = view;
    $("#nav").hidden = !ME || view === "login" || view === "onb";
    if (window.SonoShell) window.SonoShell.at(!$("#nav").hidden, view === "list" ? id : "");
    $$(".tab").forEach((b) => { const on = b.dataset.view === (UNDER[view] || view); b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
    movePill();
    if (view === "library" && first && window.SonoShelf) window.SonoShelf.part(id, !!opts.back);
    if (!first || turn) return;
    if ((view === "artist" || view === "album") && window.SonoShelf) window.SonoShelf.load(view, id, opts.name);
    if (view === "list" && window.SonoMixes) window.SonoMixes.load(id, opts.name);       // in here, so its title can take the focus
    replay($("#" + view));
    window.scrollTo({ top: opts.back ? SCROLLED[spot(view, id)] || 0 : 0, behavior: "instant" });
    if (opts.back && view === "library") { const row = $(from ? `#library [data-${left === "list" ? "mix" : left}="${CSS.escape(from)}"]` : `#library [data-go="${left}"]`); if (row) row.focus({ preventScroll: true }); }
    else if (UNDER[view] === "library" && !OF_ONE.includes(view) && opts.focus !== false) $("h1", $("#" + view)).focus({ preventScroll: true });
  };
  if (first && VIEW) SCROLLED[spot(left, from)] = window.scrollY;
  VIEW = view; AT = id;
  if (!opts.back) putPlace(view, id, turn);
  if (first && !turn && document.startViewTransition && !calm()) document.startViewTransition(go); else go();
  // 8 Dec 2026 (PRE-08): only listeners have Home data; an admin without a listener login got "Loading..." forever on You
  if (!["login", "onb"].includes(view) && ME && ME.user.listener && window.loadHome) window.loadHome(view);       // the side list needs it on every page
  if (view === "coming") loadOnway();
  if (view === "find") { loadOnway(); loadQuota(); if (opts.focus !== false) setTimeout(() => $("#q").focus(), 0); }
  if (view === "admin") loadAdmin();
  if (view === "you") loadMe();
}
// the black pill under the current tab slides to it (one shared element, so it travels instead of blinking)
function movePill() {
  const nav = $("#nav"), pill = $(".pill", nav), on = $(".tab.on", nav);
  if (!pill || !on || nav.hidden) return;
  pill.style.setProperty("--x", on.offsetLeft + "px");
  pill.style.setProperty("--w", on.offsetWidth + "px");
  pill.style.setProperty("--y", on.offsetTop + "px");         // in the side list the places stand under each other
  pill.style.setProperty("--h", on.offsetHeight + "px");
  pill.classList.add("ready");
}
addEventListener("resize", movePill);
// the entrance: everything marked .rise settles in once, in reading order, the first time a view opens
function replay(root) {
  if (!root || calm()) return;
  $$(".rise", root).forEach((el, i) => { el.style.setProperty("--i", Math.min(i, 8)); el.classList.remove("in"); void el.offsetWidth; el.classList.add("in"); });
}
window.replay = replay;
// the sheen on glass follows the pointer
document.addEventListener("pointermove", (e) => {
  if (calm() || e.pointerType !== "mouse") return;
  const g = e.target.closest && e.target.closest(".glass"); if (!g) return;
  const r = g.getBoundingClientRect();
  g.style.setProperty("--mx", ((e.clientX - r.left) / r.width * 100).toFixed(1) + "%");
  g.style.setProperty("--my", ((e.clientY - r.top) / r.height * 100).toFixed(1) + "%");
}, { passive: true });
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && ME && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && !$("#nav").hidden) { e.preventDefault(); show("find"); }
});

// ------------------------------------------------------------------------------------------- sign in
$("#loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target; $("#loginErr").textContent = "";
  f.querySelector("button").disabled = true;
  try {
    const r = await api("/api/login", { username: f.username.value, password: f.password.value, keep: f.keep.checked }); f.password.value = "";
    // roadmap 56: only a "code" step asks for a code. A normal sign-in answers with the same /api/me data, whose two_step is
    // the account's status ({on: false}), so testing r.two_step alone asked everyone for a code (21 Dec 2026 testing, finding 1).
    if (r.step === "code" && r.ticket && window.SonoTwoStep) { window.SonoTwoStep.ask(r.ticket, signedIn, r.remember_days); return; }
    signedIn(r);
  }
  catch (err) { $("#loginErr").textContent = err.message; }
  finally { f.querySelector("button").disabled = false; }
});
$$("button.tab").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

// 24 Dec 2026 (roadmap 86): right after signing in, an admin who opened /admin/ goes back there, and on an install whose setup isn't
// finished they go to Admin > Get started. Everyone else, and every later visit, starts on their own pages.
function adminFirst(me, search, hash) {
  if (!me.admin_dashboard) return "";
  if (/[?&]admin\b/.test(search)) return "admin/" + (/^#\/[\w/-]*$/.test(hash) ? hash : "");
  return me.setup_first ? "admin/#/settings/setup" : "";
}
function signedIn(me) {
  ME = me;
  const to = adminFirst(me, location.search, location.hash);
  if (to) location.replace(U(to)); else start();
}

// 25 Dec 2026 (roadmap 84c): a song shared to Sonomill from another app waits in Find's box. Nothing is asked for by itself.
function sharedSong() {
  const t = window.SonoShare ? window.SonoShare.take() : "";
  if (!t) return false;
  show("find", { focus: false }); $("#q").value = t; runSearch(t, true);
  return true;
}
let STARTED_AS = null;
const forgetPlace = () => history.replaceState(null, "", location.pathname + location.search);     // the next one starts at the front
// 23 Dec 2026: Find says up front that it gets albums too, when the server allows it. Before, only a chip after a search did.
function findWords() {
  const albums = ME.requests.enabled && ME.requests.albums && ME.user.listener, set = (el, on, off) => { el.textContent = albums ? on : off; };
  set($("#findTitle"), "Find a song or album", "Find a song");
  $("#q").placeholder = albums ? "Songs, artists or albums" : "Songs or artists";
  $("#q").setAttribute("aria-label", albums ? "Search songs, artists or albums" : "Search songs or artists");
  $("#linkHint").hidden = !(ME.requests.enabled && ME.user.listener);
}
function start() {
  // 10 Dec 2026: the look (wallpaper, theme) is per listener, and a different listener signing in on a page that already
  // showed someone (their session ran out, so no sign-out happened) starts from a fresh page, so nothing of the last
  // listener's stays in memory (Home data, search results, the Admin view).
  if (STARTED_AS !== null && STARTED_AS !== ME.user.username) { forgetPlace(); location.reload(); return; }
  STARTED_AS = ME.user.username;
  if (window.SonoLook) window.SonoLook.use(ME.user.username);
  // 30 Nov 2026 (admin split): admins get the Admin tab, which is the server dashboard (approvals live there under Listeners >
  // Requests). The old Requests view stays only when that dashboard is switched off for this page (admin_web.enabled).
  $("#adminLink").hidden = $("#adminHere").hidden = !ME.admin_dashboard;      // beside the name in the side list; on a phone, on You
  if (window.SonoShell) window.SonoShell.who(ME.user);
  $("#adminSettings").hidden = !ME.admin_dashboard;   // 9 Dec 2026: admins reach every server setting from You too, not only via the Admin link
  $("#adminTab").hidden = !ME.user.is_admin || !!ME.admin_dashboard;
  $("#homeTab").hidden = !ME.user.listener;        // 30 Nov 2026 (#17): the listener's own dashboard is the first page
  $("#libraryTab").hidden = !ME.user.listener;
  findWords();
  if (window.SonoPlaying) window.SonoPlaying.start(ME);     // 30 Dec 2026 (roadmap 79d): nothing while the admin has the player off
  if (window.SonoReset) window.SonoReset.signedIn();   // 14 Dec 2026 (item 27): "Was it you?" for an open reset request
  if (ME.admin_again && adminFirst(ME, location.search, location.hash)) return window.SonoDevices.again(ME);   // 30 Dec 2026: staying.py
  if (window.SonoTwoStep && window.SonoTwoStep.wanted(ME)) return show("you", { focus: false });   // 22 Dec 2026 (roadmap 56)
  if (ME.user.listener && ME.onboarding.enabled && !ME.onboarding.done) return onbStart();
  if (ME.user.listener && window.SonoListens && window.SonoListens.asked()) return window.SonoListens.open();   // ?youtube, from Get started
  if (window.SonoInstall) window.SonoInstall.start();
  if (sharedSong()) return;
  if (openPlace(placeOf(location.hash))) return;
  show(ME.user.listener ? "home" : (ME.user.is_admin ? "admin" : "me"), { focus: false });
}

// ------------------------------------------------------------------------------------------- onboarding
const ONB = { step: 0, genres: [], artists: [], online: [], kept: [], skipped: [], wish: "", mode: "server", previews: [], i: 0, history: false, how: false };
// -1 is the question about the player, which stands in front only when it is asked
function steps(n) { $("#onbHow").hidden = !ONB.how; $$("#onbSteps li").forEach((li, i) => li.classList.toggle("on", i === n + 1)); }
function navButtons(btns) {
  const nav = $("#onbNav"); nav.innerHTML = "";
  for (const [label, fn, primary] of btns) { const b = document.createElement("button"); b.textContent = label; if (primary) b.className = "primary"; b.onclick = fn; nav.append(b); }
}
function toggleIn(arr, v) { const i = arr.indexOf(v); if (i >= 0) arr.splice(i, 1); else arr.push(v); }

// 31 Dec 2026 (roadmap 79): is this page a player too, or only for the library? Asked once where the admin allows the player: first in the
// steps of a new listener, and on Home for one who is past those (home.js). Under You it can be changed any time (playing.js).
const playerChoice = () => (window.SonoPlaying && window.SonoPlaying.get()) || (ME && ME.player) || null;
function usePic(plays) {
  const rows = (plays ? [12, 28, 44] : [12, 29, 46, 63]).map((y, i) => `<rect class="u2" x="40" y="${y}" width="10" height="10" rx="2.5"/><rect class="u2" x="55" y="${y + 3}" width="${[44, 34, 50, 38][i]}" height="4" rx="2"/>`
    + (plays ? "" : `<path class="u3" d="M116 ${y + 1.5}v7M112.5 ${y + 5}h7"/>`)).join("");
  const bar = plays ? '<rect class="u4" x="8" y="61" width="116" height="16" rx="8"/><path class="u5" d="M63.5 65.2v7.6l6-3.8z"/>' : "";
  return `<svg viewBox="0 0 132 84" aria-hidden="true"><rect class="u0" width="132" height="84" rx="10"/><rect class="u1" x="8" y="8" width="24" height="${plays ? 48 : 68}" rx="5"/>${rows}${bar}</svg>`;
}
const USES = [[true, "Play music here", "Songs, mixes and your station play on this page, with a player at the bottom."],
  [false, "Only manage my library", "Add music and look after your lists here. You listen in your own app."]];
// now: what was chosen before, null = nothing yet
const useChoice = (now) => `<div class="uses">${USES.map(([on, name, why]) => `<button type="button" class="use" data-use="${on ? 1 : 0}"${now == null ? "" : ` aria-pressed="${now === on}"`}>${usePic(on)}<span><b>${name}</b><span class="muted">${why}</span></span></button>`).join("")}</div>`;
// true when it was saved; what went wrong is said by set()
async function useAs(on) {
  if (window.SonoPreview) { ME.player = await api("/api/play/choice", { on }); return true; }
  await window.SonoPlaying.set({ on });
  const p = window.SonoPlaying.get(); return !!p && p.asked && p.on === on;
}
function onbUse() {
  show("onb"); steps(-1);
  const p = playerChoice();
  $("#onbBody").innerHTML = `<h1>How do you want to use this page?</h1>${useChoice(p.asked ? p.on : null)}<p class="muted small">You can change this any time, under You.</p>`;
  const all = $$("#onbBody .use");
  all.forEach((b) => b.onclick = async () => {
    all.forEach((x) => { x.disabled = true; });
    if (await useAs(b.dataset.use === "1")) return onbStart(true);
    all.forEach((x) => { x.disabled = false; });
  });
  navButtons([["Skip setup", async () => { if (!playerChoice().asked) await useAs(false); onbSkip(); }]]);
}

// keep: Back from Artists keeps the genres already picked (21 Dec 2026, onboarding testing 18)
async function onbStart(keep) {
  if (keep !== true) {
    const p = playerChoice();
    Object.assign(ONB, { genres: [], artists: [], online: [], kept: [], skipped: [], wish: "", how: !!p && !p.asked });
    if (ONB.how) return onbUse();
  }
  show("onb"); steps(0);
  $("#onbBody").innerHTML = "<p class='muted'>Loading genres...</p>";
  const d = await api("/api/onboarding/genres"); ONB.mode = d.mode;
  $("#onbBody").innerHTML = `<h1>What do you like?</h1>
    <p class="muted">Pick 3 or more. ${d.mode === "server" ? "These are the genres this server has." : "This server is still small, so these come from a general list."}</p>
    <div class="grid" id="gGrid">${d.genres.map((g) => { const on = ONB.genres.includes(g.genre); return `<button class="tile${on ? " on" : ""}" data-g="${esc(g.genre)}" aria-pressed="${on}">${esc(g.genre)}${g.count ? `<small>${g.count} songs</small>` : ""}</button>`; }).join("")}</div>
    <label>Anything you like that isn't here? <textarea id="wish" maxlength="300" placeholder="For example: Afro house, 90s R&B">${esc(ONB.wish || "")}</textarea></label>`;
  $$("#gGrid .tile").forEach((b) => b.onclick = () => { toggleIn(ONB.genres, b.dataset.g); b.classList.toggle("on"); b.setAttribute("aria-pressed", b.classList.contains("on")); });
  navButtons([["Skip setup", onbSkip], ...(ONB.how ? [["Back", onbUse]] : []), ["Next", onbArtists, true]]);
}

async function onbArtists() {
  ONB.wish = ($("#wish") || {}).value || ONB.wish;
  steps(1); $("#onbBody").innerHTML = "<p class='muted'>Finding artists...</p>";
  const d = await api("/api/onboarding/artists", { genres: ONB.genres });
  $("#onbBody").innerHTML = `<h1>Pick some artists</h1>
    <p class="muted">Pick 3 or more. Search for anyone who's missing and we'll get a few of their songs.</p>
    <div class="row"><input id="aq" type="search" placeholder="Search artists" aria-label="Search artists"></div>
    <div class="grid" id="aExtra"></div>
    <div class="grid" id="aGrid">${d.artists.map((a) => artistTile(a)).join("") || "<p class='muted'>No artists to suggest yet. Search above.</p>"}</div>`;
  bindArtistTiles($("#aGrid"));
  let t; $("#aq").oninput = (e) => { clearTimeout(t); t = setTimeout(() => artistSearch(e.target.value), 400); };
  navButtons([["Back", () => onbStart(true)], ["Next", onbHistory, true]]);
}
function artistTile(a) {
  const on = a.online ? ONB.online.includes(a.artist) : ONB.artists.includes(a.artist);
  return `<button class="tile${on ? " on" : ""}" data-a="${esc(a.artist)}" data-online="${a.online ? 1 : ""}" aria-pressed="${on}">${esc(a.artist)}<small>${a.online ? "Not here yet: we'll get a few songs" : a.count + " songs"}</small></button>`;
}
function bindArtistTiles(el) {
  $$(".tile", el).forEach((b) => b.onclick = () => { toggleIn(b.dataset.online ? ONB.online : ONB.artists, b.dataset.a); b.classList.toggle("on"); b.setAttribute("aria-pressed", b.classList.contains("on")); });
}
async function artistSearch(q) {
  if (!q.trim()) { $("#aExtra").innerHTML = ""; return; }
  try {
    const d = await api("/api/onboarding/artist_search?q=" + encodeURIComponent(q));
    $("#aExtra").innerHTML = d.server.concat(d.online).map((a) => artistTile(a)).join("") || "<p class='muted'>No artists found.</p>";
    bindArtistTiles($("#aExtra"));
  } catch (e) { toast(e.message); }
}

// 20 Dec 2026 (roadmap 65, finding L1): the listener's own history is the strongest early signal, and on a new or small
// server the only real one, so first login offers the two sources that take just a public name (the same
// POST /api/me/taste connect as You > Music you play elsewhere). The file uploads (YouTube, Spotify) stay on the You page. The step is
// left out when the admin switched both sources off, and skipping it changes nothing.
// 22 Dec 2026 (roadmap 75): ListenBrainz first, since it is free for every server; Last.fm only where the server can read it
// (ready: Last.fm wants a Pro subscription on the server's key since 1 December 2026).
const HIST_NAME = { listenbrainz: "Your ListenBrainz user name", lastfm: "Your Last.fm user name" };
async function onbHistory() {
  steps(2); ONB.history = false;
  let d;
  try { d = await api("/api/me/taste"); } catch (e) { return onbPreviews(); }
  const srcs = (d.sources || []).filter((s) => HIST_NAME[s.id] && ((s.allowed && s.ready !== false) || s.connected));
  if (!srcs.length) return onbPreviews();
  ONB.history = true;
  const row = (s) => s.connected
    ? `<li class="taste-src"><b>${esc(s.name)}</b> <span class="muted">Connected as ${esc(s.user)}.</span></li>`
    : `<li class="taste-src"><form class="row" data-hist="${esc(s.id)}"><label>${esc(HIST_NAME[s.id])}
        <input name="user" maxlength="64" autocomplete="off" spellcheck="false"></label><button>Connect</button></form></li>`;
  $("#onbBody").innerHTML = `<h1>Bring your listening history</h1>
    <p class="muted">Optional. If you use ${srcs.map((s) => esc(s.name)).join(" or ")}, add your public user name and your mixes start from what you
    already play. No password is needed and nothing is posted there. You can add a YouTube or Spotify history file later on
    the You page, under Music you play elsewhere.</p><ul class="plain" id="histList">${srcs.map(row).join("")}</ul>`;
  $$("#histList form").forEach((f) => f.onsubmit = async (e) => {
    e.preventDefault();
    const user = f.user.value.trim(); if (!user) return;
    try {
      const r = await api("/api/me/taste", { action: "connect", source: f.dataset.hist, user });
      const s = (r.sources || []).find((x) => x.id === f.dataset.hist);
      f.closest("li").innerHTML = `<b>${esc(s ? s.name : "")}</b> <span class="muted">Connected as ${esc(user)}. Sonomill reads it within a few minutes.</span>`;
    } catch (err) { toast(err.message); }
  });
  navButtons([["Back", onbArtists], ["Next", onbPreviews, true]]);
}

async function onbPreviews() {
  steps(3);
  if (ONB.mode !== "server") return onbFinish();
  $("#onbBody").innerHTML = "<p class='muted'>Picking songs for you...</p>";
  const d = await api("/api/onboarding/previews", { genres: ONB.genres, artists: ONB.artists });
  ONB.previews = d.previews; ONB.i = 0; ONB.sec = d.seconds || 30;
  if (!ONB.previews.length) return onbFinish();
  drawPreview();
}
function drawPreview() {
  const p = ONB.previews[ONB.i], pl = $("#player");
  if (!p) { pl.pause(); return onbFinish(); }
  $("#onbBody").innerHTML = `<h1>Keep or skip</h1><p class="muted">Song ${ONB.i + 1} of ${ONB.previews.length}. Each plays for ${ONB.sec} seconds.</p>
    <div class="preview"><div class="now"><b>${esc(p.title)}</b><br><span class="muted">${esc(p.artist)}</span></div>
    <div class="bar"><i id="pbar"></i></div>
    <div class="row"><button id="skipBtn">Skip</button><button id="keepBtn" class="primary">Keep</button><button id="pauseBtn">Pause</button></div></div>`;
  if (p.preview) pl.src = U("/api/preview/") + encodeURIComponent(p.preview);     // none in the look-only preview (65b)
  const startAt = p.duration > ONB.sec * 2 ? Math.min(p.duration * 0.3, p.duration - ONB.sec) : 0;
  pl.onloadedmetadata = () => { try { pl.currentTime = startAt; } catch (e) { /* not seekable */ } };
  pl.ontimeupdate = () => { const el = $("#pbar"); const t = pl.currentTime - startAt; if (el) el.style.width = Math.min(100, 100 * t / ONB.sec) + "%"; if (t >= ONB.sec) pl.pause(); };
  if (p.preview) pl.play().catch(() => {}); else $("#pauseBtn").disabled = true;
  const next = (kept) => { (kept ? ONB.kept : ONB.skipped).push(p.sid); ONB.i++; drawPreview(); };
  $("#keepBtn").onclick = () => next(true);
  $("#skipBtn").onclick = () => next(false);
  $("#pauseBtn").onclick = (e) => { if (pl.paused) { pl.play(); e.target.textContent = "Pause"; } else { pl.pause(); e.target.textContent = "Play"; } };
  navButtons([["Back", ONB.history ? onbHistory : onbArtists], ["Finish now", onbFinish]]);
}

// 30 Nov 2026 fix: Skip writes nothing (no Starter Mix, no picks in the taste profile) and goes straight to Home
async function onbSkip() {
  $("#player").pause();
  try { await api("/api/onboarding/finish", { skip: true }); ME.onboarding.done = true; toast("Setup skipped. Nothing was added."); sharedSong() || show("home"); }
  catch (e) { toast(e.message); }
}

async function onbFinish() {
  $("#player").pause(); steps(4);
  ONB.wish = ($("#wish") || {}).value || ONB.wish;
  $("#onbBody").innerHTML = "<p class='muted'>Making your Starter Mix...</p>"; navButtons([]);
  try {
    const d = await api("/api/onboarding/finish", { genres: ONB.genres, artists: ONB.artists, online_artists: ONB.online,
                                                    kept: ONB.kept, skipped: ONB.skipped, wish: ONB.wish });
    ME.onboarding.done = true;
    // 21 Dec 2026 (onboarding testing, 9): name the Starter Mix only when one was made
    const next = d.mix ? "Look for <b>Starter Mix</b> in your music app. New songs arrive overnight, and anything you ask for shows up in <b>Requested</b>."
      : d.waiting ? "After that they arrive one at a time in <b>Requested</b> in your music app. <b>Find</b> shows how far each one is."
      : d.requests ? "Your songs arrive one at a time in <b>Requested</b> in your music app. Your Starter Mix fills up as they come."
      : "Search for songs you like and ask for them. Your mixes start from what you play.";
    $("#onbBody").innerHTML = `<h1>You're all set</h1><p>${esc(d.message)}</p><p class="muted">${next}</p>`;
    navButtons([["Count what I play on YouTube", () => window.SonoListens.open()], ["Search for songs", () => sharedSong() || show("find"), true]]);   // roadmap 81
  } catch (e) { $("#onbBody").innerHTML = `<p class="err">${esc(e.message)}</p>`; navButtons([["Try again", onbFinish, true]]); }
}

// ------------------------------------------------------------------------------------------- search
let searchSeq = 0, onlineTimer = null;
$("#searchForm").addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(runSearch._t); runSearch($("#q").value, true); });
$("#q").addEventListener("input", (e) => { clearTimeout(runSearch._t); runSearch._t = setTimeout(() => runSearch(e.target.value, false), 250); });

async function runSearch(q, now) {
  q = q.trim();
  if (q === runSearch._last && !now) return;            // same words: keep the results (and any Request taps)
  runSearch._last = q; const seq = ++searchSeq; clearTimeout(onlineTimer);
  $("#results").hidden = !q;
  if (!q) { $("#results").innerHTML = ""; return; }
  if (LINK.test(q)) return linkSearch(q, seq);
  $("#results").innerHTML = `<h3 class="section-title">On this server</h3><ul class="list" id="rServer"><li class="muted">Searching...</li></ul>
    ${ME.requests.enabled && ME.user.listener ? `<h3 class="section-title">Get it</h3>
    <div class="row">${ME.requests.youtube_music ? '<button class="chip on" data-src="ytm">YouTube Music</button>' : ""}${ME.requests.soundcloud ? '<button class="chip" data-src="sc">SoundCloud</button>' : ""}<button class="chip" id="topBtn">Artist's top 10</button>${ME.requests.albums ? '<button class="chip" id="albumBtn">Albums</button>' : ""}</div>
    <ul class="list" id="rOnline"><li class="muted">Searching online...</li></ul>` : ""}`;
  try {
    const d = await api("/api/search?q=" + encodeURIComponent(q));
    if (seq !== searchSeq) return;
    $("#rServer").innerHTML = d.server.map(serverRow).join("") || "<li class='muted'>Nothing on this server yet.</li>";
  } catch (e) { if ($("#rServer")) $("#rServer").innerHTML = `<li class="err">${esc(e.message)}</li>`; }
  if (!$("#rOnline")) return;
  let src = ME.requests.youtube_music ? "ytm" : "sc";
  $$("[data-src]").forEach((b) => b.onclick = () => { src = b.dataset.src; $$("[data-src]").forEach((x) => x.classList.toggle("on", x === b)); online(q, src, seq); });
  $("#topBtn").onclick = () => { $$("[data-src]").forEach((x) => x.classList.remove("on")); artistTop(q, seq); };
  if ($("#albumBtn")) $("#albumBtn").onclick = () => { $$("[data-src]").forEach((x) => x.classList.remove("on")); albumSearch(q, seq); };
  onlineTimer = setTimeout(() => online(q, src, seq), now ? 0 : 400);
}
// 24 Dec 2026 (roadmap 84b): a link pasted from another app, with or without the words shared around it. The server says
// which song it is (sonoweb/songlink.py) and never opens the address. Pasting asks for nothing: the listener presses Request.
const LINK = /https?:\/\/\S|(^|[^\w./@-])([a-z0-9-]+\.)*(youtube\.com|youtu\.be|spotify\.com|spotify\.link|apple\.com|shazam\.com|shz\.am|tiktok\.com)\/\S|\bspotify:[a-z]+:\w/i;
async function linkSearch(text, seq) {
  const el = $("#results"), li = (cls, words) => `<li class="${cls}">${esc(words)}</li>`;
  const page = (rows) => { el.innerHTML = `<h3 class="section-title">From your link</h3><ul class="list">${rows}</ul>`; };
  if (!(ME.requests.enabled && ME.user.listener)) return page(li("muted", "Links work where songs can be requested. Type the song's name to search this server."));
  page(li("muted", "Finding the song..."));
  try {
    const d = await api("/api/search/link", { text });
    if (seq !== searchSeq) return;
    if (d.ask) {
      page(li("muted", d.ask));
      const q = $("#q");
      if (document.activeElement === q) q.select();                  // typing replaces the link
      el.insertAdjacentHTML("beforeend", '<div class="row"><button class="chip" type="button" id="linkType">Type the song\'s name</button></div>');
      $("#linkType").onclick = () => {                                // 25 Dec 2026 (roadmap 84h): an empty box, ready to type in
        q.value = ""; q.placeholder = "Song and artist"; q.focus();
        q.addEventListener("input", () => { q.placeholder = "Songs or artists"; }, { once: true });
      };
      return;
    }
    const have = (r) => `<li><span class="cover"></span><div class="what"><b>${esc(r.title)}</b><span>${esc(r.artist)} · already in your library</span></div></li>`;
    const best = d.here.filter((r) => r.best).map(have).join("") + d.get.filter((r) => r.best).map(onlineRow).join("");
    const rest = d.get.filter((r) => !r.best).map(onlineRow).join("") + d.here.filter((r) => !r.best).map(have).join("");
    const name = d.song.title + (d.song.artist ? " by " + d.song.artist : "");
    page(best || li("muted", rest ? `${name}. Pick the right one below.` : `${name}. Nothing found online for it.`));
    if (rest) el.insertAdjacentHTML("beforeend", `<h3 class="section-title">${best ? "Other versions" : "Songs that fit"}</h3><ul class="list">${rest}</ul>`);
    el.insertAdjacentHTML("beforeend", '<div class="row"><button class="chip" type="button" id="linkWords">Search these words instead</button></div>');
    $("#linkWords").onclick = () => { $("#q").value = [d.song.artist, d.song.title].filter(Boolean).join(" "); runSearch($("#q").value, true); };
    bindRequest(el);
  } catch (e) { if (seq === searchSeq) page(li("err", e.message)); }
}
function serverRow(s) {
  // 14 Dec 2026 (item 40): "Add to" one of your playlists, a new one or your liked songs (static/addto.js)
  return `<li data-menu>${s.cover ? `<img class="cover" alt="" src="${U("/api/cover/")}${encodeURIComponent(s.cover)}">` : '<span class="cover"></span>'}
    <div class="what"><b>${esc(s.title)}</b><span>${esc(s.artist)}${s.album ? " · " + esc(s.album) : ""}</span></div><span class="muted small">${fmtTime(s.duration)}</span>
    ${window.SonoPlayer ? window.SonoPlayer.buttons(s) : ""}${s.id ? `<button type="button" class="addto" data-addto="${esc(s.id)}" data-title="${esc(s.title)}" aria-label="Add ${esc(s.title)} to a playlist">Add to</button>` : ""}</li>`;
}
function onlineRow(r) {
  const long = r.duration > ME.requests.max_minutes * 60;
  return `<li><div class="what"><b>${esc(r.title)}</b><span>${esc(r.artist)}${r.album ? " · " + esc(r.album) : ""}</span></div>
    <span class="muted small">${fmtTime(r.duration)}</span>
    <button class="primary" data-tok="${esc(r.token)}" data-long="${long ? 1 : ""}">${long ? "Request long mix" : "Request"}</button></li>`;
}
// YouTube Music, SoundCloud, top 10 and albums fill one list: only the answer to the newest press may
let onlineTurn = 0;
function onlineOld(seq) { const mine = ++onlineTurn; return () => seq !== searchSeq || mine !== onlineTurn; }
async function online(q, src, seq) {
  const el = $("#rOnline"); if (!el) return;
  const old = onlineOld(seq);
  el.innerHTML = "<li class='muted'>Searching online...</li>";
  try {
    const d = await api(`/api/search/online?src=${src}&q=` + encodeURIComponent(q));
    if (old()) return;
    $$("#rServer [data-have]").forEach((li) => li.remove());              // the other source found these too
    if (d.here.length) $("#rServer").insertAdjacentHTML("beforeend", d.here.map((r) => `<li data-have><span class="cover"></span><div class="what"><b>${esc(r.title)}</b><span>${esc(r.artist)} · already in your library</span></div></li>`).join(""));
    el.innerHTML = d.get.map(onlineRow).join("") || "<li class='muted'>Nothing new found online.</li>";
    bindRequest(el);
  } catch (e) { if (!old()) el.innerHTML = `<li class="err">${esc(e.message)}</li>`; }
}
async function artistTop(q, seq) {
  const el = $("#rOnline"); el.innerHTML = "<li class='muted'>Finding their top songs...</li>";
  const old = onlineOld(seq);
  try {
    const d = await api("/api/search/artist?q=" + encodeURIComponent(q));
    if (old()) return;
    if (!d.songs.length) { el.innerHTML = "<li class='muted'>No artist found, or you already have their top songs.</li>"; return; }
    el.innerHTML = `<li><div class="what"><b>${esc(d.artist)}: top ${d.songs.length}</b><span>Counts as your one album or top 10 request today</span></div>
      <button class="primary" id="bulkBtn">Request all ${d.songs.length}</button></li>` + d.songs.map(onlineRow).join("");
    $("#bulkBtn").onclick = async (e) => {
      e.target.disabled = true;
      try { const r = await api("/api/request/bulk", { tokens: d.songs.map((s) => s.token) }); toast(r.message); loadQuota(); }
      catch (err) { toast(err.message); e.target.disabled = false; }
    };
    bindRequest(el);
  } catch (e) { if (!old()) el.innerHTML = `<li class="err">${esc(e.message)}</li>`; }
}
// 21 Dec 2026 (roadmap 40b): any album, from MusicBrainz. One album is the day's "album or top 10" request, an admin OKs
// it like a song, and its songs then arrive one at a time in Requested.
async function albumSearch(q, seq) {
  const el = $("#rOnline"); el.innerHTML = "<li class='muted'>Looking up albums...</li>";
  const old = onlineOld(seq);
  try {
    const d = await api("/api/search/albums?q=" + encodeURIComponent(q));
    if (old()) return;
    const about = (a, more) => [a.artist, a.year, a.kind && a.kind !== "Album" ? a.kind : "", more].filter(Boolean).join(" · ");
    const here = d.here.map((a) => albumRow(a.title, about(a, a.songs ? `${a.songs} song${a.songs === 1 ? "" : "s"} in your library` : "in your library"), "", `data-token="${esc(a.token)}"`)).join("");
    const rows = d.get.map((a) => albumRow(a.title, about(a), `<button class="primary" type="button" data-album>Request album</button>`, `data-token="${esc(a.token)}"`)).join("");
    const note = d.get.length && ME.user.role !== "admin" ? `<li class="muted small">An album counts as your one album or top 10 request today, whether you ask for all of it or a few songs.</li>` : "";
    el.innerHTML = (note + rows + here) || "<li class='muted'>No albums found for those words.</li>";
    $$("li.alb", el).forEach((li) => {
      const b = $("[data-album]", li);
      if (b) b.onclick = () => askAlbum(li, null, b);
      bindAlbum(li, () => pickSongs(li));
    });
  } catch (e) { el.innerHTML = `<li class="err">${esc(e.message)}</li>`; }
}
// album-songs:start
// 29 Dec 2026: an album opens to show its songs, in the results (choose which ones to ask for) and under On the way (how far
// each one is). The name is the button. Opening reads the list from the server, so it is read once per opening, not per row.
let albSeq = 0;
function albumRow(title, meta, end, attrs) {
  const id = "alb" + (++albSeq);
  return `<li class="alb" ${attrs}><button type="button" class="alopen" aria-expanded="false" aria-controls="${id}"><span class="what"><b>${esc(title)}</b><span>${esc(meta)}</span></span>
      <span class="alsee"><span>See songs</span><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></span></button>${end}<div class="alsongs" id="${id}" hidden></div></li>`;
}
function bindAlbum(li, load) {
  const b = $(".alopen", li), box = $(".alsongs", li);
  b.onclick = async () => {
    const open = box.hidden;
    box.hidden = !open; b.setAttribute("aria-expanded", String(open)); $(".alsee span", b).textContent = open ? "Hide songs" : "See songs";
    li.classList.toggle("open", open);
    if (!open || li.dataset.loaded || li.dataset.loading) return;
    li.dataset.loading = 1; box.innerHTML = skel(4);
    try { await load(); li.dataset.loaded = 1; }
    catch (e) {
      box.innerHTML = `<p class="err">${esc(e.message)}</p><button type="button" class="chip">Try again</button>`;
      $("button", box).onclick = () => { b.onclick(); b.onclick(); b.focus(); };
    } finally { delete li.dataset.loading; }
  };
}
const songName = (s) => `<span class="alname">${esc(s.title)}${s.artist ? `<small>${esc(s.artist)}</small>` : ""}</span>`;
// The choice: everything starts ticked but the songs already in the library, and nothing once some songs were asked for.
async function pickSongs(li) {
  const { songs } = await api("/api/search/album?token=" + encodeURIComponent(li.dataset.token));
  const box = $(".alsongs", li), before = songs.some((s) => s.state);
  if (!songs.length) { box.innerHTML = "<p class='muted'>MusicBrainz has no song list for this album yet.</p>"; return; }
  box.innerHTML = `<div class="alhead"><span class="muted small" data-say role="status"></span><button type="button" class="chip" data-all></button></div>
    <ul class="alpick">${songs.map((s) => `<li>${s.state ? `<div class="alrow">${songName(s)}<span class="status ${s.state}">${STATUS[s.state]}</span></div>`
      : `<label class="alrow"><input type="checkbox" value="${esc(s.id)}" ${s.here || before ? "" : "checked"}>${songName(s)}<span class="muted small">${s.here ? "In your library" : fmtTime(s.duration)}</span></label>`}</li>`).join("")}</ul>
    <div class="row end"><button type="button" class="primary" data-go></button></div>`;
  const boxes = $$("input", box), go = $("[data-go]", box), all = $("[data-all]", box);
  const sync = () => {
    const n = boxes.filter((b) => b.checked).length, whole = n === songs.length;
    $("[data-say]", box).textContent = `${n} of ${songs.length} chosen`;
    all.textContent = n ? "Untick all" : "Tick all"; all.hidden = boxes.length < 2;
    go.disabled = !n; go.textContent = whole ? "Request album" : n === 1 ? "Request 1 song" : n ? `Request ${n} songs` : "Choose songs";
    return whole;
  };
  all.onclick = () => { const on = !boxes.some((b) => b.checked); boxes.forEach((b) => { b.checked = on; }); sync(); };
  box.onchange = sync;
  go.onclick = () => askAlbum(li, sync() ? null : boxes.filter((b) => b.checked).map((b) => b.value), go);
  if (!boxes.length) $("[data-say]", box).textContent = "Every song is on the way.";
  else sync();
  go.hidden = !boxes.length; all.hidden = all.hidden || !boxes.length;
}
async function askAlbum(li, songs, btn) {
  btn.disabled = true;
  try {
    const r = await api("/api/request/album", songs ? { token: li.dataset.token, songs } : { token: li.dataset.token });
    toast(r.message);
    if (!r.ok) { btn.disabled = false; return; }
    const b = $("[data-album]", li), open = $(".alopen", li);
    if (b) { b.textContent = STATUS[r.state] || "Requested"; b.disabled = true; }
    delete li.dataset.loaded;                                 // opened again, it shows which songs are on the way
    if (li.classList.contains("open")) { open.onclick(); open.focus({ preventScroll: true }); li.scrollIntoView({ block: "nearest" }); }
    loadQuota(); loadOnway();
  } catch (e) { toast(e.message); btn.disabled = false; }
}
async function onwaySongs(li) {
  const d = await api("/api/requests/album?id=" + encodeURIComponent(li.dataset.rid));
  const word = (s) => s.state === "missing" ? '<span class="status failed">Not found</span>' : s.state ? `<span class="status ${esc(s.state)}">${esc(STATUS[s.state] || s.state)}</span>`
    : `<span class="muted small">${fmtTime(s.duration)}</span>`;
  $(".alsongs", li).innerHTML = d.songs.length ? `<ul class="alpick">${d.songs.map((s) => `<li><div class="alrow">${songName(s)}${word(s)}</div></li>`).join("")}</ul>`
    : "<p class='muted'>MusicBrainz has no song list for this album yet.</p>";
}
// album-songs:end
function bindRequest(el) {
  $$("button[data-tok]", el).forEach((b) => b.onclick = async () => {
    b.disabled = true;
    try {
      const r = await api("/api/request", { token: b.dataset.tok, long: !!b.dataset.long });
      toast(r.message); b.textContent = r.ok ? STATUS[r.state] || "Requested" : "Request";
      if (!r.ok) b.disabled = false; loadQuota();
    } catch (e) { toast(e.message); b.disabled = false; }
  });
}
async function loadQuota() {
  try {
    const d = await api("/api/requests");
    const q = d.quota; $("#quota").textContent = q.day === null ? "" : `${q.day} requests left today.`;
  } catch (e) { /* not fatal */ }
}

// ------------------------------------------------------------------------------------------- genres (30 Nov 2026)
let genresLoaded = false, genreSeq = 0;
$("#genreBox").addEventListener("toggle", () => { if ($("#genreBox").open && !genresLoaded) loadGenres(); });
async function loadGenres() {
  const el = $("#genreChips");
  try {
    const d = await api("/api/genres"); genresLoaded = true;
    el.innerHTML = d.genres.map((g) => `<button class="chip" data-genre="${esc(g.genre)}">${esc(g.genre)} <small>${g.songs}</small></button>`).join("")
      || "<span class='muted small'>Your library has no genre tags yet.</span>";
    $$("[data-genre]", el).forEach((b) => b.onclick = () => { $$("[data-genre]", el).forEach((x) => x.classList.toggle("on", x === b)); genreList(b.dataset.genre, 0); });
  } catch (e) { el.innerHTML = `<span class="err">${esc(e.message)}</span>`; }
}
async function genreList(g, offset) {
  const seq = ++genreSeq; ++searchSeq; runSearch._last = null; $("#q").value = "";
  $("#results").hidden = false;
  if (!offset) $("#results").innerHTML = `<h3 class="section-title">${esc(g)} in your library</h3><ul class="list" id="rGenre">${skel(4, "li")}</ul>`;
  const ul = $("#rGenre"); if (!ul) return;
  $("#genreMore") && $("#genreMore").remove();
  try {
    const d = await api(`/api/search/genre?g=${encodeURIComponent(g)}&offset=${offset}`);
    if (seq !== genreSeq) return;
    if (!offset) ul.innerHTML = "";
    ul.insertAdjacentHTML("beforeend", d.songs.map(serverRow).join("") || (offset ? "" : "<li class='muted'>No songs in this genre.</li>"));
    if (d.songs.length >= 50) {
      ul.insertAdjacentHTML("afterend", '<div class="row" id="genreMore"><button>Show more</button></div>');
      $("#genreMore button").onclick = () => genreList(g, offset + d.songs.length);
    }
  } catch (e) { ul.innerHTML = `<li class="err">${esc(e.message)}</li>`; }
}

// ------------------------------------------------------------------------------------------- on the way
async function loadOnway() {
  const el = $(VIEW === "coming" ? "#comingList" : "#onwayList"); el.innerHTML = "<li class='muted'>Loading...</li>";
  try {
    const d = await api("/api/requests");
    el.innerHTML = d.mine.map((r) => r.kind === "albumreq" ? albumRow(r.title, [r.artist, r.note, r.reason].filter(Boolean).join(" · "),
        `<span class="status ${r.state}">${STATUS[r.state] || r.state}</span>`, `data-rid="${r.id}"`) : `<li><div class="what"><b>${esc(r.title)}</b><span>${esc(r.artist)}${r.reason ? " · " + esc(r.reason) : ""}${r.kind === "grow" ? " · picked for you" : ""}</span></div>
      <span class="status ${r.state}">${STATUS[r.state] || r.state}</span></li>`).join("")
      || "<li class='muted'>Nothing on the way. Search for a song and tap Request.</li>";
    $$("li.alb", el).forEach((li) => bindAlbum(li, () => onwaySongs(li)));
  } catch (e) { el.innerHTML = `<li class="err">${esc(e.message)}</li>`; }
}

// ------------------------------------------------------------------------------------------- admin
let ASTATE = "waiting";
$$("[data-astate]").forEach((b) => b.addEventListener("click", () => { ASTATE = b.dataset.astate; $$("[data-astate]").forEach((x) => x.classList.toggle("on", x === b)); loadAdmin(); }));
let adminTurn = 0;
async function loadAdmin() {
  const mine = ++adminTurn;
  const el = $("#adminBody"); el.innerHTML = "<p class='muted'>Loading...</p>";
  try {
    if (ASTATE === "log") {
      const d = await api("/api/admin/log");
      if (mine !== adminTurn) return;
      el.innerHTML = `<table><tr><th>When</th><th>Who</th><th>What</th><th>Details</th></tr>${d.log.map((r) => `<tr><td>${new Date(r.t * 1000).toLocaleString()}</td><td>${esc(r.username || "server")}</td><td>${esc(r.action)}</td><td>${esc(r.detail)}</td></tr>`).join("")}</table>`;
      return;
    }
    if (ASTATE === "limits") return await loadLimits(el, () => mine !== adminTurn);
    const d = await api("/api/admin/requests?state=" + ASTATE);
    if (mine !== adminTurn) return;
    const s = d.status;
    $("#adminStatus").textContent = `${s.counts.waiting} waiting, ${s.counts.queued} queued, ${s.counts.downloading} downloading. ` +
      `${s.last_hour} of ${s.per_hour_server} downloads used this hour. Requested music: ${(s.storage_bytes / 1e9).toFixed(1)} of ${(s.storage_cap_bytes / 1e9).toFixed(0)} GB.`;
    el.innerHTML = `<ul class="list">${d.requests.map((r) => `<li><div class="what"><b>${esc(r.title)}</b><span>${esc(r.artist)} · ${esc(r.who || "")} · ${esc(r.songs || r.source)}${r.reason ? " · " + esc(r.reason) : ""}</span></div>
      ${r.state === "waiting" ? `<button data-deny="${r.id}">Deny</button><button class="primary" data-ok="${r.id}">Approve</button>` : `<span class="status ${r.state}">${STATUS[r.state]}</span>`}</li>`).join("") || "<li class='muted'>Nothing here.</li>"}</ul>`;
    $$("[data-ok],[data-deny]", el).forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { const r = await api("/api/admin/decide", { id: +(b.dataset.ok || b.dataset.deny), approve: !!b.dataset.ok }); toast(r.message); loadAdmin(); }
      catch (e) { toast(e.message); b.disabled = false; }
    });
  } catch (e) { if (mine === adminTurn) el.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
}
const LIMIT_LABELS = { enabled: "Requests on", who: "Who can request", per_day: "Songs a day per person", per_week: "Songs a week per person",
  bulk_per_day: "Album or top 10 requests a day", per_hour_server: "Downloads an hour (whole server)", storage_cap_gb: "Storage cap for requests (GB)",
  max_minutes: "Longest song (minutes)", youtube_music: "YouTube Music results", soundcloud: "SoundCloud results", albums: "Whole albums (from MusicBrainz)", grow_enabled: "Nightly new songs",
  grow_per_night: "Nightly new songs per person", trusted: "Trusted users (skip approval)", banned: "Blocked users", blocked_terms: "Blocked words",
  pool: "Starter Mix songs from", previews: "Keep-or-skip songs", starter_size: "Starter Mix size", popular_row: "Popular on this server" };
async function loadLimits(el, old = () => false) {
  const d = await api("/api/admin/settings");
  if (old()) return;
  const field = (block, k, v) => {
    const id = `${block}-${k}`;
    if (typeof v === "boolean") return `<label for="${id}">${LIMIT_LABELS[k] || k}<input id="${id}" type="checkbox" data-b="${block}" data-k="${k}" ${v ? "checked" : ""} class="check"></label>`;
    if (k === "who") return `<label for="${id}">${LIMIT_LABELS[k]}<select id="${id}" data-b="${block}" data-k="${k}">${[["off", "Admins only"], ["approval", "Everyone, admin approves"], ["trusted", "Trusted skip approval"]].map(([o, t]) => `<option value="${o}" ${o === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>`;
    if (k === "pool") return `<label for="${id}">${LIMIT_LABELS[k]}<select id="${id}" data-b="${block}" data-k="${k}"><option value="shared" ${v === "shared" ? "selected" : ""}>Whole server</option><option value="own" ${v === "own" ? "selected" : ""}>Their own library</option></select></label>`;
    return `<label for="${id}">${LIMIT_LABELS[k] || k}<input id="${id}" data-b="${block}" data-k="${k}" value="${esc(Array.isArray(v) ? v.join(", ") : v)}"></label>`;
  };
  el.innerHTML = `<div class="kv"><h3 class="section-title">Requests</h3>${Object.entries(d.requests).map(([k, v]) => field("requests", k, v)).join("")}
    <h3 class="section-title">New listeners</h3>${Object.entries(d.onboarding).map(([k, v]) => field("onboarding", k, v)).join("")}</div>
    <div class="row end"><button class="primary" id="saveLimits">Save limits</button></div>`;
  $("#saveLimits").onclick = async () => {
    try {
      for (const block of ["requests", "onboarding"]) {
        const changes = {};
        $$(`[data-b="${block}"]`, el).forEach((i) => changes[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value);
        await api("/api/admin/settings", { block, changes });
      }
      toast("Limits saved.");
    } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------------------------------------- me
function loadMe() {
  $("#meName").textContent = ME.user.name;
  $("#meAvatar").textContent = String(ME.user.name || "?").trim().charAt(0).toUpperCase();
  $("#meRole").textContent = { admin: "Admin", trusted: "Trusted listener", user: "Listener" }[ME.user.role] +
    (ME.user.listener ? "" : ". " + (ME.listener_note || "Your login isn't set up as a Sonomill listener yet.") + " Search and requests are off until then.");
  $("#startPicks").hidden = !ME.user.listener;
  if (!ME.user.listener && window.SonoLook) {      // PRE-08: no Home data to wait for; the Appearance card still works
    $("#youBody").innerHTML = '<section class="glass thick panel" id="lookCard"></section><section id="pwCard"></section>';
    window.SonoLook.render($("#lookCard"));
    if (window.SonoAccount) window.SonoAccount.render($("#pwCard"), ME);   // 10 Dec 2026: admins without a listener record too
  }
}
$("#redo").onclick = () => onbStart();
// 24 Dec 2026: asks first (it deletes the picks at once and can't be undone), and answers where the button is
$("#reset").onclick = async () => {
  if (!window.confirm("Clear your starting picks? Your mixes stop using them. This can't be undone, but you can pick again.")) return;
  try { const r = await api("/api/onboarding/reset", {}); toast(r.message); } catch (e) { toast(e.message); }
};
// 10 Dec 2026: signing out puts back the plain look and reloads, which drops everything kept in memory for this listener
$("#logout").onclick = async () => { await api("/api/logout", {}).catch(() => {}); ME = null; if (window.SonoLook) window.SonoLook.use(""); forgetPlace(); location.reload(); };

// ------------------------------------------------------------------------------------------- boot
// 30 Nov 2026: on the Funnel address, move to the direct path the songs use when it is up and answers from this device
// within 2 s (it skips the Funnel relay). Funnel stays the fallback: everyone keeps opening the same link, and a direct path
// that is down simply fails the probe. Add ?funnel to the address to stay on Funnel for this tab.
async function goDirect() {
  if (!location.hostname.endsWith(".ts.net") || /[?&]funnel\b/.test(location.search)) return false;
  if (matchMedia("(display-mode: standalone)").matches) return false;      // the installed app stays at its own address (84c)
  try { if (sessionStorage.getItem("sono.funnel")) return false; } catch (e) { /* storage blocked */ }
  // 22 Dec 2026 (roadmap 69): where the direct path doesn't answer (some home routers), every load and refresh waited 2 s
  // for it. That is remembered for 10 minutes, so only the first load asks.
  const NO = "sono.nodirect";
  try { if (Date.now() - (+localStorage.getItem(NO) || 0) < 600000) return false; } catch (e) { /* storage blocked */ }
  const no = () => { try { localStorage.setItem(NO, String(Date.now())); } catch (e) { /* storage blocked */ } return false; };
  let tried = false;
  try {
    const r = await (await fetch(U("/api/route"), { cache: "no-store" })).json();
    if (!r.direct || new URL(r.direct).host === location.host) return false;      // none, or this is the direct address already
    tried = true;
    const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 2000);
    const p = await fetch(r.direct + "api/ping", { mode: "cors", cache: "no-store", signal: ctl.signal });
    clearTimeout(t);
    if (!p.ok || !(await p.json()).sonomill) return no();
    location.replace(r.direct + location.search + location.hash);
    return true;
  } catch (e) { return tried ? no() : false; }
}
function onbPreview() {
  const s = document.createElement("script");
  s.src = "static/preview.js"; s.onload = () => window.SonoPreview.start(); s.onerror = () => show("login");
  document.head.append(s);
}
(async () => {
  if (/[?&]preview=welcome\b/.test(location.search)) return onbPreview();
  if (/[?&]funnel\b/.test(location.search)) { try { sessionStorage.setItem("sono.funnel", "1"); } catch (e) { /* ignore */ } }
  // asked while the direct path is tried, so the page doesn't wait for one and then the other
  const me = fetch(U("/api/me"), { credentials: "same-origin" }).then(async (r) => { const d = await r.json(); if (r.ok) return d; window.SonoDevices.offer(d.keep_days); return null; }).catch(() => null);
  if (await goDirect()) return;
  try { ME = await me; if (ME) start(); else show("login"); } catch (e) { show("login"); }
})();
// 30 Dec 2026: with moving pages a view shows a moment after show(), so home.js could look too early and leave Home empty until another tab
addEventListener("load", () => { if (window.loadHome && ME && ME.user.listener && VIEW && !["login", "onb"].includes(VIEW)) window.loadHome(VIEW); });
