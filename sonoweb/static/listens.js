// listens.js - "Count what you play on YouTube" on the You page (23 Dec 2026, roadmap 81; sonoweb/listenweb.py).
// For someone who has never set up a server: what it does, five steps, and their own two details. The address is the one this
// page is open at (this page passes plays on), so a browser that can open this page can also send its plays. The token comes
// only on a press, only the signed-in listener's own, and is never stored. No inline styles (CSP style-src 'self').
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const LOOP = /^(localhost|127(\.\d+){3}|\[?::1\]?)$/, NUMBERS = /^(\d+(\.\d+){3}|\[.*\])$/;
  const INSTALL = "https://github.com/web-scrobbler/web-scrobbler#installation";
  const GUIDE = "https://github.com/1maginated/sonomill/blob/main/docs/BROWSER-LISTENS.md";
  const TITLE = "Count what you play on YouTube";

  // Which address to paste, and in plain words where it works. here: this page's own address, ending in "/".
  function address(d, here) {
    const base = d.public || here, u = new URL("listen/", base), host = u.hostname;
    const ask = d.admin ? `<a href="${GUIDE}#2-make-sure-their-browser-can-reach-the-server" target="_blank" rel="noopener">How to open it to other devices</a>.`
      : "Ask the person who runs this Sonomill for an address that works there.";
    let where;
    if (d.public) where = "This is your Sonomill's public address, so it works away from home too.";
    else if (LOOP.test(host)) where = `This address only works on this computer. For another computer, open this page there and copy the address it shows. If this page doesn't open there, that browser can't reach Sonomill yet. ${ask}`;
    else where = `This works wherever this page opens. Somewhere it doesn't open, like away from home, plays aren't counted. ${ask}`;
    if (!d.public && NUMBERS.test(host) && !LOOP.test(host)) where += " If Firefox doesn't accept an address made of numbers, use Chrome, Edge or Brave.";
    return { url: u.href, where };
  }
  const ago = (at, now) => {
    const m = Math.max(0, Math.round((now - at) / 60));
    return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
  };
  const song = (x) => `<b>${h(x.title)}</b>${x.artist ? ` by ${h(x.artist)}` : ""}`;
  const heardLine = (x, now) => (x.counted ? `Working. The last song counted is ${song(x)}, ${ago(x.at, now)}.`
    : `Working. Sonomill heard ${song(x)} start, ${ago(x.at, now)}. It counts once about half of it has played.`);

  const box = (name, value, id) => `<div class="lsbox"><label for="${id}">${name}</label><div class="row"><input id="${id}" readonly value="${h(value)}" spellcheck="false" autocomplete="off"><button type="button" data-copy="${id}">Copy</button></div></div>`;
  function stepsHtml(d, here, token) {
    const a = address(d, here);
    return `<ol class="lssteps">
      <li><a href="${INSTALL}" target="_blank" rel="noopener">Install Web Scrobbler</a>, a free add-on for Chrome, Edge, Firefox, Brave and Opera. Safari and the YouTube phone app can't use it.</li>
      <li>Click the puzzle-piece icon next to the address bar, then <b>Web Scrobbler</b>, then the gear. Open <b>Accounts</b>.</li>
      <li>Find <b>ListenBrainz</b> and choose <b>Use local instance</b>. You don't need a ListenBrainz account, and nothing is sent there.</li>
      <li>Paste these two and save.${token ? `${box("API URL", a.url, "lsUrl")}${box("Token", token, "lsTok")}<p class="muted small">The token is like a password for your plays. Keep it to yourself.</p>`
    : '<div><button type="button" class="primary" data-show>Show my two details</button></div>'}<p class="muted small">${a.where}</p></li>
      <li>Play a song on YouTube or YouTube Music, then press this. <div><button type="button" data-check>Did it arrive?</button></div></li></ol>
      <p class="muted small">Only the song, artist, video link and time are sent, and only to this Sonomill. <a href="${GUIDE}#if-it-doesnt-work" target="_blank" rel="noopener">Help</a></p>`;
  }
  function html(d, here, token, now) {
    const lead = '<p class="muted">If you play music on YouTube on a computer, a free add-on can tell Sonomill. Those songs then count like any other: in Home, in your mixes, and in what it finds for you.</p>';
    let body;
    if (d.state === "off") body = `<p class="calm">This isn't switched on for you yet. ${d.admin ? "Turn on <b>Browser listens</b> on your card in Admin &gt; Listeners &gt; People." : "Ask the person who runs this Sonomill to turn on Browser listens for you."}</p>`;
    else if (d.state === "down") body = `<p class="calm">Sonomill isn't collecting browser plays right now, so songs you play on YouTube aren't counted. ${d.admin ? "Admin &gt; System &gt; Health says why." : "Tell the person who runs this Sonomill."}</p>`;
    else if (d.heard) body = `<p class="lsok" role="status">${heardLine(d.heard, now)}</p><details${token ? " open" : ""}><summary>Set up another browser</summary>${stepsHtml(d, here, token)}</details>`;
    else body = stepsHtml(d, here, token);
    return `<div class="hhead"><h2 id="listensT">${TITLE}</h2></div>${lead}${body}<p class="msg" id="lsMsg" role="status"></p>`;
  }

  const req = (body) => api("/api/me/listens", body);
  const here = () => new URL("./", document.baseURI).href;
  async function copy(input) {
    input.focus(); input.select();
    try { await navigator.clipboard.writeText(input.value); return true; }
    catch (e) { try { return document.execCommand("copy"); } catch (x) { return false; } }     // http pages have no clipboard
  }

  window.SonoListens = {
    _address: address, _html: html,                                   // for tests/test_browser_listens_setup.py
    jump() { const el = document.querySelector("#listensCard"); if (el) el.scrollIntoView({ block: "start" }); },
    async render(el) {                                                // el = an empty <section> on the You page
      el.className = "hcard glass thick rise wide listenscard";
      el.setAttribute("aria-labelledby", "listensT");
      let d = null;
      const paint = () => { el.innerHTML = html(d, here(), token, Date.now() / 1000); };
      const msg = (t) => { const m = el.querySelector("#lsMsg"); if (m) m.textContent = t; };
      if (!el.dataset.wired) {
        el.dataset.wired = "1";
        el.addEventListener("click", async (e) => {
          const b = e.target.closest("button");
          if (!b) return;
          if (b.dataset.copy) {
            const ok = await copy(el.querySelector("#" + b.dataset.copy));
            return say(ok ? "Copied" : "It's selected. Press Ctrl+C to copy it.");
          }
          b.disabled = true;
          try {
            if ("show" in b.dataset) { token = (await req({ action: "show" })).token; paint(); const i = el.querySelector("#lsUrl"); if (i) i.focus(); }
            else if ("check" in b.dataset) {
              const before = d.heard ? d.heard.at : 0;
              d = await req(); paint();
              if (d.state === "ready" && !(d.heard && (d.heard.at > before || Date.now() / 1000 - d.heard.at < 600)))
                msg("Nothing new yet. Refresh the YouTube tab once, check that the token has no spaces around it, and play a song past halfway.");
            }
          } catch (x) { msg(x.message); }
          finally { if (b.isConnected) b.disabled = false; }
        });
      }
      try { d = await req(); paint(); }
      catch (x) { el.innerHTML = `<div class="hhead"><h2 id="listensT">${TITLE}</h2></div><p class="calm">${h(x.message)}</p>`; }
      if (wanted) { wanted = false; this.jump(); }
    },
    open() {
      const el = document.querySelector("#listensCard");
      wanted = !(el && el.dataset.wired);                              // not drawn yet: render() scrolls to it
      show("you", { focus: false });
      if (!wanted) this.jump();
    },
    asked: () => { const w = /[?&]youtube\b/.test(location.search) && !used; if (w) used = true; return w; },
  };
  let wanted = false, used = false, token = "";      // the token stays in this open page only, so a redraw keeps the boxes
})();
