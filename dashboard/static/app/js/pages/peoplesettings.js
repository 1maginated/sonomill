// peoplesettings.js - Settings > People (#/settings/people), 24 Dec 2026 (roadmap 78d). What holds for everyone on this server: song
// requests, what people can do for themselves, what new people get, and who else Sonomill works for. Gathered from Listeners >
// Requests and Listeners > Access, which are lists of people and requests again. One person's own settings stay on their card.
// Requests, new people and My music: panels\song_requests.py (settings). The switches: panels\listeners.py (switch). Both ask first.
import { esc } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, waiting, tickWaits, unavailable } from '../ui/sections.js';
import { PID, ask, whyNot, toggle, runIn } from './listenershared.js';
import { mount as shares } from './sharelinks.js';

const LABEL = {
  'requests.enabled': 'People can request songs', who: 'Who can request', per_day: 'Songs a day per person', per_week: 'Songs a week per person',
  bulk_per_day: 'Album or top 10 requests a day', per_hour_server: 'Downloads an hour (whole server)', storage_cap_gb: 'Storage cap (GB)',
  max_minutes: 'Longest song (minutes)', youtube_music: 'YouTube Music results', soundcloud: 'SoundCloud results', albums: 'Whole albums (from MusicBrainz)',
  grow_enabled: 'Nightly new songs', grow_per_night: 'Nightly new songs per person', grow_per_night_new: 'Nightly new songs in their first days', grow_needs_approval: 'Nightly new songs and Release Radar songs wait for your OK', trusted: 'Trusted (skip approval)', banned: 'Blocked people', blocked_terms: 'Blocked words',
  'onboarding.enabled': 'Welcome steps at the first sign-in', pool: 'Starter Mix songs from', previews: 'Keep-or-skip songs', starter_size: 'Starter Mix size', popular_row: 'Popular on this server',
  'listener_dashboard.enabled': 'Home, Mixes and You on the listener page', self_sources: 'Add their own playlists', max_sources: 'Most playlists per person',
  discovery_max_per_week: 'Most Discovery songs a week', playlist_files: 'Add playlists from a file (Spotify data download or CSV)', lookback: 'Look back at their month, their year and all time',
  story: 'Play their year as a story, from a banner on top of Home', story_more: 'Play a month, half a year and all time as a story too', story_from: 'The year\'s story is on Home from', story_to: 'Until and including',
  artist_photos: 'See photos of artists, from Deezer and YouTube',
  password_change: 'Change their own password', password_reset: 'Ask for a password reset when they forgot it', password_min_length: 'Shortest new password (6-64)',
  password_tries_per_10min: 'Wrong current passwords allowed per 10 min (1-20)', wallpaper_account: 'Keep their look on their account', wallpaper_mb: 'Wallpaper space per account (MB, 1-20)',
  taste_lastfm: 'Connect their Last.fm', taste_listenbrainz: 'Connect their ListenBrainz (loves, listens and weekly playlists)', taste_youtube: 'Upload their YouTube history (Google Takeout)',
  taste_spotify: 'Upload their Spotify listening history (Spotify data download)', taste_mal: 'Connect their MyAnimeList (anime openings and endings)',
  taste_anilist: 'Connect their AniList (anime openings and endings)',
};
const CHOICES = { who: [['off', 'Admins only'], ['approval', 'Everyone, admin approves'], ['trusted', 'Trusted skip approval']], pool: [['shared', 'Whole server'], ['own', 'Their own library']] };
// one card per part, in the order people reach for them
const CARDS = [['requests', 'music', 'Song requests', 'who can ask for songs, and how many'], ['listener_dashboard', 'headphones', 'What people can do', 'for themselves, on the listener page'],
  ['onboarding', 'sparkles', 'New people', 'their first sign-in and first days']];

// a day of the year, kept as '12-01' in the hidden field that Save reads
const DAYOF = ['story_from', 'story_to'];
const daysIn = m => new Date(2024, m, 0).getDate();       // a leap year, so Feb 29 can be picked (the server takes it too)
const monthName = m => new Date(2024, m - 1, 15).toLocaleDateString(undefined, { month: 'long' });
export function dayOfYear(label, at, v) {
  const [m, d] = String(v).split('-').map(Number), opts = (n, on, name) => Array.from({ length: n }, (_, i) => `<option value="${i + 1}" ${i + 1 === on ? 'selected' : ''}>${esc(name(i + 1))}</option>`).join('');
  return `<div class="lx-num" role="group" aria-label="${label}"><span><b>${label}</b></span><span class="lx-day"><input type="hidden" ${at} value="${esc(v)}"><select class="inp plain" data-day="m" aria-label="Month">${opts(12, m, monthName)}</select><select class="inp plain" data-day="d" aria-label="Day">${opts(31, d, String)}</select></span></div>`;
}
export function readDay(box) {
  const two = x => box.querySelector(`[data-day="${x}"]`).value.padStart(2, '0');
  const d = box.querySelector('[data-day="d"]'), n = daysIn(Number(box.querySelector('[data-day="m"]').value));
  if (Number(d.value) > n) d.value = String(n);
  Array.from(d.options).forEach(o => { o.hidden = o.disabled = Number(o.value) > n; });
  box.querySelector('input[type="hidden"]').value = two('m') + '-' + two('d');
}

function field(block, k, v) {
  const id = `rq-${block}-${k}`, label = esc(LABEL[block + '.' + k] || LABEL[k] || k), at = `id="${id}" data-b="${block}" data-k="${k}"`;
  if (typeof v === 'boolean') return `<label class="lx-feat" for="${id}"><input ${at} type="checkbox" ${v ? 'checked' : ''}><span><b>${label}</b></span></label>`;
  if (DAYOF.includes(k)) return dayOfYear(label, at, v);
  const list = Array.isArray(v);
  const input = CHOICES[k] ? `<select class="inp" ${at}>${CHOICES[k].map(([o, t]) => `<option value="${o}" ${o === v ? 'selected' : ''}>${t}</option>`).join('')}</select>`
    : `<input class="inp plain" ${at} ${typeof v === 'number' ? 'inputmode="numeric" ' : ''}autocomplete="off" value="${esc(list ? v.join(', ') : v)}"${list ? ' placeholder="none"' : ''}>`;
  return `<label class="lx-num" for="${id}"><span><b>${label}</b>${list ? '<small>Separate with commas.</small>' : ''}</span>${input}</label>`;
}
// switches first, then numbers and names
const fields = (block, all) => {
  const sw = all.filter(([, v]) => typeof v === 'boolean'), rest = all.filter(([, v]) => typeof v !== 'boolean');
  return `${sw.length ? `<div class="lx-feats">${sw.map(([k, v]) => field(block, k, v)).join('')}</div>` : ''}${rest.length ? `<div class="lx-nums lx-gap">${rest.map(([k, v]) => field(block, k, v)).join('')}</div>` : ''}`;
};

// rare: the settings the menu folds away too (sonomill/settings/menu.py ADVANCED); fewer than three aren't worth a fold
export function blockHtml(block, title, values, rare) {
  const all = Object.entries(values || {}), folded = all.filter(([k]) => rare.includes(block + '.' + k)), fold = folded.length > 2;
  return `${fields(block, fold ? all.filter(x => !folded.includes(x)) : all)}
    ${fold ? `<details class="lx-more"><summary>Advanced</summary>${fields(block, folded)}</details>` : ''}
    <div class="lx-btns"><button type="button" class="btn pri" data-save="${block}">Save ${esc(title.toLowerCase())}</button></div>`;
}

const AFTER = { onboarding: '<div data-ramps></div>', requests: '<p class="sx-foot">Requests waiting for you are on <a href="#/listeners/requests">Listeners, Requests</a>.</p>' };
const row = (title, help, attr, on) => `<div class="switchrow lx-gap"><div><b>${esc(title)}</b><div class="muted">${help}</div></div>${toggle(title, attr, on)}</div>`;
export const rampHtml = d => row('Gentle start for new listeners', "On: for someone's first 3 days, at most 3 of their songs download per 8-minute run (normally 6), so a big first playlist does not crowd the night jobs.", 'data-ramp', d.ramp) +
  '<div class="lx-res" aria-live="polite"></div>';
export const everyoneHtml = d => row('Multi-user', 'On: the 8-minute sync, the 3:30 digest and Monday Discovery also work for every active listener. Off: only you, exactly as before; their songs stay protected.', 'data-mu', d.multiuser) +
  (d.env_override ? `<p class="calm-line">${icon('info')}SONO_MULTIUSER=${esc(d.env_override)} is set in this process's environment and wins over the file.</p>` : '') +
  row('Keep my music separate', "Your smart lists and Mood mixes include only files under your main playlist folder and Discovery Trial. Other listeners' songs download into library\\_store, which your Navidrome library skips (library\\.ndignore); each listener plays them from their own library.", 'data-pool', d.pool_rule) +
  row("Hide listeners' song titles from admins", "Off: admin pages such as Library, Talk list every song on the server, whoever's library it is in, and listeners are told that admins can see their titles. On: other listeners' songs show only as a count.", 'data-hide', d.hide_titles) +
  '<div class="lx-res" aria-live="polite"></div><p class="sx-foot">One person\'s playlists, apps, limits, password and admin right are on <a href="#/listeners">their card</a>.</p>';
const SWITCH = { mu: 'multiuser', pool: 'owner_pool_rule', ramp: 'new_listener_ramp', hide: 'hide_listener_titles' };

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx pp">
    ${CARDS.map(([b, ic, title, sub]) => section({ id: 'pp-' + b, ic, title, sub, cls: 'full', body: `<div data-block>${waiting('Loading')}</div>${AFTER[b] || ''}` })).join('')}
    ${section({ id: 'pp-all', ic: 'users', title: 'Everyone on this server', sub: 'each one asks before it changes anything', cls: 'full', body: waiting('Loading') })}<div class="full" data-shares></div></div>`;
  const ticks = tickWaits(root), noShares = shares(root.querySelector('[data-shares]')), stop = () => { ticks(); noShares(); };
  let gone = false;
  const blocks = (only, keep) => getJSON('/api/panel/song_requests?fresh=1').then(r => {
    if (gone) return;
    if (!r.data || !r.data.settings) throw new Error(r.summary || 'no data');
    CARDS.filter(([b]) => !only || b === only).forEach(([b, , title]) => { bodyOf(root, 'pp-' + b).querySelector('[data-block]').innerHTML = blockHtml(b, title, r.data.settings[b], r.data.advanced || []); });
    root.querySelectorAll('.lx-day').forEach(readDay);
  }).catch(e => { if (!gone && !keep) CARDS.forEach(([b]) => { bodyOf(root, 'pp-' + b).querySelector('[data-block]').innerHTML = unavailable('these settings (' + (e.message || e) + ')'); }); });
  const switches = () => getJSON('/api/panel/' + PID + '?fresh=1').then(r => {
    if (gone) return;
    if (!r.data) throw new Error('no data');
    root.querySelector('[data-ramps]').innerHTML = rampHtml(r.data);
    bodyOf(root, 'pp-all').innerHTML = everyoneHtml(r.data);
  }).catch(e => { if (!gone) bodyOf(root, 'pp-all').innerHTML = unavailable('these switches (' + (e.message || e) + ')'); });
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    if (b.dataset.save) {
      const block = b.dataset.save, changes = {};
      root.querySelectorAll(`[data-b="${block}"]`).forEach(i => { changes[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value; });
      const box = b.closest('[data-block]');
      b.disabled = box.inert = true;                          // what is typed while this is on its way would be drawn over
      try { const r = await ask('/api/action/song_requests/settings', { block, changes }, 'Please confirm', 'Yes, save'); if (r) { toast(r.message); await blocks(block, true); } }
      catch (err) { toast(whyNot(err)); }
      b.disabled = box.inert = false;
      return;
    }
    const k = Object.keys(SWITCH).find(x => b.dataset[x] !== undefined);
    if (k && b.getAttribute('aria-pressed') !== 'true' && await runIn(b, 'switch', { key: SWITCH[k], on: b.dataset[k] === '1' })) switches();
  };
  const pick = e => { const box = e.target.closest('.lx-day'); if (box) readDay(box); };
  root.addEventListener('click', click); root.addEventListener('change', pick);
  blocks(); switches();
  return () => { gone = true; stop(); root.removeEventListener('click', click); root.removeEventListener('change', pick); };
}
