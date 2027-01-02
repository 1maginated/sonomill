// coverreview.js - Library > Cover review (#/library/review), 9 Dec 2026 (roadmap item 14, TODO-07: cover review UI v2).
// Built for going through hundreds of AI covers after a night run: every card shows the original thumbnail next to the AI
// cover, filters by state, kind, flag and vision verdict, batch use / skip / flag, undo, a compare view with a split slider,
// and keys for all of it (press ? on the page). Data and actions: panels\cover_review_ai.py; rules: sonomill/covers/ai_review.py and
// sonomill/covers/vision.py. Pictures: GET /api/cover-review/img. Styles: pages.css "Cover review".
// "In songs" (24 Dec 2026, roadmap 89) lists every cover Sonomill put into a song: painted, cropped, filled, official or found
// (sonomill/covers/changes.py). Each card shows the picture before and the one now, with Undo, or "Use it again" once undone.
// Decisions are optimistic: the card leaves at once and an Undo bar stays for 8 s. Writing into songs is undoable too
// (the old cover is restored from the backup), so only a batch "Use" of more than one cover asks first.
import { esc, age } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { openModal } from '../ui/modal.js';
import { openMenu } from '../ui/menu.js';
import { nudge } from '../spots.js';
import { seg, wireSeg, waiting, tickWaits, unavailable } from '../ui/sections.js';

import { APPROVE } from './coversettings.js';

const ACT = '/api/action/cover_review_ai/';
const STATES = [['review', 'Ready'], ['flagged', 'Flagged'], ['waiting', 'Waiting'], ['failed', 'Failed'], ['applied', 'In songs'], ['rejected', 'Skipped']];
const STATE_SUB = {
  review: 'AI covers waiting for your decision.',
  flagged: 'AI covers you looked at and flagged. The song keeps its cover until you press Use. Clear the flag to send one back to Ready.',
  waiting: 'Songs in the AI queue. The night job paints them in queue order during its quiet hours.',
  failed: 'Covers the AI could not paint after 3 tries. The song keeps its cover.',
  applied: 'Every cover Sonomill put into a song. Undo puts the old one back.',
  rejected: 'AI covers you skipped. The song kept its cover. Undo puts one back in review.',
};
const VISION = [['', 'Any'], ['problem', 'Problem'], ['unsure', 'Unsure'], ['fine', 'Looks fine'], ['unchecked', 'Not checked']];
const FLAGS = [['', 'Any'], ['yes', 'Flagged by a check'], ['no', 'Not flagged']];
const HOWS = [['', 'Everything'], ['ai', 'AI painted'], ['cropped', 'Cropped or filled'], ['official', 'Official art'], ['found', 'Found covers']];
const HOW = { ai: 'AI painted', crop: 'Cropped', fill: 'Filled', official: 'Official art', found: 'Found cover', earlier: 'Changed earlier' };
const TOOK = { ai: 'You undid this AI cover', crop: 'You undid this crop', fill: 'You undid this fill', official: 'You undid this official cover',
  found: 'You undid this found cover', earlier: 'You undid this change' };
const PAGE = 48;
const KEYS = [
  ['J or →', 'Next cover'], ['K or ←', 'Previous cover'], ['↑ ↓', 'Row above or below'],
  ['A', 'Use the AI cover (writes it into the song)'], ['X', 'Skip (the song keeps its cover)'],
  ['F', 'Flag with an issue, then 1 to 6: it moves to Flagged'], ['U', 'Clear the flag'], ['Z', 'Undo the last decision'],
  ['Space', 'Select or unselect'], ['Shift + A', 'Select every cover this filter shows'], ['Esc', 'Clear the selection'],
  ['Enter', 'Open the compare view'], ['?', 'These keys'],
];

const img = (id, v, s = 512) => `/api/cover-review/img?id=${encodeURIComponent(id)}&v=${v}&s=${s}`;
const num = n => Number(n || 0).toLocaleString();

export function mount(root) {
  const S = { status: 'review', how: '', q: '', older: null, hidden: {}, looking: '', kind: '', flag: '', vision: '', order: 'new', items: [], total: 0, allIds: [], counts: null,
    sel: new Set(), cur: 0, labels: { kind: {}, issue: {} }, info: null, busy: false, last: null, gone: false };
  root.innerHTML = `<div class="crv">
    <section class="card full crv-head" aria-labelledby="crv-t">
      <div class="chead"><span class="ico">${icon('image')}</span><div class="ct"><h3 id="crv-t">Covers</h3>
        <div class="sum" id="crv-night">${waiting('Loading')}</div></div>
        <div class="crv-tools"><button type="button" class="btn sm" id="crv-checks">${icon('scan-eye')}<span>Run checks</span></button>
        <button type="button" class="btn sm" id="crv-keys" aria-keyshortcuts="Shift+/">${icon('keyboard')}<span>Keys</span></button></div></div>
      <div class="crv-states" role="tablist" aria-label="Cover state" id="crv-states"></div>
      <p class="muted crv-sub" id="crv-sub"></p>
      <div class="crv-songs" id="crv-songs" hidden>${seg('Which covers', HOWS, '', 'how')}
        <input class="inp plain" id="crv-q" type="search" maxlength="64" autocomplete="off" spellcheck="false" placeholder="Find a song or artist" aria-label="Find a song or artist"></div>
      <div class="crv-auto" id="crv-auto" hidden></div>
      <details class="crv-fd" id="crv-fd"><summary class="btn sm" id="crv-fd-s">Filters</summary><div class="crv-filters" id="crv-filters"></div></details>
      <p class="muted crv-vis" id="crv-vis" hidden></p>
    </section>
    <div class="crv-grid" id="crv-grid" role="list" aria-label="Covers" aria-describedby="crv-sub"></div>
    <div class="crv-more" id="crv-more" hidden><button type="button" class="btn" id="crv-more-b">Show more</button></div>
    <div class="crv-bar" id="crv-bar" hidden role="region" aria-label="Selected covers">
      <span class="crv-n" id="crv-n"></span>
      <button type="button" class="btn sm pri" data-b="approve">Use</button>
      <button type="button" class="btn sm" data-b="skip">Skip</button>
      <button type="button" class="btn sm" data-b="flag">Flag</button>
      <button type="button" class="btn sm" data-b="check">Check</button>
      <button type="button" class="btn sm" data-b="all" id="crv-all"></button>
      <button type="button" class="btn sm" data-b="clear">Clear</button>
    </div>
    <div class="crv-undo" id="crv-undo" hidden role="status" aria-live="polite"><span id="crv-undo-t"></span><button type="button" class="btn sm" id="crv-undo-b">Undo</button></div>
    <div class="sr-only" aria-live="polite" id="crv-live"></div>
  </div>`;
  const $ = id => root.querySelector('#' + id);
  const stopWait = tickWaits(root);
  $('crv-fd').open = !matchMedia('(max-width: 767px)').matches;   // phones: filters fold away under one button
  const live = t => { $('crv-live').textContent = t; };

  // ---------------------------------------------------------------- header, states and filters
  // on a phone the states scroll sideways: a newly picked one is brought into view whole (25 Dec 2026: "In songs" stayed cut off)
  let shown = '';
  function showState() {
    const box = $('crv-states'), on = box.querySelector('[aria-selected="true"]');
    if (!on || S.status === shown) return;
    shown = S.status;
    const across = e => { const r = e.getBoundingClientRect(); return { top: r.left, bottom: r.right }; };
    box.scrollLeft += nudge(across(box), across(on), 16);
  }
  function drawHead() {
    const c = S.counts || { status: {}, kind: {}, vision: {} };
    $('crv-states').innerHTML = STATES.map(([k, t]) => {
      const n = c.status[k] || 0;
      const extra = k === 'waiting' && c.retrying ? `<i>${num(c.retrying)} retrying</i>` : k === 'review' && c.flagged ? `<i>${num(c.flagged)} flagged by a check</i>`
        : k === 'applied' && c.songs && c.songs.undone ? `<i>${num(c.songs.undone)} undone</i>` : '';
      return `<button type="button" role="tab" data-st="${k}" aria-selected="${S.status === k}" tabindex="${S.status === k ? 0 : -1}"><b class="fig">${num(n)}</b><span>${t}</span>${extra}</button>`;
    }).join('');
    showState();
    const gone = S.hidden[S.status] || 0;                    // 28 Dec 2026: left out, never deleted
    $('crv-sub').textContent = (STATE_SUB[S.status] || '') + (gone ? ` ${num(gone)} more ${gone === 1 ? 'is' : 'are'} hidden, because ${gone === 1 ? 'its song isn’t' : 'their songs aren’t'} in your library any more.` : '');
    const songs = S.status === 'applied';
    $('crv-songs').hidden = !songs;
    $('crv-fd').hidden = songs;
    drawAuto();
    if (songs) return;
    const kinds = [['', 'Every kind']].concat(Object.entries(S.labels.kind).filter(([k]) => S.status !== 'review' || c.kind[k]).map(([k, t]) => [k, S.status === 'review' ? `${t} ${num(c.kind[k])}` : t]));
    const order = S.status === 'waiting' ? '' : `<label class="crv-sel">Order<select class="inp plain" id="crv-order"><option value="new" ${S.order === 'new' ? 'selected' : ''}>Newest first</option><option value="old" ${S.order === 'old' ? 'selected' : ''}>Oldest first</option></select></label>`;
    $('crv-filters').innerHTML = `<label class="crv-sel">Kind<select class="inp plain" id="crv-kind">${kinds.map(([k, t]) => `<option value="${esc(k)}" ${S.kind === k ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></label>${order}
      ${S.status === 'review' ? `<div class="crv-f"><span class="crv-fl" id="crv-fl-l">Flags</span>${seg('Flag', FLAGS, S.flag, 'flag')}</div>
      <div class="crv-f"><span class="crv-fl">Checks</span>${seg('Check result', VISION.map(([k, t]) => [k, k && c.vision[k] ? `${t} ${num(c.vision[k])}` : t]), S.vision, 'vis')}</div>` : ''}`;
    const on = [S.kind, S.flag, S.vision].filter(Boolean).length;
    $('crv-fd-s').textContent = on ? `Filters (${on} on)` : 'Filters';
    const f = $('crv-filters');
    const fs = f.querySelector('[aria-label="Flag"]'); if (fs) wireSeg(fs, 'flag', v => { S.flag = v; load(true); });
    const vs = f.querySelector('[aria-label="Check result"]'); if (vs) wireSeg(vs, 'vis', v => { S.vision = v; load(true); });
  }

  // New AI covers: ask first, or use them as they come (the setting hold_ai_for_review), and one button for all that wait. "Use all"
  // looks at every one again first (S.looking), because an older check missed most lines, and leaves those that show one. Pressed
  // again, it is about those. What you flagged yourself is never part of it.
  function drawAuto() {
    const n = (S.info && S.info.night) || {}, o = S.older, el = $('crv-auto'), auto = n.hold === false;
    el.hidden = !(['review', 'applied'].includes(S.status) && (n.ai_on || o) && n.hold !== undefined);
    if (el.hidden) return;
    const here = S.status === 'review', wait = o ? `${num(o.n)} ${auto ? 'painted before that ' : ''}still wait${o.n === 1 ? 's' : ''}${here ? '' : ' under Ready'}.` : '';
    const text = S.looking || (auto ? `They go into their songs by themselves. One with a visible line still waits for you. ${wait}` : 'Each one waits here until you decide. Crops and fills already go in by themselves.');
    const left = o && !o.todo.length && !o.ok.length;
    const use = !o || !here ? '' : left ? `Use the ${num(o.n)} flagged by a check` : `Use all ${num(o.n)}`;
    el.innerHTML = `<div class="crv-auto-t"><b>New AI covers</b><p class="muted" role="status">${esc(text)}</p></div>
      <div class="crv-auto-b">${here ? seg('New AI covers', APPROVE, auto ? 'auto' : 'ask', 'auto') : ''}
      ${here ? '' : o ? '<button type="button" class="btn sm" id="crv-old-look">Look at them</button>' : ''}
      ${use ? `<button type="button" class="btn sm${left ? '' : ' pri'}" id="crv-old-use" ${S.looking ? 'disabled' : ''}>${use}</button>` : ''}</div>`;
    const s = el.querySelector('[aria-label="New AI covers"]');
    if (s) wireSeg(s, 'auto', v => approval(v === 'auto'));
  }

  async function approval(auto) {
    const ok = !auto || await confirmDialog({ title: 'Use new AI covers automatically?', confirmLabel: 'Use automatically',
      message: 'From now on each one goes into its song when it is painted. Sonomill can\'t tell a photo from a drawing, so real people can get odd faces. Every cover is listed under In songs, where Undo puts the old one back.' });
    try {
      if (ok && !S.gone) { await post('/api/action/cover_settings/save', { changes: { hold_ai_for_review: !auto }, confirmed: true }); toast(auto ? 'New AI covers are used automatically.' : 'New AI covers wait for you.'); }
    } catch (e) { toast((e.data && e.data.error) || e.message || 'That did not work'); }
    if (!S.gone) { await info(); await load(true); const on = $('crv-auto').querySelector('[aria-checked="true"]'); if (on) on.focus({ preventScroll: true }); }
  }

  async function useAll() {
    if (S.busy || !S.older) return;
    const first = S.older.todo.length || S.older.ok.length;
    S.busy = true;
    try {
      let todo = S.older.todo.slice();
      const all = todo.length;
      while (todo.length && !S.gone) {
        S.looking = `Looking for lines: ${num(all - todo.length)} of ${num(all)}`; drawAuto();
        const r = await post(ACT + 'measure', { ids: todo.slice(0, 12) });
        todo = todo.slice(12);
        if (r.older) S.older = r.older; else break;
      }
    } catch (e) { toast((e.data && e.data.error) || e.message || 'That did not work'); return; }
    finally { S.busy = false; S.looking = ''; if (!S.gone) drawAuto(); }
    if (S.gone || !S.older) return;
    const held = S.older.held.length, ids = (first ? S.older.ok : S.older.held).slice();
    if (!ids.length) { toast(`A check flagged ${held === 1 ? 'the one' : `all ${num(held)}`} that ${held === 1 ? 'waits' : 'wait'}, so nothing was used yet.`); load(true); return; }
    const kept = first && held ? `${num(held)} more show${held === 1 ? 's' : ''} a line or ${held === 1 ? 'has' : 'have'} another flag from a check and stay${held === 1 ? 's' : ''} under Ready. ` : '';
    await decide(ids, 'approve', { title: `Use ${num(ids.length)} AI cover${ids.length === 1 ? '' : 's'}?`, confirmLabel: `Use ${num(ids.length)} cover${ids.length === 1 ? '' : 's'}`,
      message: `${kept}${first ? 'The check can miss a line, even a plain one, so some of these can still have one.' : 'A check found a line or another problem on each of these, and it can be wrong.'} Every cover is listed under In songs, where Undo puts the old one back.` });
    load(true);
  }

  function drawNight() {
    const d = S.info || {}, n = d.night || {}, v = d.vision || {};
    const parts = [];
    if (n.ai_on === false) parts.push('AI outpaint is off in Settings, Covers');
    else if (n.hours) parts.push(`The night job paints in ${n.hours}${n.per_night ? `, up to ${num(n.per_night)} a night` : ''}`);
    if (d.last_painted) parts.push(`last cover painted ${age(Date.now() / 1000 - d.last_painted)} ago`);
    $('crv-night').textContent = parts.length ? parts.join('; ') + '.' : 'AI covers the night job painted.';
    const r = v.running;
    drawAuto();
    const btn = $('crv-checks');
    btn.disabled = !!r;
    btn.querySelector('span').textContent = r ? (r.total ? `Checking ${num(r.done)} of ${num(r.total)}` : 'Checking') : 'Run checks';
    const vis = $('crv-vis');
    const last = v.last;
    if (r) { vis.hidden = false; vis.textContent = r.step === 'vision' ? `The vision model (${r.model || 'model'}) is looking at flagged covers.` : 'The CPU check is looking for seams and new text.'; }
    else if (last && last.finished) {
      vis.hidden = false;
      vis.textContent = `Last checks ${age(Date.now() / 1000 - last.finished)} ago: ${num(last.checked)} covers checked, ${num(last.check_flags)} flagged by the check` +
        (last.model ? `; the vision model looked at ${num(last.asked)}: ${num(last.problem)} problem, ${num(last.unsure)} unsure, ${num(last.fine)} fine${last.no_answer ? `, ${num(last.no_answer)} got no answer and are asked again next time` : ''}.` : '; no vision model is set up, so only the CPU check ran.');
    } else vis.hidden = !v.model, vis.textContent = v.model ? `Run checks: a CPU check on every new cover, then ${v.model} on the flagged ones.` : '';
  }

  // ---------------------------------------------------------------- cards
  function stateLine(it) {
    const L = S.labels;
    if (it.status === 'waiting') return `No. ${num(it.place)} in the queue`;
    if (it.status === 'retry') return `Failed once, tries again tonight${it.error ? ': ' + it.error : ''}`;
    if (it.status === 'failed') return `Gave up after ${num(it.fails || 3)} tries${it.error ? ': ' + it.error : ''}`;
    if (it.status === 'applied') return `Written ${age(Date.now() / 1000 - it.t)} ago`;
    if (it.status === 'rejected') return `Skipped ${age(Date.now() / 1000 - it.t)} ago`;
    if (it.undone) return `You took it out of the song ${age(Date.now() / 1000 - it.undone)} ago`;
    const f = it.flag;
    if (f) return `${L.issue[f.issue] || f.issue} (${f.by === 'admin' ? 'your flag' : f.by === 'vision' ? (f.verdict === 'unsure' ? 'vision check, unsure' : 'vision check') : 'CPU check'})`;
    const v = it.vision;
    if (v && v.verdict === 'fine') return 'Checked: looks fine';
    return `Painted ${age(Date.now() / 1000 - it.t)} ago`;
  }

  // ---------------------------------------------------------------- "In songs"
  const songLine = it => it.undone ? `${TOOK[it.how]}, ${age(Date.now() / 1000 - it.t)} ago` : `${HOW[it.how] || 'Changed'}, ${age(Date.now() / 1000 - it.t)} ago`;
  const songName = it => it.title || it.id;
  // the two pictures of a card: [image name or '' when there is none, what stands under it, what stands there without one]
  function songPics(it) {
    const taken = it.how === 'ai' ? 'ai' : it.how === 'found' ? 'found' : 'undone';
    if (it.undone) return [[it.bare ? '' : 'now', 'In the song', 'No cover'], [it.act === 'again' ? taken : '', 'Taken out', 'Not kept']];
    return [[it.old ? 'backup' : '', 'Before', it.bare ? 'No cover' : 'Not kept any more'], ['now', 'Now', '']];
  }
  function songCard(it, i) {
    const [a, b] = songPics(it), t = Math.floor(it.t || 0);
    const pic = ([v, cap, none]) => `<figure>${v ? `<img loading="lazy" decoding="async" src="${img(it.id, v)}&t=${t}" alt="${cap}" width="256" height="256">` : `<span class="crv-none">${none}</span>`}<figcaption>${cap}</figcaption></figure>`;
    const act = { undo: '<button type="button" class="btn sm" data-a="undo">Undo</button>', again: '<button type="button" class="btn sm" data-a="again">Use it again</button>',
      crop: '<button type="button" class="btn sm" data-a="crop">Use a plain crop</button>' }[it.act] || '';
    return `<article class="crv-card" role="listitem" data-id="${esc(it.id)}" data-i="${i}" tabindex="${i === S.cur ? 0 : -1}" aria-label="${esc(songName(it))}${it.artist ? ', ' + esc(it.artist) : ''}: ${esc(songLine(it))}">
      <div class="crv-pair">${pic(a)}${pic(b)}<button type="button" class="crv-open" data-a="open" aria-label="Compare ${esc(songName(it))} large" tabindex="-1"></button></div>
      <div class="crv-meta"><div class="crv-txt"><b>${esc(songName(it))}</b>${it.artist ? `<span>${esc(it.artist)}</span>` : ''}<span class="muted">${esc(songLine(it))}</span></div></div>
      ${it.act === 'crop' ? '<p class="crv-why">The old cover isn\'t kept any more. The thumbnail is.</p>' : ''}
      ${act ? `<div class="crv-acts">${act}</div>` : ''}
    </article>`;
  }
  async function songAct(id, action) {
    if (S.busy) return;
    S.busy = true;
    try {
      const r = await post(ACT + action, { ids: [id], song: true });
      const i = S.items.findIndex(x => x.id === id);
      if (r.counts) S.counts = r.counts;
      if (i >= 0 && r.item) {
        S.items[i] = r.item;
        const el = cards()[i];
        if (el) { el.outerHTML = songCard(r.item, i); focusCard(i, false); }
        drawHead();
      } else load(true);
      toast(r.message, 1); live(r.message);
    } catch (e) { toast((e.data && e.data.error) || e.message || 'That did not work'); }
    finally { S.busy = false; }
  }

  function card(it, i) {
    if (S.status === 'applied') return songCard(it, i);
    const painted = it.has_ai && ['review', 'applied', 'rejected', 'done'].includes(it.status);
    const kind = S.labels.kind[it.kind] || 'Other';
    const sel = S.sel.has(it.id);
    const v = it.vision;
    const mark = it.flag ? `<span class="crv-mark" data-k="flag">${icon('flag')}<span class="sr-only">Flagged:</span></span>`
      : v && v.verdict === 'fine' ? `<span class="crv-mark" data-k="ok">${icon('check')}<span class="sr-only">Checked:</span></span>` : '';
    const acts = it.status === 'review'
      ? `<button type="button" class="btn sm pri" data-a="approve">Use</button><button type="button" class="btn sm" data-a="skip">Skip</button><button type="button" class="btn sm crv-ic" data-a="flag" aria-label="Flag" aria-haspopup="menu">${icon('flag')}</button>`
      : it.status === 'applied' || it.status === 'rejected' ? '<button type="button" class="btn sm" data-a="undo">Undo</button>' : '';
    const why = v && v.why && it.status === 'review' && v.verdict !== 'fine' ? `<p class="crv-why">${esc((v.note ? v.note + ' ' : '') + '(' + v.why + ')')}</p>` : '';
    return `<article class="crv-card${sel ? ' sel' : ''}" role="listitem" data-id="${esc(it.id)}" data-i="${i}" tabindex="${i === S.cur ? 0 : -1}"
        aria-label="${esc(songName(it))}${it.artist ? ', ' + esc(it.artist) : ''}: ${esc(kind)}, ${esc(stateLine(it))}">
      <div class="crv-pair${painted ? '' : ' solo'}">
        <figure><img loading="lazy" decoding="async" src="${img(it.id, 'orig')}" alt="Original thumbnail" width="256" height="256"><figcaption>Original</figcaption></figure>
        ${painted ? `<figure><img loading="lazy" decoding="async" src="${img(it.id, 'ai')}" alt="AI cover" width="256" height="256"><figcaption>AI cover</figcaption></figure>` : ''}
        <button type="button" class="crv-open" data-a="open" aria-label="Compare ${esc(songName(it))} large" tabindex="-1"></button>
      </div>
      <div class="crv-meta">
        ${it.status === 'review' ? `<label class="crv-chk"><input type="checkbox" data-a="sel" ${sel ? 'checked' : ''} tabindex="-1" aria-label="Select ${esc(songName(it))}"></label>` : ''}
        <div class="crv-txt"><b>${esc(songName(it))}</b>${it.artist ? `<span>${esc(it.artist)}</span>` : ''}<span class="${it.flag ? 'crv-flagged' : ''}">${mark}${esc(stateLine(it))}</span><span class="muted">${esc(kind)}</span></div>
      </div>
      ${why}
      ${acts ? `<div class="crv-acts">${acts}</div>` : ''}
    </article>`;
  }

  function drawGrid() {
    const g = $('crv-grid');
    if (!S.items.length) {
      const msg = S.status === 'applied' ? (S.how || S.q ? 'No covers match.' : 'Nothing here yet. Covers that Sonomill crops, fills, paints or finds show up here.')
        : S.status === 'review' ? (S.kind || S.flag || S.vision ? 'No covers match these filters.' : 'Nothing to review. New AI covers show up here after the night job runs.')
        : S.status === 'flagged' ? 'Nothing flagged. A cover you flag under Ready moves here.' : S.status === 'waiting' ? 'The AI queue is empty.' : S.status === 'failed' ? 'No cover has failed.' : 'Nothing here yet.';
      g.innerHTML = `<div class="calm big crv-empty">${icon(S.status === 'review' ? 'circle-check' : 'image')}<span>${msg}</span>${S.kind || S.flag || S.vision || (S.status === 'applied' && (S.how || S.q)) ? '<button type="button" class="btn sm" id="crv-clear-f">Clear the filters</button>' : ''}</div>`;
    } else g.innerHTML = S.items.map(card).join('');
    $('crv-more').hidden = S.items.length >= S.total;
    $('crv-more-b').textContent = `Show more (${num(S.total - S.items.length)} left)`;
    drawBar();
  }

  function cards() { return Array.from(root.querySelectorAll('.crv-card')); }
  function focusCard(i, scroll = true) {
    const cs = cards(); if (!cs.length) return;
    S.cur = Math.max(0, Math.min(cs.length - 1, i));
    cs.forEach((c, j) => { c.tabIndex = j === S.cur ? 0 : -1; });
    cs[S.cur].focus({ preventScroll: !scroll });
    if (scroll) cs[S.cur].scrollIntoView({ block: 'nearest' });
  }
  function cols() {
    const cs = cards(); if (cs.length < 2) return 1;
    const top = cs[0].offsetTop; let n = 0;
    for (const c of cs) { if (c.offsetTop !== top) break; n++; }
    return n || 1;
  }

  function drawBar() {
    const n = S.sel.size;
    $('crv-bar').hidden = !n;
    $('crv-n').textContent = `${num(n)} selected`;
    const all = $('crv-all');
    all.hidden = !(['review', 'flagged'].includes(S.status) && S.total > n);
    all.textContent = `Select all ${num(S.total)}`;
  }

  // ---------------------------------------------------------------- data
  async function load(reset) {
    if (reset) { S.items = []; S.sel.clear(); S.cur = 0; }
    const off = reset ? 0 : S.items.length, turn = S.turn = (S.turn || 0) + 1;
    try {
      const r = await post(ACT + 'list', { status: S.status, how: S.how, q: S.status === 'applied' ? S.q : '', kind: S.kind, flag: S.flag, vision: S.vision, order: S.order, offset: off, limit: PAGE });
      if (S.gone || turn !== S.turn) return;                 // an answer to an older search or filter
      S.older = r.older || null; S.hidden = r.hidden || {};
      S.items = reset ? r.items : S.items.concat(r.items);
      S.total = r.total; S.allIds = r.all_ids || []; S.counts = r.counts; if (r.labels) S.labels = r.labels;
      drawHead(); drawGrid();
    } catch (e) {
      if (S.gone || turn !== S.turn) return;
      $('crv-grid').innerHTML = unavailable('the AI covers (' + ((e.data && e.data.error) || e.message) + ')');
    }
  }
  async function info() {
    try {
      const r = await getJSON('/api/panel/cover_review_ai?fresh=1');
      if (S.gone || !r.data) return;
      S.info = r.data; S.labels = r.data.labels || S.labels;
      if (!S.counts) S.counts = r.data.counts;
      drawNight();
      clearTimeout(S.timer);
      if (r.data.vision && r.data.vision.running) S.timer = setTimeout(() => { info(); load(true); }, 6000);
    } catch (e) {
      $('crv-night').textContent = 'The cover review panel did not answer: ' + (e.message || e);
    }
  }

  // ---------------------------------------------------------------- decisions
  function removeIds(ids) {
    const set = new Set(ids);
    S.items = S.items.filter(it => !set.has(it.id));
    S.allIds = S.allIds.filter(id => !set.has(id));
    S.total = Math.max(0, S.total - ids.length);
    ids.forEach(id => S.sel.delete(id));
    for (const id of ids) {
      const el = root.querySelector(`.crv-card[data-id="${CSS.escape(id)}"]`);
      if (el) el.remove();
    }
    if (S.counts) {
      const c = S.counts.status;
      c[S.status] = Math.max(0, (c[S.status] || 0) - ids.length);
    }
    cards().forEach((c, j) => { c.dataset.i = j; });
    if (!S.items.length) drawGrid(); else { $('crv-more').hidden = S.items.length >= S.total; drawBar(); }
    drawHead();
    focusCard(Math.min(S.cur, cards().length - 1), false);
    if (S.items.length < 12 && S.items.length < S.total) load(false);
  }

  function showUndo(text, ids) {
    S.last = ids;
    $('crv-undo-t').textContent = text;
    $('crv-undo').hidden = false;
    clearTimeout(S.undoT);
    S.undoT = setTimeout(() => { $('crv-undo').hidden = true; }, 8000);
  }

  async function decide(ids, action, ask) {
    if (!ids.length || S.busy) return;
    if (action === 'approve' && (ask || ids.length > 1) && !(await confirmDialog(ask || { title: `Use ${num(ids.length)} AI covers?`,
      message: `They are written into their songs now. Each song's old cover is backed up first, and Undo puts it back.`, confirmLabel: `Use ${num(ids.length)} covers` }))) return;
    S.busy = true;
    const done = [], missing = [];
    try {
      for (let i = 0; i < ids.length; i += 50) {
        if (ids.length > 50) live(`${action === 'approve' ? 'Writing' : 'Skipping'} ${num(i)} of ${num(ids.length)}`), toast(`${action === 'approve' ? 'Writing' : 'Skipping'} ${num(i)} of ${num(ids.length)}…`, 60000);
        const r = await post(ACT + 'decide', { ids: ids.slice(i, i + 50), action });
        done.push(...r.done); missing.push(...r.missing);
        if (S.status === 'review' || S.status === 'flagged') removeIds(r.done.concat(r.not_waiting || []));
      }
      const word = action === 'approve' ? 'Used' : 'Skipped';
      const msg = `${word} ${done.length === 1 ? 'the cover' : num(done.length) + ' covers'}.` + (missing.length ? ` ${num(missing.length)} songs weren't found in the library.` : '');
      toast(msg, 1);
      live(msg + ` ${num(S.counts && S.counts.status.review)} left to review.`);
      if (done.length) showUndo(msg, done);
    } catch (e) { toast((e.data && e.data.error) || e.message || 'That did not work'); }
    finally { S.busy = false; }
  }

  async function undo(ids) {
    if (ids && ids.flag) { S.last = null; $('crv-undo').hidden = true; await flag(ids.flag, null, null, true); return; }
    if (!ids || !ids.length || S.busy) return;
    S.busy = true; $('crv-undo').hidden = true;
    let ok = 0, err = '';
    try {
      for (const id of ids) {
        try { await post(ACT + 'undo', { ids: [id], brief: true }); ok++; } catch (e) { err = (e.data && e.data.error) || e.message; }
      }
    } finally { S.busy = false; }
    toast(err && !ok ? err : `Back in review: ${num(ok)}.` + (err ? ' ' + err : ''));
    S.last = null;
    load(true);
  }

  // A flag is a decision too: the card leaves Ready for Flagged, and clearing it takes the card back. A change of issue stays where it is.
  async function flag(ids, issue, anchor, undone = false) {
    if (!ids.length) return;
    if (issue === undefined) {
      const items = Object.entries(S.labels.issue).map(([k, t], i) => ({ label: `${i + 1}  ${t}`, onClick: () => flag(ids, k) }));
      items.push({ sep: true }, { label: 'Clear the flag', onClick: () => flag(ids, null) });
      openMenu(anchor || document.activeElement, items);
      return;
    }
    try {
      const r = await post(ACT + 'flag', { ids, issue, undo: undone });
      const leave = issue ? S.status === 'review' : S.status === 'flagged', words = issue ? `Flagged: ${S.labels.issue[issue]}` : undone ? 'Back under Ready' : 'Flag cleared';
      if (!leave || !issue) toast(words);                       // leaving Ready shows the Undo bar instead
      live(words);
      if (undone) return void load(true);
      for (const it of S.items) if (ids.includes(it.id)) it.flag = issue ? { issue, by: 'admin' } : null;
      if (leave) removeIds(ids);
      if (r.counts) { S.counts = r.counts; S.older = r.older || null; }
      drawHead();
      if (!leave) { const keep = S.cur; drawGrid(); focusCard(keep, false); }
      else if (issue) showUndo(words, { flag: ids });
    } catch (e) { toast((e.data && e.data.error) || e.message); }
  }

  async function checks(ids) {
    try {
      const r = await post(ACT + 'checks', ids && ids.length ? { ids } : {});
      toast(r.message || 'Checks started');
      info();
    } catch (e) { toast((e.data && e.data.error) || e.message); }
  }

  // ---------------------------------------------------------------- the compare view
  function compare(i) {
    const it = S.items[i]; if (!it) return;
    S.cur = i;
    if (S.status === 'applied') return compareSong(it, i);
    const painted = it.has_ai && it.status !== 'waiting' && it.status !== 'retry' && it.status !== 'failed';
    const L = S.labels;
    const body = `<div class="crv-cmp" style="--split:50%">
        <div class="crv-stage" id="cmp-stage">
          <img src="${img(it.id, painted ? 'ai' : 'orig', 1024)}" alt="${painted ? 'AI cover' : 'Original thumbnail'}" class="crv-b">
          ${painted ? `<div class="crv-top"><img src="${img(it.id, 'orig', 1024)}" alt="Original thumbnail, in place"></div>
          <input type="range" min="0" max="100" value="50" class="crv-split" id="cmp-split" aria-label="Split between original and AI cover">` : ''}
        </div>
        ${painted ? `<div class="crv-cmp-l"><span>Original</span><span>AI cover</span></div>
        <div class="crv-cmp-opts">${seg('Compare the AI cover with', [['orig', 'Original'], ['now', 'Cover in the song now']], 'orig', 'cmp')}</div>` : ''}
        <p class="muted">${it.artist ? esc(it.artist) + ' · ' : ''}${esc(L.kind[it.kind] || 'Other')} · ${esc(stateLine(it))}${it.why ? ` · ${esc(it.why)}` : ''}</p>
        <p class="muted crv-keys-h">A use · X skip · F flag · ← → move · Esc close</p>
      </div>`;
    const acts = it.status === 'review' ? [
      { label: 'Skip', onClick: c => { c(); decide([it.id], 'skip'); } },
      { label: 'Flag', onClick: () => flag([it.id], undefined, m.el.querySelector('.macts .btn:nth-child(2)')) },
      { label: 'Use', primary: true, onClick: c => { c(); decide([it.id], 'approve'); } }] : [{ label: 'Close', value: 0 }];
    const m = openModal({ title: songName(it), body, actions: acts, className: 'crv-modal' });
    const box = m.el.querySelector('.crv-cmp');
    const sp = m.el.querySelector('#cmp-split');
    if (sp) sp.addEventListener('input', () => box.style.setProperty('--split', sp.value + '%'));
    const segEl = m.el.querySelector('[aria-label="Compare the AI cover with"]');
    if (segEl) wireSeg(segEl, 'cmp', v => { m.el.querySelector('.crv-top img').src = img(it.id, v, 1024); });
    m.el.addEventListener('keydown', e => {
      if (e.target.closest('input, select, [role="radio"]') && !['a', 'x', 'f'].includes(e.key.toLowerCase())) return;
      const k = e.key;
      if (k === 'ArrowRight' || k === 'j') { e.preventDefault(); m.close(); compare(Math.min(S.items.length - 1, i + 1)); }
      else if (k === 'ArrowLeft' || k === 'k') { e.preventDefault(); m.close(); compare(Math.max(0, i - 1)); }
      else if ((k === 'a' || k === 'A') && it.status === 'review') { e.preventDefault(); m.close(); decide([it.id], 'approve').then(() => compare(Math.min(S.cur, S.items.length - 1))); }
      else if ((k === 'x' || k === 'X') && it.status === 'review') { e.preventDefault(); m.close(); decide([it.id], 'skip').then(() => compare(Math.min(S.cur, S.items.length - 1))); }
      else if ((k === 'f' || k === 'F') && it.status === 'review') { e.preventDefault(); flag([it.id], undefined, m.el.querySelector('.macts .btn')); }
    });
  }

  function compareSong(it, i) {
    const [a, b] = songPics(it), t = Math.floor(it.t || 0), src = v => `${img(it.id, v, 1024)}&t=${t}`, both = a[0] && b[0];
    const one = both ? '' : (b[0] || a[0]);
    const body = `<div class="crv-cmp" style="--split:50%"><div class="crv-stage">
        ${both || one ? `<img src="${src(both ? b[0] : one)}" alt="${both ? b[1] : (b[0] ? b[1] : a[1])}" class="crv-b">` : ''}
        ${both ? `<div class="crv-top"><img src="${src(a[0])}" alt="${a[1]}"></div>
        <input type="range" min="0" max="100" value="50" class="crv-split" id="cmp-split" aria-label="Split between the two covers">` : ''}</div>
        ${both ? `<div class="crv-cmp-l"><span>${a[1]}</span><span>${b[1]}</span></div>` : ''}
        <p class="muted">${esc([it.artist, songLine(it)].filter(Boolean).join(' · '))}</p></div>`;
    const name = { undo: 'Undo', again: 'Use it again', crop: 'Use a plain crop' }[it.act];
    const m = openModal({ title: songName(it), body, className: 'crv-modal',
      actions: [{ label: 'Close', value: 0 }].concat(name ? [{ label: name, primary: it.act === 'again', onClick: c => { c(); songAct(it.id, it.act); } }] : []) });
    const sp = m.el.querySelector('#cmp-split');
    if (sp) sp.addEventListener('input', () => m.el.querySelector('.crv-cmp').style.setProperty('--split', sp.value + '%'));
    m.el.addEventListener('keydown', e => {
      if (e.target.closest('input') || !['ArrowRight', 'ArrowLeft', 'j', 'k'].includes(e.key)) return;
      e.preventDefault(); m.close();
      compare(e.key === 'ArrowRight' || e.key === 'j' ? Math.min(S.items.length - 1, i + 1) : Math.max(0, i - 1));
    });
  }

  function keysHelp() {
    openModal({ title: 'Keys for cover review', body: `<dl class="crv-keylist">${KEYS.map(([k, t]) => `<dt><kbd>${esc(k)}</kbd></dt><dd>${esc(t)}</dd>`).join('')}</dl>`,
      actions: [{ label: 'Close', primary: true, value: 0 }] });
  }

  // ---------------------------------------------------------------- events
  const onClick = async e => {
    const t = e.target;
    const st = t.closest('[data-st]');
    if (st) { S.status = st.dataset.st; S.kind = ''; S.flag = ''; S.vision = ''; load(true); return; }
    const how = t.closest('[data-how]');
    if (how) return;                                         // wireSeg below picks it up
    const b = t.closest('button, input[type="checkbox"]');
    if (!b) { const c = t.closest('.crv-card'); if (c) focusCard(+c.dataset.i, false); return; }
    if (b.id === 'crv-more-b') return load(false);
    if (b.id === 'crv-clear-f') { if (S.status === 'applied') { S.how = S.q = $('crv-q').value = ''; root.querySelector('[data-how=""]').click(); } S.kind = ''; S.flag = ''; S.vision = ''; return load(true); }
    if (b.id === 'crv-keys') return keysHelp();
    if (b.id === 'crv-checks') return checks();
    if (b.id === 'crv-undo-b') return undo(S.last);
    if (b.id === 'crv-old-look') { S.status = 'review'; S.kind = S.flag = S.vision = ''; return load(true); }
    if (b.id === 'crv-old-use') return useAll();
    const bar = b.dataset.b;
    if (bar) {
      const ids = Array.from(S.sel);
      if (bar === 'approve' || bar === 'skip') return decide(ids, bar);
      if (bar === 'flag') return flag(ids, undefined, b);
      if (bar === 'check') return checks(ids);
      if (bar === 'all') { S.allIds.forEach(id => S.sel.add(id)); drawGrid(); live(`${num(S.sel.size)} selected`); return; }
      if (bar === 'clear') { S.sel.clear(); drawGrid(); return; }
    }
    const c = b.closest('.crv-card'); if (!c) return;
    const id = c.dataset.id, i = +c.dataset.i;
    S.cur = i;
    const a = b.dataset.a;
    if (a === 'approve' || a === 'skip') return decide([id], a);
    if (S.status === 'applied' && ['undo', 'again', 'crop'].includes(a)) return songAct(id, a);
    if (a === 'undo') return undo([id]);
    if (a === 'flag') return flag([id], undefined, b);
    if (a === 'open') return compare(i);
    if (a === 'sel') { if (b.checked) S.sel.add(id); else S.sel.delete(id); c.classList.toggle('sel', b.checked); drawBar(); }
  };
  const onChange = e => {
    const t = e.target;
    if (t.id === 'crv-kind') { S.kind = t.value; load(true); }
    else if (t.id === 'crv-order') { S.order = t.value; load(true); }
  };
  const onKey = e => {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
    if (document.querySelector('.modal-wrap, .menu')) return;
    const tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' && e.target.type !== 'checkbox' || tag === 'select' || tag === 'textarea') return;
    if (!root.isConnected) return;
    const k = e.key;
    if (k === '?') { e.preventDefault(); return keysHelp(); }
    const tab = e.target.closest && e.target.closest('[role="tab"]');
    if (tab && (k === 'ArrowRight' || k === 'ArrowLeft')) {
      const all = Array.from(root.querySelectorAll('[role="tab"]')); let i = all.indexOf(tab);
      i = (i + (k === 'ArrowRight' ? 1 : -1) + all.length) % all.length; e.preventDefault(); all[i].focus(); all[i].click(); return;
    }
    if (e.target.closest && e.target.closest('.seg, .crv-filters, .crv-bar, .crv-states')) return;
    const card = e.target.closest && e.target.closest('.crv-card');
    if (card) S.cur = +card.dataset.i;                       // Tab can be on another card's button: the keys are for that card
    const it = S.items[S.cur];
    if ((k === 'Enter' || k === ' ') && e.target.closest && e.target.closest('button, a, summary, input')) return;    // the button's own press
    const go = d => { e.preventDefault(); focusCard(S.cur + d); };
    if (k === 'j' || k === 'ArrowRight') return go(1);
    if (k === 'k' || k === 'ArrowLeft') return go(-1);
    if (k === 'ArrowDown') return go(cols());
    if (k === 'ArrowUp') return go(-cols());
    if (k === 'z' || k === 'Z') { e.preventDefault(); return undo(S.last); }
    if (k === 'Escape' && S.sel.size) { e.preventDefault(); S.sel.clear(); drawGrid(); focusCard(S.cur, false); return; }
    if (k === 'A' && e.shiftKey && (S.status === 'review' || S.status === 'flagged')) { e.preventDefault(); S.allIds.forEach(id => S.sel.add(id)); drawGrid(); focusCard(S.cur, false); live(`${num(S.sel.size)} selected`); return; }
    if (!it) return;
    if (k === 'Enter' && card) { e.preventDefault(); return compare(S.cur); }
    if (it.status !== 'review') return;
    if (k === 'a') { e.preventDefault(); return decide(S.sel.size ? Array.from(S.sel) : [it.id], 'approve'); }
    if (k === 'x' || k === 'X') { e.preventDefault(); return decide(S.sel.size ? Array.from(S.sel) : [it.id], 'skip'); }
    if (k === 'f' || k === 'F') { e.preventDefault(); const el = cards()[S.cur]; return flag(S.sel.size ? Array.from(S.sel) : [it.id], undefined, el && el.querySelector('[data-a="flag"]')); }
    if (k === 'u' || k === 'U') { e.preventDefault(); return flag(S.sel.size ? Array.from(S.sel) : [it.id], null); }
    if (k === ' ' && card) {
      e.preventDefault();
      if (S.sel.has(it.id)) S.sel.delete(it.id); else S.sel.add(it.id);
      card.classList.toggle('sel', S.sel.has(it.id));
      const cb = card.querySelector('[data-a="sel"]'); if (cb) cb.checked = S.sel.has(it.id);
      drawBar();
    }
  };
  // number keys pick an issue while the flag menu is open
  const onMenuKey = e => {
    const menu = document.querySelector('.menu'); if (!menu || !root.isConnected) return;
    const n = parseInt(e.key, 10);
    if (n >= 1 && n <= 6) { const items = menu.querySelectorAll('.mi'); if (items[n - 1]) { e.preventDefault(); items[n - 1].click(); } }
  };
  const onInput = e => {
    if (e.target.id !== 'crv-q') return;
    clearTimeout(S.typeT);
    S.typeT = setTimeout(() => { S.q = e.target.value.trim(); load(true); }, 250);
  };
  wireSeg(root.querySelector('[aria-label="Which covers"]'), 'how', v => { S.how = v; load(true); });
  root.addEventListener('input', onInput);
  root.addEventListener('click', onClick);
  root.addEventListener('change', onChange);
  document.addEventListener('keydown', onKey);
  document.addEventListener('keydown', onMenuKey, true);
  info();
  load(true).then(() => { if (!matchMedia('(pointer: coarse)').matches) focusCard(0, false); });   // phones: no ring on load
  return () => {
    S.gone = true; root.removeEventListener('input', onInput); clearTimeout(S.typeT); clearTimeout(S.timer); clearTimeout(S.undoT); stopWait();
    root.removeEventListener('click', onClick); root.removeEventListener('change', onChange);
    document.removeEventListener('keydown', onKey); document.removeEventListener('keydown', onMenuKey, true);
  };
}
