// share.js - a song shared from another app, through Android's Share menu (25 Dec 2026, roadmap 84c; app.webmanifest names the address).
// Putting Sonomill on a home screen or taskbar is install.js.
// What was shared only fills in Find's box: the listener presses Request, because any website could open the same address.
// Loaded before app.js, which asks take() once somebody is signed in, so a song shared while signed out waits for that.
"use strict";
(function () {
  const PARAMS = ["share-title", "share-text", "share-url"], MAX = 500;

  // the words for the box. An app puts a link in the text or in the address, and a title such as "Watch X on YouTube" beside it
  function words(search) {
    const q = new URLSearchParams(search), [title, text, url] = PARAMS.map((p) => (q.get(p) || "").replace(/\s+/g, " ").trim());
    const said = [text, url && !text.includes(url) ? url : ""].filter(Boolean).join(" ");
    return (said || title).slice(0, MAX);
  }
  // the address without what was shared, so a reload or a bookmark doesn't ask for it again
  function without(search) {
    const q = new URLSearchParams(search); PARAMS.forEach((p) => q.delete(p));
    const s = q.toString().replace(/=(?=&|$)/g, ""); return s ? "?" + s : "";
  }
  let shared = words(location.search);

  window.SonoShare = {
    words, without,
    put(search) { shared = words(search) || shared; },             // shared to the page while it is open (install.js)
    take() {
      const t = shared; shared = "";
      if (t) history.replaceState(null, "", location.pathname + without(location.search) + location.hash);
      return t;
    },
  };
})();
