// taste.js - the Taste sources card on the You page (15 Dec 2026, roadmap 42a to 42c; plan docs/designs/taste-connectors-42.md).
// GET/POST /api/me/taste (sonoweb/tasteweb.py). A listener connects their public Last.fm name; Sonomill reads their top,
// loved and recent songs once a week (or on "Update now") and lets them nudge mixes a little or more. The page only ever
// gets counts and times, never the songs read. No inline styles (CSP style-src 'self').
// 42b: YouTube history. The listener picks watch-history.json from a Google Takeout export; this page reads it in the
// browser and sends only lines that can be music from the last 90 days, counted per video (POST /api/me/taste/youtube).
// The rest of their history (searches, other videos, anything older) never leaves their device.
// 42e (18 Dec): Spotify history. The listener picks the StreamingHistory files from Spotify's data download (either the
// "Account data" or the "Extended streaming history" one, several at once); this page counts plays of 30 seconds or more
// per song for the last year and sends only {artist, title, count, last} (POST /api/me/taste/spotify). IP addresses,
// devices, podcasts and everything else in those files never leave their device.
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const url = () => (typeof U === "function" ? U("/api/me/taste") : "api/me/taste");
  const LEVEL = { off: "Off", little: "A little", more: "More" };
  const WHAT = {
    lastfm: "Your public Last.fm profile: your top songs of the last six months, your loved songs and the last 90 days of scrobbles. Nothing is posted to Last.fm and no password is needed.",
    listenbrainz: "Your public ListenBrainz profile: your loved songs, the last 90 days of listens and the songs in the newest Weekly Jams, Weekly Exploration and Daily Jams it made for you. Nothing is posted to ListenBrainz and no token is needed.",
    mal: "Your public MyAnimeList anime list: shows you're watching or scored 8 or more. Sonomill looks up their openings and endings on AnimeThemes; nothing else from your list is kept.",
    youtube: "Music you watched on YouTube and YouTube Music in the last 90 days, from your Google Takeout file. Your browser picks out the songs; searches and other videos stay on your device.",
    spotify: "Songs you played on Spotify in the last year, from Spotify's own download of your data. Your browser counts the plays; IP addresses, devices and podcasts stay on your device.",
  };
  const HOWTO_YT = `At takeout.google.com, pick only "YouTube and YouTube Music", set its format to JSON and include history. Unzip the export and choose watch-history.json from the history folder.`;
  const HOWTO_SP = `In Spotify, open your account page, then Privacy, and ask for "Account data" (about five days) or "Extended streaming history" (up to 30). Unzip what Spotify emails you and choose every StreamingHistory_music or Streaming_History_Audio file.`;
  const HOWTO = HOWTO_YT;
  // 42d (19 Dec 2026): sending plays to ListenBrainz is Navidrome's own feature, so Sonomill keeps no ListenBrainz token
  const SEND = { listenbrainz: "To send your plays to ListenBrainz too, open Navidrome, then your Personal settings, and add your ListenBrainz user token there." };
  const MAXLEN = { mal: 16, listenbrainz: 64 };
  const PICK = { youtube: ["Choose watch-history.json", HOWTO_YT, false], spotify: ["Choose your StreamingHistory files", HOWTO_SP, true] };
  const DAY = 86400, KEEP_DAYS = 90, MAX_ROWS = 4000, SP_KEEP_DAYS = 365, SP_MAX_ROWS = 6000, SP_MIN_MS = 30000;
  const MUSICY = /\s-\s*Topic$|VEVO$/i;

  // watch-history.json -> [{title, channel, count, last, music}], music-looking lines of the last 90 days only
  function reduce(list) {
    if (!Array.isArray(list)) throw new Error("That isn't watch-history.json. " + HOWTO);
    const since = Date.now() / 1000 - KEEP_DAYS * DAY, rows = new Map();
    for (const e of list) {
      if (!e || typeof e !== "object" || e.details) continue;               // "details" marks ads
      const t = Date.parse(e.time) / 1000;
      const ch = (Array.isArray(e.subtitles) && e.subtitles[0] && e.subtitles[0].name) || "";
      const title = String(e.title || "");
      if (!(t >= since) || !ch || !title) continue;
      const music = e.header === "YouTube Music";
      if (!music && !MUSICY.test(ch) && !/\s[-\u2013\u2014]\s/.test(title)) continue;
      const k = title + "\u0000" + ch;
      const r = rows.get(k) || { title: title.slice(0, 300), channel: String(ch).slice(0, 200), count: 0, last: 0, music };
      r.count += 1; r.last = Math.max(r.last, Math.round(t)); r.music = r.music || music;
      rows.set(k, r);
    }
    return [...rows.values()].sort((a, b) => b.count - a.count || b.last - a.last).slice(0, MAX_ROWS);
  }

  // Spotify's StreamingHistory files -> [{artist, title, count, last}]: plays of 30 s or more, songs of the last year only.
  // Account data lines: {endTime "2026-03-01 12:34", artistName, trackName, msPlayed}. Extended lines: {ts, ms_played,
  // master_metadata_album_artist_name, master_metadata_track_name, ...}; podcasts have no track name and are skipped.
  function reduceSpotify(lists) {
    const since = Date.now() / 1000 - SP_KEEP_DAYS * DAY, rows = new Map();
    let any = false;
    for (const list of lists) {
      if (!Array.isArray(list)) continue;
      for (const e of list) {
        if (!e || typeof e !== "object") continue;
        const artist = e.master_metadata_album_artist_name ?? e.artistName;
        const title = e.master_metadata_track_name ?? e.trackName;
        const ms = Number(e.ms_played ?? e.msPlayed);
        const when = e.ts ? Date.parse(e.ts) : e.endTime ? Date.parse(String(e.endTime).replace(" ", "T") + "Z") : NaN;
        if (artist == null && title == null) continue;
        any = true;
        if (!artist || !title || !(ms >= SP_MIN_MS)) continue;
        const t = when / 1000;
        if (!(t >= since)) continue;
        const k = String(artist).toLowerCase() + "\u0000" + String(title).toLowerCase();
        const r = rows.get(k) || { artist: String(artist).slice(0, 200), title: String(title).slice(0, 200), count: 0, last: 0 };
        r.count += 1; r.last = Math.max(r.last, Math.round(t));
        rows.set(k, r);
      }
    }
    if (!any) throw new Error("Those aren't Spotify StreamingHistory files. " + HOWTO_SP);
    return [...rows.values()].sort((a, b) => b.count - a.count || b.last - a.last).slice(0, SP_MAX_ROWS);
  }

  async function upload(source, files) {
    if (!files || !files.length) return null;
    const howto = source === "spotify" ? HOWTO_SP : HOWTO_YT;
    if ([...files].some((f) => !/\.json$/i.test(f.name))) throw new Error("Pick the .json file. " + howto);
    const lists = [];
    for (const f of files) {
      try { lists.push(JSON.parse(await f.text())); } catch (e) { throw new Error(`${f.name} couldn't be read as JSON. ` + howto); }
    }
    const rows = source === "spotify" ? reduceSpotify(lists) : reduce(lists[0]);
    if (!rows.length) throw new Error((source === "spotify" ? "No songs from the last year were found in those files. " : "No music from the last 90 days was found in that file. ") + howto);
    const path = source === "spotify" ? "/api/me/taste/spotify" : "/api/me/taste/youtube";
    const u = typeof U === "function" ? U(path) : path.slice(1);
    const r = await fetch(u, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify({ rows }) });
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

  function state(s) {
    if (s.kind === "file") return `<span class="muted small">${Number(s.matched || 0).toLocaleString()} songs kept, uploaded ${when(s.updated_at)}.</span>`;
    const read = s.read_at ? `${Number(s.matched || 0).toLocaleString()} different songs, read ${when(s.read_at)}.` : "Not read yet.";
    if (s.late_since) {      // the server's own job isn't reading it: say so instead of "in the next few minutes"
      return `<span class="err small">${s.error ? h(s.error) + " " : ""}${read} The next read was due ${when(s.late_since)}, so this server isn't doing it. Ask the admin whether the library sync runs the taste step.</span>`;
    }
    if (s.pending) return `<span class="muted small">Reading ${h(s.name)} in the next few minutes.${s.read_at ? ` Last read ${when(s.read_at)}.` : ""}</span>`;
    if (s.error) return `<span class="err small">${h(s.error)}${s.read_at ? ` What was read ${when(s.read_at)} still counts.` : " Nothing has been read yet."}${s.next_at ? ` Next try ${soon(s.next_at)}.` : ""}</span>`;
    return `<span class="muted small">${read}</span>`;
  }

  function fileInput(s, label) {
    const [, howto, many] = PICK[s.id] || ["", HOWTO, false];
    return `<label class="drop"><input type="file" accept=".json,application/json" data-file="${h(s.id)}"${many ? " multiple" : ""}><b>${h(label)}</b><span class="muted small">${h(howto)}</span></label>`;
  }

  function row(s) {
    if (s.kind === "file") {
      return `<li class="taste-src"><div class="what"><b>${h(s.name)}</b><span>${s.connected ? state(s) : h(WHAT[s.id] || "")}</span></div>
        <div class="srcform">${fileInput(s, s.connected ? (s.id === "spotify" ? "Upload newer files" : "Upload a newer file") : (PICK[s.id] || ["Choose the file"])[0])}</div>
        ${s.connected ? `<div class="row end"><button class="small-btn" data-disconnect="${h(s.id)}" data-name="${h(s.name)}">Disconnect and delete</button></div>` : ""}</li>`;
    }
    if (!s.connected && s.ready === false) {        // only Last.fm, so far: a form here would only end in an error
      return `<li class="taste-src"><div class="what"><b>${h(s.name)}</b><span>This server can't read ${h(s.name)} right now: since December 2026 Last.fm only answers a server whose key has a Pro subscription. ListenBrainz works without one.</span></div></li>`;
    }
    if (!s.connected) {
      return `<li class="taste-src"><div class="what"><b>${h(s.name)}</b><span>${h(WHAT[s.id] || "")}</span>${SEND[s.id] ? `<span class="muted small">${h(SEND[s.id])}</span>` : ""}</div>
        <form class="srcform" data-connect="${h(s.id)}">
          <label>Your ${h(s.name)} user name <input name="user" maxlength="${MAXLEN[s.id] || 15}" autocomplete="off" autocapitalize="off" spellcheck="false" required></label>
          <div class="row end"><button class="primary" type="submit">Connect ${h(s.name)}</button></div>
        </form></li>`;
    }
    return `<li class="taste-src"><div class="what"><b>${h(s.name)}</b><span>Connected as ${h(s.user)}. ${state(s)}</span>${SEND[s.id] ? `<span class="muted small">${h(SEND[s.id])}</span>` : ""}</div>
      <div class="row end"><button class="small-btn" data-update="${h(s.id)}" ${s.pending && !s.late_since ? "disabled" : ""}>Update now</button>
      <button class="small-btn" data-disconnect="${h(s.id)}" data-name="${h(s.name)}">Disconnect and delete</button></div></li>`;
  }

  function list(names) { return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; }

  function again(srcs) {      // only what this page shows, so a new source is never left out
    const of = (kind) => srcs.filter((s) => s.kind === kind).map((s) => h(s.name));
    const [read, file] = [of("name"), of("file")];
    return [read.length ? `${list(read)} ${read.length > 1 ? "are" : "is"} read again once a week.` : "",
      file.length ? `${list(file)} change${file.length > 1 ? "" : "s"} only when you upload newer files.` : ""].filter(Boolean).join(" ");
  }

  function paint(el, d) {
    const srcs = (d.sources || []).filter((s) => s.allowed || s.connected);
    if (!srcs.length) {
      el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2></div><p class="calm">The admin hasn't switched on any taste sources on this server.</p>`;
      return;
    }
    const any = srcs.some((s) => s.connected);
    const levels = (d.levels || []).map((l) => `<button type="button" role="radio" data-level="${h(l.id)}" aria-checked="${l.id === d.level}">${h(LEVEL[l.id] || l.id)}</button>`).join("");
    el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2><span class="muted small">what you listen to elsewhere</span></div>
      <p class="small muted">${d.steers_mixes === false
        ? "Connect a service you use and Sonomill picks some of your weekly Discovery songs from what you play there. It can't steer your mixes yet: this server has no sound data of its songs."
        : "Connect a service you use and Sonomill leans your mixes toward what you play there. Songs you already played here aren't counted twice."} ${again(srcs)}</p>
      <ul class="list compact wrap">${srcs.map(row).join("")}</ul>
      ${any ? `<div class="lk"><span class="lbl">How much it counts <span class="muted small">at most ${Math.round(((d.levels || []).find((l) => l.id === "more") || { share: 0.2 }).share * 100)}% of a song's score</span></span>
        <div class="seg" role="radiogroup" aria-label="How much taste sources count">${levels}</div></div>` : ""}
      <p class="small muted">Disconnecting deletes everything read from that service at once.</p>`;
  }

  async function act(el, body, btn) {
    if (btn) btn.disabled = true;
    try { const d = await req(body); paint(el, d); return d; }
    catch (x) { say(x.message); if (x.status === 401 && typeof show === "function") show("login"); }
    finally { if (btn && btn.isConnected) btn.disabled = false; }
    return null;
  }

  window.SonoTaste = {
    _reduce: reduce, _reduceSpotify: reduceSpotify, _state: state, _row: row, _again: again,     // for tests/test_taste_sources.py
    // el = an empty <section> on the You page
    async render(el) {
      el.className = "hcard glass thick rise wide tastecard";
      el.setAttribute("aria-labelledby", "tasteT");
      el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2></div>${typeof skel === "function" ? skel(1) : ""}`;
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
            if (!window.confirm(`Disconnect ${b.dataset.name} and delete what was read from it?`)) return;
            const d = await act(el, { action: "disconnect", source: b.dataset.disconnect }, b); if (d) say(`${b.dataset.name} disconnected and deleted.`);
          } else if (b.dataset.level) await act(el, { action: "level", level: b.dataset.level }, b);
        });
        el.addEventListener("change", async (e) => {
          const inp = e.target.closest("input[data-file]");
          if (!inp || !inp.files || !inp.files[0]) return;
          inp.disabled = true;
          const src = inp.dataset.file;
          say(src === "spotify" ? "Reading your files. Only songs and play counts are sent." : "Reading your file. Only the music lines are sent.");
          try { const d = await upload(src, inp.files); if (d) { paint(el, d); say(src === "spotify" ? "Spotify history added." : "YouTube history added."); } }
          catch (x) { say(x.message); if (x.status === 401 && typeof show === "function") show("login"); }
          finally { if (inp.isConnected) { inp.disabled = false; inp.value = ""; } }
        });
      }
      try { paint(el, await req()); }
      catch (x) { el.innerHTML = `<div class="hhead"><h2 id="tasteT">Taste sources</h2></div><p class="calm">${h(x.message)}</p>`; }
    },
  };
})();
