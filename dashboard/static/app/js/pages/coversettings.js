// coversettings.js - Settings > Covers (#/settings/covers), 2 Dec 2026. Data and actions: panels\cover_settings.py,
// rules: cover_settings.py. How Sonomill turns a thumbnail into a square cover: a preset (Light, Balanced, Best) or a method
// per shape (Custom), official album art, where AI outpaint runs, and Redo from the kept original thumbnails.
// Built from the shared pieces (section, seg, switchrow, .inp, .btn, confirmDialog, toast); styles in pages.css "Cover settings".
import { esc, age } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable } from '../ui/sections.js';

const PRESET_SUB = {
  light: 'CPU only, never AI. Two tiny detectors (faces and text, under 3 MB) download once; about 0.1 s a cover.',
  balanced: 'Like Light, but illustrated title cards get AI outpaint when AI is on.',
  best: 'AI outpaint wherever a crop would lose something. Needs a GPU here or on another computer.',
  custom: 'Pick the method for each shape yourself.',
};
const OFFICIAL = [['off', 'Off'], ['official_uploads', 'Official uploads only'], ['all_matches', 'Every strict match']];
const WHERE = [['off', 'Off'], ['local', 'This computer'], ['remote', 'Another computer']];
const MODEL = { flux2_klein_4b: 'FLUX.2 klein 4B (8.4 GB GPU)', sdxl_controlnet: 'SDXL + ControlNet (8 GB GPU)' };

async function act(action, body) {
  try { return await post('/api/action/cover_settings/' + action, body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title: 'Please confirm', message: e.data.needs_confirm, confirmLabel: 'Yes, go ahead' }))) return null;
      return post('/api/action/cover_settings/' + action, Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

function shapeRows(d, draft) {
  const L = d.labels;
  const custom = draft.preset === 'custom';
  const methods = custom ? draft.shapes : Object.assign({}, d.presets[draft.preset] || {});
  return `<ul class="cs-shapes">${Object.keys(L.shape).map(s => {
    const row = (d.summary.rows || []).find(r => r.shape === s) || {};
    let what;
    if (s === 'square') what = `<span class="cs-m">${esc(L.method.crop_square)}</span>`;
    else if (custom) {
      what = `<select class="inp plain" data-shape="${esc(s)}" aria-label="Method for ${esc(L.shape[s])}">${d.methods[s].map(m =>
        `<option value="${esc(m)}" ${m === methods[s] ? 'selected' : ''}>${esc(L.method[m])}</option>`).join('')}</select>`;
    } else what = `<span class="cs-m">${esc(L.method[methods[s]] || '')}</span>`;
    const saved = JSON.stringify(draft) === JSON.stringify(d.settings);
    const note = saved && row.falls_back ? `<small>AI is off, so: ${esc(L.method[row.runs_art] || row.runs_art)}</small>`
      : saved && row.runs_art && row.runs_live && row.runs_art !== row.runs_live ? `<small>Art: ${esc(L.method[row.runs_art])} · Live action: ${esc(L.method[row.runs_live])}</small>` : '';
    return `<li><span class="cs-s">${esc(L.shape[s])}</span><span class="cs-w">${what}${note}</span></li>`;
  }).join('')}</ul>`;
}

function formHtml(d, draft) {
  const ai = draft.ai_where !== 'off';
  return `
    <div class="cs-block">
      <label class="cs-check"><input type="checkbox" id="cs-enabled" ${draft.enabled ? 'checked' : ''}> <span><b>Process covers for new songs</b><small>${draft.enabled
        ? 'New songs get the cover these settings describe. Their original thumbnails are kept.'
        : 'Off: new songs keep the cover the downloader gives them, and AI outpaint never runs. You can still redo covers below.'}</small></span></label>
    </div>
    <div class="cs-block"><h4 id="cs-preset-l">Style</h4>
      ${seg('Cover style', Object.entries(d.labels.preset), draft.preset, 'preset')}
      <p class="muted cs-gap">${esc(PRESET_SUB[draft.preset] || '')}</p>
      ${shapeRows(d, draft)}
      <div class="switchrow"><div><b>Fill for crops that would cut something</b><div class="muted">Used by "Crop if the title fits" and whenever AI is off.</div></div>
        <select class="inp plain" id="cs-fill" aria-label="Fill method"><option value="blur" ${draft.fill === 'blur' ? 'selected' : ''}>Blur fill</option><option value="mirror" ${draft.fill === 'mirror' ? 'selected' : ''}>Mirror fill</option></select></div>
    </div>
    <div class="cs-block"><h4>Official album art</h4>
      <div class="switchrow"><div><b>Use Cover Art Archive art</b><div class="muted">A song with a strict MusicBrainz match gets its official cover, and no other processing runs on it. "Official uploads only" skips edits such as nightcore, slowed or AMVs.</div></div>
        <select class="inp plain" id="cs-official" aria-label="Official album art">${OFFICIAL.map(([v, t]) => `<option value="${v}" ${draft.official_art === v ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
    </div>
    <div class="cs-block"><h4>AI outpaint</h4>
      ${draft.preset === 'light' ? '<p class="muted">The Light preset never uses AI. Pick Balanced, Best or Custom to use it.</p>' : ''}
      <div class="switchrow"><div><b>Where it runs</b><div class="muted">The model downloads only when this is on.</div></div>${seg('Where AI outpaint runs', WHERE, draft.ai_where, 'where')}</div>
      ${draft.ai_where === 'remote' ? `<p class="muted cs-gap">ComfyUI address: <code>${esc(d.comfyui_url || 'not set')}</code>. Set it as "comfyui_url" in config.json.</p>` : ''}
      <div class="cs-grid" ${ai ? '' : 'hidden'}>
        <label for="cs-model">Model<select class="inp plain" id="cs-model">${Object.entries(MODEL).map(([v, t]) => `<option value="${v}" ${draft.ai_model === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
        <label for="cs-night">Most AI covers a night<input class="inp plain" id="cs-night" type="number" min="0" max="10000" value="${esc(draft.ai_per_night)}"></label>
        <label class="cs-check"><input type="checkbox" id="cs-live" ${draft.ai_live_action ? 'checked' : ''}> <span><b>Also on live action</b><small>AI may draw odd faces at the edges of real people.</small></span></label>
        <label for="cs-hours">Quiet hours (this computer's time)<input class="inp plain" id="cs-hours" value="${esc(draft.ai_quiet_hours)}" placeholder="01:00-07:00" pattern="[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]"></label>
        <label class="cs-check"><input type="checkbox" id="cs-quiet" ${draft.ai_quiet_hours_only ? 'checked' : ''}> <span><b>Only in quiet hours</b><small>Keeps the GPU free while people listen.</small></span></label>
        <label class="cs-check"><input type="checkbox" id="cs-hold" ${draft.hold_ai_for_review ? 'checked' : ''}> <span><b>Hold AI covers for review</b><small>They wait on the Covers page until an admin approves them.</small></span></label>
      </div>
    </div>
    <div class="cs-actions"><button type="button" class="btn pri" id="cs-save" ${JSON.stringify(draft) === JSON.stringify(d.settings) ? 'disabled' : ''}>Save</button>
      <button type="button" class="btn" id="cs-reset" ${JSON.stringify(draft) === JSON.stringify(d.settings) ? 'disabled' : ''}>Undo changes</button></div>`;
}

function redoHtml(d) {
  const r = d.redo || {};
  const last = r.last;
  const L = d.labels.method;
  const res = last ? `<p class="muted">Last ${last.applied ? 'redo' : 'preview'} ${esc(last.finished ? age(Date.now() / 1000 - last.finished) + ' ago' : '')}: ${Object.entries(last.methods || {}).map(([m, n]) => `${n} ${esc((L[m] || m).toLowerCase())}`).join(', ') || 'nothing to do'}${last.applied ? `; ${last.changed} covers written` : ''}${last.no_original ? `; ${last.no_original} songs have no original kept` : ''}.</p>` : '';
  const ai = d.ai || {};
  const aiLine = (ai.waiting || ai.review || ai.applied || ai.failed)
    ? `<p class="muted">AI covers: ${ai.waiting || 0} waiting, ${ai.review || 0} ready for review, ${ai.applied || 0} written${ai.failed ? `, ${ai.failed} failed` : ''}. They are painted each night at 01:30.</p>` : '';
  const approve = ai.review ? `<button type="button" class="btn" id="cs-review">Review ${ai.review} AI covers</button>` : '';
  return `<p>${d.originals} original thumbnails kept.</p>${aiLine}${res}
    ${r.running ? `<div class="calm">${icon('clock')}<span>A ${r.running.apply ? 'redo' : 'preview'} is running. This page updates when it finishes.</span></div>` : `
    <div class="cs-actions"><button type="button" class="btn" id="cs-preview">Preview</button><button type="button" class="btn" id="cs-redo">Redo all covers</button>${approve}</div>`}
    <div id="cs-gallery"></div>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs sys-grid">
    ${section({ id: 'cs-style', ic: 'image', title: 'Covers', sub: 'how a thumbnail becomes a square cover', cls: 'full', body: waiting('Loading cover settings') })}
    ${section({ id: 'cs-redo', ic: 'refresh-cw', title: 'Redo covers with these settings', sub: 'rebuild covers from the original thumbnails', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, draft = null, timer = 0, gone = false;

  const draw = () => {
    const b = bodyOf(root, 'cs-style');
    b.innerHTML = formHtml(d, draft);
    subOf(root, 'cs-style').textContent = d.settings.enabled === false
      ? 'Off · new songs keep the downloader\'s cover'
      : `${d.labels.preset[d.settings.preset]} preset · official art ${d.settings.official_art === 'off' ? 'off' : 'on'} · AI ${d.summary.ai_on ? 'on' : 'off'}`;
    const p = b.querySelector('[aria-label="Cover style"]');
    if (p) wireSeg(p, 'preset', v => { draft.preset = v; if (d.presets[v]) draft.shapes = Object.assign({}, d.presets[v]); draw(); });
    const w = b.querySelector('[aria-label="Where AI outpaint runs"]');
    if (w) wireSeg(w, 'where', v => { draft.ai_where = v; draw(); });
    bodyOf(root, 'cs-redo').innerHTML = redoHtml(d);
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/cover_settings?fresh=1');
      if (gone) return;
      d = res.data;
      if (!d) throw new Error(res.summary || 'no data');
      if (!draft || JSON.stringify(draft) === JSON.stringify(d.settings)) draft = JSON.parse(JSON.stringify(d.settings));
      draw();
      clearTimeout(timer);
      if (d.redo && d.redo.running) timer = setTimeout(load, 5000);
    } catch (e) {
      bodyOf(root, 'cs-style').innerHTML = unavailable('the cover settings (' + (e.message || e) + ')');
      bodyOf(root, 'cs-redo').innerHTML = '';
    }
  };

  const change = e => {
    if (!draft) return;
    const t = e.target;
    if (t.id === 'cs-enabled') draft.enabled = t.checked;
    else if (t.dataset.shape) draft.shapes[t.dataset.shape] = t.value;
    else if (t.id === 'cs-fill') draft.fill = t.value;
    else if (t.id === 'cs-official') draft.official_art = t.value;
    else if (t.id === 'cs-model') draft.ai_model = t.value;
    else if (t.id === 'cs-night') draft.ai_per_night = Math.max(0, Math.min(10000, parseInt(t.value, 10) || 0));
    else if (t.id === 'cs-live') draft.ai_live_action = t.checked;
    else if (t.id === 'cs-hours') draft.ai_quiet_hours = t.value.trim();
    else if (t.id === 'cs-quiet') draft.ai_quiet_hours_only = t.checked;
    else if (t.id === 'cs-hold') draft.hold_ai_for_review = t.checked;
    else return;
    draw();
  };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    try {
      if (b.id === 'cs-reset') { draft = JSON.parse(JSON.stringify(d.settings)); draw(); }
      else if (b.id === 'cs-save') {
        b.disabled = true;
        const r = await act('save', { changes: draft });
        if (r) { toast(r.message || 'Saved'); draft = null; await load(); } else b.disabled = false;
      } else if (b.id === 'cs-review') {
        b.disabled = true;
        const r = await post('/api/action/cover_settings/ai_previews', {});
        const g = root.querySelector('#cs-gallery');
        g.innerHTML = (r.items || []).length ? `<ul class="cs-gal">${r.items.map(it => `<li data-id="${esc(it.id)}">
          <div class="cs-pair">${it.before ? `<img src="${it.before}" alt="Original thumbnail">` : ''}<img src="${it.after}" alt="AI cover"></div>
          <div class="cs-actions"><button type="button" class="btn sm" data-ai="approve">Use it</button><button type="button" class="btn sm" data-ai="reject">Skip</button></div></li>`).join('')}</ul>
          <div class="cs-actions"><button type="button" class="btn" id="cs-approve">Use all waiting</button></div>` : '<p class="muted">Nothing waiting.</p>';
        b.disabled = false;
      } else if (b.dataset.ai) {
        const li = b.closest('[data-id]');
        b.disabled = true;
        const r = await post('/api/action/cover_settings/' + (b.dataset.ai === 'approve' ? 'approve_ai' : 'reject_ai'), { id: li.dataset.id });
        toast(r.message || 'Done'); li.remove();
      } else if (b.id === 'cs-approve') {
        b.disabled = true;
        const r = await act('approve_ai', {});
        if (r) toast(r.message || 'Done');
        await load();
      } else if (b.id === 'cs-preview' || b.id === 'cs-redo') {
        b.disabled = true;
        const r = await act('redo', { apply: b.id === 'cs-redo' });
        if (r) toast(r.message || 'Started');
        await load();
      }
    } catch (err) { toast((err.data && err.data.error) || err.message || 'That did not work'); b.disabled = false; }
  };
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load();
  return () => { gone = true; clearTimeout(timer); root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
