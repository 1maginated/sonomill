// lyricssettings.js - Settings > Lyrics (#/settings/lyrics), 9 Dec 2026, roadmap 16. Data and actions: panels\lyrics.py; settings:
// lyrics_settings.py (config.json "lyrics" + the extras "lyrics_transcribe" / "lyrics_similarity"); docs/LYRICS.md.
// Every lyrics option is editable here: AI transcription for songs with no lyrics (engine, where it runs, quiet hours, limits) and
// lyrics as a similarity signal (switch, weight, embedding model). Below: the songs transcribed so far, each with Undo.
// Built from the shared pieces (section, seg, cs-check, .inp, .btn, confirmDialog, toast) like Settings > Worker; styles in
// pages.css "Lyrics".
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { isTyped, settle } from '../ui/typing.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, bodyOf, subOf, seg, wireSeg, waiting, tickWaits, unavailable } from '../ui/sections.js';

const URL_ACT = a => '/api/action/lyrics/' + a;
const ENGINE = [['qwen', 'Qwen3-ASR'], ['whisper', 'Whisper']];
const ENGINE_SUB = {
  qwen: 'Most accurate on songs with music behind the voice. Falls back to Whisper when it is not installed.',
  whisper: 'The older model lyrics timing already uses. Makes more mistakes when the music is loud.',
};
const DEVICE = [['auto', 'Automatic'], ['cpu', 'Processor'], ['cuda', 'NVIDIA GPU']];
const NUMBERS = ['min_seconds', 'max_seconds', 'budget_s', 'retry_days'];
const UNITS = { min_seconds: 's', max_seconds: 's', budget_s: 's', retry_days: 'days' };
const INSTALL = { qwen: 'pip install qwen-asr', whisper: 'pip install stable-ts', demucs: 'pip install demucs', sentence_transformers: 'pip install sentence-transformers' };

async function act(action, body, title, label) {
  try { return await post(URL_ACT(action), body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      if (!(await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel: label }))) return null;
      return post(URL_ACT(action), Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const plural = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const field = (d, k) => d.fields.find(f => f.key === k);

function nowHtml(d) {
  const c = d.counts, s = d.settings, e = d.engines;
  const lines = [];
  if (!s.transcribe_on && !s.similarity_on) lines.push('Both are off. Nothing is transcribed and recommendations ignore lyrics.');
  lines.push(c.transcribed || c.edited
    ? `${plural(c.transcribed, 'song has', 'songs have')} AI lyrics${c.edited ? `, and a person has since corrected ${plural(c.edited, 'more', 'more')}` : ''}.`
    : 'No song has AI lyrics yet.');
  if (c.rejected) lines.push(`${plural(c.rejected, 'song was', 'songs were')} left without lyrics because the result did not look like singing.`);
  if (c.errors) lines.push(`${plural(c.errors, 'file', 'files')} could not be read.`);
  const want = s.engine === 'whisper' ? 'whisper' : 'qwen';
  const ready = e[want] || e[want === 'qwen' ? 'whisper' : 'qwen'];
  const missing = s.transcribe_on && !ready;
  return `<div class="set-split"><div><p class="ly-lead">${esc(lines.join(' '))}</p>
    ${d.venv ? '<p class="ly-need">Transcription runs in its own Python (the <code>lyrics-venv</code> folder in the AI folder), so the list below may not match what it has.</p>' : ''}
    ${missing ? `<p class="ly-need"><b>No transcription engine is installed on this server.</b> Run <code>${esc(INSTALL[want])}</code>, then the next nightly run starts.</p>` : ''}
    </div><ul class="ly-engines" aria-label="Installed engines">${[['qwen', 'Qwen3-ASR'], ['whisper', 'Whisper'], ['demucs', 'Voice separation'], ['sentence_transformers', 'Lyrics vectors without LM Studio']]
      .map(([k, t]) => `<li><span class="ly-mark" aria-hidden="true">${e[k] ? '✓' : '–'}</span><span>${esc(t)}</span><span class="muted">${e[k] ? 'installed' : `not installed: <code>${esc(INSTALL[k])}</code>`}</span></li>`).join('')}</ul></div>`;
}

function numberRow(d, draft, k) {
  const f = field(d, k);
  return `<label for="ly-${k}"><span>${esc(f.label)}</span><span class="wk-num"><input class="inp plain" id="ly-${k}" data-k="${k}" type="number"
    inputmode="numeric" min="${f.min}" max="${f.max}" step="1" value="${esc(draft[k])}"><span class="faint">${UNITS[k]}</span></span></label>`;
}

function check(id, on, title, sub) {
  return `<label class="cs-check"><input type="checkbox" id="${id}" ${on ? 'checked' : ''}> <span><b>${esc(title)}</b><small>${esc(sub)}</small></span></label>`;
}

function formHtml(d, draft) {
  const changed = !same(draft, d.settings);
  const t = draft.transcribe_on, sim = draft.similarity_on;
  return `<div class="cs-two">
    <div class="cs-block"><h4>Transcribe lyrics</h4>
      ${check('ly-t-on', t, 'Write lyrics for songs that have none', t
        ? 'Each night, songs with no lyrics from any site get words from the singing itself. Real lyrics always replace them.'
        : 'Off: nothing is transcribed and no model is downloaded.')}
      <div class="ly-sub" ${t ? '' : 'hidden'}>
        <div class="switchrow"><div><b>Engine</b><div class="muted">${esc(ENGINE_SUB[draft.engine] || '')}</div></div>${seg('Transcription engine', ENGINE, draft.engine, 'engine')}</div>
        <div class="switchrow"><div><b>Runs on</b><div class="muted">Automatic uses an NVIDIA GPU when there is one. GPU runs keep to the quiet hours below.</div></div>${seg('Where transcription runs', DEVICE, draft.device, 'device')}</div>
        ${check('ly-note', draft.visible_note, 'Show "Lyrics transcribed by AI" as the first line', 'Listeners see that the words may contain mistakes. The files are marked as AI either way.')}
        ${check('ly-sep', draft.separate_vocals, 'Separate the voice from the music first', 'Better words on loud songs, but each song takes several times longer on a processor.')}
        <label class="wk-inline" for="ly-window"><span>Keep the GPU free between (this computer's time)</span><input class="inp plain" id="ly-window" value="${esc(draft.avoid_window)}"
          placeholder="Any time" pattern="[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]" aria-describedby="ly-window-h"></label>
        <p class="sx-foot" id="ly-window-h">${esc(field(d, 'avoid_window').help)}</p>
        <div class="wk-grid">${NUMBERS.map(k => numberRow(d, draft, k)).join('')}</div>
        <details class="wk-more ly-models"><summary><h4>Models</h4><span class="muted">${esc(draft.qwen_model)} or Whisper ${esc(draft.whisper_model)}</span></summary>
          <div class="wk-grid">
            <label class="wk-inline" for="ly-qwen"><span>${esc(field(d, 'qwen_model').label)}</span><input class="inp plain" id="ly-qwen" value="${esc(draft.qwen_model)}" spellcheck="false" autocapitalize="off"></label>
            <label class="wk-inline" for="ly-whisper"><span>${esc(field(d, 'whisper_model').label)}</span><input class="inp plain" id="ly-whisper" value="${esc(draft.whisper_model)}" spellcheck="false" autocapitalize="off"></label>
          </div>
          <p class="sx-foot">${esc(field(d, 'qwen_model').help)}</p>
        </details>
      </div>
    </div>
    <div class="cs-block"><h4>Lyrics in recommendations</h4>
      ${check('ly-s-on', sim, 'Use lyrics to find similar songs', sim
        ? 'Every song with lyrics, real or AI, gets a vector for what its words are about.'
        : 'Off: recommendations use sound, taste and genre only.')}
      <div class="ly-sub" ${sim ? '' : 'hidden'}>
        <div class="wk-grid">
          <label for="ly-weight"><span>${esc(field(d, 'weight').label)}</span><span class="wk-num"><input class="inp plain" id="ly-weight" data-k="weight" type="number"
            inputmode="decimal" min="0" max="0.6" step="0.05" value="${esc(draft.weight)}"><span class="faint">0 to 0.6</span></span></label>
          <label class="wk-inline" for="ly-embed"><span>${esc(field(d, 'embed_model').label)}</span><input class="inp plain" id="ly-embed" value="${esc(draft.embed_model)}" spellcheck="false" autocapitalize="off"></label>
        </div>
        <p class="sx-foot">At 0 the vectors are made but not used. Run <code>python -m sonomill.lyrics.evaluate</code> to see which share predicts your next day's songs best before raising it. Songs without lyrics are never pushed down.</p>
      </div>
    </div>
    </div>
    <div class="cs-actions"><button type="button" class="btn pri" id="ly-save" ${changed ? '' : 'disabled'}>Save</button>
      <button type="button" class="btn" id="ly-reset" ${changed ? '' : 'disabled'}>Undo changes</button></div>`;
}

function recentHtml(d) {
  if (!d.recent.length) return '<p class="calm">No AI lyrics yet. Songs appear here the morning after transcription runs.</p>';
  return `<ul class="ly-list">${d.recent.map(r => `<li>
      <span class="ly-name">${r.title ? `<span class="ly-title">${esc(r.title)}</span>${r.artist ? `<span class="muted"> by ${esc(r.artist)}</span>` : ''}` : esc(r.name)}
        ${r.exists ? `<button type="button" class="btn sm ly-show" data-show="${esc(r.key)}" aria-expanded="false">Show lyrics</button>` : ''}
        <pre class="ly-text" id="ly-t-${esc(r.key)}" hidden></pre></span>
      <span class="muted ly-when">${esc((r.when || '').replace('T', ' ').slice(0, 16))}${r.engine ? `, ${esc(r.engine === 'qwen' ? 'Qwen3-ASR' : r.engine === 'whisper' ? 'Whisper' : r.engine)}` : ''}</span>
      ${!r.exists ? '<span class="muted">Replaced or removed</span>'
        : r.ours ? `<button type="button" class="btn" data-undo="${esc(r.key)}" aria-label="Remove the AI lyrics of ${esc(r.title || r.name)}">Remove</button>`
        : '<span class="muted">Edited by a person, kept</span>'}
    </li>`).join('')}</ul>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs ly sys-grid">
    ${section({ id: 'ly-now', ic: 'music', title: 'Lyrics now', sub: 'AI lyrics for songs that have none, and lyrics in recommendations', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'ly-rules', ic: 'sliders', title: 'Lyrics settings', sub: 'used from the next nightly run', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'ly-recent', ic: 'file-text', title: 'Songs with AI lyrics', sub: 'newest first', cls: 'full', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let d = null, draft = null, gone = false;

  const drawRules = () => {
    const b = bodyOf(root, 'ly-rules');
    const keep = document.activeElement && b.contains(document.activeElement) ? document.activeElement.id : '';
    b.innerHTML = formHtml(d, draft);
    const e = b.querySelector('[aria-label="Transcription engine"]');
    if (e) wireSeg(e, 'engine', v => { draft.engine = v; drawRules(); });
    const w = b.querySelector('[aria-label="Where transcription runs"]');
    if (w) wireSeg(w, 'device', v => { draft.device = v; drawRules(); });
    if (keep) { const el = b.querySelector('#' + keep); if (el) el.focus(); }
  };
  const drawAll = () => {
    bodyOf(root, 'ly-now').innerHTML = nowHtml(d);
    const s = d.settings;
    subOf(root, 'ly-now').textContent = `Transcription ${s.transcribe_on ? 'on' : 'off'}, lyrics in recommendations ${s.similarity_on ? 'on' : 'off'}`;
    bodyOf(root, 'ly-recent').innerHTML = recentHtml(d);
    subOf(root, 'ly-recent').textContent = d.recent.length ? `newest ${d.recent.length}, newest first` : 'none yet';
    drawRules();
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/lyrics?fresh=1');
      if (gone) return;
      d = res.data;
      if (!d) throw new Error(res.summary || 'no data');
      if (!draft || same(draft, d.settings)) draft = JSON.parse(JSON.stringify(d.settings));
      drawAll();
    } catch (e) {
      bodyOf(root, 'ly-now').innerHTML = unavailable('the lyrics settings (' + (e.message || e) + ')');
      bodyOf(root, 'ly-rules').innerHTML = '';
      bodyOf(root, 'ly-recent').innerHTML = '';
    }
  };

  const TEXT = { 'ly-window': 'avoid_window', 'ly-qwen': 'qwen_model', 'ly-whisper': 'whisper_model', 'ly-embed': 'embed_model' };
  const CHECK = { 'ly-t-on': 'transcribe_on', 'ly-s-on': 'similarity_on', 'ly-note': 'visible_note', 'ly-sep': 'separate_vocals' };
  const change = e => {
    const t = e.target;
    if (!draft || (e.type === 'input' && !isTyped(t))) return;
    if (t.dataset.k) { const v = parseFloat(t.value); if (!Number.isNaN(v)) draft[t.dataset.k] = t.dataset.k === 'weight' ? Math.round(v * 100) / 100 : Math.round(v); }
    else if (TEXT[t.id]) draft[TEXT[t.id]] = t.value.trim();
    else if (CHECK[t.id]) draft[CHECK[t.id]] = t.checked;
    else return;
    if (isTyped(t)) settle(bodyOf(root, 'ly-rules'), t, formHtml(d, draft), e.type === 'change'); else drawRules();
  };
  const click = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    try {
      if (b.id === 'ly-reset') { draft = JSON.parse(JSON.stringify(d.settings)); drawRules(); }
      else if (b.id === 'ly-save') {
        b.disabled = true;
        const changes = {};
        for (const k of Object.keys(draft)) if (!same(draft[k], d.settings[k])) changes[k] = draft[k];
        const r = await act('save', { changes }, 'Save the lyrics settings?', 'Save');
        if (r) { toast(r.message || 'Saved'); draft = null; await load(); } else b.disabled = false;
      } else if (b.dataset.show) {
        const box = root.querySelector('#ly-t-' + CSS.escape(b.dataset.show));
        if (!box) return;
        if (!box.hidden) { box.hidden = true; b.textContent = 'Show lyrics'; b.setAttribute('aria-expanded', 'false'); return; }
        if (!box.dataset.loaded) {
          b.disabled = true;
          const r = await post(URL_ACT('show'), { key: b.dataset.show });
          box.textContent = (r.lyrics || 'No words in this file.') + (r.cut ? '\n…' : '');
          box.dataset.loaded = '1';
          b.disabled = false;
        }
        box.hidden = false; b.textContent = 'Hide lyrics'; b.setAttribute('aria-expanded', 'true');
      } else if (b.dataset.undo) {
        b.disabled = true;
        const r = await act('undo', { key: b.dataset.undo }, 'Remove these AI lyrics? The song will not be transcribed again.', 'Remove');
        if (r) { toast(r.message || 'Removed'); await load(); } else b.disabled = false;
      }
    } catch (err) {
      toast((err.data && err.data.error) || err.message || 'That did not work'); b.disabled = false;
    }
  };
  root.addEventListener('input', change);
  root.addEventListener('change', change);
  root.addEventListener('click', click);
  load();
  return () => { gone = true; root.removeEventListener('input', change); root.removeEventListener('change', change); root.removeEventListener('click', click); };
}
