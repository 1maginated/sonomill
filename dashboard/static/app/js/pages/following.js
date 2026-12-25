// following.js - Library > Following (#/library/follow), 19 Dec 2026 (roadmap 53 step 2).
// Data and actions: panels\follow_artists.py, over sonomill/ops/follow.py (digest\follows.json, digest\new-releases.json).
// Follow an artist by name: MusicBrainz lists everyone with that name, with its own note that tells namesakes apart, and
// the admin picks one. New releases (albums, EPs and singles out since the follow) are listed newest first; Clear takes
// one off for good, Clear all takes them all. The nightly run checks by itself; Check now does it at once. Nothing here
// downloads by itself: "Get it" (below) asks for one release's songs.
// 19 Dec 2026 (roadmap 54 step 2): with Lidarr set up in Settings > Services and keys, a switch "Get albums with Lidarr";
// with it on, each release has "Get with Lidarr" and shows what Lidarr is doing with it.
// 21 Dec 2026 (roadmap 53 step 3): without Lidarr, a release that is out has "Get it": Sonomill reads its track list from
// MusicBrainz, finds each song on YouTube Music and puts it in the request queue (sonomill/ops/release_get.py). The row
// then says how many songs were requested.
// 21 Dec 2026 (roadmap 53 step 4): each followed artist has "Get new releases by themselves" (off by default): after each
// check, that artist's releases that are out and not in the library are got without a press (release_get.auto_get).
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { section, num, plural } from '../ui/sections.js';
import { pickAlbums } from '../ui/albumpicker.js';

const PID = 'follow_artists';
const POLL_MS = 4000;
const CSS = `
.fw-list { display: grid; gap: 0; }
.fw-row { display: flex; gap: var(--s3); align-items: center; justify-content: space-between; padding: var(--s2) 0; border-bottom: 1px solid var(--line); }
.fw-row:last-child { border-bottom: 0; }
.fw-row > div { min-width: 0; overflow-wrap: anywhere; }
.fw-row .btn { flex: none; }
.fw-find { display: flex; flex-wrap: wrap; gap: var(--s2); align-items: center; }
.fw-find .inp { flex: 1 1 240px; min-width: 0; border: 1px solid var(--line); }
.fw-tag { font-size: var(--fs-caption); color: var(--text-2); }
.fw-auto { display: flex; gap: var(--s2); align-items: center; font-size: var(--fs-caption); margin-top: var(--s1); }
@media (max-width: 767px) { .fw-row { flex-direction: column; align-items: stretch; } .fw-row .btn, .fw-find .btn, .fw-find .inp, .fw .lx-btns .btn { min-height: 44px; } }
`;
function styleOnce() {
  if (document.getElementById('fw-css')) return;
  const s = document.createElement('style'); s.id = 'fw-css'; s.textContent = CSS; document.head.appendChild(s);
}

const when = d => d ? esc(String(d)) : 'date not known';

let getting = '';                                      // the release whose songs are being looked up now

function releaseRow(it, lid) {
  const tags = [it.type || 'Release', when(it.date)];
  if (it.upcoming) tags.push('coming out');
  if (it.have) tags.push('seems to be in your library already');
  const sent = it.lidarr && typeof it.lidarr === 'object';
  const state = sent ? ((lid.states || {})[it.rg] || 'sent to Lidarr') : '';
  if (state) tags.push(`Lidarr: ${state}`);
  const got = it.get && typeof it.get === 'object' ? it.get : null;
  if (it.auto) tags.push('got by itself');
  if (got) tags.push(got.tracks ? `${num(got.requested)} of ${num(got.tracks)} ${plural(got.tracks, 'song', 'songs')} requested` : 'no track list yet');
  const busy = getting === it.rg;
  const get = lid.on ? (!sent ? `<button type="button" class="btn" data-lidarr="${esc(it.rg)}">Get with Lidarr</button>` : '')
    : (!it.upcoming && !sent ? `<button type="button" class="btn" data-get="${esc(it.rg)}" data-title="${esc(it.title)}" data-date="${esc(it.date || '')}" ${busy || getting ? 'disabled' : ''}>${busy ? 'Getting\u2026' : (got && got.requested ? 'Get again' : 'Get it')}</button>` : '');
  return `<div class="fw-row"><div><b>${esc(it.title)}</b> <span class="muted">by ${esc(it.artist)}</span>
    <div class="fw-tag">${tags.map(esc).join(' · ')}</div></div>
    <div class="lx-btns">${get}<button type="button" class="btn" data-clear="${esc(it.rg)}">Clear</button></div></div>`;
}

function artistRow(a) {
  return `<div class="fw-row"><div><b>${esc(a.name)}</b>${a.about ? ` <span class="muted">${esc(a.about)}</span>` : ''}
    <div class="fw-tag">New releases from ${esc(a.since || '')}</div>
    <label class="fw-auto"><input type="checkbox" data-auto="${esc(a.id)}" ${a.auto ? 'checked' : ''}> Get new releases by themselves</label></div>
    <button type="button" class="btn" data-unfollow="${esc(a.id)}" data-name="${esc(a.name)}">Unfollow</button></div>`;
}

function hitRow(h, followed) {
  const on = followed.has(h.id);
  return `<div class="fw-row"><div><b>${esc(h.name)}</b> <span class="muted">${esc(h.about || 'no note on MusicBrainz')}</span></div>
    ${on ? '<span class="muted">Following</span>' : `<button type="button" class="btn pri" data-follow="${esc(h.id)}" data-name="${esc(h.name)}">Follow</button>`}</div>`;
}

// 21 Dec 2026 (roadmap 53 step 4b): "Fill in the discography" for one followed artist. The server lists the artist's
// studio albums on MusicBrainz; the admin ticks the albums, and songs inside each (step 4c, 22 Dec, ui/albumpicker.js); then
// those go to Lidarr or the request queue in the background (sonomill/ops/discography.py).
function discoSection(d) {
  if (!d.artists.length) return '';
  const done = d.disco || {};
  const opts = d.artists.map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('');
  const lines = d.artists.filter(a => done[a.id] && done[a.id].albums)
    .map(a => `<div class="fw-tag">${esc(a.name)}: ${num(done[a.id].albums)} ${plural(done[a.id].albums, 'album', 'albums')} got${done[a.id].at ? ` on ${esc(new Date(done[a.id].at * 1000).toLocaleDateString())}` : ''}</div>`).join('');
  const busy = d.filling ? `<p class="calm-line">${icon('refresh-cw')}Getting albums. This page updates by itself.</p>` : '';
  return section({ id: 'fw-disco', ic: 'layers', title: 'Fill in a discography', cls: 'full',
    body: `<p class="muted">Get an artist's studio albums from before you followed them. Sonomill lists them first, and you choose which albums and songs to get. EPs, singles, live albums and compilations are left out.</p>
      <form class="fw-find" data-disco-form><label class="sr-only" for="fw-disco">Artist</label>
        <select class="inp plain" id="fw-disco" name="id">${opts}</select>
        <button type="submit" class="btn" ${d.running ? 'disabled' : ''}>Choose albums</button></form>${lines ? `<div class="lx-gap">${lines}</div>` : ''}${busy}` });
}

const albumSongs = async rg => (await post(`/api/action/${PID}/songs`, { rg })).songs;

export function mount(root) {
  styleOnce();
  let dead = false, timer = null, hits = null, lastName = '', findErr = '';   // findErr: the look-up itself failed
  let finding = false, slow = null, data = null;      // finding: a look-up is running; data: what the page last showed
  const grid = inner => `<div class="sys-grid lx fw">${inner}</div>`;
  root.innerHTML = grid(section({ id: 'fw', ic: 'users', title: 'Following', cls: 'full', body: '<p class="calm-line">Loading...</p>' }));

  const FINDING = 'Asking MusicBrainz\u2026', STILL = 'MusicBrainz is busy, so Sonomill is asking again. This can take up to 15 seconds.';
  function render(d) {
    data = d;
    const followed = new Set(d.artists.map(a => a.id));
    const at = d.at ? ` Last check: ${esc(new Date(d.at * 1000).toLocaleString())}.` : '';
    const failed = d.failed && d.failed.length ? `<p class="muted">MusicBrainz didn't answer for ${esc(d.failed.join(', '))}; the next check tries again.</p>` : '';
    const job = d.running ? `<p class="calm-line">${icon('refresh-cw')}Looking for new releases. This page updates by itself.</p>` : '';
    const log = d.log && d.log.length ? `<details class="lx-gap"><summary>Check log</summary><pre class="logview lx-out">${esc(d.log.join('\n'))}</pre></details>` : '';
    const found = finding ? `<p class="calm-line lx-gap" role="status">${icon('refresh-cw')}<span data-finding>${esc(FINDING)}</span></p>` : findErr ? `<p class="calm-line lx-gap">${icon('triangle-alert')}${esc(findErr)}</p><div class="lx-btns"><button type="button" class="btn" data-again>Try again</button></div>`
      : hits === null ? '' : (hits.length
      ? `<div class="fw-list lx-gap">${hits.map(h => hitRow(h, followed)).join('')}</div>`
      : `<p class="muted lx-gap">MusicBrainz has no artist called ${esc(lastName)}. Check the spelling.</p>`);
    const follow = section({ id: 'fw', ic: 'users', title: 'Follow an artist', cls: 'full',
      sub: d.artists.length ? `${num(d.artists.length)} ${plural(d.artists.length, 'artist', 'artists')} followed` : 'no one yet',
      body: `<p class="muted">Sonomill looks up each followed artist on MusicBrainz every night and lists their new albums, EPs and singles here. Live albums, compilations and remixes are left out. Nothing downloads by itself unless you tick Get new releases by themselves for an artist below.${at}</p>
        <form class="fw-find" data-find autocomplete="off"><label class="sr-only" for="fw-name">Artist name</label>
          <input class="inp plain" id="fw-name" name="name" maxlength="200" placeholder="Artist name" value="${esc(lastName)}">
          <button type="submit" class="btn pri" ${finding ? 'disabled' : ''}>${finding ? 'Looking\u2026' : 'Find'}</button></form>${found}${failed}${job}${log}` });
    const lid = d.lidarr || { configured: false, on: false, states: {} };
    const lidLine = lid.configured
      ? `<label class="lx-gap"><input type="checkbox" data-lidarr-switch ${lid.on ? 'checked' : ''}> Get albums with Lidarr</label>
         <p class="muted">${lid.on ? 'Each release has Get with Lidarr: Lidarr wants that album and searches for it now, through the indexers and download clients you set up there. Lidarr\u2019s music folder has to be one Navidrome reads.' : 'Off: nothing goes to Lidarr.'}</p>`
      : '';
    const list = section({ id: 'fw-new', ic: 'sparkles', title: 'New releases', cls: 'full',
      sub: d.items.length ? `${num(d.items.length)} on the list` : 'none yet',
      body: (d.items.length
        ? `<div class="fw-list">${d.items.map(it => releaseRow(it, lid)).join('')}</div>${d.more ? `<p class="muted">And ${num(d.more)} more.</p>` : ''}`
        : '<p class="muted">New releases from the artists you follow show up here after the next check.</p>')
        + `<div class="lx-btns lx-gap"><button type="button" class="btn" data-check ${d.running || !d.artists.length ? 'disabled' : ''}>Check now</button>
           ${d.items.length ? '<button type="button" class="btn" data-clear-all>Clear all</button>' : ''}</div>${lidLine}` });
    const who = d.artists.length ? section({ id: 'fw-who', ic: 'list-checks', title: 'Followed artists', cls: 'full',
      body: `<div class="fw-list">${d.artists.map(artistRow).join('')}</div>` }) : '';
    root.innerHTML = grid(follow + list + who + discoSection(d));
    wire();
  }

  async function load() {
    clearTimeout(timer);
    let res;
    try { res = await getJSON(`/api/panel/${PID}?fresh=1`); }
    catch (e) { if (!dead) root.innerHTML = grid(section({ id: 'fw', ic: 'users', title: 'Following', cls: 'full', body: `<p class="calm-line">${esc(e.message)}</p>` })); return; }
    if (dead || !res.data) return;
    getting = res.data.getting || '';
    render(res.data);
    if (res.data.running) timer = setTimeout(load, POLL_MS);
  }

  // 22 Dec 2026 (live test of beta 43): a look-up can take a while, so the page says what it is doing, and shows the answer
  // as soon as it is there instead of after another read of the whole page
  async function find(name) {
    lastName = name; finding = true; findErr = ''; hits = null;
    clearTimeout(timer);
    render(data);
    slow = setTimeout(() => { const el = root.querySelector('[data-finding]'); if (el) el.textContent = STILL; }, 4000);
    try { hits = (await post(`/api/action/${PID}/find`, { name })).artists || []; }
    catch (e) { findErr = e.message || String(e); }
    clearTimeout(slow);
    finding = false;
    if (dead) return;
    render(data);
    if (data.running) timer = setTimeout(load, POLL_MS);
  }

  async function run(btn, action, body) {
    if (btn) btn.disabled = true;                      // a button stays disabled while its own request runs
    try {
      const r = await post(`/api/action/${PID}/${action}`, body);
      toast(r.message || 'Done');
    } catch (e) { toast(e.message || String(e)); }
    finally { if (!dead) load(); }
  }

  function wire() {
    const again = root.querySelector('[data-again]');
    if (again) again.addEventListener('click', () => find(lastName));
    const f = root.querySelector('[data-find]');
    if (f) f.addEventListener('submit', ev => {
      ev.preventDefault();
      const name = f.querySelector('input[name=name]').value.trim();
      if (!name) { toast('Type an artist\u2019s name.'); return; }
      if (!finding) find(name);
    });
    root.querySelectorAll('[data-follow]').forEach(b => b.addEventListener('click', () => run(b, 'follow', { id: b.dataset.follow, name: b.dataset.name })));
    root.querySelectorAll('[data-unfollow]').forEach(b => b.addEventListener('click', () => run(b, 'unfollow', { id: b.dataset.unfollow })));
    root.querySelectorAll('[data-clear]').forEach(b => b.addEventListener('click', () => run(b, 'clear', { rg: b.dataset.clear })));
    root.querySelectorAll('[data-lidarr]').forEach(b => b.addEventListener('click', () => run(b, 'lidarr_get', { rg: b.dataset.lidarr })));
    root.querySelectorAll('[data-auto]').forEach(b => b.addEventListener('change', () => run(b, 'auto', { id: b.dataset.auto, value: b.checked ? 'on' : 'off' })));
    root.querySelectorAll('[data-get]').forEach(b => b.addEventListener('click', async () => {
      const picks = await pickAlbums({ title: `Get ${b.dataset.title}?`, intro: 'The ticked songs go to the request queue and arrive one at a time.',
        albums: [{ rg: b.dataset.get, title: b.dataset.title, date: b.dataset.date }], songs: albumSongs });
      if (picks) run(b, 'get', { rg: b.dataset.get, songs: picks[b.dataset.get] });
    }));
    const sw = root.querySelector('[data-lidarr-switch]');
    if (sw) sw.addEventListener('change', () => run(sw, 'lidarr_switch', { value: sw.checked ? 'on' : 'off' }));
    const all = root.querySelector('[data-clear-all]');
    if (all) all.addEventListener('click', () => run(all, 'clear_all', {}));
    const chk = root.querySelector('[data-check]');
    if (chk) chk.addEventListener('click', () => run(chk, 'check', {}));
    const df = root.querySelector('[data-disco-form]');
    if (df) df.addEventListener('submit', async ev => {
      ev.preventDefault();
      const btn = df.querySelector('button'), id = df.querySelector('select').value;
      btn.disabled = true;
      try {
        const a = await post(`/api/action/${PID}/albums`, { id });
        if (!a.albums.length) { toast(a.message); return; }
        const picks = await pickAlbums({ title: `Albums by ${a.name}`, albums: a.albums, max: a.max, whole: a.lidarr, songs: albumSongs,
          intro: a.lidarr ? 'Lidarr gets each ticked album whole and searches for it now.'
            : 'Get only what is ticked. Songs go to the request queue and arrive one at a time, inside the server\u2019s request and storage limits.' });
        if (!picks) return;
        const r = await post(`/api/action/${PID}/discography`, { id, albums: picks });
        toast(r.message || 'Done');
      } catch (e) { toast(e.message || String(e)); }
      finally { if (!dead) load(); }
    });
  }

  load();
  return () => { dead = true; clearTimeout(timer); clearTimeout(slow); };
}
