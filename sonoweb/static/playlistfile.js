// playlistfile.js - "From a file" under Your source playlists on the You page (23 Dec 2026, roadmap 52).
// The listener picks Spotify's own data download (Playlist1.json, YourLibrary.json) or a CSV from a playlist exporter. This page
// reads it in the browser, shows its playlists, and sends only the song names of the ticked ones (POST /api/home/playlist-file,
// sonoweb/playlistfile.py). Collaborators, followers, dates and everything else in the file stay on the device.
// No inline styles (CSP style-src 'self').
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const say = (m) => (typeof toast === "function" ? toast(m) : null);
  const MAX = 5000;
  const HOWTO = "Pick Playlist1.json from Spotify's data download, or a CSV file with a title and an artist column.";
  const first = (rows) => (rows.length > MAX ? { tracks: rows.slice(0, MAX), all: rows.length } : { tracks: rows });       // all: said before it is added
  const str = (v) => (typeof v === "string" ? v.trim() : "");

  // Spotify's files -> [{name, from, tracks: [[artist, title, album, seconds]]}]; podcasts and local files are left out
  function fromJson(d) {
    const out = [];
    for (const p of (d && Array.isArray(d.playlists) ? d.playlists : [])) {
      const rows = [];
      for (const it of (p && Array.isArray(p.items) ? p.items : [])) {
        const t = it && it.track;
        if (t && str(t.trackName) && str(t.artistName)) rows.push([str(t.artistName), str(t.trackName), str(t.albumName), 0]);
      }
      if (rows.length) out.push({ name: str(p.name) || "Playlist", from: "spotify", ...first(rows) });
    }
    if (d && Array.isArray(d.tracks)) {                 // YourLibrary.json: the liked songs
      const rows = d.tracks.filter((t) => t && str(t.track) && str(t.artist)).map((t) => [str(t.artist), str(t.track), str(t.album), 0]);
      if (rows.length) out.push({ name: "Liked Songs", from: "spotify", ...first(rows) });
    }
    return out;
  }

  function csvRows(text) {
    const s = text.replace(/^\uFEFF/, ""), head = s.split(/\r?\n/, 1)[0];
    const sep = [",", ";", "\t"].sort((a, b) => head.split(b).length - head.split(a).length)[0];
    const rows = []; let row = [], cell = "", quoted = false;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (quoted) { if (c === '"') { if (s[i + 1] === '"') { cell += '"'; i++; } else quoted = false; } else cell += c; }
      else if (c === '"' && !cell) quoted = true;
      else if (c === sep) { row.push(cell); cell = ""; }
      else if (c === "\n") { row.push(cell.replace(/\r$/, "")); rows.push(row); row = []; cell = ""; }
      else cell += c;
    }
    if (cell || row.length) { row.push(cell); rows.push(row); }
    return rows;
  }
  function fromCsv(text, file) {
    const rows = csvRows(text), head = (rows.shift() || []).map((x) => x.trim().toLowerCase());
    const col = (re) => head.findIndex((x) => re.test(x));
    const title = col(/^((track|song)( name| title)?|title|name)$/), artist = col(/^artists?( name(\(s\)|s)?)?$/);
    if (title < 0 || artist < 0) return [];
    const album = col(/^album( name| title)?$/), list = col(/^playlist( name| title)?$/), ms = col(/duration ?\(ms\)$|^duration_ms$/), kind = col(/^type$/);
    const by = new Map(), base = file.replace(/\.csv$/i, "").replace(/[_-]+/g, " ").trim() || "Playlist";
    for (const r of rows) {
      if (!str(r[title]) || !str(r[artist]) || (kind >= 0 && /album|artist/i.test(r[kind] || ""))) continue;
      const name = (list >= 0 && str(r[list])) || base;
      if (!by.has(name)) by.set(name, []);
      by.get(name).push([str(r[artist]).replace(/\s*;\s*/g, ", "), str(r[title]), album >= 0 ? str(r[album]) : "", ms >= 0 ? Math.round((+r[ms] || 0) / 1000) : 0]);
    }
    return [...by].map(([name, tracks]) => ({ name, from: "csv", ...first(tracks) }));
  }
  function read(name, text) {
    if (/\.csv$/i.test(name)) return fromCsv(text, name);
    if (!/\.json$/i.test(name)) throw new Error(`${name} isn't a .json or .csv file. If you have a .zip, unzip it first. ` + HOWTO);
    let d; try { d = JSON.parse(text); } catch (e) { throw new Error(`${name} couldn't be read. ` + HOWTO); }
    return fromJson(d);
  }

  const songs = (n) => `${n.toLocaleString()} song${n === 1 ? "" : "s"}`;
  const start = () => `<details class="srcfile"><summary>Add playlists from a file</summary>
      <p class="small">Every playlist you made on Spotify at once, with your Liked Songs, at any size. No Premium and no other account needed.</p>
      <ol class="small">
        <li>In a browser, open your Spotify account page, then Privacy, and ask for "Account data" (<a href="https://support.spotify.com/us/article/data-rights-and-privacy-settings/" target="_blank" rel="noopener noreferrer">Spotify's help page</a>). Spotify mails you when it's ready, usually after a few days.</li>
        <li>Download and unzip it.</li>
        <li>Choose Playlist1.json here, and YourLibrary.json for your Liked Songs.</li>
      </ol>
      <label class="drop"><input type="file" accept=".json,.csv,application/json,text/csv" multiple><b>Choose files</b><span class="muted small">A CSV from a playlist exporter works too.</span></label>
      <p class="small muted">This is a copy from the day Spotify made the file, so later changes don't arrive by themselves. Adding a newer file updates the playlists with the same names. Playlists you only follow aren't in Spotify's file.</p>
      <div data-picked></div></details>`;
  const pickForm = (lists) => `<form class="srcform"><fieldset><legend class="small">Tick the playlists to add</legend>
      <ul class="list compact wrap">${lists.map((l, i) => `<li><label class="what"><input type="checkbox" name="l" value="${i}"${lists.length === 1 ? " checked" : ""}> <b>${h(l.name)}</b> <span>${l.all ? `the first ${l.tracks.length.toLocaleString()} of ${songs(l.all)}` : songs(l.tracks.length)}</span></label></li>`).join("")}</ul></fieldset>
      <button class="primary" type="submit">Add ticked playlists</button></form>`;

  async function send(lists) {
    const url = typeof U === "function" ? U("/api/home/playlist-file") : "api/home/playlist-file";
    const r = await fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify({ lists }) });
    let d = {}; try { d = await r.json(); } catch (e) { /* empty */ }
    if (!r.ok) throw new Error(d.error || "Something went wrong. Try again.");
    return d;
  }

  window.SonoPlaylistFile = {
    _read: read,                                       // for tests/test_playlist_file.py
    render(el, done) {
      if (!el) return;
      el.innerHTML = start();
      const inp = el.querySelector("input[type=file]"), picked = el.querySelector("[data-picked]");
      let lists = [];
      inp.addEventListener("change", async () => {
        try {
          const got = [];
          for (const f of inp.files) got.push(...read(f.name, await f.text()));
          if (!got.length) throw new Error("No playlists were found in there. " + HOWTO);
          lists = got;
          picked.innerHTML = pickForm(lists);
          picked.querySelector("input").focus();
        } catch (x) { picked.innerHTML = ""; say(x.message); }
        finally { inp.value = ""; }
      });
      picked.addEventListener("submit", async (e) => {
        e.preventDefault();
        const on = [...picked.querySelectorAll("input:checked")].map((x) => lists[+x.value]);
        if (!on.length) { say("Tick at least one playlist."); return; }
        const b = picked.querySelector("button"); b.disabled = true;
        try { const r = await send(on); say(r.message); done(r); }
        catch (x) { say(x.message); } finally { if (b.isConnected) b.disabled = false; }
      });
    },
  };
})();
