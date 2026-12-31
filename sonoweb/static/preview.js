// preview.js (22 Dec 2026, roadmap 65b): a look-only walk through a new listener's first sign-in. app.js loads this file only
// for ?preview=welcome (the links are on the dashboard's Get started and Listeners > People). The steps are the real ones in
// app.js; every address they ask is answered here with made-up data, so no sign-in is needed, nothing reaches the server,
// and no pick, request or mix is made.
"use strict";
(() => {
  const GENRES = [["Hip-Hop", 214], ["Pop", 180], ["R&B", 122], ["Dancehall", 96], ["Soca", 74], ["Electronic", 61], ["Rock", 48], ["Jazz", 23]];
  const ARTISTS = [["The Paper Lanterns", 31], ["Nova Quay", 24], ["Eastbound Echo", 19], ["Marlow & Finch", 14], ["Saltwater Radio", 11], ["Juno Vale", 9]];
  const SONGS = [["Glass Harbour", "Nova Quay"], ["Late Bus Home", "The Paper Lanterns"], ["Copper Sky", "Eastbound Echo"]];
  const history = [{ id: "lastfm", name: "Last.fm", allowed: true }, { id: "listenbrainz", name: "ListenBrainz", allowed: true }];

  function answer(path, body) {
    const p = path.split("?")[0];
    if (p === "/api/play/choice") return Object.assign({ orbit: true, share: "balanced", asked: true }, body);
    if (p === "/api/onboarding/genres") return { mode: "server", genres: GENRES.map(([genre, count]) => ({ genre, count })) };
    if (p === "/api/onboarding/artists") return { mode: "server", artists: ARTISTS.map(([artist, count]) => ({ artist, count })) };
    if (p === "/api/onboarding/artist_search") {
      const q = new URLSearchParams(path.split("?")[1] || "").get("q") || "";
      return { server: [], online: [{ artist: q.trim().slice(0, 60), online: true, count: 0 }] };
    }
    if (p === "/api/me/taste") {
      if (body && body.action === "connect") for (const s of history) if (s.id === body.source) Object.assign(s, { connected: true, user: body.user });
      return { sources: history };
    }
    if (p === "/api/onboarding/previews") return { seconds: 30, previews: SONGS.map(([title, artist], i) => ({ sid: "sample" + i, title, artist, preview: "" })) };
    if (p === "/api/onboarding/finish") {
      const n = ((body && body.online_artists) || []).length * 3;
      return { mix: 50, requests: n, message: "Your Starter Mix is ready with 50 songs. It shows up in your player within a few minutes." };
    }
    return {};
  }

  function close() {
    window.close();                                     // works in a tab the dashboard opened; else go to the real page
    setTimeout(() => location.replace(BASE), 150);
  }

  function bar() {
    const el = document.createElement("p");
    el.className = "pvbar glass thick"; el.id = "pvBar"; el.setAttribute("role", "status");
    el.innerHTML = "<span><b>Preview.</b> This is what a new listener sees at their first sign-in, with sample music and no sound. Nothing is saved.</span>";
    const b = document.createElement("button"); b.type = "button"; b.textContent = "Close preview"; b.onclick = close;
    el.append(b);
    $("#app").prepend(el);
  }

  window.SonoPreview = {
    answer: async (path, body) => answer(path, body),
    start() {
      ME = { user: { name: "New listener", username: "", listener: true, role: "user" }, onboarding: { enabled: true, done: false }, requests: {},
        player: /[?&]player\b/.test(location.search) ? { on: false, orbit: true, share: "balanced", asked: false } : null };     // the link says whether the server has the player on
      bar(); onbStart();
    },
    // app.js show(): the steps are over (finished or skipped) and would open Find or Home
    end() {
      steps(4);
      $("#onbBody").innerHTML = `<h1>That's the whole preview</h1><p>A real listener lands on their Home or Find page now. Nothing was saved.</p>`;
      navButtons([["Start again", () => onbStart()], ["Close preview", close, true]]);
    },
  };
})();
