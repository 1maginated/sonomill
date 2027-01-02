// install.js - Sonomill on a home screen or a taskbar, opening like an app (2 Jan 2027, roadmap 79f; began in share.js with 84c).
// Two cards say how: one on You that stays, and a short one on Home that can be put away. What they say depends on the device:
//   prompt   the browser can install the page and told us so: Chrome and Edge on a computer, and those and Samsung Internet on Android
//   steps    an iPhone or iPad. A page can't ask there, so the card shows the three presses
//   dock     Safari on a Mac: its own menu does it
//   moved    any of these, at an address that doesn't always answer (the direct one, or a home address): the card leads to the lasting one
// Anywhere else, and in the installed app itself, there is no card. Loaded before app.js, because the browser's offer can come early.
"use strict";
(function () {
  const ua = navigator.userAgent, touch = navigator.maxTouchPoints > 1;
  const ipad = /iPad/.test(ua) || (/Macintosh/.test(ua) && touch), ios = (ipad || /iPhone|iPod/.test(ua)) && /Safari\//.test(ua);      // without Safari/ it is another app's own browser, which has no such menu
  const safari = /Version\/(\d+)[\d.]* Safari\//.exec(ua), dock = /Macintosh/.test(ua) && !touch && safari && +safari[1] >= 17;
  const android = /Android/.test(ua), thing = ipad ? "iPad" : ios ? "iPhone" : android ? "phone" : "computer";
  const app = () => navigator.standalone === true || ["standalone", "minimal-ui", "window-controls-overlay"].some((m) => matchMedia(`(display-mode: ${m})`).matches);
  const AWAY = "sono.install";
  let offer = null, lasting = "", asked = false, opening = true, signed = false;

  const el = (s) => document.querySelector(s), kind = () => (app() ? "" : offer ? "prompt" : ios ? "steps" : dock ? "dock" : "");
  const away = () => { try { return !!localStorage.getItem(AWAY); } catch (e) { return false; } };
  const SHARE = '<svg class="ic" viewBox="0 0 24 24" role="img" aria-label="a square with an arrow up"><path d="M12 15V3.500M8 7l4-3.800L16 7M8 10.500H6.500A1.500 1.500 0 0 0 5 12v7.500A1.500 1.500 0 0 0 6.500 21h11a1.500 1.500 0 0 0 1.500-1.500V12a1.500 1.500 0 0 0-1.500-1.500H16"/></svg>';
  const STEPS = `<ol class="appsteps"><li>Press Share ${SHARE}. If you don't see it, press the three dots beside the address first.</li>
    <li>Scroll down and choose <b>Add to Home Screen</b>.</li><li>Press <b>Add</b>. Sonomill may ask you to sign in once more.</li></ol>`;

  function words(k) {
    const plays = window.SonoPlaying && (window.SonoPlaying.get() || {}).on;
    if (ios) return "Add it to your Home Screen and it opens by itself, without the browser around it.";
    if (android) return "It gets an icon on your home screen and opens without the browser around it. It's in the Share menu too: share a song from YouTube, Spotify, Apple Music or Shazam, and it's ready in Find.";
    return "It gets its own window and its own icon." + (plays ? " The play and skip keys on your keyboard work while you do something else." : "") + (k === "dock" && !lasting ? " In the menu bar, press File, then Add to Dock." : "");
  }
  function fill(box, id, home) {
    const k = kind(), open = box.querySelector(".appsteps");
    box.hidden = !k || (home && away());
    if (box.hidden) return box.replaceChildren();
    const steps = k === "steps" && !lasting, shown = steps && (!home || !!open);
    box.innerHTML = `<img src="static/app-192.png" alt="" width="52" height="52"><div><h2 id="${id}T">${home ? "Open Sonomill like an app" : "Sonomill on this " + thing}</h2><p class="muted">${words(k)}</p>
      ${lasting ? '<p class="muted small">You\'re at an address that may not work everywhere. Add Sonomill from your usual one.</p>' : ""}${shown ? STEPS : ""}</div>
      <div class="row">${home ? '<button type="button" data-app="away">Not now</button>' : ""}${lasting ? `<a class="as-btn primary" data-app="go">Open the usual address</a>`
        : k === "prompt" ? '<button class="primary" type="button" data-app="install">Install</button>' : steps && !shown ? '<button class="primary" type="button" data-app="how">Show me how</button>' : ""}</div>`;
    const go = box.querySelector("[data-app=go]"); if (go) go.href = lasting;
    box.classList.toggle("bare", !box.querySelector(".row").children.length);
  }
  function draw() { for (const [s, id, home] of [["#appCard", "appCard", false], ["#appOffer", "appOffer", true]]) { const box = el(s); if (box) fill(box, id, home); } }

  addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); offer = e; place(); });       // over HTTPS, and not installed yet
  addEventListener("appinstalled", () => { offer = null; draw(); if (window.toast) window.toast("Sonomill is installed. Open it from its icon."); });
  document.addEventListener("click", async (e) => {
    const b = e.target.closest && e.target.closest("[data-app]"); if (!b) return;
    if (b.dataset.app === "away") {
      try { localStorage.setItem(AWAY, "no"); } catch (x) { /* only until the next visit then */ }
      const box = el("#appOffer"); box.hidden = true; box.replaceChildren();
      const t = el("#homeHello"); if (t) { t.tabIndex = -1; t.focus({ preventScroll: true }); }
      if (window.toast) window.toast("You'll find it under You.");
    } else if (b.dataset.app === "how") {
      b.closest(".appcard").querySelector("div").insertAdjacentHTML("beforeend", STEPS); b.remove();
    } else if (b.dataset.app === "install" && offer) {
      const now = offer; offer = null;                            // the browser takes one press per offer, and sends a new one after a no
      try { await now.prompt(); } catch (x) { /* it changed its mind */ } finally { draw(); }
    }
  });

  // Is this address one to keep? The server knows its lasting one (GET /api/install)
  async function place() {
    if (!signed || !kind()) return;
    if (!asked) { asked = true; try { const at = (await (await fetch(U("/api/install"), { credentials: "same-origin" })).json()).at; lasting = at && new URL(at).origin !== location.origin ? at : ""; } catch (e) { asked = false; } }
    draw();
  }

  // The installed app is opened a second time, from its icon, a shortcut or a link: the browser brings this window to the front and says what was
  // asked for (app.webmanifest, launch_handler), so the music goes on. What the page itself was opened with comes here too, and is done already.
  // sharedSong, openPlace and VIEW are app.js's.
  const station = () => window.SonoPlaying && window.SonoPlaying.press(() => window.SonoPlayer.playStation());
  const wants = (u) => u.searchParams.get("play") === "station";
  function launched(address) {
    const u = new URL(address, location.href);
    if (window.SonoShare) window.SonoShare.put(u.search);
    if (!signed || ["login", "onb"].includes(VIEW)) return;          // a shared song waits for that
    document.querySelectorAll("dialog[open]").forEach((d) => d.close());
    if (sharedSong()) return;
    if (wants(u)) station();
    else openPlace(placeOf(u.hash));
  }
  if (window.launchQueue) {
    window.launchQueue.setConsumer((p) => { if (!opening && p && p.targetURL) launched(p.targetURL); });
    addEventListener("load", () => setTimeout(() => { opening = false; }, 500));
  }

  window.SonoInstall = {
    // app.js, once someone is signed in
    start() {
      signed = true; place();
      const u = new URL(location.href); if (!wants(u)) return;
      u.searchParams.delete("play"); history.replaceState(history.state, "", u);
      if (app()) station();                                       // a link on some website doesn't start music here
    },
    kind, draw,
  };
})();
