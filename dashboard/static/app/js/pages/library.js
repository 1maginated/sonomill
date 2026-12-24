// library.js - the Library page (UI-01 phase 3, 20 Nov 2026; docs/UI-01_DESIGN_BRIEF.md). A hand-built permanent page.
// Tagging at a glance: genre verdicts, artist evidence, ReplayGain and bad audio. Every figure is the pipeline panel's own "data"
// (it reads genre-results.jsonl, artist-evidence.jsonl, artist-web.jsonl and the ReplayGain files); nothing is computed here
// beyond percentages for display. Below: the full Tagging pipeline card, mounted unchanged. Read-only page, apart from one switch (18 Dec 2026, roadmap 48c: write tags into songs Sonomill didn't add).
// 26 Nov 2026: a fourth tab, Talk (#/library/talk, docs/designs/talk-vs-music.md DT1/DT2/DT4/DT6). Its two buttons write
// digest\talk-overrides.json through panels\talk.py; everything else on this page stays read-only.
import { esc } from '../util.js';
import { getJSON, post, watch } from '../api.js';
import { store } from '../store.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { pick, block, section, bodyOf, subOf, metaOf, put as sput, text as stext, unavailable, watchPanel, waiting, tickWaits, freshness, seg, wireSeg, plural } from '../ui/sections.js';
import { skeleton } from '../ui/skeleton.js';
import { toneMark } from '../blocks/shared.js';
import { confirmDialog } from '../ui/confirm.js';
import { tempoSection, mountTempo } from './tempotags.js';

const num = n => (n == null || !Number.isFinite(Number(n)) ? 'n/a' : Number(n).toLocaleString());
const pct = (a, b) => (b ? Math.round((100 * a) / b) + '%' : 'n/a');
const TIERS = [['verified', 'verified'], ['likely2', 'likely'], ['likely1', 'possible'], ['conflict', 'conflict'], ['weak', 'weak'], ['unknown', 'unknown']];

function tile(label, value, sub, src, tone = '') {
  return `<div class="stat"><b class="fig" data-src="${esc(src)}" title="Source: pipeline panel (${esc(src)})">${value}</b><span>${toneMark(tone)}${esc(label)}</span>${sub ? `<i>${esc(sub)}</i>` : ''}</div>`;
}

function summaryHtml(d) {
  const tiers = d.artist_tiers || {}, ver = tiers.verified || 0;
  const bad = d.bad_audio || 0;
  return `<div class="stats">
    ${tile('Songs in the library', num(d.library), d.verdicts ? num(d.verdicts) + ' with a genre verdict' : '', 'data.library')}
    ${tile('Genre verdicts current', pct(d.current, d.verdicts), `${num(d.current)} of ${num(d.verdicts)} at v${esc(d.verdict_version)} · ${num(d.gym)} Gym`, 'data.current')}
    ${tile('Artists verified', pct(ver, d.evidence_songs), `${num(ver)} of ${num(d.evidence_songs)} songs`, 'data.artist_tiers.verified')}
    ${tile('ReplayGain measured', pct(d.rg_measured, d.library), `${num(d.rg_measured)} songs`, 'data.rg_measured')}
    ${tile('Bad audio', num(bad), d.gave_up ? d.gave_up + ' given up' : 'silent or unreadable files', 'data.bad_audio', d.gave_up ? 'warn' : '')}</div>`;
}

function genresHtml(top) {
  if (!top || !top.length) return `<div class="empty">${icon('disc-3', 'lg')}<div><b>No genre verdicts yet</b></div></div>`;
  const max = top[0][1] || 1;
  return top.map(([g, n]) => `<div class="bar"><span class="l">${esc(g)}</span><span class="t"><span class="f" style="width:${((100 * n) / max).toFixed(1)}%"></span></span><span class="v">${num(n)}</span></div>`).join('');
}

function tiersHtml(d) {
  const t = d.artist_tiers || {}, total = d.evidence_songs || Object.values(t).reduce((a, b) => a + b, 0) || 1;
  const parts = TIERS.filter(([k]) => t[k]).map(([k, label], i) => ({ k, label, n: t[k], i }));
  const seg = parts.map(p => `<i class="lb-${p.i}" style="width:${((100 * p.n) / total).toFixed(2)}%" title="${esc(p.label)}: ${p.n}"></i>`).join('');
  const legend = parts.map(p => `<span><i class="lb-${p.i}"></i>${esc(p.label)} ${num(p.n)}</span>`).join('');
  const search = d.search_budget ? `<p class="ls-src">Web lookups: ${num(d.web_answers)} answers so far; search budget this month ${num(d.search_used)} of ${num(d.search_budget)}.</p>` : '';
  return `<div class="lb-stack" role="img" aria-label="${esc(parts.map(p => p.label + ' ' + p.n).join(', '))}">${seg}</div><div class="ls-legend lb-legend">${legend}</div>
    <p class="ls-src">Songs whose real artist the evidence pass could confirm. Only verified answers (and your own review answers) are written to the tags.</p>${search}`;
}

// Roadmap 48c (18 Dec 2026): one switch, "Write tags into songs Sonomill didn't add" (the pipeline panel's tag_others action,
// saved as config.json "tag_others"; off unless switched on). The server asks first: 409 with a sentence, then the same call
// goes again with confirmed.
function othersHtml(d) {
  const on = d.tag_others === true, n = d.others_songs;
  const count = n == null ? '' : n === 0 ? 'Your library folder holds no songs outside Sonomill\'s own folders right now.'
    : `${num(n)} ${plural(n, 'song', 'songs')} in your library folder sit outside Sonomill's own folders.`;
  return `<div class="switchrow"><div><b>Write tags into songs Sonomill didn't add</b>
      <div class="muted">${on ? 'On: genres, ReplayGain, tempo and activity tags are written into your own files too.'
        : 'Off: Sonomill reads your own files but leaves them exactly as they are. Off is the default.'} ${esc(count)}</div></div>
    <div class="toggle" role="group" aria-label="Write tags into songs Sonomill didn't add">
      <button type="button" data-others="on" aria-pressed="${on}">On</button><button type="button" data-others="off" aria-pressed="${!on}">Off</button></div></div>`;
}

async function setOthers(value) {
  const url = '/api/action/pipeline/tag_others';
  try { return await post(url, { value }); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title: 'Please confirm', message: e.data.needs_confirm, confirmLabel: 'Yes, go ahead' }))) return null;
      return post(url, { value, confirmed: true });
    }
    throw e;
  }
}

// 24 Dec 2026 (roadmap 86): a library with nothing in it says what to do next, in place of a row of zeros and "n/a". `setup` is
// the setup panel's data: while a needed step is left that step is the next thing, after that it's the sync.
export const libraryEmpty = d => !!d && !d.library && !d.others_songs;
export function emptyHtml(setup) {
  const left = ((setup && setup.steps) || []).filter(s => s.kind === 'required' && s.status !== 'done');
  const next = left[0];
  return `<div class="empty lb-empty">${icon('music', 'lg')}<div><b>No songs yet</b><p>${next
    ? `Songs arrive from your playlists once setup is done. The next step is “${esc(next.title)}”. ${esc(next.text || '')}`
    : 'Setup is done, so songs arrive with each sync. If one has run and nothing came, the jobs show how it went, and <a href="#/listeners">Listeners</a> says when YouTube is holding downloads back.'}</p>
    <div class="acts">${next ? '<a class="btn pri" href="#/settings/setup">Open Get started</a>' : '<button type="button" class="btn pri" data-lb-sync>Sync now</button>'}
      <a class="btn" href="#/system/jobs">See the jobs</a></div></div></div>`;
}

function tagging(root) {
  root.innerHTML = `<section class="card full" id="lb-empty" aria-label="No songs yet" hidden></section>
    <section class="card full" id="lb-glance" aria-labelledby="lb-sum-t"><div class="chead"><span class="ico">${icon('disc-3')}</span>
      <div class="ct"><h3 id="lb-sum-t">Library at a glance</h3><div class="sum" id="lb-sum-s">genres, artists and loudness across every song</div></div></div>
      <div id="lb-sum">${skeleton(2)}</div></section>
    <section class="card full" aria-labelledby="lb-o-t"><div class="chead"><span class="ico">${icon('folder-open')}</span>
      <div class="ct"><h3 id="lb-o-t">Songs Sonomill didn't add</h3><div class="sum">music you brought with you</div></div></div>
      <div id="lb-o">${skeleton(1)}</div></section>
    <div class="grid lb-grid" id="lb-charts">
      <section class="card" aria-labelledby="lb-g-t"><div class="chead"><span class="ico">${icon('music')}</span><div class="ct"><h3 id="lb-g-t">Top genres</h3><div class="sum">primary genre of each song</div></div></div><div id="lb-g">${skeleton(3)}</div></section>
      <section class="card wide" aria-labelledby="lb-a-t"><div class="chead"><span class="ico">${icon('shield')}</span><div class="ct"><h3 id="lb-a-t">Artist evidence</h3><div class="sum">how sure the tagger is about each song's real artist</div></div></div><div id="lb-a">${skeleton(2)}</div></section>
    </div>
    <div class="grid cv-cards" id="lb-cards"><section class="card full" aria-labelledby="lb-r-t"><div class="chead"><span class="ico">${icon('sliders')}</span><div class="ct"><h3 id="lb-r-t">Write rules</h3><div class="sum">which answers the tagger may write by itself</div></div></div><div id="lb-r">${skeleton(1)}</div></section></div>`;
  root.insertAdjacentHTML('beforeend', `<div class="sys-grid at">${tempoSection()}</div>`);
  const stopTempo = mountTempo(root), stopW = tickWaits(root);
  const $ = id => root.querySelector('#' + id);
  const put = (el, h) => { if (el && el.__h !== h) { el.innerHTML = h; el.__h = h; } };
  $('lb-o').addEventListener('click', async ev => {
    const b = ev.target.closest('[data-others]');
    if (!b || b.getAttribute('aria-pressed') === 'true') return;
    b.disabled = true;
    try {
      const r = await setOthers(b.dataset.others);
      if (r) { toast(r.message || 'Saved.'); w.refresh(); }
    } catch (e) { toast((e && e.data && e.data.error) || 'Not saved. Try again.'); }
    finally { b.disabled = false; }
  });

  const setupData = () => getJSON('/api/panel/setup').then(r => r && r.data).catch(() => null);
  $('lb-empty').addEventListener('click', async ev => {
    const b = ev.target.closest('[data-lb-sync]');
    if (!b || b.disabled) return;
    b.disabled = true;
    try { const r = await post('/api/action/tasks/run_now', { job: 'library-sync' }); toast(r.message || 'Asked for a sync.'); }
    catch (e) { toast((e && e.message) || 'The sync could not be started.'); }
    finally { b.disabled = false; }
  });

  const w = watch(root, async () => {
    try {
      const p = await getJSON('/api/panel/pipeline'), d = p && p.data;
      if (!d) { put($('lb-sum'), `<div class="errstate"><div><b>Unavailable</b><br>${esc((p && p.summary) || 'The pipeline panel sent no data.')}</div></div>`); return; }
      const none = libraryEmpty(d);
      $('lb-empty').hidden = !none;
      $('lb-glance').hidden = $('lb-charts').hidden = none;
      if (none) put($('lb-empty'), emptyHtml(await setupData()));
      put($('lb-sum'), summaryHtml(d));
      put($('lb-o'), 'tag_others' in d ? othersHtml(d) : '<p class="muted">Not reported.</p>');
      put($('lb-g'), genresHtml(d.top_genres));
      put($('lb-a'), tiersHtml(d));
      put($('lb-r'), block(pick(p, 'kv')) || '<p class="muted">No write rules reported.</p>');
    } catch (e) {
      put($('lb-sum'), `<div class="errstate"><div><b>Unavailable</b><br>The pipeline panel did not answer.</div></div>`);
    }
  }, 60);
  return () => { w.stop(); stopTempo(); stopW(); };
}

// Navidrome: the music server itself (redesign, 21 Nov 2026; replaces the assembled Navidrome page)
function navidrome(root) {
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'nd', ic: 'music', title: 'Navidrome', sub: '', cls: 'full', body: waiting('Checking Navidrome') })}
    ${section({ id: 'starts', ic: 'activity', title: 'Track starts, last 24 hours', sub: '', cls: 'wide', body: waiting('Loading') })}
    ${section({ id: 'players', ic: 'headphones', title: 'Players', sub: 'last 7 days', body: waiting('Loading') })}
    ${section({ id: 'resp', ic: 'gauge', title: 'Response time', sub: '', cls: 'full', body: waiting('Loading') })}</div>`;
  const metric = (f, k) => { const m = f && f.metrics && f.metrics[k]; return m && m.value !== undefined ? m.value : null; };
  const num = n => (n == null ? 'n/a' : Number(n).toLocaleString());
  const draw = () => {
    const f = store.get('feed');
    if (!f) return;
    const up = metric(f, 'nav_up'), age = metric(f, 'backup_age_s');
    stext(subOf(root, 'nd'), up === false ? 'not answering' : up ? 'up · ' + (metric(f, 'nav_container') || '') : 'status unknown');
    sput(bodyOf(root, 'nd'), up === false ? `<div class="calm bad">${icon('triangle-alert')}<span><b>Navidrome does not answer.</b> No phone or browser can play music.</span></div>`
      : `<div class="kpis"><div class="kpi"><b>${metric(f, 'nav_ms') == null ? 'n/a' : metric(f, 'nav_ms') + ' ms'}</b><span>answer time</span></div>
        <div class="kpi"><b>${num(metric(f, 'mp3_count'))}</b><span>songs in the library</span></div>
        <div class="kpi"><b>${num(metric(f, 'starts_24h'))}</b><span>track starts today</span><i>${num(metric(f, 'starts_7d'))} in 7 days</i></div>
        <div class="kpi"><b>${metric(f, 'nav_db_mb') == null ? 'n/a' : metric(f, 'nav_db_mb') + ' MB'}</b><span>database</span><i>${age == null ? '' : 'newest backup ' + Math.round(age / 3600) + ' h old'}</i></div></div>`);
  };
  draw();
  const off = store.on('feed', draw);
  const stopW = tickWaits(root);
  const w = watchPanel(root, 'navidrome', 60, r => {
    sput(bodyOf(root, 'starts'), block(pick(r, 'spark')) || unavailable('No starts recorded.'));
    sput(bodyOf(root, 'players'), block(pick(r, 'table')) || unavailable('No players seen.'));
    sput(bodyOf(root, 'resp'), block(pick(r, 'line')) || unavailable('No response-time history yet.'));
  }, () => sput(bodyOf(root, 'starts'), unavailable('The Navidrome panel did not answer.')));
  return () => { off(); w.stop(); stopW(); };
}

// Talk: podcasts and essay videos kept out of mixes (26 Nov 2026, docs/designs/talk-vs-music.md "Dashboard Talk panel").
// One section; inside it the summary line, the three seg tabs, the search box and divided two-line rows (design 1B, 4A, 5A).
// A click writes an override at once and the row moves to Corrected with Undo (2A, R4). Listener-only items are a count (7B).
const TK_TABS = [['talk', 'Talk'], ['unsure', 'Unsure'], ['corrected', 'Corrected']];
const TK_NONE = { talk: 'Nothing is filed as talk.', unsure: 'Nothing is unsure.', corrected: 'No corrections yet.' };
const TK_MSG = {
  never: "Talk sorting hasn't run yet. It runs each night after the digest.",
  empty: 'No talk yet. Items from Longer Videos/Podcasts appear here after the next sync.',
  off: 'Talk sorting is off. Delete digest\\talk-off.flag to turn it back on.',
};
const tkClock = t => {
  const d = new Date(t * 1000), hm = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? hm : d.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ' ' + hm;
};
const tkSince = s => { const h = Math.round(s / 3600); return h < 48 ? h + ' ' + plural(h, 'hour', 'hours') + ' ago' : Math.round(h / 24) + ' days ago'; };

function tkNote(r) {
  if (!r.override) return '';
  if (r.verdict === 'song' && r.mix) return 'Still skipped as a long mix';          // re-review R2: the override changes talk only
  if (!r.pending) return '';
  return (r.verdict === 'song' ? 'Moved to songs.' : 'Moved to talk.') + ' Talk list updates tonight.';
}

function tkRow(r, searching) {
  const meta = [r.channel, r.minutes != null ? r.minutes + ' min' : '', r.by, r.listener ? "in a listener's library" : ''].filter(Boolean).join(' · ');   // 20 Dec 2026 (roadmap 67)
  const why = [r.score != null ? 'speech ' + Number(r.score).toFixed(2) : '', ...(r.reasons || [])].filter(Boolean).join(' · ');
  const from = r.override && r.override.when != null ? String(r.override.when) : '';
  const attrs = `data-stem="${esc(r.stem)}" data-from="${esc(from)}"`;
  let btn;
  if (r.override && !searching) btn = `<button type="button" class="tk-undo" data-tk="undo" ${attrs} aria-label="${esc('Undo the change to ' + r.title)}">Undo</button>`;
  else if (r.verdict === 'talk') btn = `<button type="button" class="btn sm" data-tk="song" ${attrs} aria-label="${esc('Mark ' + r.title + ' as a song')}">Actually a song</button>`;
  else btn = `<button type="button" class="btn sm" data-tk="talk" ${attrs} aria-label="${esc('Mark ' + r.title + ' as talk')}">Actually talk</button>`;
  const note = tkNote(r);
  return `<div class="tk-row" role="listitem"><div class="tk-txt"><div class="tk-t" title="${esc(r.title)}">${esc(r.title)}</div>
    ${meta ? `<div class="tk-m">${esc(meta)}</div>` : ''}${why ? `<div class="tk-r">${esc(why)}</div>` : ''}${note ? `<div class="tk-n">${esc(note)}</div>` : ''}</div>
    <div class="tk-act">${btn}</div></div>`;
}

function talk(root) {
  root.innerHTML = `<div class="sys-grid">${section({ id: 'tk', ic: 'headphones', title: 'Talk', sub: 'podcasts and essays kept out of your mixes', cls: 'full', body: waiting('Loading') })}</div>`;
  const body = bodyOf(root, 'tk');
  let res = null, cur = 'talk', q = '', found = null, seq = 0, timer = 0, built = false;
  const el = {};

  const shell = () => {
    body.innerHTML = `<div class="tk-msg" hidden></div><div class="tk-main" hidden>
      <p class="tk-sum"></p><p class="tk-sum tk-bad" hidden>${toneMark('warn')}digest\\talk-overrides.json cannot be read; your corrections may not apply.</p>
      <div class="tk-bar">${seg('Talk lists', TK_TABS, cur, 'tkt')}</div>
      <div class="inp-wrap tk-search">${icon('search')}<input class="inp" type="search" placeholder="Search your library…" aria-label="Search your library by title" autocomplete="off"></div>
      <div class="tk-list"></div></div><div class="sr-only" aria-live="polite"></div>`;
    el.msg = body.querySelector('.tk-msg'); el.main = body.querySelector('.tk-main');
    [el.sum, el.bad] = body.querySelectorAll('.tk-sum');
    el.bar = body.querySelector('.tk-bar'); el.inp = body.querySelector('.tk-search input');
    el.list = body.querySelector('.tk-list'); el.live = body.querySelector('[aria-live]');
    wireSeg(el.bar, 'tkt', id => { cur = id; list(); });
    el.inp.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(search, 300); });
    el.inp.addEventListener('keydown', e => { if (e.key === 'Escape' && el.inp.value) { el.inp.value = ''; search(); } });
    el.list.addEventListener('click', onClick);
    built = true;
  };

  const list = () => {
    const d = res && res.data;
    if (!d || d.state !== 'ok') return;
    if (q) {
      if (found == null) { sput(el.list, waiting('Searching')); return; }
      sput(el.list, found.length ? `<div role="list" aria-label="Search results">${found.map(r => tkRow(r, true)).join('')}</div>`
        : '<p class="muted tk-none">No song in your library matches.</p>');
      return;
    }
    const rows = (d.rows && d.rows[cur]) || [], hid = (d.hidden && d.hidden[cur]) || 0;
    sput(el.list, (rows.length ? `<div role="list" aria-label="Talk items">${rows.map(r => tkRow(r, false)).join('')}</div>`
      : `<p class="muted tk-none">${esc(TK_NONE[cur])}</p>`)
      + (hid > 0 ? `<p class="muted tk-more">+ ${hid} more in listeners' libraries (titles hidden)</p>` : ''));
  };

  const draw = r => {
    res = r;
    const d = r && r.data;
    if (!built) shell();
    stext(metaOf(root, 'tk'), freshness(r));
    if (!d) { el.main.hidden = true; el.msg.hidden = false; sput(el.msg, unavailable((r && r.summary) || 'The Talk panel sent no data.')); return; }
    if (d.state !== 'ok') {
      el.main.hidden = true; el.msg.hidden = false;
      sput(el.msg, d.state === 'error' ? unavailable(d.error || 'The Talk panel could not read its data.')
        : `<div class="empty">${icon('headphones')}<div>${esc(TK_MSG[d.state] || TK_MSG.never)}</div></div>`);
      return;
    }
    el.msg.hidden = true; el.main.hidden = false;
    const n = d.counts || {}, age = d.built ? Date.now() / 1000 - d.built : null;
    el.sum.classList.toggle('tk-warn', !!d.stale);
    sput(el.sum, d.stale
      ? `${toneMark('warn')}Last sorted ${age == null ? 'at an unknown time' : esc(tkSince(age))}, check Today › Needs you`
      : esc(`${n.talk || 0} talk · ${n.unsure || 0} unsure · ${n.corrected || 0} corrected · sorted ${tkClock(d.built)}`));
    el.bad.hidden = !d.overrides_bad;
    el.bar.querySelectorAll('[data-tkt]').forEach(b => { const t = TK_TABS.find(x => x[0] === b.dataset.tkt); stext(b, t[1] + ' ' + (n[t[0]] || 0)); });
    list();
  };

  async function search() {
    q = el.inp.value.trim();
    const my = ++seq;
    if (q.length < 2) { q = ''; found = null; list(); return; }
    found = null; list();
    try {
      const r = await post('/api/action/talk/search', { q });
      if (my === seq) { found = r.rows || []; list(); }
    } catch (e) { if (my === seq) sput(el.list, unavailable(e.message || 'The search did not answer.')); }
  }

  async function onClick(e) {
    const b = e.target.closest('[data-tk]');
    if (!b || b.disabled) return;
    const all = Array.from(el.list.querySelectorAll('[data-tk]')), at = all.indexOf(b), stem = b.dataset.stem;
    const from = b.dataset.from === '' ? null : Number(b.dataset.from);
    b.disabled = true;
    let r;
    try {
      r = b.dataset.tk === 'undo' ? await post('/api/action/talk/undo', { stem, from })
        : await post('/api/action/talk/set', { stem, from, verdict: b.dataset.tk });
    } catch (err) {
      b.disabled = false;                                   // design 2B: the 409 sentence, and the row does not change
      const msg = err.message || String(err);
      el.live.textContent = msg; toast(msg, 5000);
      return;
    }
    el.live.textContent = b.dataset.tk === 'undo' ? 'Undone.' : (r.verdict === 'song' ? 'Moved to songs. Undo available.' : 'Moved to talk. Undo available.');
    try { draw(await getJSON('/api/panel/talk')); } catch (err) { /* the next watch tick redraws */ }
    if (q) { const my = ++seq; try { const s = await post('/api/action/talk/search', { q }); if (my === seq) { found = s.rows || []; list(); } } catch (err) { /* keep the list */ } }
    // design 6B: focus goes to the next row's button (the row that now sits where this one was, or the one after it if it stayed)
    const now = Array.from(el.list.querySelectorAll('[data-tk]'));
    const stayed = now[at] && now[at].dataset.stem === stem;
    const next = now[stayed ? at + 1 : at] || now[now.length - 1];
    if (next) next.focus(); else el.inp.focus();
  }

  const stopW = tickWaits(root);
  const w = watchPanel(root, 'talk', 30, draw, () => {
    if (!built) shell();
    el.main.hidden = true; el.msg.hidden = false; sput(el.msg, unavailable('The Talk panel did not answer.'));
  });
  return () => { w.stop(); stopW(); clearTimeout(timer); };
}

export function mount(root, ctx) {
  if (ctx.tab === 'talk') return talk(root);
  // 30 Nov 2026 (section B #18): the describe-a-playlist box lives in its own module (pages/playlistbox.js, panels\\playlistbox.py)
  if (ctx.tab === 'playlist') { let d = null, dead = false; import('./playlistbox.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  // 9 Dec 2026 (roadmap item 12): admin-made activity tags (pages/activitytags.js, panels\\activity.py)
  if (ctx.tab === 'health') { let d = null, dead = false; import('./libraryhealth.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  if (ctx.tab === 'names') { let d = null, dead = false; import('./tidynames.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  if (ctx.tab === 'follow') { let d = null, dead = false; import('./following.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  if (ctx.tab === 'recognise') { let d = null, dead = false; import('./recognise.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  if (ctx.tab === 'tags') { let d = null, dead = false; import('./activitytags.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  if (ctx.tab === 'review') { let d = null, dead = false; import('./coverreview.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }   // 9 Dec 2026: cover review v2
  if (ctx.tab === 'covers') { let d = null, dead = false; import('./covers.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  if (ctx.tab === 'navidrome') return navidrome(root);
  return tagging(root);
}
