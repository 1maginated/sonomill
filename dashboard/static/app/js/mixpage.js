// mixpage.js - reads the list of songs out of a YouTube Mix page that somebody saved from their own browser (25 Dec 2026, roadmap
// 79b, the blind listening test). It runs in the browser on purpose: a saved page also holds an account's name and other private
// things, and only the songs' ids, names, channels and lengths go on to the server. No page access and no imports, so it is easy to test.
const ID = /^[A-Za-z0-9_-]{11}$/;
const ENT = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' };
const plain = s => String(s || '').replace(/&(?:#(\d+)|#x([0-9a-f]+)|(\w+));/gi, (m, d, x, n) => (n ? ENT[n.toLowerCase()] || m : String.fromCodePoint(Math.min(0x10ffff, d ? +d : parseInt(x, 16))))).replace(/\s+/g, ' ').trim();
const seconds = t => { const m = /(?:(\d+):)?(\d{1,2}):(\d{2})/.exec(t || ''); return m ? (+m[1] || 0) * 3600 + +m[2] * 60 + +m[3] : null; };
const words = t => (!t ? '' : typeof t === 'string' ? t : t.simpleText || t.content || (t.runs || []).map(r => r.text).join('') || '');

// the {...} that starts at `at`, parsed; null when it isn't whole
function objectAt(s, at) {
  let deep = 0, quoted = false;
  for (let i = at; i < s.length; i++) {
    const c = s[i];
    if (quoted) { if (c === '\\') i++; else if (c === '"') quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === '{') deep++;
    else if (c === '}' && --deep === 0) { try { return JSON.parse(s.slice(at, i + 1)); } catch (e) { return null; } }
  }
  return null;
}

// from a link: [video, list]
function link(href) {
  const q = new URLSearchParams(String(href || '').replace(/\\u0026|&amp;/g, '&').split('?')[1] || '');
  return [q.get('v') || '', q.get('list') || ''];
}

// the list as YouTube sent it, inside the page's own data
function fromData(html) {
  const out = [], find = /"(playlistPanelVideoRenderer|lockupViewModel)"\s*:\s*(?=\{)/g;
  for (let m; (m = find.exec(html));) {
    const o = objectAt(html, find.lastIndex);
    if (!o) continue;
    if (m[1] === 'playlistPanelVideoRenderer') {
      const go = (o.navigationEndpoint && o.navigationEndpoint.watchEndpoint) || {};
      out.push({ id: o.videoId || go.videoId, list: go.playlistId || '', title: words(o.title), channel: words(o.shortBylineText || o.longBylineText), seconds: seconds(words(o.lengthText)) });
    } else {                                                 // the newer kind of row; suggestions beside the video use it too, without the Mix's list
      const all = JSON.stringify(o), meta = (o.metadata && o.metadata.lockupMetadataViewModel) || {}, list = /"playlistId":"(RD[\w-]+)"/.exec(all);
      const rows = (((meta.metadata || {}).contentMetadataViewModel || {}).metadataRows || [])[0] || {}, by = (rows.metadataParts || [])[0] || {};
      if (list && /"index":\d/.test(all)) out.push({ id: o.contentId, list: list[1], title: words(meta.title), channel: words(by.text), seconds: seconds((/"text":"((?:\d+:)?\d{1,2}:\d{2})"/.exec(all) || [])[1]) });
    }
  }
  return out;
}

// the list as it was on screen when the page was saved
function fromScreen(html) {
  return html.split(/<ytd-playlist-panel-video-renderer[\s>]/).slice(1).map(part => {
    const row = part.split('</ytd-playlist-panel-video-renderer>')[0], [id, list] = link((/href="([^"]*watch\?v=[^"]*)"/.exec(row) || [])[1]);
    const name = /<[^>]*id="video-title"[^>]*>([^<]*)/.exec(row), titled = name && /\stitle="([^"]*)"/.exec(name[0]), by = /<[^>]*id="byline"[^>]*>([^<]*)/.exec(row);
    const time = />\s*((?:\d+:)?\d{1,2}:\d{2})\s*</.exec(row);
    return { id, list, title: plain((titled && titled[1]) || (name && name[1])), channel: plain(by && by[1]), seconds: time ? seconds(time[1]) : null };
  });
}

// { seed, signedIn: true | false | null when the page doesn't say, rows: [{id, title, channel, seconds}] in YouTube's order }
export function readMix(html) {
  const s = String(html || ''), said = /"LOGGED_IN"\s*:\s*(true|false)/.exec(s), good = r => ID.test(r.id || '') && /^RD/.test(r.list);
  const data = fromData(s).filter(good), screen = fromScreen(s).filter(good), count = {};
  (screen.length ? screen : data).forEach(r => { count[r.list] = (count[r.list] || 0) + 1; });
  const list = Object.keys(count).sort((a, b) => count[b] - count[a])[0] || '', of = rows => rows.filter(r => r.list === list);
  const a = of(data), b = of(screen), more = new Map([...a, ...b].map(r => [r.id, r])), seen = new Set(), rows = [];
  for (const r of a.length >= b.length ? a : b) {
    if (seen.has(r.id)) continue;
    seen.add(r.id);
    const o = a.find(x => x.id === r.id && x.seconds) || more.get(r.id);
    rows.push({ id: r.id, title: r.title || o.title, channel: r.channel || o.channel, seconds: r.seconds || o.seconds });
  }
  return { seed: list.slice(2), signedIn: said ? said[1] === 'true' : null, rows };
}
