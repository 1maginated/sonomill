// playing.js - whether this page plays music (30 Dec 2026, roadmap 79d). Always loaded, and small: the player itself (player.js,
// playerlook.js, playerqueue.js, playerwords.js, playerview.js, playerelsewhere.js, player.css, and Home's rows in rows.js and rows.css) is fetched only for a listener who switched it on, on a server where the admin allows it.
// The two switches are a card on the You page and are kept with the listener's account (sonoweb/stationweb.py).
// A song pressed where the page doesn't play music says why, and where to change that (press).
"use strict";
(() => {
  const FILES = ["player.js", "playerlook.js", "playerqueue.js", "playerwords.js", "playerview.js", "playerelsewhere.js", "rows.js"];
  let mine = null, loading = null;

  function load() {
    if (loading) return loading;
    const add = (tag, set) => new Promise((ok, no) => {
      const el = Object.assign(document.createElement(tag), set);
      el.onload = ok; el.onerror = () => { el.remove(); no(new Error("The player didn't load. Check the connection and try again.")); };
      document.head.append(el);
    });
    loading = (async () => {
      await Promise.all(["player.css", "rows.css"].map((f) => add("link", { rel: "stylesheet", href: U("/static/" + f) })));
      for (const f of FILES) await add("script", { src: U("/static/" + f) });
    })();
    loading.catch(() => { loading = null; });
    return loading;
  }
  const live = () => !!(window.SonoPlayer && window.SonoPlayer.get().live);
  async function run() { await load(); if (mine && mine.on) window.SonoPlayer.start(mine, ME.user.username); }

  // changes: {on, orbit, share, even}. The page follows at once and goes back if the server says no
  // Presses are sent one after the other, and the last answer counts once they are all in
  let line = Promise.resolve(), waiting = 0, sure = null, switched = false;
  function set(changes) {
    if (!waiting++) { sure = mine; switched = false; }
    if ("on" in changes) switched = true;
    mine = Object.assign({}, mine, changes, "on" in changes ? { asked: true } : {}); follow();
    line = line.then(async () => {
      try { sure = await api("/api/play/choice", changes); } catch (e) { toast(e.message); }
      if (--waiting) return;
      mine = sure;
      if (switched && mine.on) await run().catch((e) => toast(e.message));       // also back to a player that was just stopped
      follow();
    });
    return line;
  }
  function follow() {
    if (window.loadHome && window.loadHome.redraw) window.loadHome.redraw();      // Home and You hold other cards with a player on the page
    const on = document.getElementById("plOn"), orbit = document.getElementById("plOrbit");
    if (on) { on.checked = mine.on; orbit.checked = mine.orbit; orbit.closest("label").hidden = document.getElementById("plNo").hidden = !mine.on; const even = document.getElementById("plEven"); if (even) { even.checked = mine.even; even.closest("label").hidden = !mine.on; } }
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
        <input type="checkbox" class="switch" role="switch" id="plOrbit"></label>
      <label class="opt plorbitopt"><span>Even loudness<small class="muted">Loud songs are turned down, so you don't reach for the volume between two songs.</small></span>
        <input type="checkbox" class="switch" role="switch" id="plEven"></label>
      <div class="opt plorbitopt" id="plNo"><span>Not for me<small class="muted">The songs you turned down. They stay out of your station until you take them back.</small></span>
        <button type="button" data-pl="turned">See them</button></div>`;
    document.getElementById("youBody").before(el);
    el.querySelector("#plOn").onchange = (e) => set({ on: e.target.checked });
    el.querySelector("#plOrbit").onchange = (e) => set({ orbit: e.target.checked });
    const a = new Audio(); a.volume = .5;
    if (a.volume !== .5) el.querySelector("#plEven").closest("label").remove();        // an iPhone keeps the volume to its own buttons
    else el.querySelector("#plEven").onchange = (e) => set({ even: e.target.checked });
  }

  // A song was pressed: play() does it, at once when the player is there. Without it the listener is asked, or told who can switch it on
  async function press(play) {
    if (live()) return play();
    try {
      if (!mine) window.SonoPlaying.start(await api("/api/me"));      // the admin may have switched it on since this page was opened
      if (mine && mine.on) { await run(); return play(); }
    } catch (e) { return toast(e.message); }
    if (mine) return ask("Play music on this page?", "The songs you press here then play here, with a player at the bottom of every page. You can change it any time under You.",
      `<button type="button" data-shut>Not now</button><button type="button" class="primary" data-yes>Switch it on</button>`, async () => { await set({ on: true }); if (live()) play(); });
    const admin = ME.user.is_admin, open = admin && ME.admin_dashboard;
    ask("Playing here is switched off", admin ? "You can switch it on for this server in Admin, under Settings > Connections: Play music on the listener page. After that, each listener chooses for themselves under You."
      : "The admin of this server hasn't switched it on. Until then, play this in your own music app.",
    `<button type="button" data-shut>Close</button>${open ? `<a class="as-btn primary" href="${U("admin/#/settings/connect")}">Open the setting</a>` : ""}`);
  }
  function ask(title, words, buttons, yes) {
    const from = document.activeElement;
    let d = document.getElementById("plAsk");
    if (!d) { d = document.createElement("dialog"); d.id = "plAsk"; d.className = "glass thick addsheet"; d.setAttribute("aria-labelledby", "plAskT"); document.body.append(d); }
    d.innerHTML = `<h2 id="plAskT">${esc(title)}</h2><p class="muted">${esc(words)}</p><div class="row end">${buttons}</div>`;
    d.onclick = (e) => { const b = e.target.closest("button"); if (!b) return; d.close(); if (b.hasAttribute("data-yes")) yes(); };
    d.onclose = () => { if (from && document.contains(from)) from.focus({ preventScroll: true }); };
    if (!d.open) d.showModal();
  }

  window.SonoPlaying = {
    // app.js, once someone is signed in. me.player is null while the admin has the player off
    start(me) { if (mine) return; mine = me.player || null; if (!mine) return; card(); follow(); if (mine.on) run().catch((e) => toast(e.message)); },
    set, press, get: () => mine,
  };
  if (ME) window.SonoPlaying.start(ME);       // app.js was ready before this file
})();
