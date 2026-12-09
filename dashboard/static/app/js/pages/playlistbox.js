// playlistbox.js - Library > Playlist box (#/library/playlist), 30 Nov 2026, section B #18. Data and actions: panels\playlistbox.py.
// Describe a playlist, pick who it is for and the scope, "Find songs" (runs in the background, this page polls), untick
// anything you don't want, then "Save to Navidrome" writes "[Box] <title>" for that listener. Nothing is written before Save.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, metaOf, put as sput, text as stext, unavailable, watchPanel, waiting, tickWaits, freshness, seg, wireSeg } from '../ui/sections.js';
import { toneMark } from '../blocks/shared.js';

const CSS = `
.pb-form { display: grid; gap: 10px; }
.pb-form textarea.inp { width: 100%; min-height: 72px; resize: vertical; font: inherit; }
.pb-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.pb-row label { display: inline-flex; gap: 6px; align-items: center; }
.pb-row select.inp, .pb-row input.inp { width: auto; min-width: 0; }
.pb-recipe { margin: 12px 0 6px; line-height: 1.5; }
.pb-recipe b { font-weight: 600; }
.pb-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0; }
.pb-chip { padding: 2px 8px; border-radius: 999px; border: 1px solid var(--line, rgba(127,127,127,.35)); font-size: var(--fs-caption); line-height: var(--lh-caption); }
.pb-list { list-style: none; margin: 8px 0; padding: 0; max-height: 420px; overflow: auto; }
.pb-list li { display: flex; gap: 8px; align-items: center; padding: 4px 2px; border-bottom: 1px solid var(--line, rgba(127,127,127,.15)); }
.pb-list li.off { opacity: .45; text-decoration: line-through; }
.pb-list .pb-t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pb-log { font-size: var(--fs-small); line-height: var(--lh-small); opacity: .75; }
.pb-status { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.pb-hist { margin: 6px 0 0; padding-left: 18px; }
@media (pointer: coarse), (max-width: 767px) { .pb-row .btn, .pb-list input { min-height: 44px; } .pb-row { flex-direction: column; align-items: stretch; } }
`;
function styleOnce() {
  if (document.getElementById('pb-css')) return;
  const s = document.createElement('style'); s.id = 'pb-css'; s.textContent = CSS; document.head.appendChild(s);
}

const SCOPES = [['server', 'Whole library'], ['mine', 'Their likes & playlists']];
const KNOW = { wikipedia: 'Wikipedia lookup for names', big_model: 'Bigger model on the laptop', off: 'Off' };
const EXAMPLE = 'high-energy music for a 30-minute run: fast drums, punchy bass, no lyrics';

function amLine(am) {
  if (!am) return '';
  if (!am.up) return `${toneMark('warn')}Sound search (AudioMuse) is not running. Lists use genre tags and words until it is.`;
  const p = am.progress != null ? ` ${Math.round(am.progress)}%` : '';
  const st = String(am.status || '').toUpperCase();
  if (/SUCCESS|FINISHED/.test(st)) return `${toneMark('ok')}Sound search ready (library scan finished).`;
  if (/PROGRESS|STARTED|PENDING|QUEUED|RUNNING/.test(st)) return `${toneMark('run')}Library scan running${esc(p)}. Results improve as it goes.`;
  if (/NO_PREVIOUS/.test(st)) return `${toneMark('warn')}AudioMuse is up but has not scanned the library yet.`;
  return `${toneMark('warn')}AudioMuse: ${esc(am.status)}${esc(p)} ${esc(am.note || '')}`;
}

export function mount(root) {
  styleOnce();
  root.innerHTML = `<div class="sys-grid">${section({ id: 'pb', ic: 'music', title: 'Playlist box', sub: 'Describe the mood or scene, then add sound details; Sonomill finds matching songs in your library', cls: 'full', body: waiting('Loading') })}</div>`;
  const body = bodyOf(root, 'pb');
  let data = null, built = false, scope = 'server', job = null, poll = 0, dropped = new Set(), dead = false;
  const el = {};

  const shell = () => {
    body.innerHTML = `
      <div class="pb-off" hidden></div>
      <div class="pb-main" hidden>
        <div class="pb-status"><span class="pb-am"></span><button type="button" class="btn sm pb-scan" hidden>Start library scan</button></div>
        <form class="pb-form" autocomplete="off">
          <label class="sr-only" for="pb-q">Describe the playlist</label>
          <textarea id="pb-q" class="inp" maxlength="400" placeholder="${esc('e.g. ' + EXAMPLE + ', or rainy night drive with mellow synths, slow tempo, soft vocals')}"></textarea>
          <div class="pb-row">
            <label>For <select class="inp pb-uid" aria-label="Who the playlist is for"></select></label>
            <span class="pb-scope">${seg('Scope', SCOPES, scope, 'pbs')}</span>
            <label>Songs <input class="inp pb-n" type="number" min="5" max="100" step="1" aria-label="Number of songs"></label>
            <button type="submit" class="btn pb-go">${icon('search')} Find songs</button>
          </div>
        </form>
        <div class="pb-out" aria-live="polite"></div>
        <details class="pb-more"><summary>Settings and recent playlists</summary>
          <div class="pb-row" style="margin-top:8px"><label>World knowledge <select class="inp pb-know" aria-label="Where names like shows or games are looked up">
            ${Object.entries(KNOW).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select></label>
            <button type="button" class="btn sm pb-offbtn">Turn the playlist box off</button></div>
          <p class="muted pb-model"></p><div class="pb-hist-wrap"></div>
        </details>
      </div>`;
    el.off = body.querySelector('.pb-off'); el.main = body.querySelector('.pb-main');
    el.am = body.querySelector('.pb-am'); el.scan = body.querySelector('.pb-scan');
    el.form = body.querySelector('.pb-form'); el.q = body.querySelector('#pb-q');
    el.uid = body.querySelector('.pb-uid'); el.n = body.querySelector('.pb-n'); el.go = body.querySelector('.pb-go');
    el.out = body.querySelector('.pb-out'); el.know = body.querySelector('.pb-know');
    el.model = body.querySelector('.pb-model'); el.hist = body.querySelector('.pb-hist-wrap');
    wireSeg(body.querySelector('.pb-scope'), 'pbs', id => { scope = id; });
    el.form.addEventListener('submit', e => { e.preventDefault(); find(); });
    el.q.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); find(); } });
    el.scan.addEventListener('click', scan);
    el.know.addEventListener('change', () => setSwitch({ knowledge: el.know.value }));
    body.querySelector('.pb-offbtn').addEventListener('click', () => setSwitch({ enabled: false }));
    el.out.addEventListener('change', e => {
      const cb = e.target.closest('input[data-id]'); if (!cb) return;
      if (cb.checked) dropped.delete(cb.dataset.id); else dropped.add(cb.dataset.id);
      cb.closest('li').classList.toggle('off', !cb.checked); countLine();
    });
    el.out.addEventListener('click', e => { if (e.target.closest('.pb-save')) save(); });
    built = true;
  };

  const draw = r => {
    if (!built) shell();
    stext(metaOf(root, 'pb'), freshness(r));
    data = r && r.data;
    if (!data) { el.main.hidden = true; el.off.hidden = false; sput(el.off, unavailable((r && r.summary) || 'The playlist box panel sent no data.')); return; }
    if (!data.enabled) {
      el.main.hidden = true; el.off.hidden = false;
      sput(el.off, `<div class="empty">${icon('music')}<div>The playlist box is off. It uses a local model and the AudioMuse sound search.<br><button type="button" class="btn pb-on" style="margin-top:8px">Turn it on</button></div></div>`);
      const b = el.off.querySelector('.pb-on'); if (b) b.onclick = () => setSwitch({ enabled: true });
      return;
    }
    el.off.hidden = true; el.main.hidden = false;
    sput(el.am, amLine(data.audiomuse));
    const st = String((data.audiomuse && data.audiomuse.status) || '').toUpperCase();
    el.scan.hidden = !(data.audiomuse && data.audiomuse.up) || /PROGRESS|STARTED|PENDING|QUEUED|RUNNING/.test(st);
    el.scan.textContent = /SUCCESS|FINISHED/.test(st) ? 'Scan new songs' : 'Start library scan';
    const cur = el.uid.value;
    const opts = (data.listeners || []).map(l => `<option value="${esc(l.uid)}">${esc(l.name)}${l.owner ? ' (you)' : ''}</option>`).join('');
    if (el.uid.__h !== opts) { el.uid.innerHTML = opts; el.uid.__h = opts; if (cur) el.uid.value = cur; }
    if (!el.n.value) el.n.value = data.length || 30;
    if (document.activeElement !== el.know) el.know.value = data.knowledge;
    stext(el.model, `Recipe model: ${data.model}. The model only writes the search recipe; songs always come from your library.`);
    const h = (data.history || {})[el.uid.value] || [];
    sput(el.hist, h.length ? `<ul class="pb-hist">${h.map(x => `<li>${esc(x.name)} · ${esc(x.count)} songs · ${esc(new Date(x.when * 1000).toLocaleString())}</li>`).join('')}</ul>` : '<p class="muted">No box playlists saved for this listener yet.</p>');
  };

  function countLine() {
    const c = el.out.querySelector('.pb-count'); if (!c || !job || !job.result) return;
    const n = job.result.songs.length - dropped.size; c.textContent = `${n} of ${job.result.songs.length} songs ticked`;
  }

  function showJob() {
    if (!job) { sput(el.out, ''); return; }
    if (job.state === 'running') {
      sput(el.out, `${waiting('Finding songs')}<p class="pb-log">${esc((job.log || []).slice(-1)[0] || '')} · ${esc(job.seconds)} s</p>`);
      return;
    }
    if (job.state === 'failed') { sput(el.out, unavailable(job.error || 'The search failed.')); return; }
    const r = job.result, it = r.intent;
    const chips = a => (a && a.length ? `<span class="pb-chips">${a.map(x => `<span class="pb-chip">${esc(x)}</span>`).join('')}</span>` : '<span class="muted">none</span>');
    const saved = job.saved ? `<p>${toneMark('ok')}Saved as <b>${esc(job.saved.name)}</b> (${esc(job.saved.count)} songs${job.saved.replaced ? ', replaced the old one' : ''}). Open Navidrome or the phone app to play it.</p>` : '';
    sput(el.out, `<div class="pb-recipe">
        <div><b>${esc(r.name)}</b> <span class="muted">· ${esc(r.took)} s · recipe from ${esc(it.source === 'model' ? 'the model' : 'keywords (model did not answer)')}${r.background.length ? ' · looked up ' + esc(r.background.join(', ')) : ''}</span></div>
        <div>${esc(it.interpretation)}</div>
        <div>Genres ${chips(it.genres)} Moods ${chips(it.moods)}</div>
        <div class="muted">Sound: ${esc((it.sound_descriptions || []).join(' | '))} · energy ${esc(Number(it.energy_min).toFixed(1))} to ${esc(Number(it.energy_max).toFixed(1))}</div>
        ${(r.notes || []).map(n => `<div>${toneMark('info')}${esc(n)}</div>`).join('')}
      </div>
      ${r.songs.length ? `<ol class="pb-list" aria-label="Songs found">${r.songs.map(s => `<li class="${dropped.has(s.id) ? 'off' : ''}"><input type="checkbox" data-id="${esc(s.id)}" ${dropped.has(s.id) ? '' : 'checked'} aria-label="${esc('Keep ' + s.title)}"><span class="pb-t">${esc(s.artist)} – ${esc(s.title)}</span></li>`).join('')}</ol>
        <div class="pb-row"><span class="pb-count muted"></span><button type="button" class="btn pb-save" ${job.saved ? 'disabled' : ''}>${icon('check')} Save to Navidrome</button></div>` : '<p class="muted">No songs found.</p>'}
      ${saved}`);
    countLine();
  }

  async function find() {
    const request = el.q.value.trim();
    if (request.length < 3) { toast('Describe the playlist you want first.', 3000); el.q.focus(); return; }
    el.go.disabled = true; dropped = new Set();
    try {
      const r = await post('/api/action/playlistbox/plan', { request, uid: el.uid.value, scope, n: Number(el.n.value) || undefined });
      job = { id: r.job, state: 'running', log: ['started'], seconds: 0 }; showJob(); tick();
    } catch (e) { toast(e.message || String(e), 5000); el.go.disabled = false; }
  }

  async function tick() {
    clearTimeout(poll);
    if (dead || !job) return;
    try {
      job = await post('/api/action/playlistbox/job', { job: job.id });
    } catch (e) { job = { state: 'failed', error: e.message || String(e) }; }
    showJob();
    if (job.state === 'running') poll = setTimeout(tick, 1500); else el.go.disabled = false;
  }

  async function save() {
    const b = el.out.querySelector('.pb-save'); if (b) b.disabled = true;
    try {
      const r = await post('/api/action/playlistbox/save', { job: job.id, drop: Array.from(dropped) });
      job.saved = r; showJob(); toast('Saved ' + r.name, 4000);
      try { draw(await getJSON('/api/panel/playlistbox')); } catch (e) { /* next tick */ }
    } catch (e) { toast(e.message || String(e), 6000); if (b) b.disabled = false; }
  }

  async function scan() {
    el.scan.disabled = true;
    try { await post('/api/action/playlistbox/scan', {}); toast('Library scan started. It runs in the background.', 4000); }
    catch (e) { toast(e.message || String(e), 6000); }
    el.scan.disabled = false;
    try { draw(await getJSON('/api/panel/playlistbox')); } catch (e) { /* next tick */ }
  }

  async function setSwitch(b) {
    try { await post('/api/action/playlistbox/switch', b); draw(await getJSON('/api/panel/playlistbox')); }
    catch (e) { toast(e.message || String(e), 5000); }
  }

  const stopW = tickWaits(root);
  const w = watchPanel(root, 'playlistbox', 20, draw, () => {
    if (!built) shell();
    el.main.hidden = true; el.off.hidden = false; sput(el.off, unavailable('The playlist box panel did not answer.'));
  });
  return () => { dead = true; clearTimeout(poll); w.stop(); stopW(); };
}
