// folderbrowser.js - the folder browser (plan C10-C23, C70). A modal on desktop, a bottom sheet below 768 px. Opened with openBrowser(path).
import { $, esc, copyText } from '../util.js';
import { getJSON, post } from '../api.js';
import { store, ls } from '../store.js';
import { toast } from '../ui/toast.js';
import { icon } from '../ui/icon.js';

let M = { path: null, parent: null, entries: [], shown: [], view: 'dir', cur: null, thumbN: 80, sort: ls.get('navdash.sort', 'new'), thumbs: ls.get('navdash.thumbs', false), filter: '', total: 0, capped: false, err: null, missing: null };
let timer = 0;

const fmtSize = n => n == null ? '' : n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB';
const agoS = t => { const s = Date.now() / 1000 - t; return s < 90 ? Math.max(0, Math.round(s)) + 's ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : s < 172800 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' d ago'; };
const join = (a, b) => a.replace(/[\\\/]+$/, '') + '\\' + b;
const imgUrl = e => '/api/img?path=' + encodeURIComponent(join(M.path, e.name)) + '&v=' + Math.floor(e.mtime);
const curPath = () => (M.view !== 'dir' && M.cur) ? join(M.path, M.cur.name) : M.path;

function ensureDOM() {
  if (document.getElementById('wb-wrap')) return;
  const div = document.createElement('div');
  div.id = 'wb-wrap';
  div.className = 'wb-wrap';
  div.hidden = true;
  div.innerHTML = `
    <div class="wb-modal" role="dialog" aria-label="Folder browser">
      <div class="wb-head">
        <button class="btn" id="wb-up">Up</button>
        <div class="wb-path" id="wb-path"></div>
        <button class="btn" id="wb-copy">Copy path</button>
        <button class="btn" id="wb-open" hidden>${icon('external-link')} Open on this PC</button>
        <button class="btn" id="wb-close" aria-label="Close">${icon('x')}</button>
      </div>
      <div class="wb-tools">
        <input type="text" id="wb-filter" placeholder="Filter by name" style="width: 140px;">
        <select id="wb-sort">
          <option value="new">Newest first</option><option value="old">Oldest first</option>
          <option value="name">Name</option><option value="size">Size</option>
        </select>
        <label><input type="checkbox" id="wb-thumbs"> Thumbnails</label>
        <label><input type="checkbox" id="wb-live"> Live (8 s)</label>
        <button class="btn sm" id="wb-ref">${icon('refresh-cw')} Refresh</button>
        <span id="wb-count"></span>
      </div>
      <div class="wb-body" id="wb-body"></div>
    </div>
  `;
  document.body.appendChild(div);

  const info = store.get('info') || {};
  if (info.viewer === 'this PC') $('#wb-open').hidden = false;      // Explorer can only be opened from the server PC itself

  $('#wb-sort').value = M.sort;
  $('#wb-thumbs').checked = !!M.thumbs;

  $('#wb-up').onclick = () => { if (M.parent) openBrowser(M.parent); };
  $('#wb-close').onclick = closeM;
  $('#wb-wrap').onpointerdown = e => { if (e.target === $('#wb-wrap')) closeM(); };
  $('#wb-ref').onclick = () => { refresh(); toast('Refreshed'); };

  $('#wb-filter').oninput = e => { M.filter = e.target.value; if (M.view === 'dir') drawDir(); };
  $('#wb-sort').onchange = e => { M.sort = e.target.value; ls.set('navdash.sort', M.sort); if (M.view === 'dir') drawDir(); };
  $('#wb-thumbs').onchange = e => { M.thumbs = e.target.checked; ls.set('navdash.thumbs', M.thumbs); if (M.view === 'dir') drawDir(); };

  $('#wb-copy').onclick = async () => {
    const t = curPath();
    const ok = await copyText(t);
    toast(ok ? 'Path copied' : 'Could not copy. Path: ' + t);
  };

  $('#wb-open').onclick = async () => {
    try {
      const res = await post('/api/open', { path: curPath() });
      toast(res.ok ? 'Opened in Explorer on this PC' : (res.error || 'Could not open'));
    } catch (e) { toast(e.message || 'Could not reach the dashboard server'); }
  };

  $('#wb-body').addEventListener('click', e => {
    const a = e.target.closest('[data-wb-act]');
    if (a) {
      const k = a.dataset.wbAct;
      if (k === 'back') backToDir();
      else if (k === 'prev') stepImg(-1);
      else if (k === 'next') stepImg(1);
      else if (k === 'end') $('#wb-body').scrollTop = $('#wb-body').scrollHeight;
      else if (k === 'more') { M.thumbN += 120; drawDir(true); }
      return;
    }
    const r = e.target.closest('[data-name]');
    if (!r) return;
    const ent = M.entries.find(x => x.name === r.dataset.name);
    if (ent) openEntry(ent);
  });

  document.addEventListener('keydown', e => {
    if ($('#wb-wrap').hidden) return;
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return;
    if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      M.view === 'dir' ? closeM() : backToDir();
    }
    else if (M.view === 'img' && e.key === 'ArrowLeft') { e.preventDefault(); stepImg(-1); }
    else if (M.view === 'img' && e.key === 'ArrowRight') { e.preventDefault(); stepImg(1); }
  });

  timer = setInterval(() => {
    if (!$('#wb-wrap').hidden && $('#wb-live').checked && !document.hidden) refresh();
  }, 8000);
}

export async function openBrowser(p, keep = false) {
  ensureDOM();
  try {
    const d = await getJSON('/api/browse?path=' + encodeURIComponent(p));
    Object.assign(M, { path: d.path, parent: d.parent, entries: d.entries, total: d.total, capped: d.capped, err: d.error || null, missing: d.missing || null });
    $('#wb-wrap').hidden = false;
    document.body.style.overflow = 'hidden';
    if (!keep || M.view !== 'dir') { M.view = 'dir'; M.thumbN = 80; }
    drawDir(keep);
    if (d.focus && !keep) {
      const e = M.entries.find(x => x.name === d.focus);
      if (e) openEntry(e);
    }
  } catch (err) {
    if ($('#wb-wrap').hidden) { toast('Cannot open: ' + (err.message || err)); }
    else { M.err = err.message || err; if (M.view === 'dir') drawDir(true); }
  }
}

function sortedEntries() {
  const f = M.filter.toLowerCase();
  const cmp = {
    new: (x, y) => y.mtime - x.mtime,
    old: (x, y) => x.mtime - y.mtime,
    name: (x, y) => x.name.localeCompare(y.name, undefined, { numeric: true }),
    size: (x, y) => (y.size || 0) - (x.size || 0)
  }[M.sort] || ((x, y) => 0);
  return M.entries.filter(e => !f || e.name.toLowerCase().includes(f)).sort((x, y) => (Number(y.dir) - Number(x.dir)) || cmp(x, y));
}

function drawDir(keep) {
  const body = $('#wb-body'), top = keep ? body.scrollTop : 0;
  $('#wb-path').textContent = M.path;
  $('#wb-up').disabled = !M.parent;
  const list = sortedEntries();
  M.shown = list;
  const imgs = list.filter(e => e.kind === 'image');
  const newest = M.entries.reduce((m, e) => Math.max(m, e.mtime), 0);
  $('#wb-count').textContent = `${M.total} item${M.total === 1 ? '' : 's'}${M.capped ? ` (first ${M.entries.length} shown)` : ''}${newest ? ` · newest ${agoS(newest)}` : ''}`;

  let h = '';
  if (M.err) h += `<div class="errstate" style="margin-bottom: 8px"><div>${esc(M.err)}</div></div>`;
  if (M.missing) h += `<div class="errstate" style="margin-bottom: 8px"><div><b>${esc(M.missing)}</b> does not exist yet (the step that makes it has not started or has not written anything). Showing the nearest folder that exists.</div></div>`;

  if (M.thumbs && imgs.length) {
    h += `<div class="wb-grid">${imgs.slice(0, M.thumbN).map(e => `<figure data-name="${esc(e.name)}" title="${esc(e.name)} - ${agoS(e.mtime)}"><img loading="lazy" src="${imgUrl(e)}" alt=""><figcaption>${esc(e.name)}</figcaption></figure>`).join('')}</div>`;
    if (imgs.length > M.thumbN) h += `<button type="button" class="btn" data-wb-act="more" style="margin-top:8px">Show more (${imgs.length - M.thumbN} left)</button>`;
  }

  const rest = M.thumbs ? list.filter(e => e.kind !== 'image') : list;
  h += rest.map(e => `<div class="wb-row ${e.kind}${e.dir ? ' dir' : ''}" data-name="${esc(e.name)}"><span class="ic">${e.dir ? '&#9656;' : e.kind === 'image' ? '&#9635;' : e.kind === 'text' ? '&#9776;' : '&middot;'}</span><span class="nm">${esc(e.name)}</span><span class="sz">${e.dir ? '' : fmtSize(e.size)}</span><span class="dt">${agoS(e.mtime)}</span></div>`).join('');

  if (!list.length && !M.err) h += `<div class="empty"><div>${M.filter ? 'Nothing matches the filter.' : 'This folder is empty.'}</div></div>`;

  body.innerHTML = h;
  body.scrollTop = top;
}

function openEntry(e) {
  if (e.dir) return openBrowser(join(M.path, e.name));
  if (e.kind === 'image') return viewImg(e);
  if (e.kind === 'text') return viewText(e, false);
  const info = store.get('info') || {};
  toast('This file type cannot be previewed here' + (info.viewer === 'this PC' ? ' - use "Open on this PC"' : ''));
}

function viewImg(e) {
  M.view = 'img'; M.cur = e;
  const imgs = M.shown.filter(x => x.kind === 'image'), i = imgs.findIndex(x => x.name === e.name);
  $('#wb-body').innerHTML = `<div class="wb-vbar"><button class="btn sm" data-wb-act="back">&#8249; Back</button><button class="btn sm" data-wb-act="prev"${i <= 0 ? ' disabled' : ''}>&#8592; Prev</button><button class="btn sm" data-wb-act="next"${i >= imgs.length - 1 ? ' disabled' : ''}>Next &#8594;</button><span>${esc(e.name)} · ${fmtSize(e.size)} · ${agoS(e.mtime)} · ${i + 1}/${imgs.length}</span></div><img class="wb-big" src="${imgUrl(e)}" alt="${esc(e.name)}">`;
  $('#wb-body').scrollTop = 0;
}

function stepImg(d) {
  const imgs = M.shown.filter(x => x.kind === 'image'), i = imgs.findIndex(x => M.cur && x.name === M.cur.name), n = imgs[i + d];
  if (n) viewImg(n);
}

async function viewText(e, live) {
  const body = $('#wb-body');
  const atEnd = live && (body.scrollHeight - body.scrollTop - body.clientHeight < 40);
  try {
    const d = await getJSON('/api/text?path=' + encodeURIComponent(join(M.path, e.name)));
    M.view = 'text'; M.cur = e;
    const top = body.scrollTop;
    body.innerHTML = `<div class="wb-vbar"><button class="btn sm" data-wb-act="back">&#8249; Back</button><button class="btn sm" data-wb-act="end">Jump to end</button><span>${esc(d.name)} · ${fmtSize(d.size)} · changed ${agoS(d.mtime)}${d.truncated ? ' · showing the last 200 KB' : ''}</span></div><pre class="wb-log">${esc(d.text) || '(empty)'}</pre>`;
    if (!live || atEnd) body.scrollTop = body.scrollHeight; else body.scrollTop = top;
  } catch (err) {
    toast('Cannot read: ' + err.message);
  }
}

function backToDir() { M.view = 'dir'; drawDir(); openBrowser(M.path, true); }
function refresh() { if (M.view === 'dir') openBrowser(M.path, true); else if (M.view === 'text' && M.cur) viewText(M.cur, true); }
function closeM() { $('#wb-wrap').hidden = true; document.body.style.overflow = ''; }
