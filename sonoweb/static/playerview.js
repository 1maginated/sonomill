// playerview.js - what the player looks like: the bar at the bottom, the full view with the songs in orbit (or one big cover), the
// queue, the station's card on Home and the play buttons in Find (30 Dec 2026, roadmap 79d; look picked by the owner on 29 Dec).
// It only draws: everything it shows comes from SonoPlayer.get(), and every press goes back to SonoPlayer (player.js).
//
// The orbit is the ring of Sonomill's own mark. The next four songs sit on it, the nearest one first; when the song changes they
// travel along the ring and the first lands in the middle. While a song plays the ring sways and the next song comes nearer as this
// one ends (--go, player.css). It stands still when calm motion is on or the device asks for less.
"use strict";
(() => {
  const P = window.SonoPlayer, K = window.SonoPlayerLook, Q = window.SonoPlayerQueue, W = window.SonoPlayerWords, g = () => P.get();
  const ICON = {
    play: '<path class="fill" d="M7.5 4.8v14.4L19 12z"/>', pause: '<path class="thick" d="M8.5 5.5v13M15.5 5.5v13"/>',
    next: '<path class="fill" d="M5.5 5v14l10-7z"/><path d="M18.5 5v14"/>', prev: '<path class="fill" d="M18.5 5v14l-10-7z"/><path d="M5.5 5v14"/>',
    no: '<circle cx="12" cy="12" r="8.5"/><path d="m6 6 12 12"/>',
    heart: '<path d="M12 20s-7-4.5-9-9a4.8 4.8 0 0 1 9-3 4.8 4.8 0 0 1 9 3c-2 4.5-9 9-9 9z"/>',
    more: '<circle class="fill" cx="12" cy="12" r="2"/><path d="M8.3 15.7a5.2 5.2 0 0 1 0-7.4M15.7 8.3a5.2 5.2 0 0 1 0 7.4M5.3 18.7a9.5 9.5 0 0 1 0-13.4M18.7 5.3a9.5 9.5 0 0 1 0 13.4"/>',      // the station, never a heart: a heart is love.js
    queue: '<path d="M4 6h16M4 12h10M4 18h7"/><path class="fill" d="M17 13.500v7l5-3.500z"/>',
    vol: '<path d="M4 9.500v5h3.500l4.5 4v-13l-4.5 4zM15.5 9a4.2 4.2 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11"/>', mute: '<path d="M4 9.500v5h3.500l4.5 4v-13l-4.5 4zM16 9.500l5 5M21 9.500l-5 5"/>',
    down: '<path d="m6 9 6 6 6-6"/>', up: '<path d="m6 15 6-6 6 6"/>', moon: '<path d="M20 14.500A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.500z"/>', x: '<path d="m6 6 12 12M18 6 6 18"/>',
    words: '<path d="M4.500 5h15a1 1 0 0 1 1 1v9.500a1 1 0 0 1-1 1H12L7.500 20v-3.500h-3a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z"/><path d="M10.500 9c-1.700.3-2.500 1.200-2.500 2.700h2.200V9.800M16 9c-1.700.3-2.500 1.200-2.500 2.700h2.200V9.800"/>',
    dots: '<circle class="fill" cx="5" cy="12" r="1.5"/><circle class="fill" cx="12" cy="12" r="1.5"/><circle class="fill" cx="19" cy="12" r="1.5"/>',
    shuffle: '<path d="M4 7h3.200c1.300 0 2.500.700 3.200 1.800l3.200 6.400A3.600 3.600 0 0 0 16.800 17H20M4 17h3.200c1.300 0 2.500-.700 3.200-1.800M13.600 8.800A3.600 3.600 0 0 1 16.800 7H20M17.500 4.500 20 7l-2.500 2.500M17.500 14.500 20 17l-2.500 2.500"/>',
    repeat: '<path d="M4.500 11V9.500A3 3 0 0 1 7.500 6.500h11M16 4l2.500 2.500L16 9M19.500 13v1.500a3 3 0 0 1-3 3h-11M8 20l-2.500-2.500L8 15"/>',
    one: '<path d="M4.500 11V9.500A3 3 0 0 1 7.500 6.500h11M16 4l2.500 2.500L16 9M19.500 13v1.500a3 3 0 0 1-3 3h-11M8 20l-2.500-2.500L8 15"/><path d="m11 10.800 1.300-.800v4"/>',
    back10: '<path d="M7.200 5.700A8.200 8.200 0 1 1 3.800 12M7.600 2.500 7 5.900l3.400.600"/><text x="12" y="15.200">10</text>',
    on10: '<path d="M16.800 5.700A8.200 8.200 0 1 0 20.200 12M16.400 2.500 17 5.900l-3.400.600"/><text x="12" y="15.200">10</text>',
    grip: '<g class="fill"><circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></g>',
    disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
  };
  const ic = (n) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${ICON[n]}</svg>`;
  const btn = (act, icon, label, cls = "plib") => `<button type="button" class="${cls}" data-pl="${act}" aria-label="${label}" title="${label}">${ic(icon)}</button>`;
  const call = (b, words) => { if (b.getAttribute("aria-label") !== words) { b.setAttribute("aria-label", words); b.title = words; } };
  const art = (s, size) => (s && s.cover ? U("/api/cover/") + encodeURIComponent(s.cover) + (size ? "?size=800" : "") : "");
  const pic = (s, cls, size, lazy) => (art(s) ? `<img class="${cls}" alt=""${lazy ? ' loading="lazy" decoding="async"' : ""} src="${art(s, size)}">` : `<span class="${cls} plblank">${ic("disc")}</span>`);
  const two = (n) => String(n).padStart(2, "0"), clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return (h ? h + ":" + two(m) : m) + ":" + two(s % 60); };
  const make = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; };
  const title = (st) => (st.start && st.start.label ? "Songs like " + st.start.label : "Your station");
  const wide = matchMedia("(min-width: 1100px)"), phone = matchMedia("(max-width: 767px)");
  const place = () => `<span class="plseek"><i class="plcuts" aria-hidden="true"></i><input type="range" class="plrange" data-plr="seek" min="0" max="1000" value="0" step="1" aria-label="Position in the song"><span class="pltip" aria-hidden="true" hidden><b></b><span></span></span></span>`;

  // ------------------------------------------------------------------------------------------ the orbit
  const RING = (half) => `<svg class="plring ${half}" viewBox="0 0 100 100" aria-hidden="true"><g transform="rotate(-18 50 50)">${half === "front" ? '<path class="under" pathLength="1" d="M3 50A47 17 0 0 0 97 50"/><path pathLength="1" d="M3 50A47 17 0 0 0 97 50"/>' : '<path pathLength="1" d="M3 50A47 17 0 0 1 97 50"/>'}</g></svg>`;
  // big pictures take the place of the ones before them once they are there, so the middle is never empty
  function swapIn(box, songs, still = () => true, done = () => {}) {
    const els = songs.map((s) => make(pic(s, "plart", true))), put = () => { if (still()) box.replaceChildren(...els); done(); };
    if (!box.firstChild) return put();
    Promise.race([Promise.all(els.map((x) => (x.decode ? x.decode().catch(() => {}) : 0))), new Promise((r) => setTimeout(r, 2500))]).then(put);
  }
  class Orbit {
    constructor(press) {
      this.el = make(`<div class="plorbit">${RING("back")}<div class="plsun"></div>${RING("front")}</div>`);
      this.sun = this.el.querySelector(".plsun"); this.moons = new Map(); this.at = null;
      if (press) this.el.addEventListener("click", (e) => { const b = e.target.closest(".plmoon"); if (b) press(+b.dataset.i); });
      this.press = press;
    }
    // how far the song in the middle is, 0 to 1: the ones on the ring come nearer
    go(part) { part = part.toFixed(3); if (part !== this.part) this.el.style.setProperty("--go", this.part = part); }
    // sun: the song in the middle; next: the songs after it, nearest first
    draw(sun, next) {
      const still = calm() || !this.el.isConnected || !this.at, keys = new Map();
      next = next.slice(0, 4);
      next.forEach((s, i) => { let k = s.id; while (keys.has(k)) k += "+"; keys.set(k, [s, i]); });
      const id = sun ? sun.id : "";
      if (id !== this.at) {
        const lands = this.moons.get(id), put = () => swapIn(this.sun, [sun], () => this.at === id, () => { if (lands) lands.remove(); });
        this.el.querySelectorAll(".land").forEach((el) => el.remove());
        this.at = id;
        if (lands && !still) {
          this.moons.delete(id); lands.className = "plmoon land"; lands.tabIndex = -1;
          clearTimeout(this.t); this.t = setTimeout(put, 620);
        } else { if (lands) { this.moons.delete(id); lands.remove(); } clearTimeout(this.t); put(); }
      }
      for (const [k, el] of this.moons) if (!keys.has(k)) { this.moons.delete(k); if (still) el.remove(); else { el.classList.add("gone"); setTimeout(() => el.remove(), 400); } }
      for (const [k, [s, i]] of keys) {
        let el = this.moons.get(k);
        if (!el) {
          el = make(`<${this.press ? 'button type="button"' : "span"} class="plmoon m5">${pic(s, "plart")}</${this.press ? "button" : "span"}>`);
          this.el.append(el); this.moons.set(k, el);
          if (!still) void el.offsetWidth;                          // starts far away, then travels in
        }
        const behind = !still && el.classList.contains("m3") && i < 2;       // the far side of the ring runs behind the cover
        el.className = `plmoon m${i + 1}${behind ? " behind" : ""}`; el.dataset.i = i;
        if (behind) setTimeout(() => el.classList.remove("behind"), 620);
        if (this.press) el.setAttribute("aria-label", `Play ${s.title}${s.artist ? " by " + s.artist : ""}`);
      }
    }
  }
  // look B: one big cover (the full view) or a small stack (Home)
  class Cover {
    go() {}
    constructor(stack) { this.stack = stack; this.el = make(`<div class="${stack ? "plstack" : "plbig"}"></div>`); this.at = ""; }
    draw(sun, next) {
      const songs = this.stack ? [sun, ...next.slice(0, 2)].filter(Boolean) : [sun], now = songs.map((s) => (s ? s.id : "")).join();
      if (now === this.at) return;
      this.at = now; swapIn(this.el, songs, () => this.at === now);
    }
  }

  // ------------------------------------------------------------------------------------------ the parts, made once
  const CTL = `<div class="plctl">${btn("back10", "back10", "Back 10 seconds", "plib pl10")}${btn("prev", "prev", "Previous song")}${btn("toggle", "play", "Play", "plplay")}${btn("skip", "next", "Next song")}${btn("on10", "on10", "On 10 seconds", "plib pl10")}</div>`;
  const VOL = `<div class="plloud">${btn("mute", "vol", "Mute")}<input type="range" class="plrange plvol" data-plr="vol" min="0" max="100" step="1" aria-label="Volume"></div>`;
  const HEART = `<button type="button" class="plib plheart" data-love="" data-say aria-pressed="false" aria-label="Love" title="Love">${ic("heart")}</button>`;
  const ORDER = btn("shuffle", "shuffle", "Shuffle") + btn("repeat", "repeat", "Repeat");
  const TIMES = (inner) => `<div class="pltime"><span data-at></span>${inner}<span data-len></span></div>`;
  const bar = make(`<section class="plbar glass thick" id="plBar" aria-label="Player" hidden>
      <div class="plsong"><button type="button" class="plwhat" data-pl="full" aria-label="Open the player"><span data-art></span><span class="what"><b data-title></b><span data-artist></span></span></button>${HEART}</div>
      <div class="plmid">${CTL}${TIMES(place())}</div>
      <div class="plend">${btn("no", "no", "Not for me")}${btn("more", "more", "Play more like this")}${btn("words", "words", "Words", "plib plw")}${btn("queue", "queue", "Queue")}${VOL}</div>
      <i class="plhair" aria-hidden="true"></i></section>`);
  const full = make(`<section class="plfull" id="plFull" role="dialog" aria-modal="true" aria-label="Player" hidden>
      <div class="plbg" aria-hidden="true"><i></i><i></i><i></i></div>
      <div class="pltop"><div class="glass plclear">${btn("close", "down", "Close the player")}</div><p><span class="muted">Playing from</span><b data-from></b></p><div class="glass plclear">${btn("sleep", "moon", "Sleep timer")}${btn("dots", "dots", "More for this song")}</div></div>
      <div class="plbody"><div class="plstage"></div>
        <div class="plside"><div class="pltxt"><div class="plname"><div><h2 data-title></h2><p data-artist></p></div>${HEART}</div><p class="plwhy" data-why></p></div>
          <div class="plprog">${place()}${TIMES('<button type="button" class="plpart" data-pl="parts" hidden><b></b><span></span></button><button type="button" class="plspeed" data-pl="speed" hidden></button>')}</div>${CTL.replace("plctl", "plctl plbigc glass plclear lens")}
          <div class="pltools glass plclear lens">${btn("no", "no", "Not for me")}${btn("more", "more", "Play more like this")}${ORDER}${btn("words", "words", "Words", "plib plw")}${VOL}${btn("queue", "queue", "Queue", "plib plq")}</div>
          <button type="button" class="plnx" data-pl="queue" aria-label="Next in the queue"><span class="muted small">Next</span><span data-nart></span><span class="what"><b data-ntitle></b><span data-nartist></span></span></button></div></div></section>`);
  const queue = make(`<aside class="plqueue glass thick lens" id="plQueue" aria-label="Queue" hidden>
      <div class="plqh plqtop"><h2>Queue</h2>${btn("closeq", "x", "Close the queue")}</div><p class="sr" id="plGripT">Drag to move. The up and down arrows move it too, and a press opens its menu.</p><p class="sr" role="status" data-moved></p>
      <div class="plqbody"><div data-pastbox><div class="plqh"><h2>Played before</h2></div><ul class="pllist plpast" data-list="past"></ul></div>
      <div class="plqrest"><div data-nowbox><div class="plqh"><h2>Now playing</h2><button type="button" class="linkbtn" data-pl="before">${ic("up")}<span></span></button></div><ul class="pllist plnow" data-list="now"></ul></div>
      <div data-nextbox><div class="plqh"><h2>Up next</h2><button type="button" class="linkbtn" data-pl="clear">Clear</button></div><ul class="pllist" data-list="next"></ul></div>
      <div data-listbox><div class="plqh"><h2 data-from3></h2><div class="plqb">${ORDER}<button type="button" class="linkbtn" data-pl="clearlist">Clear</button></div></div><p class="muted small" data-rest></p><ul class="pllist" data-list="list"></ul></div>
      <div class="plqh"><h2 data-from2></h2><label class="plkeep"><span class="muted small">Keep playing</span><input type="checkbox" class="switch" role="switch" data-keep></label></div>
      <p class="muted small" data-note role="status"></p><ul class="pllist" data-list="station"></ul></div></div></aside>`);
  const card = make(`<section class="plstation glass thick rise" id="plStation" aria-labelledby="plStationT">
      <div class="plpic"></div><div class="plwords"><h2 class="ptitle" id="plStationT"></h2><p class="muted" data-lead></p>
        <div class="row"><button type="button" class="primary plgo" data-pl="station"></button><button type="button" class="plgo" data-pl="from">Start from a song or artist</button></div>
        <div class="plfam"><span class="muted" id="plFamT">How familiar</span><div class="seg" role="radiogroup" aria-labelledby="plFamT">${[["favourites", "Favourites"], ["balanced", "Balanced"], ["explore", "Explore"]].map(([v, t]) => `<button type="button" role="radio" data-share="${v}">${t}</button>`).join("")}</div></div></div></section>`);
  const dlg = make(`<dialog class="glass thick addsheet plsheet" aria-labelledby="plDlgT"></dialog>`);
  const body = queue.querySelector(".plqbody"), rest = body.querySelector(".plqrest");       // what scrolls; from the song that plays on
  let bigLook = null, homeLook = null, count = null, told = "", side = 1, open = false;       // side: where the next title comes in from
  [...full.querySelectorAll(".lens"), queue].forEach(K.lens); full.querySelector(".plbody").append(W.box);

  const LISTS = ["next", "list", "station"], FIRST = 100, NEAR = 8;            // in the order they play; how many rows of a long list are drawn at first
  let drawn = FIRST;                                                // the rest is drawn as the listener scrolls to it
  const ahead = (st) => LISTS.flatMap((l) => st[l].slice(0, NEAR));
  const each = (sel, f) => { for (const root of [bar, full, queue, card]) root.querySelectorAll(sel).forEach(f); };
  const put = (root, sel, words) => { const el = root.querySelector(sel); if (el && el.textContent !== words) el.textContent = words; };
  // list: past, next, list, station, or ask (songs to start again from: nothing to sort there)
  function row(s, list, i) {
    const t = esc(s.title), past = list === "past", press = past ? `data-again="${i}"` : `data-jump="${list}" data-i="${i}"`;
    return `<li data-k="${esc(s.id)}"${list === "ask" ? "" : ` data-l="${list}" data-i="${i}" data-menu`}><button type="button" class="plrow" ${press} aria-label="Play ${t}${s.artist ? " by " + esc(s.artist) : ""}${past ? " again" : ""}">${pic(s, "plth", false, true)}<span class="what"><b>${t}</b><span>${esc(s.artist)}</span></span>${list === "ask" ? `<span class="plt">${clock(s.duration)}</span>` : ""}</button>
      ${list === "ask" ? "" : past ? `<button type="button" class="plib dots" aria-haspopup="menu" aria-expanded="false" aria-label="More for ${t}">${ic("dots")}</button>`
    : `<button type="button" class="plib plrm" data-drop="${list}" data-i="${i}" aria-label="Take ${t} out of the queue">${ic("x")}</button><button type="button" class="plib dots plgrip" data-grip="${list}" data-i="${i}" aria-haspopup="menu" aria-expanded="false" aria-describedby="plGripT" aria-label="Move ${t}">${ic("grip")}</button>`}</li>`;
  }
  const nowRow = (s) => `<li data-k="${esc(s.id)}"><div class="plrow" aria-current="true"><span class="plbars">${pic(s, "plth")}<i></i><i></i><i></i></span><span class="what"><b>${esc(s.title)}</b><span>${esc(s.artist)}</span></span></div>${btn("toggle", "play", "Play", "plplay")}</li>`;

  function looks(st) {
    const Big = st.orbit ? Orbit : Cover;
    if (!(bigLook instanceof Big)) {
      bigLook = st.orbit ? new Orbit((i) => pressMoon(i)) : new Cover(false); full.querySelector(".plstage").replaceChildren(bigLook.el);
      homeLook = st.orbit ? new Orbit(null) : new Cover(true); card.querySelector(".plpic").replaceChildren(homeLook.el);
      full.classList.toggle("plone", !st.orbit);
    }
  }
  function pressMoon(i) { const st = g(); for (const l of LISTS) { const n = Math.min(NEAR, st[l].length); if (i < n) return P.jump(l, i); i -= n; } }

  function drawSong() {
    const st = g(), s = st.now, after = ahead(st);
    looks(st);
    bar.hidden = !st.live || !s; document.documentElement.toggleAttribute("data-player", !bar.hidden);
    if (!s && open && !st.busy) closeFull();
    each("[data-title]", (el) => { el.textContent = s ? s.title : "Finding your next song"; }); put(full, "[data-artist]", s ? s.artist : ""); if (partAt < 0) put(bar, "[data-artist]", s ? s.artist : "");
    if (told !== (s ? s.id : "")) { told = s ? s.id : ""; bar.querySelector("[data-art]").innerHTML = pic(s, "plth"); K.paint(art(s), [bar, full, queue]);
      for (const el of [...bar.querySelectorAll(".what > *"), ...full.querySelectorAll(".pltxt h2, .pltxt p")]) K.swap(el, 22 * side); side = 1; findParts(s); }
    put(full, "[data-why]", (s && st.from === "station" && s.why) || "");
    put(full, "[data-from]", st.from === "station" ? title(st) : st.from === "next" ? "Up next" : st.from === "list" && st.of ? st.of.name.charAt(0).toUpperCase() + st.of.name.slice(1) : "Your library");
    if (s) bigLook.draw(s, after);
    if (window.SonoMixes) window.SonoMixes.playing();
    each('[data-pl="more"]', (b) => b.setAttribute("aria-pressed", String(!!(s && s.more))));
    each('[data-pl="no"], [data-pl="more"], [data-pl="skip"], [data-pl="prev"], .pl10', (b) => { b.disabled = !s; });
    drawLove(); drawLists(); drawState(); drawTime(); drawWords();
  }
  // the two hearts are the song's own, and love.js does the rest. One that was just pressed keeps its little movement
  function drawLove() {
    const s = g().now, on = window.SonoLove.is(s);
    each(".plheart", (b) => { const id = s ? s.id : ""; if (b.dataset.love !== id) b.classList.remove("given"); b.dataset.love = id; b.disabled = !s; b.setAttribute("aria-pressed", String(on)); b.title = on ? "Loved" : "Love"; });
  }
  // the song that plays stays where it is in the window: the ones before it pile up above
  const drawLists = () => { if (!Q.busy()) K.glide(body, () => { const y = rest.offsetTop - body.scrollTop; putLists(); body.scrollTop = rest.offsetTop - y; }); };
  function putLists() {
    const st = g(), after = ahead(st), n = after[0], held = queue.contains(document.activeElement) && document.activeElement.dataset;
    if (st.now) bigLook.draw(st.now, after);
    full.querySelector(".plnx").hidden = !n;
    if (n) { full.querySelector("[data-nart]").innerHTML = pic(n, "plth"); put(full, "[data-ntitle]", n.title); put(full, "[data-nartist]", n.artist); }
    queue.querySelector("[data-pastbox]").hidden = !st.past.length; queue.querySelector('[data-list="past"]').innerHTML = st.past.map((s, i) => row(s, "past", i)).join("");
    queue.querySelector("[data-nowbox]").hidden = !st.now; queue.querySelector('[data-list="now"]').innerHTML = st.now ? nowRow(st.now) : "";
    queue.querySelector('[data-pl="before"]').hidden = !st.past.length; put(queue, '[data-pl="before"] span', `${st.past.length} played before`);
    queue.querySelector("[data-nextbox]").hidden = !st.next.length;
    queue.querySelector('[data-list="next"]').innerHTML = st.next.map((s, i) => row(s, "next", i)).join("");
    queue.querySelector("[data-listbox]").hidden = !st.list.length; put(queue, "[data-from3]", st.of ? "From " + st.of.name : "");
    queue.querySelector('[data-list="list"]').innerHTML = st.list.slice(0, drawn).map((s, i) => row(s, "list", i)).join("") + (st.list.length > drawn ? '<li class="plmore" aria-hidden="true"></li>' : "");
    const end = queue.querySelector(".plmore"); if (end && near) { near.disconnect(); near.observe(end); }
    put(queue, "[data-rest]", st.list.length ? `${st.list.length.toLocaleString()} ${st.list.length === 1 ? "song" : "songs"} to go${st.repeat === "list" ? ", then from the top" : ""}${length(st.list)}.` : "");
    each('[data-pl="shuffle"]', (b) => { b.setAttribute("aria-pressed", String(st.shuffle)); b.disabled = !st.of; call(b, st.of || !full.contains(b) ? "Shuffle" : "Shuffle is for a playlist"); });
    each('[data-pl="repeat"]', (b) => { b.setAttribute("aria-pressed", String(!!st.repeat)); if (b.dataset.rep !== (b.dataset.rep = st.repeat || "off")) b.innerHTML = ic(st.repeat === "one" ? "one" : "repeat"); call(b, st.repeat === "one" ? "Repeats this song" : st.repeat ? "Repeats the list" : "Repeat"); });
    put(queue, "[data-from2]", st.start && st.start.label ? title(st) : "From your station"); queue.querySelector("[data-keep]").checked = st.keep;
    queue.querySelector('[data-list="station"]').innerHTML = st.ask.length ? st.ask.map((s, i) => row(s, "ask", i)).join("") : st.keep ? st.station.map((s, i) => row(s, "station", i)).join("") : "";
    put(queue, "[data-note]", note(st));
    // a row that was pressed is gone: the keyboard stays where it was
    if (held && !queue.contains(document.activeElement)) { const kind = ["drop", "jump", "grip", "again"].find((k) => held[k]), to = kind && [...queue.querySelectorAll(kind === "again" ? "[data-again]" : `[data-${kind}="${held[kind]}"]`)]; (to && to[Math.min(+(held.i || held.again), to.length - 1)] || queue.querySelector("[data-keep]")).focus({ preventScroll: true }); }
    drawPlay(st); drawCard(st);
  }
  const length = (l) => { const w = window.SonoMixes && window.SonoMixes.long(l.reduce((n, s) => n + (s.duration || 0), 0)); return w ? ", " + w : ""; };
  // the next part of a long list, before the listener gets there
  const near = window.IntersectionObserver ? new IntersectionObserver((l) => { if (l.some((x) => x.isIntersecting)) further(); }, { root: body, rootMargin: "800px" }) : null;
  if (!near) drawn = Infinity;
  function further() {
    const end = queue.querySelector(".plmore"), all = g().list, from = drawn; if (!end) return;
    drawn += 200; end.insertAdjacentHTML("beforebegin", all.slice(from, drawn).map((s, i) => row(s, "list", from + i)).join(""));
    near.unobserve(end); if (drawn >= all.length) end.remove(); else near.observe(end);       // asked again, in case it is still in sight
  }
  function note(st) {
    if (st.repeat === "one") return "This song plays again until you press Next.";
    if (st.repeat === "list") return "";
    if (st.ask.length) return "Nothing right so far? Start again from one of these.";
    if (!st.keep) return st.next.length || st.list.length ? "Music stops after the songs above." : "Music stops after this song.";
    if (st.list.length && !st.station.length) return "Songs picked for you go on after the ones above.";
    if (st.state === "loading" || (st.thinking && !st.station.length)) return "Reading your library. This takes a moment the first time.";
    if (st.state === "error") return st.message;
    if (st.state === "empty" && !st.station.length) return "That's every song that fits for now. Songs you just heard come back after a rest.";
    return "";
  }
  function drawState() {
    const st = g(), off = st.sleep;
    full.toggleAttribute("data-sounding", st.playing); queue.toggleAttribute("data-sounding", st.playing); card.toggleAttribute("data-sounding", st.playing && st.from === "station");
    drawPlay(st);
    const sp = full.querySelector(".plspeed"); sp.hidden = st.rate === 1; sp.textContent = times(st.rate); call(sp, `Speed: ${times(st.rate)}. Change it`);
    if (window.SonoMixes) window.SonoMixes.playing();
    full.querySelector('[data-pl="sleep"]').toggleAttribute("data-on", !!off);
    full.querySelector('[data-pl="sleep"]').setAttribute("aria-label", off === 1 ? "Sleep timer: stops after this song" : off ? `Sleep timer: stops at ${new Date(off).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}` : "Sleep timer");
    drawCard(st);
  }
  function drawPlay(st) {
    each(".plplay", (b) => { const was = b.dataset.on; if (was !== (b.dataset.on = String(st.playing))) { b.innerHTML = ic(st.playing ? "pause" : "play"); if (was) K.pop(b.firstChild); } call(b, st.playing ? "Pause" : "Play"); b.toggleAttribute("data-busy", st.busy); });
  }
  function drawTime() {
    const st = g(), part = st.length ? Math.min(1, st.at / st.length) : 0;
    drawPart(st);
    each("[data-at]", (el) => { el.textContent = clock(st.at); }); each("[data-len]", (el) => { el.textContent = clock(st.length); });
    each('[data-plr="seek"]', (r) => { if (r.dataset.held) return; r.value = Math.round(part * 1000); r.parentNode.style.setProperty("--p", part * 100 + "%"); r.setAttribute("aria-valuetext", `${clock(st.at)} of ${clock(st.length)}${partAt < 0 ? "" : ", " + nameOf(partAt)}`); });
    bar.querySelector(".plhair").style.setProperty("--p", part * 100 + "%");
    if (bigLook) { bigLook.go(part); homeLook.go(st.from === "station" ? part : 0); }
  }
  // ------------------------------------------------------------------------------------------ the parts of a long mix (/api/play/chapters)
  const LONG = 355, PARTS = new Map(); let parts = [], partAt = -1;           // seconds from which a file can have parts (mix_detect.py); by song id; those of this song, and which one plays
  const partOf = (at) => parts.findLastIndex((p) => at >= p.start);
  const nameOf = (i) => { const p = parts[i]; return !p ? "" : p.title ? (p.artist ? p.artist + " - " : "") + p.title : "Part " + (i + 1); };
  async function findParts(s) {
    setParts([]);
    if (!s || !(s.duration >= LONG)) return;
    try { if (!PARTS.has(s.id)) PARTS.set(s.id, (await api("/api/play/chapters/" + encodeURIComponent(s.id))).parts); } catch (e) { return; }        // the bar does without; asked again next time
    if (told === s.id) { setParts(PARTS.get(s.id)); drawTime(); }
  }
  function setParts(list) {
    const len = (g().now || {}).duration || 0; parts = list.filter((p) => p.start < len); partAt = -1; if (parts.length < 2) parts = [];
    const gap = parts.length > 40 ? 1.5 : 3, cuts = parts.slice(1).map((p) => p.start / len * 100);
    each(".plseek", (el) => {
      el.toggleAttribute("data-parts", !!parts.length);
      if (parts.length) el.style.setProperty("--cuts", `linear-gradient(90deg, ${cuts.map((c, i) => `black ${i ? `calc(${cuts[i - 1].toFixed(3)}% + ${gap}px)` : "0%"} ${c.toFixed(3)}%, transparent ${c.toFixed(3)}% calc(${c.toFixed(3)}% + ${gap}px)`).join(", ")}, black calc(${cuts.at(-1).toFixed(3)}% + ${gap}px))`);
    });
    full.querySelector(".plpart").hidden = !parts.length; put(bar, "[data-artist]", g().now ? g().now.artist : "");
  }
  function drawPart(st) {
    const i = parts.length ? Math.max(0, partOf(st.at)) : -1; if (i === partAt) return;
    const way = i > partAt ? 14 : -14; partAt = i; if (i < 0) return;
    const b = full.querySelector(".plpart"), line = bar.querySelector("[data-artist]");
    put(b, "b", nameOf(i)); put(b, "span", `${i + 1} of ${parts.length}`); line.textContent = nameOf(i); call(b, `${nameOf(i)}, part ${i + 1} of ${parts.length}. Show all parts`);
    K.swap(b.firstChild, way); K.swap(line, way);
  }
  const toPart = (i) => { if (parts[i]) P.seek(parts[i].start); };
  function partsSheet() {
    if (!parts.length) return;
    const song = told;                                              // the next song may have begun while the list was open
    dlg.innerHTML = `<h2 id="plDlgT">In this mix</h2><p class="muted small">${esc(g().now.title)}</p><ol class="pllist plparts">${parts.map((p, i) => `<li><button type="button" class="plrow" data-n="${i}"${i === partAt ? ' aria-current="true"' : ""}><span class="plt">${clock(p.start)}</span><span class="what"><b>${esc(p.title || nameOf(i))}</b><span>${esc(p.artist)}</span></span></button></li>`).join("")}</ol><div class="row end"><button type="button" data-shut>Close</button></div>`;
    dlg.onclick = (e) => { const b = e.target.closest("button"); if (!b) return; dlg.close(); if (b.dataset.n && told === song) toPart(+b.dataset.n); };
    openSheet(); const on = dlg.querySelector("[aria-current]"); if (on) { on.scrollIntoView({ block: "center" }); on.focus({ preventScroll: true }); }
  }
  // the small label over the bar: the time there, and the part
  function tip(el, share) {
    const box = el.querySelector(".pltip"), n = g().length, at = share * n; box.hidden = !n; if (!n) return;
    put(box, "b", parts.length ? nameOf(Math.max(0, partOf(at))) : ""); put(box, "span", clock(at));
    const w = el.offsetWidth, half = box.offsetWidth / 2; box.style.setProperty("--left", Math.max(half, Math.min(w - half, share * w)) + "px");
  }
  function drawVolume() {
    const st = g(), v = st.muted ? 0 : Math.round(st.vol * 100);
    each(".plloud", (el) => { el.hidden = !st.loud; });
    each(".plvol", (r) => { r.value = v; r.style.setProperty("--p", v + "%"); r.setAttribute("aria-valuetext", v + "%"); });
    each('[data-pl="mute"]', (b) => { b.innerHTML = ic(v ? "vol" : "mute"); call(b, v ? "Mute" : "Sound on"); });
  }
  function drawCard(st) {
    looks(st);
    const on = st.now && st.from === "station", sun = on ? st.now : st.station[0] || st.now, rest = on ? st.station : st.station.slice(1);
    put(card, "#plStationT", title(st));
    put(card, "[data-lead]", st.state === "loading" ? "Reading your library. This takes a moment the first time." : st.state === "error" ? st.message
      : count === 0 ? "Your station starts once there are songs in your library."
        : `Endless play from ${count ? `the ${count.toLocaleString()} songs in` : ""} your library. It follows what you finish and what you skip.`);
    const b = card.querySelector('[data-pl="station"]'), words = on && st.playing ? "Pause" : "Play";
    if (b.textContent !== words) b.innerHTML = ic(on && st.playing ? "pause" : "play") + words;
    b.disabled = count === 0;
    card.querySelectorAll("[data-share]").forEach((x) => { const y = x.dataset.share === st.share; x.setAttribute("aria-checked", String(y)); x.tabIndex = y ? 0 : -1; });
    card.classList.toggle("plwait", !sun);
    homeLook.draw(sun, rest);
  }
  async function howMany(tries = 20) {
    try { const d = await api("/api/play/station"); if (d.state === "loading" && tries) setTimeout(() => howMany(tries - 1), 3000); else if (d.state === "ready") { count = d.songs; drawCard(g()); } } catch (e) { /* the card does without the number */ }
  }

  // ------------------------------------------------------------------------------------------ opening and closing
  const BEHIND = ["#top", "#app"];
  const behind = (off) => { for (const s of BEHIND) document.querySelector(s).inert = off; bar.inert = off; };
  const grown = (shut, done) => K.grow({ bar, small: bar.querySelector(".plth"), full, big: full.querySelector(".plsun, .plbig"), shut, done });
  function openFull() {
    if (open || !g().now) return;
    open = true; full.hidden = false; full.inert = false; behind(true); full.classList.add("fresh"); beside(); W.full(true);
    history.pushState(Object.assign({}, history.state, { player: 1 }), "");       // a phone's Back closes the player, not the page
    drawSong(); grown(false);
    full.querySelector('[data-pl="close"]').focus({ preventScroll: true });
  }
  // The page and the bar can be used at once; the full view is only seen going. now: no movement, the page behind it changes
  function closeFull(back = true, now = false) {
    if (!open) { if (now) full.hidden = true; return; }
    open = false; W.full(false); full.inert = true; behind(false); showQueue(false, false); full.classList.remove("fresh");
    const gone = () => { if (!open) full.hidden = true; };
    if (now) gone(); else grown(true, gone);
    if (back && history.state && history.state.player) history.back();
    if (!bar.hidden && app.dataset.view !== "login") bar.querySelector(".plwhat").focus({ preventScroll: true });
  }
  addEventListener("popstate", (e) => closeFull(false, e.hasUAVisualTransition));       // a swipe back on an iPhone moves the page itself
  function showQueue(on, focus = true) {
    queue.hidden = !on; queue.classList.toggle("infull", open); full.classList.toggle("withq", on);
    document.documentElement.toggleAttribute("data-queue", on && !open);          // a wide page makes room for it (player.css)
    each('[data-pl="queue"]', (b) => { if (!b.classList.contains("plnx")) b.setAttribute("aria-expanded", String(on)); });
    if (on) { body.scrollTop = 0; drawLists(); body.scrollTop = rest.offsetTop; } else if (near) drawn = FIRST;       // it opens at the song that plays
    if (on && focus) queue.querySelector('[data-pl="closeq"]').focus({ preventScroll: true });
    if (!on && focus) { const b = open || !bar.hidden ? (open ? full : bar).querySelector('[data-pl="queue"]') : card.querySelector('[data-pl="station"]'); if (b) b.focus({ preventScroll: true }); }
  }
  // what stands beside the orbit on a wide screen: the words while they are on and there are some, else the queue
  function beside() { full.classList.toggle("withw", W.showing()); showQueue(wide.matches && g().orbit && !W.showing(), false); }
  // another song, with words where the last had none or the other way round. A queue that lies over the words was opened by hand: it stays
  function words() {
    if (Q.busy()) return void setTimeout(words, 300);                // a song of the queue is in the hand
    if (open && full.classList.contains("withw") !== W.showing()) K.shift([full.querySelector(".plstage"), full.querySelector(".plside")], () => { if (wide.matches || queue.hidden) beside(); else full.classList.toggle("withw", W.showing()); }, W.box);
    drawWords();
  }
  function drawWords() {
    const on = W.showing(), none = open && W.has() === false;
    each(".plw", (b) => { b.setAttribute("aria-pressed", String(open && on)); b.disabled = !g().now || none; call(b, none ? "No words for this song" : on ? "Hide the words" : "Words"); });
  }
  W.wire(words);
  wide.addEventListener("change", () => { if (open) beside(); });

  // ------------------------------------------------------------------------------------------ small sheets
  function sheet(head, sub, items) {
    dlg.innerHTML = `<h2 id="plDlgT">${esc(head)}</h2>${sub ? `<p class="muted small">${esc(sub)}</p>` : ""}<ul class="picks">${items.map((x, i) => `<li><button type="button" data-n="${i}"${x[2] ? ' aria-current="true"' : ""}>${esc(x[0])}</button></li>`).join("")}</ul><div class="row end"><button type="button" data-shut>Close</button></div>`;
    dlg.onclick = (e) => { const b = e.target.closest("button"); if (!b) return; if (b.hasAttribute("data-shut")) dlg.close(); else if (b.dataset.n) { dlg.close(); items[+b.dataset.n][1](); } };
    openSheet();
  }
  function openSheet() { const from = document.activeElement; dlg.onclose = () => { if (from && document.contains(from) && !from.closest("[inert]") && (document.activeElement === document.body || dlg.contains(document.activeElement))) from.focus({ preventScroll: true }); }; dlg.showModal(); }
  function sleepSheet() {
    const st = g();
    sheet("Sleep timer", "Music stops by itself.", [...(st.sleep ? [["Turn it off", () => P.setSleep(0)]] : []), ["After this song", () => P.setSleep(1)], ...[15, 30, 45, 60].map((m) => [`In ${m} minutes`, () => P.setSleep(m)])]);
  }
  const times = (r) => `${r.toLocaleString()}\u00d7`;
  function speedSheet() {
    const s = g().now; if (!s) return;
    sheet("Speed", "For this song. The next one plays at its own speed.", [.75, .9, 1, 1.1, 1.25, 1.5, 2].map((r) => [r === 1 ? "Normal" : times(r), () => { if (g().now && g().now.id === s.id) P.setRate(r); }, r === g().rate]));
  }
  function songSheet() {
    const st = g(), s = st.now; if (!s) return;
    sheet(s.title, s.artist, [["Add to a playlist", () => window.SonoAddTo && window.SonoAddTo.open(s.id, s.title + (s.artist ? " - " + s.artist : ""), full.querySelector('[data-pl="dots"]'))],
      ["Play more like this", () => { if (g().now === s) P.moreLike(); }, s.more],
      [`Speed${st.rate === 1 ? "" : ": " + times(st.rate)}`, speedSheet],
      ["Start a station from this song", () => { P.playStation({ song: s.id, label: s.title }, s); }],
      [st.orbit ? "Show one big cover" : "Show the songs in orbit", () => window.SonoPlaying.set({ orbit: !st.orbit })]]);
  }
  // the songs turned down with Not for me. Taken back, a song stays in the list, so a wrong press is taken back the same way
  async function turnedSheet() {
    const shut = '<div class="row end"><button type="button" data-shut>Close</button></div>', head = '<h2 id="plDlgT">Songs you turned down</h2>';
    dlg.innerHTML = `${head}<p class="muted small" role="status">Reading the list...</p>${shut}`; let songs = [];
    dlg.onclick = async (e) => {
      const b = e.target.closest("button"); if (!b) return; if (b.hasAttribute("data-shut")) return dlg.close();
      const s = songs[+b.dataset.n], back = !s.back; b.disabled = true;
      try { await api("/api/play/mark", { song: s.id, kind: "no", on: !back }); s.back = back; b.textContent = back ? "Turn down again" : "Take back"; put(b.closest("li"), "[data-since]", back ? "Can play again" : since(s)); call(b, `${b.textContent}: ${s.title}`); }
      catch (x) { toast(x.message); } finally { b.disabled = false; b.focus({ preventScroll: true }); }
    };
    const since = (s) => `Since ${new Date(s.since * 1000).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}`;
    openSheet();
    try {
      const d = await api("/api/play/no"); songs = d.songs;
      dlg.innerHTML = `${head}<p class="muted small">${!songs.length ? "None so far. Press Not for me while a song plays, and it stays out of your station." : d.total > songs.length ? `The newest ${songs.length} of ${d.total.toLocaleString()}. They stay out of your station.` : "They stay out of your station until you take them back."}</p>
        ${songs.length ? `<ul class="pllist plturned">${songs.map((s, i) => `<li>${pic(s, "plth", false, true)}<span class="what"><b>${esc(s.title)}</b><span>${esc(s.artist)}</span><span data-since>${since(s)}</span></span><button type="button" data-n="${i}" aria-label="Take back: ${esc(s.title)}">Take back</button></li>`).join("")}</ul>` : ""}${shut}`;
      dlg.querySelector("button").focus({ preventScroll: true });
    } catch (x) { dlg.querySelector("p").textContent = x.message; }
  }
  // Start from a song or artist: the library's own search, as you type
  function fromSheet() {
    dlg.innerHTML = `<h2 id="plDlgT">Start from a song or artist</h2><form><label class="sr" for="plQ">Song or artist</label><input id="plQ" type="search" autocomplete="off" placeholder="Song or artist"></form><ul class="pllist" id="plFound" aria-live="polite"></ul>
      <div class="row end">${g().start ? '<button type="button" data-whole>Use the whole library</button>' : ""}<button type="button" data-shut>Close</button></div>`;
    const box = dlg.querySelector("#plFound"), q = dlg.querySelector("#plQ"); let t = 0, seq = 0, found = [];
    const look = async () => {
      const words = q.value.trim(), mark = ++seq; if (!words) { box.innerHTML = ""; return; }
      try {
        const d = await api("/api/search?q=" + encodeURIComponent(words)); if (mark !== seq) return;
        const by = [...new Set(d.server.map((s) => s.artist))].filter((a) => a && a.toLowerCase().includes(words.toLowerCase())).slice(0, 2);
        found = [...by.map((a) => ({ artist: a, cover: d.server.find((s) => s.artist === a).cover })), ...d.server.slice(0, 8)];
        box.innerHTML = found.map((s, i) => `<li><button type="button" class="plrow" data-n="${i}">${pic(s, s.title ? "plth" : "plth round")}<span class="what"><b>${esc(s.title || s.artist)}</b><span>${esc(s.title ? s.artist : "Artist")}</span></span></button></li>`).join("") || '<li class="muted">Nothing in your library by that name.</li>';
      } catch (e) { if (mark === seq) box.innerHTML = `<li class="err">${esc(e.message)}</li>`; }
    };
    q.oninput = () => { clearTimeout(t); t = setTimeout(look, 250); };
    dlg.querySelector("form").onsubmit = (e) => { e.preventDefault(); clearTimeout(t); look(); };
    dlg.onclick = (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.hasAttribute("data-shut")) dlg.close();
      else if (b.hasAttribute("data-whole")) { dlg.close(); P.playStation(); }
      else if (b.dataset.n) { const s = found[+b.dataset.n]; dlg.close(); P.playStation(s.title ? { song: s.id, label: s.title } : { artist: s.artist, label: s.artist }, s.title ? s : null); }
    };
    openSheet(); q.focus();
  }

  // ------------------------------------------------------------------------------------------ presses
  const ACTS = {
    toggle: P.toggle, prev: () => { side = -1; P.prev(); side = 1; }, skip: () => P.skip(), back10: () => P.nudge(-10), on10: () => P.nudge(10), shuffle: () => P.setShuffle(!g().shuffle), no: P.notForMe, more: P.moreLike, clear: P.clearNext, clearlist: P.clearList, full: openFull, parts: partsSheet, close: () => closeFull(), sleep: sleepSheet, dots: songSheet, from: fromSheet,
    repeat: () => { const st = g(); P.setRepeat(!st.repeat ? (st.of ? "list" : "one") : st.repeat === "list" ? "one" : ""); },
    mute: () => P.volume(null, !g().muted), queue: () => { const on = queue.hidden; if (on && open && wide.matches && W.showing()) W.turn(false); showQueue(on); }, turned: turnedSheet, speed: speedSheet, words: () => { if (open) { if (!wide.matches && !W.showing()) showQueue(false, false); W.turn(!W.showing()); } else { W.turn(true); openFull(); } }, before: () => toPast(), closeq: () => showQueue(false),
    station: () => { const st = g(); if (st.now && st.from === "station") P.toggle(); else P.playStation(st.start, null); },
  };
  // up to the songs that played: the newest stand right above the one that plays
  function toPast() {
    const all = body.querySelectorAll("[data-again]"), last = all[all.length - 1]; if (!last) return;
    body.scrollTo({ top: Math.max(0, rest.offsetTop - body.clientHeight * .6), behavior: calm() ? "auto" : "smooth" }); last.focus({ preventScroll: true });
  }
  const SONGS = new Map();                                          // the songs with a play button on the page, by id
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("button"); if (!b) return;
    if (b.dataset.pl) ACTS[b.dataset.pl]();
    else if (b.dataset.jump === "ask") { const s = g().ask[+b.dataset.i]; if (s) P.playStation({ song: s.id, label: s.title }, s); }
    else if (b.dataset.again) P.replay(+b.dataset.again);
    else if (b.dataset.jump) P.jump(b.dataset.jump, +b.dataset.i);
    else if (b.dataset.drop) P.take(b.dataset.drop, +b.dataset.i);
    else if (b.dataset.share) window.SonoPlaying.set({ share: b.dataset.share });
    else if (b.dataset.plsong) P.play(SONGS.get(b.dataset.plsong));
  });
  card.querySelector(".seg").addEventListener("keydown", (e) => {   // a group of choices is one stop for Tab; the arrows move inside it
    const way = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]; if (!way) return;
    e.preventDefault(); const all = [...card.querySelectorAll("[data-share]")], to = all[(all.indexOf(document.activeElement) + way + all.length) % all.length]; to.focus(); to.click();
  });
  Q.wire(body, drawLists, (words) => put(queue, "[data-moved]", words));
  // Find: what can be done with a song that is in the library
  window.SonoMenu.rows(document.getElementById("find"), (li) => {
    const b = li.querySelector("[data-plsong]"), s = b && SONGS.get(b.dataset.plsong); if (!s) return null;
    return { title: s.title, sub: s.artist, cover: s.cover ? U("/api/cover/") + encodeURIComponent(s.cover) : "", items: [...Q.after(s), Q.playlist(s), { icon: "orbit", label: "Start a station from this", run: () => P.playStation({ song: s.id, label: s.title }, s) }] };
  });
  queue.querySelector("[data-keep]").addEventListener("change", (e) => P.setKeep(e.target.checked));
  for (const r of [...bar.querySelectorAll("[data-plr]"), ...full.querySelectorAll("[data-plr]")]) {
    const seek = r.dataset.plr === "seek";
    r.addEventListener("input", () => { (seek ? r.parentNode : r).style.setProperty("--p", (seek ? r.value / 10 : r.value) + "%"); if (seek) { r.dataset.held = "1"; tip(r.parentNode, r.value / 1000); each("[data-at]", (el) => { el.textContent = clock(r.value / 1000 * g().length); }); } else P.volume(r.value / 100, false); });
    if (!seek) continue;
    r.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" && !r.dataset.held) { const b = r.getBoundingClientRect(); tip(r.parentNode, Math.min(1, Math.max(0, (e.clientX - b.left) / b.width))); } });
    for (const off of ["pointerleave", "pointerup", "pointercancel", "blur", "keyup"]) r.addEventListener(off, () => { r.parentNode.querySelector(".pltip").hidden = true; });
    r.addEventListener("change", () => { delete r.dataset.held; P.seek(r.value / 1000 * g().length); });
    // let go where it was picked up, there is no change to hear about: the slider still has to follow the song again
    for (const up of ["pointerup", "pointercancel", "blur"]) r.addEventListener(up, () => setTimeout(() => { if (r.dataset.held) { delete r.dataset.held; drawTime(); } }, 150));
    // a thousandth of a song is no step for a keyboard
    r.addEventListener("keydown", (e) => {
      const st = g(), to = { ArrowRight: st.at + 5, ArrowUp: st.at + 5, ArrowLeft: st.at - 5, ArrowDown: st.at - 5, PageUp: st.at + 30, PageDown: st.at - 30 }[e.key];
      if (parts.length && (e.key === "PageUp" || e.key === "PageDown")) { e.preventDefault(); return toPart(Math.max(0, e.key === "PageUp" ? Math.min(partAt + 1, parts.length - 1) : st.at - parts[partAt].start > 3 ? partAt : partAt - 1)); }
      if (to != null) { e.preventDefault(); P.seek(Math.min(to, Math.max(0, st.length - 1))); }
    });
  }
  document.addEventListener("keydown", (e) => {
    if (!g().live || document.querySelector("dialog[open]")) return;
    if (e.key === "Escape") { if (!queue.hidden && !(wide.matches && open)) showQueue(false); else if (open) closeFull(); return; }
    if (e.key === "Tab" && open && !queue.hidden && phone.matches && !queue.contains(document.activeElement)) { e.preventDefault(); queue.querySelector("button").focus(); }
    if (e.key === " " && g().now && (document.activeElement === document.body || !document.activeElement)) { e.preventDefault(); P.toggle(); }
    // the arrows jump inside the song, except where they already have a job: a field, a slider, a group of choices, a menu
    const way = { ArrowLeft: -10, ArrowRight: 10 }[e.key], el = document.activeElement;
    if (way && !e.defaultPrevented && !e.altKey && !e.ctrlKey && !e.metaKey && g().now && (!el || el === document.body || ((bar.contains(el) || full.contains(el)) && el.tagName !== "INPUT"))) { e.preventDefault(); P.nudge(way); }
  });

  // whoever has to sign in again needs the form: nothing of the player stands over it or keeps it from being used
  const app = document.getElementById("app");
  new MutationObserver(() => { if (app.dataset.view !== "login") return; P.pause(); if (dlg.open) dlg.close(); closeFull(true, true); showQueue(false, false); }).observe(app, { attributes: true, attributeFilter: ["data-view"] });

  // ------------------------------------------------------------------------------------------ put on the page
  function mount(on) {
    document.documentElement.toggleAttribute("data-plays", on);     // the play buttons in the lists (style.css)
    if (window.SonoMixes) window.SonoMixes.playing();
    if (!on) { closeFull(true, true); showQueue(false, false); for (const el of [bar, full, queue, card, dlg]) el.remove(); document.documentElement.removeAttribute("data-player"); return; }
    if (!bar.isConnected) { document.body.append(bar, full, queue, dlg); document.getElementById("homeBody").before(card); if (window.replay && !document.getElementById("home").hidden) window.replay(card.parentNode); }
    drawVolume(); drawSong(); howMany();
  }
  P.on((what) => {
    if (what === "start") mount(true); else if (what === "stop") mount(false);
    else if (what === "time") drawTime(); else if (what === "volume") drawVolume(); else if (what === "state") drawState(); else if (what === "lists") drawLists(); else if (what === "loved") drawLove();
    else if (what === "stuck") { if (g().ask.length) showQueue(true); else if (note(g())) toast(note(g())); }        // says why it is silent, also where there is no bar yet
    else { drawSong(); if (what === "choice" && open) beside(); }
  });
  // app.js, for a song found in the library: play it now, and the rest of what can be done with it
  P.buttons = (s) => {
    if (!g().live || !s.id) return "";
    SONGS.set(s.id, s);
    return `<button type="button" class="plib" data-plsong="${esc(s.id)}" aria-label="Play ${esc(s.title)}">${ic("play")}</button><button type="button" class="plib dots" aria-haspopup="menu" aria-expanded="false" aria-label="More for ${esc(s.title)}">${ic("dots")}</button>`;
  };
  P._orbit = Orbit;
})();
