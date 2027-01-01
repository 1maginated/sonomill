// playerelsewhere.js - the listener's other devices (1 Jan 2027, roadmap 79i; sonoweb/handoffweb.py). Fetched with the player only.
// This device tells the server what it plays and what comes after it. When the page opens, or is looked at again, and music played last
// somewhere else, a small bar offers to go on with it here. Nothing moves by itself, and the offer goes once something plays here.
"use strict";
(() => {
  const P = window.SonoPlayer, g = () => P.get();
  const WAIT = 2500, AWAY = 60e3, MOST = 55_000, CUT = { next: 40, list: 150, done: 40, station: 20 };      // ms until a change is told; ms out of sight before it asks again; bytes the server takes
  const NAME = (() => {
    const u = navigator.userAgent || "", has = (x) => new RegExp(x).test(u);
    const what = has("Edg") ? "Edge" : has("Firefox|FxiOS") ? "Firefox" : has("OPR") ? "Opera" : has("Chrome|CriOS") ? "Chrome" : has("Safari") ? "Safari" : "a browser";
    const where = has("iPhone") ? "iPhone" : has("iPad") || (has("Macintosh") && navigator.maxTouchPoints > 1) ? "iPad" : has("Android") ? "Android" : has("Windows") ? "Windows" : has("Mac OS") ? "Mac" : has("CrOS") ? "Chromebook" : has("Linux") ? "Linux" : "";
    return what + (where ? " on " + where : "");
  })();
  const el = document.createElement("section");
  el.className = "plelse glass thick"; el.hidden = true; el.setAttribute("aria-label", "Music on your other device");
  let timer = 0, sent = "", other = null, hiddenAt = 0;

  // ------------------------------------------------------------------------------------------ what plays here
  const slim = (s) => s && { id: s.id, title: s.title, artist: s.artist, duration: s.duration, cover: s.cover, n: s.n, why: s.why || undefined, more: s.more || undefined };
  function body() {
    const m = P.mine(), d = Object.assign({}, m, { now: slim(m.now) }), size = (x) => new TextEncoder().encode(JSON.stringify(x)).length;
    for (const [k, n] of Object.entries(CUT)) d[k] = (k === "done" ? m[k].slice(-n) : m[k].slice(0, n)).map(slim);
    while (size(d) > MOST && (d.list.length || d.done.length)) { d.list = d.list.slice(0, d.list.length >> 1); d.done = []; }
    d.left = m.list.length - d.list.length;                         // songs of a long playlist that stay behind
    return d;
  }
  function later() { clearTimeout(timer); timer = setTimeout(tell, WAIT); }
  // only a song that was really started here: a page that is opened and shut again says nothing
  async function tell() {
    const st = g(); if (!st.live || !st.now || (!st.playing && !sent)) return;
    const state = body(), mark = JSON.stringify([st.now.id, st.playing, state.next.map((s) => s.id), state.list.map((s) => s.id), state.station.map((s) => s.id), state.shuffle, state.repeat, state.rate, state.keep]);
    if (mark === sent) return;
    const was = sent; sent = mark;
    try { const d = await api("/api/play/queue", { device: P.device, name: NAME, song: st.now.id, position: P.clock(), playing: st.playing, state }); P.moved(d.moved); }
    catch (e) { if (sent === mark) sent = was || "-"; }             // told with the next change
  }

  // ------------------------------------------------------------------------------------------ what played on the other one
  const later_ = (o) => { try { return localStorage.getItem("sono.elsewhere") === o.device + o.state.now.id; } catch (e) { return false; } };
  async function look() {
    if (!g().live || g().playing) return;
    let d; try { d = await api("/api/play/queue/" + P.device); } catch (e) { return; }
    if (!g().live || g().playing) return;
    other = d.other && !later_(d.other) ? d.other : null; draw();
  }
  const second = () => Math.min(other.position + (other.playing ? other.ago * (other.state.rate || 1) : 0), Math.max(0, (other.state.now.duration || Infinity) - 5));
  function draw() {
    el.hidden = !other; if (!other) return;
    const s = other.state.now, t = Math.floor(second());
    el.innerHTML = `${s.cover ? `<img class="plth" alt="" src="${U("/api/cover/")}${encodeURIComponent(s.cover)}">` : ""}<span class="what"><b>${esc(s.title)}</b><span>${other.playing ? `Playing on ${esc(other.name)}` : `Left at ${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")} on ${esc(other.name)}`}</span></span>
      <button type="button" class="primary" data-here>Play here</button><button type="button" class="plib" data-not aria-label="Not now"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button>`;
  }
  el.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), o = other; if (!b || !o) return;
    other = null;
    if (b.hasAttribute("data-not")) { try { localStorage.setItem("sono.elsewhere", o.device + o.state.now.id); } catch (x) { /* asked again next time */ } return draw(); }
    other = o; const at = second(); other = null; draw();
    P.adopt(o.state, at);
    if (o.state.left > 0 && o.state.of) toast(`The next ${o.state.list.length} songs of ${o.state.of.name} came along.`);
    try { await api("/api/play/queue/take", { device: P.device, from: o.device, name: NAME }); } catch (x) { /* the other one plays on until it is paused there */ }
  });

  document.addEventListener("visibilitychange", () => { if (document.hidden) hiddenAt = Date.now(); else if (hiddenAt && Date.now() - hiddenAt > AWAY) look(); });
  P.on((what) => {
    if (what === "start") { if (!el.isConnected) document.body.append(el); look(); }
    else if (what === "stop") { clearTimeout(timer); other = null; sent = ""; el.remove(); }
    else if (what === "song" || what === "lists" || what === "state") { later(); if (other && g().playing) { other = null; draw(); } }
  });
  window.SonoPlayerElsewhere = { look, _body: body, _name: NAME };
})();
