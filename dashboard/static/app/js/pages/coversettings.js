// coversettings.js - Settings > Covers (#/settings/covers), 2 Dec 2026. Data and actions: panels\cover_settings.py,
// rules: sonomill/covers/settings.py. How Sonomill turns a thumbnail into a square cover: a preset (Light, Balanced, Best) or a method
// per shape (Custom), official album art, where AI outpaint runs, and Redo from the kept original thumbnails.
// Built from the shared pieces (section, seg, switchrow, .inp, .btn, confirmDialog, toast); styles in pages.css "Cover settings".
import { esc, age } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { isTyped, settle } from '../ui/typing.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable } from '../ui/sections.js';

const PRESET_SUB = {
  light: 'CPU only, never AI. Two tiny detectors (faces and text, under 3 MB) download once; about 0.1 s a cover.',
  balanced: 'Like Light, but illustrated title cards get AI outpaint when AI is on.',
  best: 'AI outpaint wherever a crop would lose something. Quick on a graphics card, here or on another computer. Without one it is slow, or use the cloud service.',
  custom: 'Pick the method for each shape yourself.',
};
const OFFICIAL = [['off', 'Off'], ['official_uploads', 'Official uploads only'], ['all_matches', 'Every strict match']];
const WHERE = [['off', 'Off'], ['local', 'This computer'], ['remote', 'Another computer'], ['cloud', 'Cloud service']];
export const APPROVE = [['ask', 'Ask me first'], ['auto', 'Use automatically']];       // hold_ai_for_review; Cover review has the same choice
const PLACE = { local: 'This computer', remote: 'Another computer', cloud: 'Cloud service' };
const EDGE = { repaint: 'Repaint the whole cover (no seam)', keep_original: 'Keep the original sharp (may show an edge)', blend: 'Blend the edge' };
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

// 24 Dec 2026 (roadmap 77): more places that paint at the same time, each with its own hours (sonomill/covers/lanes.py)
const also = draft => (draft.ai_also || []).filter(p => p !== draft.ai_where);
const dur = s => s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1).replace('.0', '')} h`;

function alsoHtml(draft) {
  if (draft.ai_where === 'off') return '';
  const more = also(draft), all = [draft.ai_where, ...more];
  const quiet = draft.ai_quiet_hours_only ? draft.ai_quiet_hours : 'any time';
  const ticks = Object.keys(PLACE).filter(p => p !== draft.ai_where).map(p =>
    `<label class="cs-check"><input type="checkbox" data-also="${p}" ${more.includes(p) ? 'checked' : ''}> <span><b>${PLACE[p]}</b></span></label>`).join('');
  const busy = all.includes('local') ? `<label class="cs-check cs-gap"><input type="checkbox" id="cs-busy" ${draft.ai_local_busy ? 'checked' : ''}> <span><b>Wait while this computer is busy</b><small>No new cover starts here while its processor or memory is nearly full, or its ComfyUI has other work.</small></span></label>` : '';
  const hours = more.length ? `<div class="cs-grid cs-gap">${all.map(p =>
    `<label for="cs-h-${p}">${PLACE[p]}: its own hours<input class="inp plain" id="cs-h-${p}" data-hours="${p}" value="${esc((draft.ai_hours || {})[p] || '')}" placeholder="${esc(quiet)}" pattern="[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]"></label>`).join('')}</div>` : '';
  return `<fieldset class="cs-also cs-gap"><legend>Paint here too, at the same time</legend>
    <p class="muted">They share one queue and no cover is painted twice. A place that is slow or busy doesn't hold up the others.</p>
    <div class="cs-ticks">${ticks}</div>${hours}</fieldset>${busy}`;
}

// what each place did in the last run, or is doing now, with the time left per place
function lanesHtml(d) {
  const l = d.lanes || {}, rows = l.places || [];
  if (!rows.some(r => r.state !== 'idle' || r.done || r.failed || r.usual_s || r.why)) return '';
  const line = r => {
    const say = [];
    if (r.state === 'painting') say.push(r.left_s ? `painting, about ${dur(r.left_s)} left on this cover` : 'painting');
    else if (r.state === 'waiting') say.push('waiting' + (r.why ? `: ${r.why}` : ''));
    else if (r.why) say.push(r.why);
    if (r.done || r.failed) say.push(`${r.done} painted${r.failed ? `, ${r.failed} failed` : ''} ${l.running ? 'in this run' : 'in the last run'}`);
    if (r.usual_s) say.push(`about ${dur(r.usual_s)} a cover`);
    return `<li><b>${esc(PLACE[r.place] || r.label)}</b><span class="muted">${esc(say.join(' · ') || 'nothing yet')}</span></li>`;
  };
  return `<ul class="cs-lanes">${rows.map(line).join('')}</ul>${l.running && l.left_s ? `<p class="muted">About ${dur(l.left_s)} of painting for the ${l.waiting} waiting covers, with the places painting now.</p>` : ''}`;
}

// 18 Dec 2026 (roadmap 58): a hosted image service with the owner's own key, for a PC with no graphics card
function cloudHtml(d, draft) {
  const c = d.cloud || {};
  const on = draft.ai_where !== 'off', paints = on && (draft.ai_where === 'cloud' || also(draft).includes('cloud'));
  const uses = paints || (on && draft.ai_cloud_fallback);
  const fallback = on && !paints
    ? `<label class="cs-check cs-gap"><input type="checkbox" id="cs-cloudfb" ${draft.ai_cloud_fallback ? 'checked' : ''}> <span><b>Use the cloud service when ComfyUI is down</b><small>ComfyUI stays first whenever it answers.</small></span></label>` : '';
  if (!uses) return fallback;
  return `${fallback}
    <p class="muted cs-gap">${esc(c.label || 'The cloud service')} gets each cover's thumbnail and a fixed prompt, nothing else. ${c.key_set ? 'Your key is set.' : 'Add your Cloudflare account ID and token in <a href="#/settings/keys">Services and keys</a> first.'} The free allowance resets each day at 00:00 UTC and can change without notice. Sent today: ${esc(c.sent_today || 0)}.${c.stopped ? ` Last stop: ${esc(c.stopped.why)}` : ''}</p>
    <label class="cs-gap" for="cs-cloudday">Most cloud covers a day<input class="inp plain" id="cs-cloudday" type="number" min="0" max="10000" value="${esc(draft.ai_cloud_per_day)}"></label>`;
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
      ${alsoHtml(draft)}
      ${draft.ai_where === 'remote' || (ai && also(draft).includes('remote')) ? `<div class="cs-grid cs-gap"><label for="cs-comfy">ComfyUI on another computer, address<input class="inp plain" id="cs-comfy" inputmode="url" autocomplete="off" spellcheck="false" maxlength="300" value="${esc(d.comfyui_own || '')}" placeholder="${esc(d.comfyui_url || 'http://192.168.1.20:8188')}"></label></div>
        <div class="cs-actions"><button type="button" class="btn" id="cs-comfy-save">Save address</button><span class="muted">${d.comfyui_url ? `Used now: <code>${esc(d.comfyui_url)}</code>` : 'No address yet.'}</span></div>` : ''}
      ${cloudHtml(d, draft)}
      <div class="cs-grid" ${ai ? '' : 'hidden'}>
        <label for="cs-model" ${draft.ai_where === 'cloud' ? 'hidden' : ''}>Model<select class="inp plain" id="cs-model">${Object.entries(MODEL).map(([v, t]) => `<option value="${v}" ${draft.ai_model === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
        <label for="cs-edge">Where the art meets the new edges<select class="inp plain" id="cs-edge">${Object.entries(EDGE).map(([v, t]) => `<option value="${v}" ${(draft.ai_edge || 'repaint') === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
        <label for="cs-night">Most AI covers a night<input class="inp plain" id="cs-night" type="number" min="0" max="10000" value="${esc(draft.ai_per_night)}"></label>
        <label class="cs-check"><input type="checkbox" id="cs-live" ${draft.ai_live_action ? 'checked' : ''}> <span><b>Also on live action</b><small>AI may draw odd faces at the edges of real people.</small></span></label>
        <label for="cs-hours">Quiet hours (this computer's time)<input class="inp plain" id="cs-hours" value="${esc(draft.ai_quiet_hours)}" placeholder="01:00-07:00" pattern="[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]"></label>
        <label class="cs-check"><input type="checkbox" id="cs-quiet" ${draft.ai_quiet_hours_only ? 'checked' : ''}> <span><b>Only in quiet hours</b><small>Keeps the computer free while people listen.</small></span></label>
      </div>
      <div class="switchrow cs-gap"><div><b>New AI covers</b><div class="muted">${draft.hold_ai_for_review ? 'They wait under <a href="#/library/review">Cover review</a> until you press Use there.' : 'They go into the songs by themselves, and <a href="#/library/review">Cover review</a> lists them with an Undo. One with a visible line still waits. Sonomill can\'t tell a photo from a drawing, so real people can get odd faces.'}</div></div>${seg('New AI covers', APPROVE, draft.hold_ai_for_review ? 'ask' : 'auto', 'hold')}</div>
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
  // 9 Dec 2026 (cover review v2): the review lives on its own page now, with batch decisions, flags, checks and keys
  const approve = (ai.review || ai.waiting || ai.applied) ? `<a class="btn" href="#/library/review">${ai.review ? `Review ${ai.review} AI covers` : 'Open cover review'}</a>` : '';
  return `<div class="set-split"><div><p>${d.originals} original thumbnails kept.</p>${aiLine}${lanesHtml(d)}${res}</div>
    ${r.running ? `<div class="calm">${icon('clock')}<span>A ${r.running.apply ? 'redo' : 'preview'} is running. This page updates when it finishes.</span></div>` : `
    <div class="cs-actions"><button type="button" class="btn" id="cs-preview">Preview</button><button type="button" class="btn" id="cs-redo">Redo all covers</button>${approve}</div>`}</div>`;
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
    if (w) wireSeg(w, 'where', v => {
      if ((draft.ai_also || []).includes(v)) draft.ai_also = Object.keys(PLACE).filter(p => p !== v && (p === draft.ai_where || draft.ai_also.includes(p)));
      draft.ai_where = v; draw();
    });
    const h = b.querySelector('[aria-label="New AI covers"]');
    if (h) wireSeg(h, 'hold', v => { draft.hold_ai_for_review = v === 'ask'; draw(); });
    bodyOf(root, 'cs-redo').innerHTML = redoHtml(d);
  };
  const load = async quiet => {                 // quiet: only the numbers below, so a form being filled in is left alone
    try {
      const res = await getJSON('/api/panel/cover_settings?fresh=1');
      if (gone) return;
      d = res.data;
      if (!d) throw new Error(res.summary || 'no data');
      if (!draft || JSON.stringify(draft) === JSON.stringify(d.settings)) draft = JSON.parse(JSON.stringify(d.settings));
      if (quiet) bodyOf(root, 'cs-redo').innerHTML = redoHtml(d); else draw();
      clearTimeout(timer);
      if (d.redo && d.redo.running) timer = setTimeout(() => load(), 5000);
      else if (d.lanes && d.lanes.running) timer = setTimeout(() => load(true), 30000);
    } catch (e) {
      bodyOf(root, 'cs-style').innerHTML = unavailable('the cover settings (' + (e.message || e) + ')');
      bodyOf(root, 'cs-redo').innerHTML = '';
    }
  };

  const change = e => {
    const t = e.target;
    if (!draft || (e.type === 'input' && !isTyped(t))) return;
    if (t.id === 'cs-enabled') draft.enabled = t.checked;
    else if (t.dataset.shape) draft.shapes[t.dataset.shape] = t.value;
    else if (t.id === 'cs-fill') draft.fill = t.value;
    else if (t.id === 'cs-official') draft.official_art = t.value;
    else if (t.id === 'cs-model') draft.ai_model = t.value;
    else if (t.id === 'cs-edge') draft.ai_edge = t.value;
    else if (t.id === 'cs-night') draft.ai_per_night = Math.max(0, Math.min(10000, parseInt(t.value, 10) || 0));
    else if (t.id === 'cs-live') draft.ai_live_action = t.checked;
    else if (t.id === 'cs-hours') draft.ai_quiet_hours = t.value.trim();
    else if (t.id === 'cs-quiet') draft.ai_quiet_hours_only = t.checked;
    else if (t.dataset.also) draft.ai_also = Object.keys(PLACE).filter(p => p === t.dataset.also ? t.checked : also(draft).includes(p));
    else if (t.dataset.hours) {
      draft.ai_hours = Object.assign({}, draft.ai_hours);
      if (t.value.trim()) draft.ai_hours[t.dataset.hours] = t.value.trim(); else delete draft.ai_hours[t.dataset.hours];
    } else if (t.id === 'cs-busy') draft.ai_local_busy = t.checked;
    else if (t.id === 'cs-cloudfb') draft.ai_cloud_fallback = t.checked;
    else if (t.id === 'cs-cloudday') draft.ai_cloud_per_day = Math.max(0, Math.min(10000, parseInt(t.value, 10) || 0));
    else return;
    if (isTyped(t)) settle(bodyOf(root, 'cs-style'), t, formHtml(d, draft), e.type === 'change'); else draw();
  };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    try {
      if (b.id === 'cs-reset') { draft = JSON.parse(JSON.stringify(d.settings)); draw(); }
      else if (b.id === 'cs-save') {
        b.disabled = true;
        const r = await act('save', { changes: draft });
        if (r) { toast(r.message || 'Saved'); draft = null; await load(); } else b.disabled = false;
      } else if (b.id === 'cs-comfy-save') {        // its own button: the address isn't one of the cover settings above
        b.disabled = true;
        const r = await act('comfyui', { url: root.querySelector('#cs-comfy').value });
        if (r) { toast(r.message || 'Saved'); await load(); } else b.disabled = false;
      } else if (b.id === 'cs-preview' || b.id === 'cs-redo') {
        b.disabled = true;
        const r = await act('redo', { apply: b.id === 'cs-redo' });
        if (r) toast(r.message || 'Started');
        await load();
      }
    } catch (err) { toast((err.data && err.data.error) || err.message || 'That did not work'); b.disabled = false; }
  };
  root.addEventListener('input', change);
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load();
  return () => { gone = true; clearTimeout(timer); root.removeEventListener('input', change); root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
