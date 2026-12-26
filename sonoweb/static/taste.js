// taste.js - "Music you play elsewhere" on the You page (roadmap 42a to 42e, December 2026; with dates since 83c, 25 Dec 2026;
// plans docs/designs/taste-connectors-42.md and plays-elsewhere-83c.md). GET/POST /api/me/taste (sonoweb/tasteweb.py).
// A listener adds what they play on Spotify, YouTube and elsewhere, by themselves and only for themselves. It counts in their week
// on Home, their look back, their mixes and what Discovery finds. This page only ever gets counts and times, never the songs.
// Two ways: a public user name that Sonomill reads now and then (ListenBrainz, Last.fm, MyAnimeList, AniList), or the file of their own
// history that Spotify or Google gives them. A file is read here, in the browser, the .zip as it came or the .json files from it:
// only songs, when each play began and how long it played are sent (POST /api/me/taste/spotify and /youtube). IP addresses, devices,
// countries, private sessions, podcasts, searches and other videos never leave their device. No inline styles (CSP style-src 'self').
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const url = () => (typeof U === "function" ? U("/api/me/taste") : "api/me/taste");
  const LEVEL = { off: "Off", little: "A little", more: "More" };
  // what the card calls a source: Spotify is two of them, and most people have never heard of ListenBrainz
  const TITLE = { spotify: "Spotify: what you played before", listenbrainz: "Spotify from now on, and other apps", youtube: "YouTube: what you played before" };
  const name = (s) => TITLE[s.id] || s.name;
  const WHAT = {
    lastfm: "Your public Last.fm profile, read once a week: your top songs of the last six months, your loved songs and the last 90 days. Nothing is posted there and no password is needed.",
    listenbrainz: "Through ListenBrainz, a free site that keeps a list of what you play. Link your Spotify to it once, and new plays arrive here a few times a day. Other apps that report to ListenBrainz count too.",
    mal: "Your public MyAnimeList, read once a week: shows you're watching or scored 8 or more. Sonomill looks up their openings and endings on AnimeThemes; nothing else from your list is kept.",
    anilist: "Your public AniList, read once a week: shows you're watching or scored 8 or more. Sonomill looks up their openings and endings on AnimeThemes; nothing else from your list is kept.",
    youtube: "Music you played on YouTube and YouTube Music, from the file Google gives you. Good for the phone app, which nothing else can hear.",
    spotify: "Spotify gives you your own history as a file: the last year, or everything. Add it once.",
  };
  const link = (url, text) => `<a href="${url}" target="_blank" rel="noopener">${text}</a>`;
  const SERVICES = "https://listenbrainz.org/settings/music-services/details/";
  const STEPS = {
    spotify: [`Open ${link("https://www.spotify.com/account/privacy/", "Spotify's privacy page")} and ask for your data. "Account data" is the last year and takes about five days. "Extended streaming history" is everything and can take 30.`,
      "Spotify emails you when it's ready. Download the .zip.", "Choose that .zip here."],
    listenbrainz: [`${link("https://listenbrainz.org/", "Make a free ListenBrainz account")} and add your email there. It needs one before it links Spotify.`,
      `Open ${link(SERVICES, "Music services")} on ListenBrainz. Under Spotify, press <b>Record listening history</b> and say yes to Spotify.`,
      "Type your ListenBrainz name here and press Connect."],
    youtube: [`Open ${link("https://takeout.google.com/", "Google Takeout")}, press <b>Deselect all</b>, then tick only <b>YouTube and YouTube Music</b>.`,
      "Press <b>All YouTube data included</b> and keep only <b>history</b>. With the button beside it, set history to <b>JSON</b>.",
      "Press <b>Next step</b> and <b>Create export</b>. Google emails you when the .zip is ready, often within the hour. Choose it here."],
  };
  const NOTE = {
    listenbrainz: "What you play is public on ListenBrainz: anyone can look up your name there. Here, only you see it. Every six months Spotify ends the link. ListenBrainz emails you a month and a week before, and this card tells you if plays stop.",
    spotify: "Your browser reads the file. Only songs, times and lengths are sent. IP addresses, devices, podcasts and private sessions stay on your device.",
    youtube: "Your browser reads the file and picks out the music. Searches and other videos stay on your device.",
  };
  const PICK = {
    spotify: { button: "Choose the .zip from Spotify", more: "Add a newer file", files: /(?:^|\/)(?:StreamingHistory(?:_music)?_?\d*|Streaming_History_Audio[^/]*)\.json$/i,
      wrong: "That isn't Spotify's download. Choose the .zip Spotify gave you, or the StreamingHistory .json files from it." },
    youtube: { button: "Choose the .zip from Google", more: "Add a newer file", files: /(?:^|\/)watch-history\.json$/i,
      wrong: "There's no watch-history.json in that. Ask Takeout for your YouTube history again and set its format to JSON." },
  };
  // 42d (19 Dec 2026): sending plays to ListenBrainz is Navidrome's own feature, so Sonomill keeps no ListenBrainz token
  const SEND = { listenbrainz: "To send your plays to ListenBrainz too, use Your music apps, further down this page." };
  const MAXLEN = { mal: 16, anilist: 20, listenbrainz: 64 };
  const MIN_S = 30, MAX_PLAYS = 150000, MAX_MB = 400;
  const MUSICY = /\s-\s*Topic$|VEVO$/i;
  const text = (v) => String(v ?? "").slice(0, 300);

  // plays [[time it began, seconds, song...]] -> {songs: [song], plays: [[time, which song, seconds]]}, the newest MAX_PLAYS, oldest first
  function pack(rows) {
    rows.sort((a, b) => a[0] - b[0]);
    const songs = [], at = new Map(), plays = [];
    for (const [t, sec, ...song] of rows.slice(-MAX_PLAYS)) {
      const k = JSON.stringify(song);
      if (!at.has(k)) { at.set(k, songs.length); songs.push(song); }
      plays.push([t, at.get(k), sec]);
    }
    return { songs, plays };
  }

  // watch-history.json -> music-looking lines, as {songs: [[title, channel, from YouTube Music]], plays}. The file has no lengths, but
  // it has everything that was opened: something else within 30 seconds means this one was skipped.
  function reduce(list) {
    if (!Array.isArray(list)) throw new Error(PICK.youtube.wrong);
    const all = list.filter((e) => e && typeof e === "object" && !e.details).map((e) => [Math.round(Date.parse(e.time) / 1000), e])   // "details" marks ads
      .filter(([t]) => t > 0).sort((a, b) => a[0] - b[0]), rows = [];
    all.forEach(([t, e], i) => {
      const ch = text(Array.isArray(e.subtitles) && e.subtitles[0] && e.subtitles[0].name), title = text(e.title);
      if (!ch || !title || (i + 1 < all.length && all[i + 1][0] - t < MIN_S)) return;
      const music = e.header === "YouTube Music";
      if (music || MUSICY.test(ch) || /\s[-\u2013\u2014]\s/.test(title)) rows.push([t, 0, title, ch, music]);
    });
    return pack(rows);
  }

  // Spotify's files -> {songs: [[artist, title]], plays}: plays of 30 seconds or more, songs only. Account data lines: {endTime
  // "2026-03-01 12:34", artistName, trackName, msPlayed}. Extended lines: {ts, ms_played, master_metadata_album_artist_name,
  // master_metadata_track_name, incognito_mode, ...}; podcasts have no track name. Both say when a play ended, in UTC.
  function reduceSpotify(lists) {
    const rows = [];
    let any = false;
    for (const e of lists.filter(Array.isArray).flat()) {
      if (!e || typeof e !== "object") continue;
      const artist = e.master_metadata_album_artist_name ?? e.artistName, title = e.master_metadata_track_name ?? e.trackName;
      const sec = Math.round(Number(e.ms_played ?? e.msPlayed) / 1000);
      const end = e.ts ? Date.parse(e.ts) : e.endTime ? Date.parse(String(e.endTime).replace(" ", "T") + "Z") : NaN;
      if (artist != null || title != null || "episode_name" in e) any = true;
      if (artist && title && sec >= MIN_S && end > 0 && e.incognito_mode !== true) rows.push([Math.round(end / 1000) - sec, sec, text(artist), text(title)]);
    }
    if (!any) throw new Error(PICK.spotify.wrong);
    return pack(rows);
  }

  // The files a .zip holds whose name fits, unpacked by the browser itself. Reads the list at the end, then only those files.
  async function unzip(file, want) {
    const view = async (from, to) => new DataView(await file.slice(from, to).arrayBuffer());
    const tail = Math.max(0, file.size - 65557), end = await view(tail, file.size);
    let i = end.byteLength - 22;
    while (i >= 0 && end.getUint32(i, true) !== 0x06054b50) i--;
    if (i < 0) throw new Error("That .zip can't be opened. Download it again.");
    const count = end.getUint16(i + 10, true), size = end.getUint32(i + 12, true), start = end.getUint32(i + 16, true);
    if (start === 0xffffffff || count === 0xffff) throw new Error("That .zip is too big to open here. Unzip it first, then choose the .json files from it.");
    const dir = await view(start, start + size), out = [];
    for (let p = 0, n = 0; n < count && p + 46 <= dir.byteLength && dir.getUint32(p, true) === 0x02014b50; n++) {
      const how = dir.getUint16(p + 10, true), packed = dir.getUint32(p + 20, true), full = dir.getUint32(p + 24, true), len = dir.getUint16(p + 28, true);
      const path = new TextDecoder().decode(new Uint8Array(dir.buffer, dir.byteOffset + p + 46, len)), at = dir.getUint32(p + 42, true);
      if (want.test(path)) out.push({ how, packed, full, at });
      p += 46 + len + dir.getUint16(p + 30, true) + dir.getUint16(p + 32, true);
    }
    if (out.reduce((sum, f) => sum + f.full, 0) > MAX_MB * 1e6) throw new Error("That history is too big to open here.");
    return Promise.all(out.map(async (f) => {
      const head = await view(f.at, f.at + 30), from = f.at + 30 + head.getUint16(26, true) + head.getUint16(28, true);
      const body = file.slice(from, from + f.packed);
      if (f.how === 0) return body.text();
      if (f.how !== 8 || typeof DecompressionStream === "undefined") throw new Error("This browser can't open a .zip. Unzip it first, then choose the .json files from it.");
      return new Response(body.stream().pipeThrough(new DecompressionStream("deflate-raw"))).text();
    }));
  }
  // what was chosen -> the parsed .json files that hold the history
  async function open(source, files) {
    const pick = PICK[source], texts = [];
    for (const f of files) {
      if (/\.zip$/i.test(f.name)) texts.push(...await unzip(f, pick.files));
      else if (/\.json$/i.test(f.name)) texts.push(await f.text());
    }
    if (!texts.length) throw new Error(pick.wrong);
    try { return texts.map((t) => JSON.parse(t)); } catch (e) { throw new Error(pick.wrong); }
  }

  async function upload(source, files) {
    const lists = await open(source, files);
    const body = source === "spotify" ? reduceSpotify(lists) : reduce(lists.flat());
    if (!body.plays.length) throw new Error("No songs were found in that.");
    const path = "/api/me/taste/" + source;
    const r = await fetch(typeof U === "function" ? U(path) : path.slice(1), { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) { const err = new Error(d.error || "Something went wrong. Try again."); err.status = r.status; throw err; }
    return d;
  }

  async function req(body) {
    const r = await fetch(url(), body ? { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) }
      : { credentials: "same-origin", headers: { "X-Sonomill": "1" } });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) { const err = new Error(d.error || "Something went wrong. Try again."); err.status = r.status; throw err; }
    return d;
  }

  function when(t) {
    if (!t) return "";
    const s = Math.max(0, Date.now() / 1000 - t);
    return s < 3600 ? "less than an hour ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " days ago";
  }

  function soon(t) {
    const m = Math.round((t - Date.now() / 1000) / 60);
    return m <= 10 ? "in the next few minutes" : m < 60 ? `in about ${m} minutes` : m < 1380 ? `in about ${Math.round(m / 60)} h` : m < 2880 ? "tomorrow" : `in ${Math.round(m / 1440)} days`;
  }

  const num = (n) => Number(n || 0).toLocaleString();
  const plays = (n) => `${num(n)} ${n === 1 ? "play" : "plays"}`;
  const day = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
  // "4,210 plays, from 3 June 2026 to 24 December 2026: 4,000 on Spotify, 210 on YouTube."
  function counted(p) {
    if (!p || !p.plays) return "";
    const where = p.places.length > 1 ? `: ${p.places.map(([n, k]) => `${num(k)} ${n === "Other apps" ? "in other apps" : `on ${h(n)}`}`).join(", ")}` : "";
    return `${plays(p.plays)}, from ${day(p.first)} to ${day(p.last)}${where}.${p.more ? " Older ones are still coming in." : ""}`;
  }
  const relink = (p) => (p && p.quiet ? `<p class="err small">No Spotify plays have come in since ${day(p.quiet)}. If you've used Spotify since, its link with ListenBrainz has most likely ended. Open ${link(SERVICES, "Music services")} there and press <b>Record listening history</b> again.</p>` : "");

  function state(s) {
    if (s.kind === "file") return `<span class="muted small">${counted(s.plays) || `${num(s.matched)} songs, without dates. Choose the file again and they count in your week and look back too.`} Added ${when(s.updated_at)}.</span>`;
    const read = s.read_at ? `${counted(s.plays) || `${num(s.matched)} different songs.`} Read ${when(s.read_at)}.` : "Not read yet.";
    if (s.late_since) {      // the server's own job isn't reading it: say so instead of "in the next few minutes"
      return `<span class="err small">${s.error ? h(s.error) + " " : ""}${read} The next read was due ${when(s.late_since)}, so this server isn't doing it. Ask the admin whether the library sync runs the taste step.</span>`;
    }
    if (s.pending) return `<span class="muted small">Reading ${h(s.name)} in the next few minutes.${s.read_at ? ` Last read ${when(s.read_at)}.` : ""}</span>`;
    if (s.error) return `<span class="err small">${h(s.error)}${s.read_at ? ` What was read ${when(s.read_at)} still counts.` : " Nothing has been read yet."}${s.next_at ? ` Next try ${soon(s.next_at)}.` : ""}</span>`;
    return `<span class="muted small">${read}</span>`;
  }

  const steps = (s) => (STEPS[s.id] ? `<ol class="lssteps small">${STEPS[s.id].map((x) => `<li>${x}</li>`).join("")}</ol>` : "") + (NOTE[s.id] ? `<p class="muted small">${NOTE[s.id]}</p>` : "");
  const fileInput = (s, label) => `<label class="drop"><input type="file" accept=".zip,.json,application/zip,application/json" data-file="${h(s.id)}" multiple><b>${h(label)}</b></label>`;
  const what = (s, inner) => `<div class="what"><b>${h(name(s))}</b>${inner}</div>`;
  const how = (s, inner, label = "How to") => `<details class="tsteps"><summary>${label}</summary>${steps(s)}${inner}</details>`;

  function row(s) {
    if (!s.connected && s.ready === false) {        // only Last.fm, so far: a form here would only end in an error
      return `<li class="taste-src">${what(s, `<span>This server can't read ${h(s.name)} right now: since December 2026 Last.fm only answers a server whose key has a Pro subscription. ListenBrainz works without one.</span>`)}</li>`;
    }
    const send = SEND[s.id] ? `<span class="muted small">${h(SEND[s.id])}</span>` : "";
    const off = `<button class="small-btn" data-disconnect="${h(s.id)}" data-name="${h(name(s))}">Remove and delete</button>`;
    if (s.kind === "file") {
      const pick = PICK[s.id];
      return s.connected ? `<li class="taste-src">${what(s, state(s))}<div class="row end">${fileInput(s, pick.more)}${off}</div></li>`
        : `<li class="taste-src">${what(s, `<span>${WHAT[s.id]}</span>${how(s, fileInput(s, pick.button), "Add it: three steps")}`)}</li>`;
    }
    const form = `<form class="srcform" data-connect="${h(s.id)}">
          <label>Your ${h(s.name)} name <input name="user" maxlength="${MAXLEN[s.id] || 15}" autocomplete="off" autocapitalize="off" spellcheck="false" required></label>
          <div class="row end"><button class="primary" type="submit">Connect</button></div></form>`;
    if (!s.connected) return `<li class="taste-src">${what(s, `<span>${h(WHAT[s.id] || "")}</span>${STEPS[s.id] ? how(s, form, "Set it up: three steps") : ""}`)}${STEPS[s.id] ? "" : form}</li>`;
    return `<li class="taste-src">${what(s, `<span>Connected as ${h(s.user)}. ${state(s)}</span>${relink(s.plays)}${send}`)}
      <div class="row end"><button class="small-btn" data-update="${h(s.id)}" ${s.pending && !s.late_since ? "disabled" : ""}>Update now</button>${off}</div></li>`;
  }

  const head = (sub) => `<div class="hhead"><h2 id="tasteT">Music you play elsewhere</h2>${sub ? `<span class="muted small">${sub}</span>` : ""}</div>`;
  const ORDER = ["spotify", "listenbrainz", "youtube"];
  function paint(el, d) {
    const place = (s) => (ORDER.indexOf(s.id) + 1 || 9), srcs = (d.sources || []).filter((s) => s.allowed || s.connected).sort((a, b) => place(a) - place(b));
    if (!srcs.length) {
      el.innerHTML = head() + '<p class="calm">The admin has switched this off on this server.</p>';
      return;
    }
    const any = srcs.some((s) => s.connected), dated = srcs.some((s) => s.plays);
    const levels = (d.levels || []).map((l) => `<button type="button" role="radio" data-level="${h(l.id)}" aria-checked="${l.id === d.level}">${h(LEVEL[l.id] || l.id)}</button>`).join("");
    const most = Math.round(((d.levels || []).find((l) => l.id === "more") || { share: 0.2 }).share * 100);
    el.innerHTML = `${head("only you see it")}
      <p>Play music on Spotify or YouTube too? Add it here, and it counts in your week, your look back${d.steers_mixes === false ? "" : ", your mixes"} and the new songs Sonomill finds for you. A song that reaches Sonomill two ways is counted once.</p>
      <ul class="list compact wrap">${srcs.map(row).join("")}</ul>
      ${dated ? `<div class="lk"><span class="lbl">Count these plays in my week and look back</span>
        <div class="seg" role="radiogroup" aria-label="Count these plays in my week and look back">${[[true, "Yes"], [false, "No"]].map(([v, t]) => `<button type="button" role="radio" data-stats="${v}" aria-checked="${v === (d.stats !== false)}">${t}</button>`).join("")}</div></div>` : ""}
      ${any ? `<div class="lk"><span class="lbl">How much it steers ${d.steers_mixes === false ? "Discovery" : "my mixes"} <span class="muted small">at most ${most}% of a song's score</span></span>
        <div class="seg" role="radiogroup" aria-label="How much it steers my mixes">${levels}</div></div>` : ""}
      ${d.steers_mixes === false ? '<p class="small muted">It can\'t steer your mixes yet: this server has no sound data of its songs.</p>' : ""}
      <p class="small muted">Removing one deletes everything Sonomill has from it, here and in your look back.</p>`;
  }

  const changed = () => { if (window.loadHome && window.loadHome.stale) window.loadHome.stale(); };
  async function act(el, body, btn) {
    if (btn) btn.disabled = true;
    try { const d = await req(body); paint(el, d); changed(); return d; }
    catch (x) { say(x.message); if (x.status === 401 && typeof show === "function") show("login"); }
    finally { if (btn && btn.isConnected) btn.disabled = false; }
    return null;
  }

  let wanted = false;
  const jump = () => { const el = document.querySelector("#tasteCard"); if (el) el.scrollIntoView({ block: "start" }); };
  window.SonoTaste = {
    _reduce: reduce, _reduceSpotify: reduceSpotify, _state: state, _row: row, _open: open,     // for tests/test_taste_sources.py and test_elsewhere.py
    open() {                                          // from Home and the look back
      const el = document.querySelector("#tasteCard");
      wanted = !(el && el.dataset.drawn);             // not drawn yet: render() scrolls to it
      show("you", { focus: false });
      if (!wanted) jump();
    },
    // el = an empty <section> on the You page
    async render(el) {
      el.className = "hcard glass thick rise wide tastecard";
      el.setAttribute("aria-labelledby", "tasteT");
      el.innerHTML = head() + (typeof skel === "function" ? skel(1) : "");
      if (!el.dataset.wired) {
        el.dataset.wired = "1";
        el.addEventListener("submit", async (e) => {
          const f = e.target.closest("form[data-connect]");
          if (!f) return;
          e.preventDefault();
          const d = await act(el, { action: "connect", source: f.dataset.connect, user: f.user.value.trim() }, f.querySelector("button"));
          if (d) say("Connected. Sonomill reads it in the next few minutes.");
        });
        el.addEventListener("click", async (e) => {
          const b = e.target.closest("button");
          if (!b) return;
          if (b.dataset.update) { const d = await act(el, { action: "update", source: b.dataset.update }, b); if (d) say("Reading it again in the next few minutes."); }
          else if (b.dataset.disconnect) {
            if (!window.confirm(`Remove "${b.dataset.name}" and delete everything Sonomill has from it?`)) return;
            const d = await act(el, { action: "disconnect", source: b.dataset.disconnect }, b); if (d) say("Removed and deleted.");
          } else if (b.dataset.stats) { const d = await act(el, { action: "stats", on: b.dataset.stats === "true" }, b); if (d) say(d.stats ? "They count from now on." : "They don't count there any more."); }
          else if (b.dataset.level) await act(el, { action: "level", level: b.dataset.level }, b);
        });
        el.addEventListener("change", async (e) => {
          const inp = e.target.closest("input[data-file]");
          if (!inp || !inp.files || !inp.files[0]) return;
          inp.disabled = true;
          const label = inp.parentElement.querySelector("b"), was = label.textContent;
          label.textContent = "Reading it on your device...";
          try {
            const d = await upload(inp.dataset.file, [...inp.files]), got = d.sources.find((x) => x.id === inp.dataset.file);
            paint(el, d); changed(); say(`Added. ${plays(got && got.plays ? got.plays.plays : 0)} in total.`);
          }
          catch (x) { say(x.message); if (x.status === 401 && typeof show === "function") show("login"); }
          finally { if (inp.isConnected) { inp.disabled = false; inp.value = ""; label.textContent = was; } }
        });
      }
      try { paint(el, await req()); }
      catch (x) { el.innerHTML = head() + `<p class="calm">${h(x.message)}</p>`; }
      el.dataset.drawn = "1";
      if (wanted) { wanted = false; jump(); }
    },
  };
  if (typeof document !== "undefined") document.addEventListener("click", (e) => { if (e.target.closest && e.target.closest("[data-elsewhere]")) window.SonoTaste.open(); });
})();
