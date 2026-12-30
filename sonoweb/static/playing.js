// playing.js - whether this page plays music (30 Dec 2026, roadmap 79d). Always loaded, and small: the player itself (player.js,
// playerview.js, player.css) is fetched only for a listener who switched it on, on a server where the admin allows it.
// The two switches are a card on the You page and are kept with the listener's account (sonoweb/stationweb.py).
"use strict";
(() => {
  const FILES = ["player.js", "playerview.js"];
  let mine = null, loading = null;

  function load() {
    if (loading) return loading;
    const add = (tag, set) => new Promise((ok, no) => {
      const el = Object.assign(document.createElement(tag), set);
      el.onload = ok; el.onerror = () => { el.remove(); no(new Error("The player didn't load. Check the connection and try again.")); };
      document.head.append(el);
    });
    loading = (async () => {
      await add("link", { rel: "stylesheet", href: U("/static/player.css") });
      for (const f of FILES) await add("script", { src: U("/static/" + f) });
    })();
    loading.catch(() => { loading = null; });
    return loading;
  }
  async function run() { await load(); if (mine && mine.on) window.SonoPlayer.start(mine, ME.user.username); }

  // changes: {on, orbit, share}. The page follows at once and goes back if the server says no
  async function set(changes) {
    const before = mine;
    mine = Object.assign({}, mine, changes); follow();
    try { mine = await api("/api/play/choice", changes); if (changes.on) await run(); }
    catch (e) { mine = before; toast(e.message); if (mine.on) run().catch(() => {}); }       // back to a player that was just stopped
    follow();
  }
  function follow() {
    if (window.loadHome && window.loadHome.redraw) window.loadHome.redraw();      // Home and You hold other cards with a player on the page
    const on = document.getElementById("plOn"), orbit = document.getElementById("plOrbit");
    if (on) { on.checked = mine.on; orbit.checked = mine.orbit; orbit.closest("label").hidden = !mine.on; }
    if (!window.SonoPlayer) return;
    if (mine.on) window.SonoPlayer.choose(mine); else window.SonoPlayer.stop();
  }

  function card() {
    if (document.getElementById("plChoice")) return;
    const el = document.createElement("div");
    el.className = "glass thick panel rise"; el.id = "plChoice";
    el.innerHTML = `<div class="hhead"><h2>Play music on this page</h2></div>
      <label class="opt"><span>Use Sonomill as a player<small class="muted">Your station, a queue and a player at the bottom of every page. Off, the page is for looking after your library, and you play in your own app.</small></span>
        <input type="checkbox" class="switch" role="switch" id="plOn"></label>
      <label class="opt plorbitopt"><span>Songs in orbit<small class="muted">The next four songs circle the cover. Off, you get one big cover.</small></span>
        <input type="checkbox" class="switch" role="switch" id="plOrbit"></label>`;
    document.getElementById("youBody").before(el);
    el.querySelector("#plOn").onchange = (e) => set({ on: e.target.checked });
    el.querySelector("#plOrbit").onchange = (e) => set({ orbit: e.target.checked });
  }

  window.SonoPlaying = {
    // app.js, once someone is signed in. me.player is null while the admin has the player off
    start(me) { if (mine) return; mine = me.player || null; if (!mine) return; card(); follow(); if (mine.on) run().catch((e) => toast(e.message)); },
    set, get: () => mine,
  };
  if (ME) window.SonoPlaying.start(ME);       // app.js was ready before this file
})();
