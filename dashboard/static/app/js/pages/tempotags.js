// tempotags.js - "Slowed and sped-up versions" card on Library > Overview (9 Dec 2026, roadmap item 15; on Activity
// tags until 22 Dec, but these tags are Sonomill's own and nobody seeds them, roadmap 72). The switch saves at once.
// Data and actions: panels\activity.py (tempo, tempo_save, tempo_preview, tempo_undo); the nightly writer is tempo_tags.py.
// The title of each song decides whether it is Slowed, Sped Up or Nightcore; this card turns that on or off, names the three
// values, sets how many of these songs the daily mixes get by default (each listener can override it on their own page) and
// shows the last run and preview. The one strong mark is the tempo strip: how much of the library each value covers.
// Styles: redesign.css "Slowed and sped-up versions".
import { esc } from '../util.js';
import { post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, metaOf, unavailable, waiting, seg, wireSeg, ago, num, plural } from '../ui/sections.js';

const URL_ACT = a => '/api/action/activity/' + a;
const FAM = [['slowed', 'Slowed'], ['sped', 'Sped Up'], ['nightcore', 'Nightcore']];
const MODES = [['mixed', 'Mixed in'], ['fewer', 'Fewer'], ['none', 'None']];
const MODE_HINT = {
  mixed: 'They land in mixes like any other song.',
  fewer: share => `At most about ${Math.round(share * 100)}% of each mix.`,
  none: 'Kept out of the genre, mood, Wild Card and Radio mixes. Tempo Warp and the Slowed mix still play them.',
};
const WHY = { 'added from title': 'tagged from the title', 'renamed': 'renamed', 'title disagrees': 'corrected to match the title',
  'not in the title': 'untagged because the title does not say so', 'measured tier': 'given their measured tier' };
const toggle = (label, on) => `<div class="toggle" role="group" aria-label="${esc(label)}"><button type="button" data-on="1" aria-pressed="${!!on}">On</button><button type="button" data-on="0" aria-pressed="${!on}">Off</button></div>`;

export function tempoSection() {
  return section({ id: 'tt', ic: 'gauge', title: 'Slowed and sped-up versions', cls: 'full',
    sub: 'Automatic. Marks slowed, sped-up and nightcore uploads in the Genre field, going by the song title, so every player can show and filter them.',
    body: waiting('Loading') });
}

function strip(d) {
  const lib = d.library, names = Object.keys(d.counts);
  if (!lib || names.some(n => d.counts[n] == null)) return '<p class="tt-legend faint">Song counts show after the next Daily mixes run.</p>';
  const parts = names.map((n, i) => ({ n, c: d.counts[n], cls: 'tt-s' + i }));
  const tot = parts.reduce((a, p) => a + p.c, 0);
  const label = parts.map(p => `${p.n} ${num(p.c)}`).join(', ') + `, of ${num(lib)} songs`;
  return `<div class="tt-strip" role="img" aria-label="${esc(label)}">${parts.map(p => p.c ? `<span class="${p.cls}" style="width:${(100 * p.c / lib).toFixed(2)}%"></span>` : '').join('')}</div>
    <ul class="tt-legend">${parts.map(p => `<li><span class="tt-key ${p.cls}" aria-hidden="true"></span>${esc(p.n)} <b class="num">${num(p.c)}</b></li>`).join('')}
      <li class="faint">${Math.round(100 * tot / lib)}% of ${num(lib)} songs tagged now, as the last Daily mixes run read them</li></ul>`;
}

function runText(r, would) {
  if (!r) return '';
  if (r.enabled === false) return 'Tagging was off; nothing changed.';
  const n = Number(r.changes || 0);
  if (!n) return would ? 'No songs would change.' : 'No songs changed.';
  const parts = Object.entries(r.why || {}).map(([k, v]) => `${num(v)} ${WHY[k] || k}`);
  return `${would ? 'Would change' : 'Changed'} ${num(n)} ${plural(n, 'song', 'songs')}${parts.length ? ': ' + parts.join(', ') : ''}.`;
}

// What the Genre field would hold after this preview is written (tempo_tags.plan counts), so the strip's "now" is not
// read as the result (11 Dec 2026).
function afterText(r) {
  const c = r && r.enabled !== false && r.counts;
  if (!c || !Object.keys(c).length) return '';
  return ' After writing: ' + Object.entries(c).map(([n, v]) => `${n} ${num(v)}`).join(', ') + '.';
}

function examples(r) {
  const groups = Object.entries((r && r.examples) || {});
  if (!groups.length) return '';
  return `<details class="tt-ex"><summary>See examples</summary>${groups.map(([k, list]) => `<h5>${esc((WHY[k] || k).replace(/^./, m => m.toUpperCase()))}</h5>
    <ul>${list.slice(0, 6).map(e => `<li><span class="tt-t">${esc(e.title || '(no title)')}</span>
      <span class="tt-chg"><span class="faint">${esc((e.before || []).join(', ') || 'no genre')}</span> ${icon('arrow-right')} <span>${esc((e.after || []).join(', ') || 'no genre')}</span></span></li>`).join('')}</ul>`).join('')}</details>`;
}

export function mountTempo(root) {
  let alive = true, data = null, mode = 'mixed', enabled = true, poll = 0, open = false, drawn = null;
  const body = bodyOf(root, 'tt'), meta = metaOf(root, 'tt');

  // the options as they stand in the form, and the ones changed since it was drawn
  const fields = () => Object.fromEntries(Array.from((body.querySelector('.tt-form') || { elements: [] }).elements).filter(x => x.name).map(x => [x.name, x.type === 'checkbox' ? x.checked : x.value]));
  const edits = () => { const now = fields(); return drawn ? Object.entries(now).filter(([k, v]) => v !== drawn[k]) : []; };
  const dirty = () => !!data && (edits().length > 0 || mode !== data.settings.mixes);

  // keep: options that were changed but not saved stay, as on the look every 5 seconds while a run is going
  async function load(keep) {
    try {
      const d = await post(URL_ACT('tempo'), {});
      if (!alive) return;
      const typed = keep ? edits() : [], own = keep && data && mode !== data.settings.mixes, at = document.activeElement, was = body.contains(at) && at;
      const sel = was && (was.name ? `[name="${was.name}"]` : ['ttpv', 'ttmx', 'on', 'ttundo'].filter(k => was.dataset[k] !== undefined).map(k => `[data-${k}="${was.dataset[k]}"]`)[0]), caret = was && was.type === 'text' ? [was.selectionStart, was.selectionEnd] : null;
      data = d; enabled = d.settings.enabled;
      if (!own) mode = d.settings.mixes;
      draw();
      typed.forEach(([k, v]) => { const x = body.querySelector(`[name="${k}"]`); if (typeof v === 'boolean') x.checked = v; else x.value = v; });
      const back = sel && body.querySelector(sel);
      if (back) { back.focus({ preventScroll: true }); if (caret) back.setSelectionRange(...caret); }
      clearTimeout(poll);
      if (d.running) poll = setTimeout(() => load(true), 5000);
    } catch (e) {
      if (alive && keep && data) { clearTimeout(poll); poll = setTimeout(() => load(true), 5000); }
      else if (alive) body.innerHTML = unavailable('The slowed and sped-up settings did not answer: ' + (e.message || e));
    }
  }

  function draw() {
    const d = data, s = d.settings, lr = d.last_run, pv = d.preview;
    meta.textContent = lr && lr.time ? 'last written ' + ago(Date.now() / 1000 - lr.time)
      : pv && pv.time ? 'previewed ' + ago(Date.now() / 1000 - pv.time) + ', not written yet' : 'not written yet';
    const freshPv = pv && pv.time > ((lr && lr.time) || 0) ? pv : null;
    const hint = typeof MODE_HINT[mode] === 'function' ? MODE_HINT[mode](s.fewer_share) : MODE_HINT[mode];
    body.innerHTML = `${strip(d)}
      <form class="tt-form" autocomplete="off" novalidate>
        <div class="switchrow"><div><b>Tag these versions</b><div class="muted">Off leaves every file as it is now.</div></div>${toggle('Tag these versions', enabled)}</div>
        <details class="at-more" data-ttopt ${open ? 'open' : ''}><summary>Options</summary><div class="tt-form">
        <div class="tt-field"><span class="kx-lab" id="tt-mx-l">In daily mixes, by default</span>${seg('In daily mixes', MODES, mode, 'ttmx')}
          <p class="sx-foot tt-hint">${esc(hint)} Each listener can change this for their own mixes on their Home page.</p></div>
        <label class="at-check"><input type="checkbox" name="own_mix" ${s.own_mix ? 'checked' : ''}> <span>Make a Daily - ${esc(s.names.slowed)} mix</span></label>
        <label class="at-check"><input type="checkbox" name="tiers" ${s.tiers ? 'checked' : ''}> <span>Add the measured tier, such as ${esc(s.names.slowed)} (Heavy)</span></label>
        <p class="sx-foot">Light, Heavy or Extreme, from how much the song is really slowed or sped up against its original. Songs not measured yet get only ${esc(s.names.slowed)}.</p>
          <div class="tt-names">${FAM.map(([f, l]) => `<div class="at-field"><label class="kx-lab" for="tt-n-${f}">${esc(l)}</label>
            <input class="inp plain" id="tt-n-${f}" name="n_${f}" maxlength="40" required value="${esc(s.names[f])}"></div>`).join('')}
            <div class="at-field"><label class="kx-lab" for="tt-share">Fewer keeps up to (%)</label>
              <input class="inp plain" id="tt-share" name="fewer_share" type="number" min="5" max="90" step="5" inputmode="numeric" value="${Math.round(s.fewer_share * 100)}"></div>
          </div>
          <label class="at-check"><input type="checkbox" name="keep_unbacked" ${s.title_only ? '' : 'checked'}> <span>Keep a tag the title does not mention</span></label>
          <p class="sx-foot">Renaming changes the value on every tagged song at the next run. Off by default: a Slowed or Nightcore
            tag the AI guessed without the title saying so is removed.</p>
        <p class="at-err" role="alert" hidden></p>
        <div class="at-foot"><button type="submit" class="btn pri">Save options</button></div></div></details>
        <div class="at-foot">
          <button type="button" class="btn" data-ttpv ${d.running ? 'disabled' : ''}>${icon('search')} Preview changes</button>
          ${d.running ? '<span class="at-pv" role="status"><span class="spin" aria-hidden="true"></span> Running. A preview changes no files.</span>' : ''}</div>
      </form>
      ${lr ? `<p class="at-run"><span class="faint">Last run:</span> ${esc(runText(lr, false))}</p>${examples(lr)}` : ''}
      ${freshPv ? `<p class="at-run"><span class="faint">Preview ${esc(ago(Date.now() / 1000 - freshPv.time))}:</span> ${esc(runText(freshPv, true))}${esc(afterText(freshPv))}</p>${examples(freshPv)}` : ''}
      ${d.can_undo ? `<div class="at-foot tt-undo"><button type="button" class="btn sm" data-ttundo>Put back the old values</button>
        <span class="sx-foot">Turns tagging off and restores what earlier runs changed.</span></div>` : ''}`;
    drawn = fields();
    wireSeg(body.querySelector('.seg'), 'ttmx', v => {
      mode = v; const h = body.querySelector('.tt-hint');
      h.textContent = (typeof MODE_HINT[v] === 'function' ? MODE_HINT[v](s.fewer_share) : MODE_HINT[v]) + ' Each listener can change this for their own mixes on their Home page.';
    });
  }

  async function submit(f) {
    const err = f.querySelector('.at-err'), fd = new FormData(f);
    const names = Object.fromEntries(FAM.map(([k]) => [k, String(fd.get('n_' + k) || '').trim()]));
    if (Object.values(names).some(v => !v)) { err.textContent = 'Give each of the three tags a name.'; err.hidden = false; return; }
    try {
      const r = await post(URL_ACT('tempo_save'), { mixes: mode, own_mix: !!fd.get('own_mix'), tiers: !!fd.get('tiers'), title_only: !fd.get('keep_unbacked'), names,
        fewer_share: Number(fd.get('fewer_share')) / 100 });
      toast(r.message || 'Saved', 6000);
      await load();
    } catch (e) { err.textContent = e.message || 'Not saved.'; err.hidden = false; }
  }

  async function undo() {
    let r;
    try { r = await post(URL_ACT('tempo_undo'), {}); } catch (e) {
      if (!(e.status === 409 && e.data && e.data.needs_confirm)) { toast(e.message || 'Nothing put back'); return; }
      if (!await confirmDialog({ title: 'Put back the old values?', message: e.data.needs_confirm, confirmLabel: 'Put back', danger: true })) return;
      try { r = await post(URL_ACT('tempo_undo'), { confirmed: true }); } catch (e2) { toast(e2.message || 'Nothing put back'); return; }
    }
    toast(r.message, 6000);
    load(true);
  }

  const onClick = async ev => {
    const t = ev.target;
    if (!body.contains(t)) return;
    const tg = t.closest('[data-on]');
    if (tg) {                                           // saved at once; the options below keep what is typed but not saved
      const on = tg.dataset.on === '1', both = [...tg.parentElement.querySelectorAll('button')];
      if (on === enabled) return;
      both.forEach(b => { b.disabled = true; });
      try {
        const r = await post(URL_ACT('tempo_save'), { enabled: on });
        enabled = on;
        toast(r.message || 'Saved', 6000);
      } catch (e) { toast(e.message || 'Not saved.'); }
      both.forEach(b => { b.disabled = false; b.setAttribute('aria-pressed', String((b.dataset.on === '1') === enabled)); });
      return;
    }
    if (t.closest('[data-ttpv]')) {
      if (dirty()) { toast('Save the options first. A preview goes by the saved ones.', 6000); open = true; body.querySelector('[data-ttopt]').open = true; return; }
      try { const r = await post(URL_ACT('tempo_preview'), {}); toast(r.message, 6000); } catch (e) { toast(e.message || 'Preview did not start'); }
      return load(true);
    }
    if (t.closest('[data-ttundo]')) return undo();
  };
  const onSubmit = ev => { const f = ev.target.closest('.tt-form'); if (!f) return; ev.preventDefault(); ev.stopPropagation(); submit(f); };
  const onToggle = ev => { if (ev.target.matches && ev.target.matches('[data-ttopt]')) open = ev.target.open; };
  root.addEventListener('toggle', onToggle, true);
  root.addEventListener('click', onClick);
  root.addEventListener('submit', onSubmit, true);
  load();
  return () => { alive = false; clearTimeout(poll); root.removeEventListener('toggle', onToggle, true); root.removeEventListener('click', onClick); root.removeEventListener('submit', onSubmit, true); };
}
