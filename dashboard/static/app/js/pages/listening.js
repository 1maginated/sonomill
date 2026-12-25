// listening.js - the Listening page (UI-01, 20 Nov 2026; docs/UI-01_DESIGN_BRIEF.md). A hand-built permanent page.
// It computes nothing: every figure comes from the listening_now panel (skipdata.py judges each start; that panel only groups the
// result) and the Brain card shows the brain_slate panel's own summary. Read-only: no write control on this page.
import { esc, clock } from '../util.js';
import { getJSON, watch } from '../api.js';
import { icon } from '../ui/icon.js';
import { skeleton } from '../ui/skeleton.js';
import { pick, block, watchPanel } from '../ui/sections.js';

const OUTCOME = { completed: 'played', skipped: 'skipped', open: 'playing', unknown: 'stopped' };
const mmss = s => (s == null || !Number.isFinite(s) ? '' : Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0'));
function hm(s) {
  if (!s) return '0 m';
  const m = Math.round(s / 60);
  return m < 60 ? m + ' m' : Math.floor(m / 60) + ' h ' + (m % 60) + ' m';
}
const hhmm = t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
// 20 Nov 2026: starts from earlier days showed only a time, so 16 Nov plays looked like today's. Today: time; this week: weekday + time;
// older: day and month + time.
const when = t => {
  const d = new Date(t * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return hhmm(t);
  const days = (now - d) / 86400000;
  const day = days < 6 ? d.toLocaleDateString([], { weekday: 'short' }) : d.toLocaleDateString([], { day: 'numeric', month: 'short' });
  return day + ' ' + hhmm(t);
};
const ago = t => { const s = Date.now() / 1000 - t; return s < 90 ? Math.round(s) + ' s ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : Math.round(s / 3600) + ' h ago'; };
const card = (id, ic, title, sum, cls = '') => `<section class="card ${cls}" aria-labelledby="ls-${id}-t"><div class="chead"><span class="ico">${icon(ic)}</span>
  <div class="ct"><h3 id="ls-${id}-t">${esc(title)}</h3><div class="sum" id="ls-${id}-sum">${esc(sum)}</div></div></div><div id="ls-${id}">${skeleton(2)}</div></section>`;
const FIRST = '<b>No plays yet</b><br>Play a song in your music app, and it shows here.';
const nothing = what => `<div class="empty">${icon('headphones', 'lg')}<div>${what}</div></div>`;
const unavailable = what => `<div class="errstate"><div><b>Unavailable</b><br>${esc(what)}</div></div>`;

function nowHtml(n) {
  if (!n) return nothing(FIRST);
  const playing = n.state === 'playing';
  const pct = n.duration ? Math.min(100, Math.round(100 * (Date.now() / 1000 - n.started) / n.duration)) : 0;
  const chips = [playing ? '' : 'last played ' + ago(n.started), n.plays_today ? (n.plays_today === 1 ? '1st play today' : n.plays_today + ' plays today') : '',
    n.last_skip_days == null ? '' : n.last_skip_days === 0 ? 'skipped earlier today' : 'last skipped ' + n.last_skip_days + ' d ago'].filter(Boolean);
  return `<div class="ls-np"><div class="art">${icon('music')}</div><div class="ls-npt">
      <h2>${esc(n.title || 'Unknown title')}</h2><div class="who">${esc(n.artist || '')}${n.player ? ' · ' + esc(n.player) : ''}</div>
      ${playing && n.duration ? `<div class="ls-prog" role="progressbar" aria-label="Song progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i data-start="${n.started}" data-dur="${n.duration}" style="width:${pct}%"></i></div>
        <div class="ls-times"><span data-el="1">${mmss(Date.now() / 1000 - n.started)}</span><span>${mmss(n.duration)}</span></div>` : ''}</div></div>
    ${chips.length ? `<div class="chips ls-chips">${chips.map(c => `<span class="ls-tag">${esc(c)}</span>`).join('')}</div>` : ''}`;
}

function todayHtml(t) {
  const rate = t.skip_rate == null ? 'n/a' : Math.round(100 * t.skip_rate) + '%';
  // 1 Dec 2026: plays include browser plays (YouTube via Web Scrobbler); the skip rate is judged on player starts only.
  const judged = t.judged == null ? t.plays + t.skipped : t.judged;
  const sub = `${t.starts} start${t.starts === 1 ? '' : 's'}${t.browser ? ` · ${t.browser} in the browser` : ''}`;
  return `<div class="stats"><div class="stat"><b>${t.plays}</b><span>Plays</span><i>${esc(sub)}</i></div>
    <div class="stat"><b>${rate}</b><span>Skip rate</span><i>${t.skipped} of ${judged} judged</i></div>
    <div class="stat"><b>${esc(hm(t.listened_s))}</b><span>Listened</span></div><div class="stat"><b>${t.first_listens}</b><span>First listens</span></div></div>`;
}

function daysHtml(days) {
  const max = Math.max(1, ...days.map(d => d.played + d.skipped));
  const label = d => new Date(d.day + 'T12:00:00').getDate();
  const gaps = days.filter(d => !d.starts).length;
  return `<div class="ls-bars" role="img" aria-label="${esc(days.map(d => d.day + ': ' + d.played + ' played, ' + d.skipped + ' skipped').join('; '))}">${days.map(d => `<div class="d${d.starts ? '' : ' gap'}" title="${esc(d.day)}: ${d.played} played, ${d.skipped} skipped">
      <i class="p" style="height:${(100 * d.played / max).toFixed(1)}%"></i><i class="s" style="height:${(100 * d.skipped / max).toFixed(1)}%"></i></div>`).join('')}</div>
    <div class="ls-days">${days.map(d => `<span>${label(d)}</span>`).join('')}</div>
    <div class="ls-legend"><span><i class="p"></i>Played</span><span><i class="s"></i>Skipped</span>${gaps ? `<span>${gaps} day${gaps === 1 ? '' : 's'} with no starts: server off or nothing played</span>` : ''}</div>`;
}

function lotHtml(lot) {
  if (!lot.length) return `<div class="empty">${icon('circle-check', 'lg')}<div><b>Nothing skipped repeatedly</b><br>No song has 3 or more skips and no finished play in 14 days.</div></div>`;
  return `<div class="ls-rows">${lot.map(r => `<div class="r"><span class="t">${r.skips} skips</span><span class="n">${esc(r.title)}<small>${esc(r.artist)}</small></span></div>`).join('')}</div>
    <p class="ls-src">Read-only. What to do with a song you keep skipping stays your call; the mixes already weigh it down.</p>`;
}

function recentHtml(rows) {
  if (!rows.length) return `<div class="empty">${icon('clock', 'lg')}<div><b>No starts yet</b></div></div>`;
  const tag = r => {
    const o = OUTCOME[r.outcome] || r.outcome;
    return r.outcome === 'skipped' && r.listened != null ? `skipped at ${mmss(r.listened)}` : o;
  };
  return `<div class="ls-rows">${rows.map(r => `<div class="r"><span class="t">${esc(when(r.t))}</span><span class="n">${esc(r.title)}<small>${esc(r.artist)}${r.player ? ' · ' + esc(r.player) : ''}</small></span>
    <span class="ls-tag${r.outcome === 'open' ? ' ink' : ''}">${esc(tag(r))}</span></div>`).join('')}</div>`;
}

// Redesign (21 Nov 2026): the whole Brain lives here now (it was a raw card on the Navidrome page). Short counts as tiles, the two
// guarded buttons (freeze, rebuild; this section carries data-panel so they reach brain_slate's act()), the lists, then the detail.
function brainHtml(p) {
  const st = ((p.blocks || []).find(b => b.type === 'stats') || {}).items || [];
  const tiles = st.slice(0, 3).map(s => `<div class="tile"><b>${esc(s.label)}</b><span>${esc(s.value)}</span></div>`).join('');
  const rest = st.slice(3).map(s => `${esc(s.label)}: ${esc(s.value)}`).join(' · ');
  const lists = pick(p, 'brainlists');
  const naming = pick(p, 'list', 'Naming and checks'), skipped = pick(p, 'list', 'Considered but not chosen'), note = pick(p, 'text');
  return `${tiles ? `<div class="tiles">${tiles}</div>` : ''}${rest ? `<p class="sx-foot">${rest}</p>` : ''}${block(pick(p, 'actions'))}${block(lists)}
    ${naming || skipped ? `<details class="more-d"><summary>How today's lists were chosen</summary>${naming ? '<div class="mini-h"><span>Naming and checks</span></div>' + block(naming) : ''}${skipped ? '<div class="mini-h"><span>Considered but not chosen</span></div>' + block(skipped) : ''}</details>` : ''}
    ${note ? `<p class="sx-foot">${esc(note.text)}</p>` : ''}`;
}

// your taste, from the listening digest (listening panel data): the profile that used to be a long card on the Navidrome page
function profileHtml(d) {
  if (!d) return '';
  const gmax = Math.max(1, ...(d.genres || []).map(g => g.plays || 0));
  const genres = (d.genres || []).map(g => `<div class="bar"><span class="l">${esc(g.genre)}</span><span class="t"><span class="f" style="width:${((100 * g.plays) / gmax).toFixed(1)}%"></span></span><span class="v">${g.plays}${g.lift ? ' · x' + esc(g.lift) : ''}</span></div>`).join('');
  const arts = (d.artists || []).map(a => `<tr><td data-h="Artist">${esc(a.artist)}</td><td data-h="Plays" class="num">${a.plays}</td><td data-h="Songs played" class="num">${a.songs_played} of ${a.library_songs}</td></tr>`).join('');
  const hrs = d.by_hour || [], hmax = Math.max(1, ...hrs);
  const hours = hrs.length ? `<div class="mini-bars hours" role="img" aria-label="Plays by hour of day">${hrs.map((n, i) => `<i style="height:${Math.max(3, Math.round((100 * n) / hmax))}%" title="${String(i).padStart(2, '0')}:00, ${n} plays"></i>`).join('')}</div><div class="hours-x"><span>0h</span><span>6h</span><span>12h</span><span>18h</span><span>23h</span></div>` : '';
  const sig = (d.signals || []).map(x => `<li>${esc(x)}</li>`).join('');
  return `<div class="prof">
    <div><div class="mini-h"><span>Top genres by plays</span><span class="muted">x = how much more than the library share</span></div><div class="bars">${genres}</div></div>
    <div><div class="mini-h"><span>Top artists</span></div><div class="tw"><table><thead><tr><th>Artist</th><th>Plays</th><th>Songs played</th></tr></thead><tbody>${arts}</tbody></table></div></div>
    <div><div class="mini-h"><span>When you listen</span></div>${hours}</div>
    <div><div class="mini-h"><span>Standout signals</span></div><ul class="plain">${sig}</ul></div></div>
    <p class="sx-foot">${d.taste_ready ? 'History bars for the first taste-model pass are met.' : d.taste_eta_days ? 'Taste model: about ' + esc(d.taste_eta_days) + ' more days of history needed.' : ''} ${d.gap_note ? esc(d.gap_note) : ''}</p>`;
}

export function mount(root) {
  root.innerHTML = `<div class="grid ls">
      ${card('now', 'headphones', 'Now playing', '', 'wide hero')}
      ${card('today', 'activity', 'Today', 'since midnight')}
      ${card('days', 'calendar', 'Last 14 days', 'played and skipped per day', 'wide')}
      ${card('lot', 'triangle-alert', 'Skipped a lot', '3 or more skips in 14 days, never finished')}
      ${card('recent', 'clock', 'Recent starts', 'every player, newest first', 'wide')}
      ${card('profile', 'music', 'Your profile', 'what you play most, from the nightly digest', 'full')}
      <section class="card full" data-panel="brain_slate" aria-labelledby="ls-brain-t"><div class="chead"><span class="ico">${icon('shuffle')}</span>
        <div class="ct"><h3 id="ls-brain-t">Brain playlists</h3><div class="sum" id="ls-brain-sum"></div></div></div><div id="ls-brain">${skeleton(2)}</div></section>
    </div>
    <p class="ls-src ls-foot" id="ls-foot"></p>`;
  const $ = id => root.querySelector('#' + id);
  const put = (el, html) => { if (el && el.__h !== html) { el.innerHTML = html; el.__h = html; } };
  const text = (el, s) => { if (el && el.textContent !== s) el.textContent = s; };

  const w1 = watch(root, async () => {
    try {
      const p = await getJSON('/api/panel/listening_now');
      const d = p && p.data;
      if (!d) {
        ['ls-now', 'ls-today', 'ls-days', 'ls-lot', 'ls-recent'].forEach(id => put($(id), p && p.status !== 'bad' ? nothing(id === 'ls-now' ? FIRST : 'Fills in once there are plays.') : unavailable((p && p.summary) || 'No listening data.')));
        return;
      }
      const n = d.now || {};
      text($('ls-now-sum'), n.state === 'playing' ? (n.player || 'A player') + ', started ' + ago(n.started) : 'Nothing playing right now');
      put($('ls-now'), nowHtml(n));
      put($('ls-today'), todayHtml(d.today));
      put($('ls-days'), daysHtml(d.days || []));
      put($('ls-lot'), lotHtml(d.skipped_lot || []));
      put($('ls-recent'), recentHtml(d.recent || []));
      const cap = d.capture || {};
      text($('ls-foot'), `${cap.starts || 0} song starts seen since ${cap.first ? new Date(cap.first * 1000).toLocaleDateString() : 'today'}, ${cap.from_poll || 0} of them by asking Navidrome what is playing${cap.browser ? `, plus ${cap.browser} browser plays (Web Scrobbler) in 14 days` : ''}. Updated ${clock(Date.now() / 1000)}.`);
    } catch (e) {
      ['ls-now', 'ls-today', 'ls-days', 'ls-lot', 'ls-recent'].forEach(id => put($(id), unavailable('The listening panel did not answer (' + (e.message || 'error') + ').')));
    }
  }, 20);
  const w2 = watch($('ls-brain'), async () => {
    try {
      const p = await getJSON('/api/panel/brain_slate');
      text($('ls-brain-sum'), p.summary || '');
      put($('ls-brain'), brainHtml(p));
    } catch (e) { put($('ls-brain'), unavailable('The Brain panel did not answer.')); }
  }, 60);
  const w3 = watchPanel($('ls-profile'), 'listening', 120, p => { text($('ls-profile-sum'), p && p.data && p.summary ? p.summary : 'what you play most, from the nightly digest'); put($('ls-profile'), profileHtml(p && p.data) || nothing('Fills in after the first night with plays.')); },
    () => put($('ls-profile'), unavailable('The listening digest did not answer.')));
  root.querySelector('[data-panel="brain_slate"]').addEventListener('refresh-card', () => w2.refresh());
  // the progress bar moves every second between the 20 s refreshes
  const tick = setInterval(() => {
    const bar = root.querySelector('.ls-prog i'), el = root.querySelector('.ls-times [data-el]');
    if (!bar) return;
    const s = Date.now() / 1000 - Number(bar.dataset.start), dur = Number(bar.dataset.dur);
    bar.style.width = Math.min(100, (100 * s) / dur).toFixed(1) + '%';
    if (el) el.textContent = mmss(Math.min(s, dur));
  }, 1000);
  return () => { w1.stop(); w2.stop(); w3.stop(); clearInterval(tick); };
}
