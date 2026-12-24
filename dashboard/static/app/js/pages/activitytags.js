// activitytags.js - Library > Activity tags (#/library/tags), 9 Dec 2026, roadmap item 12. Data and actions: panels\activity.py.
// Admins make labels for what people do while listening (Gym, Study, Run). A tag learns from a Navidrome playlist or seed songs
// picked here; the nightly run (activity_tags.py) finds songs that sound alike and writes the tag into the Genre field.
// The one distinctive piece is the share meter on each row: how much of the library carries the tag now, with a tick at the
// limit, because a tag on half the library separates nothing (Gym was on 47% on 9 Dec 2026). Styles: redesign.css "Activity tags".
import { esc } from '../util.js';
import { post } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, metaOf, unavailable, waiting, tickWaits, seg, wireSeg, ago, num, plural } from '../ui/sections.js';

const URL_ACT = a => '/api/action/activity/' + a;
const ENERGY = [['any', 'Any'], ['high', 'High'], ['low', 'Low']];
const ENERGY_HINT = {
  any: 'Mixes treat it like any other song.',
  high: 'Kept out of the Calm, Steady, Wind Down and Focus mixes, and added to Hype Mode.',
  low: 'Kept out of Hype Mode.',
};

function learnPill(t) {
  if (t.gym_builtin) return statusPill('info', 'Built-in Gym classifier');
  const bits = [];
  if (t.playlist) bits.push('playlist ' + t.playlist);
  if (t.seeds.length) bits.push(t.seeds.length + ' seed ' + plural(t.seeds.length, 'song', 'songs'));
  if (t.has_ids_file) bits.push('a song list file');
  return bits.length ? statusPill('ok', 'Learns from ' + bits.join(' and ')) : statusPill('idle', 'Tagged by hand only');
}

function meter(t, lib) {
  if (t.songs == null || !lib) return '<p class="at-cap-line faint">Song count shows after the next Daily mixes run.</p>';
  const share = t.songs / lib, cap = t.learns ? t.max_share : null;
  const pct = Math.round(share * 100);
  const over = cap != null && share > cap + 0.005;
  const label = `${num(t.songs)} ${plural(t.songs, 'song', 'songs')}, ${pct}% of the library${cap != null ? `; limit ${Math.round(cap * 100)}%` : ''}`;
  return `<div class="at-meter${over ? ' over' : ''}" role="img" aria-label="${esc(label)}">
      <span class="at-fill" style="width:${Math.min(100, share * 100).toFixed(1)}%"></span>
      ${cap != null ? `<span class="at-tick" style="left:${(cap * 100).toFixed(1)}%" aria-hidden="true"></span>` : ''}</div>
    <p class="at-cap-line"><b class="num">${num(t.songs)}</b> ${plural(t.songs, 'song carries', 'songs carry')} ${esc(t.name)} now (${pct}%).
      ${cap != null ? (over ? `Above the ${Math.round(cap * 100)}% limit: the next run trims what it added.` : `Limit ${Math.round(cap * 100)}%.`) : ''}</p>`;
}

function runLine(r, word) {
  if (!r) return '';
  if (r.note && !r.expanded) return `<p class="at-run"><span class="faint">${word}:</span> ${esc(cap1(r.note))}. ${changes(r, word === 'Preview')}</p>`;
  const found = `${num(r.examples)} ${plural(r.examples, 'example', 'examples')}, found ${num(r.expanded)} more`;
  const raised = r.raised_to ? ` Strictness raised to ${r.raised_to} to stay under the limit.` : '';
  return `<p class="at-run"><span class="faint">${word}:</span> ${found}.${raised} ${changes(r, word === 'Preview')}</p>`;
}
const cap1 = s => String(s || '').replace(/^./, m => m.toUpperCase());
function changes(r, would) {
  const a = Number(r.add || 0), d = Number(r.remove || 0);
  if (!a && !d) return would ? 'No songs would change.' : 'No songs changed.';
  return [a ? `${would ? 'would add it to' : 'added it to'} ${num(a)} ${plural(a, 'song', 'songs')}` : '', d ? `${would ? 'would take it off' : 'took it off'} ${num(d)}` : ''].filter(Boolean).join(' and ').replace(/^./, m => m.toUpperCase()) + '.';
}

function row(t, lib, preview) {
  const traits = [t.energy !== 'any' ? (t.energy === 'high' ? 'High energy' : 'Low energy') : '', t.mix ? `Has a Daily - ${t.name} mix` : '']
    .filter(Boolean).join('. ');
  const prev = preview && t.preview && preview.time > ((t.last && t.last.time) || 0) ? t.preview : null;
  return `<li class="at-row" data-name="${esc(t.name)}">
    <div class="at-head"><h4 class="at-name">${esc(t.name)}</h4>${learnPill(t)}</div>
    ${traits ? `<p class="at-traits muted">${esc(traits)}.</p>` : ''}
    ${meter(t, lib)}
    ${t.gym_builtin ? '<p class="at-run muted">Gym keeps using the built-in classifier until you give it a playlist or seed songs. Then this list takes over.</p>' : ''}
    ${runLine(t.last, 'Last run')}${prev ? runLine(prev, 'Preview') : ''}
    <div class="at-acts"><button type="button" class="btn sm" data-edit>${icon('sliders')} Edit</button>
      <button type="button" class="btn sm" data-del>Delete</button></div></li>`;
}

export function mount(root) {
  let alive = true, data = null, editing = null, seeds = [], energy = 'any', poll = 0, undoT = 0, searchT = 0;
  root.innerHTML = `<div class="sys-grid at">
    ${section({ id: 'at', ic: 'activity', title: 'Activity tags', cls: 'full',
      sub: 'Labels for what people do while listening, like Gym, Study or Run. Each one learns from songs you pick and goes into the Genre field.', body: waiting('Loading') })}
    ${section({ id: 'ate', ic: 'sliders', title: 'Add a tag', cls: 'full', body: '' })}
    <p class="sx-foot full">Slowed, Sped Up and Nightcore are tagged automatically from the song title. They are on <a href="#/library">Library > Overview</a>.</p></div>`;
  const body = bodyOf(root, 'at'), meta = metaOf(root, 'at');
  const edSec = root.querySelector('#sx-ate'), ed = bodyOf(root, 'ate'), edTitle = root.querySelector('#sx-ate-t'), edSub = root.querySelector('#sx-ate-s');
  edSec.hidden = true;
  const stopW = tickWaits(root);

  async function load() {
    try {
      const d = await post(URL_ACT('list'), {});
      if (!alive) return;
      data = d;
      draw();
      clearTimeout(poll);
      if (d.preview_running) poll = setTimeout(load, 5000);
    } catch (e) {
      if (alive) body.innerHTML = unavailable('The activity tags list did not answer: ' + (e.message || e));
    }
  }

  function draw() {
    const d = data, lr = d.last_run;
    meta.textContent = lr && lr.time ? (lr.applied ? 'last run ' : 'last preview ') + ago(Date.now() / 1000 - lr.time) : 'not run yet';
    const list = d.tags.length
      ? `<ul class="at-list">${d.tags.map(t => row(t, d.library, d.preview)).join('')}</ul>`
      : '<p class="calm">No activity tags yet. Add one, give it a playlist or about ten songs that fit, and tonight’s run ' + (d.sound_note ? 'tags those songs.</p>' : 'finds the rest.</p>');
    const pv = d.preview_running ? `<span class="at-pv" role="status"><span class="spin" aria-hidden="true"></span> Preview running. It changes no files.</span>`
      : (d.preview && d.preview.time ? `<span class="at-pv faint">Preview ${esc(ago(Date.now() / 1000 - d.preview.time))}</span>` : '');
    body.innerHTML = `${list}
      <div class="at-undo" role="status" hidden></div>
      <div class="at-foot">
        <button type="button" class="btn pri" data-add ${d.tags.length >= d.limits.max_tags ? 'disabled' : ''}>${icon('plus')} Add a tag</button>
        <button type="button" class="btn" data-preview ${d.preview_running || !d.tags.length ? 'disabled' : ''}>${icon('search')} Preview changes</button>${pv}
      </div>
      <p class="sx-foot">The nightly run adds the tag to songs that sound like the examples and removes it only from songs it tagged itself. Tags typed by hand stay.
        A tag needs ${d.limits.min_examples} examples before it finds more songs.</p>${d.sound_note ? `<p class="sx-foot"><b>Only your examples get the tag for now.</b> Finding more songs: ${esc(d.sound_note.charAt(0).toLowerCase() + d.sound_note.slice(1))}</p>` : ''}`;
  }

  // ---- editor ----
  function openEditor(t) {
    editing = t ? t.name : '';
    seeds = t ? t.seed_songs.map(s => ({ ...s })) : [];
    energy = t ? t.energy : 'any';
    const L = data.limits;
    edTitle.textContent = t ? 'Edit ' + t.name : 'Add a tag';
    edSub.textContent = t ? 'Changes apply from tonight’s run.' : 'Name it, then show Sonomill what it sounds like.';
    const pls = data.playlists;
    const plOpts = pls === null ? '' : ['<option value="">No playlist</option>']
      .concat(pls.map(p => `<option value="${esc(p.name)}"${t && t.playlist === p.name ? ' selected' : ''}>${esc(p.name)} (${num(p.songs)})</option>`))
      .concat(t && t.playlist && !pls.some(p => p.name === t.playlist) ? [`<option value="${esc(t.playlist)}" selected>${esc(t.playlist)} (not found)</option>`] : []).join('');
    ed.innerHTML = `<form class="at-form" autocomplete="off" novalidate>
      <div class="at-field"><label class="kx-lab" for="at-name">Name</label>
        <input class="inp plain" id="at-name" name="name" maxlength="40" required value="${esc(t ? t.name : '')}" placeholder="Study"></div>
      <fieldset class="at-field"><legend class="kx-lab">Learn from</legend>
        <label class="kx-lab at-sub" for="at-pl">A Navidrome playlist</label>
        ${pls === null ? `<input class="inp plain" id="at-pl" name="playlist" maxlength="200" value="${esc(t ? t.playlist : '')}" placeholder="Playlist name">
          <p class="sx-foot">The playlist list could not be read; type the playlist’s exact name.</p>`
          : `<select class="inp plain" id="at-pl" name="playlist">${plOpts}</select>`}
        <label class="kx-lab at-sub" for="at-q">Seed songs</label>
        <div class="at-seeds" aria-live="polite"></div>
        <input class="inp plain" id="at-q" type="search" maxlength="100" placeholder="Search by title or artist" aria-controls="at-results">
        <ul class="at-results" id="at-results" aria-label="Search results"></ul>
        ${t && t.has_ids_file ? '<p class="sx-foot">This tag also reads a song list file on the server; that stays as it is.</p>' : ''}
      </fieldset>
      <div class="at-field"><span class="kx-lab" id="at-en-l">Energy</span><span class="at-en">${seg('Energy', ENERGY, energy, 'aten')}</span>
        <p class="sx-foot at-en-hint">${esc(ENERGY_HINT[energy])}</p></div>
      <label class="at-check"><input type="checkbox" name="mix" ${t && t.mix ? 'checked' : ''}> <span>Make a daily mix of it</span></label>
      <details class="at-more"><summary>Fine-tune</summary>
        <div class="at-two">
          <div class="at-field"><label class="kx-lab" for="at-thr">Match strictness (0.05 to 0.99)</label>
            <input class="inp plain" id="at-thr" name="threshold" type="number" min="0.05" max="0.99" step="0.05" inputmode="decimal" value="${t ? t.threshold : L.threshold}">
            <p class="sx-foot">Higher finds fewer, closer songs.</p></div>
          <div class="at-field"><label class="kx-lab" for="at-share">Largest share of the library (%)</label>
            <input class="inp plain" id="at-share" name="max_share" type="number" min="1" max="100" step="1" inputmode="numeric" value="${Math.round((t ? t.max_share : L.max_share) * 100)}">
            <p class="sx-foot">Strictness rises on its own to stay under this.</p></div>
        </div></details>
      <p class="at-err" role="alert" hidden></p>
      <div class="at-foot"><button type="submit" class="btn pri">${t ? 'Save changes' : 'Add tag'}</button><button type="button" class="btn" data-cancel>Cancel</button></div>
    </form>`;
    drawSeeds();
    wireSeg(ed.querySelector('.at-en .seg'), 'aten', v => { energy = v; ed.querySelector('.at-en-hint').textContent = ENERGY_HINT[v]; });
    edSec.hidden = false;
    edSec.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    ed.querySelector('#at-name').focus({ preventScroll: true });
  }

  function drawSeeds() {
    const box = ed.querySelector('.at-seeds'); if (!box) return;
    const need = data.limits.min_examples;
    box.innerHTML = (seeds.length ? `<ul class="at-chips">${seeds.map(s => `<li class="at-chip"><span>${esc(s.title)}${s.artist ? ` <span class="faint">${esc(s.artist)}</span>` : ''}</span>
        <button type="button" class="at-x" data-unseed="${esc(s.id)}" aria-label="Remove ${esc(s.title)}">${icon('x')}</button></li>`).join('')}</ul>` : '')
      + `<p class="sx-foot">${seeds.length} picked. ${seeds.length >= need ? 'Enough to find more songs.' : `Together with the playlist, ${need} or more songs let it find others; about ten is a good start.`}</p>`;
  }

  async function search(q) {
    const ul = ed.querySelector('.at-results'); if (!ul) return;
    if (q.trim().length < 2) { ul.innerHTML = ''; return; }
    try {
      const r = await post(URL_ACT('search'), { q });
      if (!alive || ed.querySelector('#at-q').value !== q) return;
      const have = new Set(seeds.map(s => s.id));
      ul.innerHTML = r.songs.length ? r.songs.map(s => `<li><button type="button" class="at-hit" data-seed="${esc(s.id)}" data-title="${esc(s.title)}" data-artist="${esc(s.artist)}" ${have.has(s.id) ? 'disabled' : ''}>
          ${icon(have.has(s.id) ? 'check' : 'plus')}<span>${esc(s.title)}${s.artist ? ` <span class="faint">${esc(s.artist)}</span>` : ''}</span></button></li>`).join('')
        : '<li class="faint at-none">No songs match.</li>';
    } catch (e) { ul.innerHTML = `<li class="faint at-none">${esc(e.message || 'Search did not answer.')}</li>`; }
  }

  function closeEditor() { edSec.hidden = true; ed.innerHTML = ''; editing = null; }

  async function submit(f) {
    const err = f.querySelector('.at-err');
    const fd = new FormData(f);
    const payload = {
      original: editing || '', name: String(fd.get('name') || '').trim(), energy, mix: !!fd.get('mix'),
      playlist: String(fd.get('playlist') || '').trim(), seeds: seeds.map(s => s.id),
      threshold: fd.get('threshold'), max_share: fd.get('max_share') === '' ? '' : Number(fd.get('max_share')) / 100,
    };
    if (!payload.name) { err.textContent = 'Give the tag a name.'; err.hidden = false; f.querySelector('#at-name').focus(); return; }
    try {
      const r = await post(URL_ACT('save'), payload);
      toast(r.message || 'Saved', 6000);
      closeEditor();
      await load();
    } catch (e) { err.textContent = e.message || 'Not saved.'; err.hidden = false; }
  }

  async function del(name) {
    let r;
    try { r = await post(URL_ACT('delete'), { name }); } catch (e) {
      if (!(e.status === 409 && e.data && e.data.needs_confirm)) { toast(e.message || 'Not deleted'); return; }
      if (!await confirmDialog({ title: 'Delete ' + name + '?', message: e.data.needs_confirm, confirmLabel: 'Delete', danger: true })) return;
      try { r = await post(URL_ACT('delete'), { name, confirmed: true }); } catch (e2) { toast(e2.message || 'Not deleted'); return; }
    }
    if (editing === name) closeEditor();
    await load();
    const u = body.querySelector('.at-undo');
    if (!u) return;
    u.innerHTML = `<span>${esc(r.message)}</span> <button type="button" class="btn sm" data-undo>Undo</button>`;
    u.hidden = false;
    u.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    u._row = r.removed; u._index = r.index;
    clearTimeout(undoT);
    undoT = setTimeout(() => { if (u.isConnected) u.hidden = true; }, 12000);
  }

  async function undo(u) {
    clearTimeout(undoT);
    try { const r = await post(URL_ACT('restore'), { row: u._row, index: u._index }); toast(r.message); await load(); }
    catch (e) { toast(e.message || 'Could not put it back'); }
  }

  const onClick = async ev => {
    const t = ev.target;
    const rowEl = t.closest('.at-row'), tag = rowEl && data ? data.tags.find(x => x.name === rowEl.dataset.name) : null;
    if (t.closest('[data-add]')) return openEditor(null);
    if (t.closest('[data-edit]') && tag) return openEditor(tag);
    if (t.closest('[data-del]') && tag) return del(tag.name);
    if (t.closest('[data-cancel]')) return closeEditor();
    if (t.closest('[data-undo]')) return undo(t.closest('.at-undo'));
    if (t.closest('[data-preview]')) {
      try { const r = await post(URL_ACT('preview'), {}); toast(r.message, 6000); } catch (e) { toast(e.message || 'Preview did not start'); }
      return load();
    }
    const hit = t.closest('[data-seed]');
    if (hit) {
      if (seeds.length >= data.limits.max_seeds) { toast(`At most ${data.limits.max_seeds} seed songs.`); return; }
      seeds.push({ id: hit.dataset.seed, title: hit.dataset.title, artist: hit.dataset.artist });
      hit.disabled = true; drawSeeds(); return;
    }
    const un = t.closest('[data-unseed]');
    if (un) {
      seeds = seeds.filter(s => s.id !== un.dataset.unseed); drawSeeds();
      const q = ed.querySelector('#at-q'); if (q) { search(q.value); q.focus(); }
    }
  };
  const onSubmit = ev => { const f = ev.target.closest('.at-form'); if (!f) return; ev.preventDefault(); submit(f); };
  const onInput = ev => {
    if (ev.target.id !== 'at-q') return;
    clearTimeout(searchT); const q = ev.target.value; searchT = setTimeout(() => search(q), 250);
  };
  const onKey = ev => { if (ev.key === 'Enter' && ev.target.id === 'at-q') ev.preventDefault(); };
  root.addEventListener('click', onClick);
  root.addEventListener('submit', onSubmit);
  root.addEventListener('input', onInput);
  root.addEventListener('keydown', onKey);
  load();
  return () => {
    alive = false; clearTimeout(poll); clearTimeout(undoT); clearTimeout(searchT); stopW();
    root.removeEventListener('click', onClick); root.removeEventListener('submit', onSubmit);
    root.removeEventListener('input', onInput); root.removeEventListener('keydown', onKey);
  };
}
