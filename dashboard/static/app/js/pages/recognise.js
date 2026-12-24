// recognise.js - Library > Recognise (#/library/recognise), 19 Dec 2026 (roadmap item 48e step 2).
// Data and actions: panels\sound_id.py, over digest\sound-id.json (sonomill/tags/soundid.py).
// Songs whose title or artist is missing or a placeholder, with what AcoustID and MusicBrainz found from the audio itself,
// next to what the file says now. Tick the ones that are right and Write tags (it asks first); Recent changes has an Undo
// for each write. Dismiss keeps a wrong suggestion off the list. Scan now listens to more songs in the background.
// Songs inside your mixes (22 Dec 2026, roadmap 48i step 4): the parts of long video mixes that no chapter names.
import { esc } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { section, num, plural } from '../ui/sections.js';

const PID = 'sound_id';
const POLL_MS = 4000;
const CSS = `
.rc-list { display: grid; gap: 0; }
.rc-row { display: grid; grid-template-columns: auto 1fr auto; gap: var(--s3); align-items: start; padding: var(--s2) 0; border-bottom: 1px solid var(--line); }
.rc-row:last-child { border-bottom: 0; }
.rc-row > div { min-width: 0; overflow-wrap: anywhere; }
.rc-now { font-size: var(--fs-small); color: var(--text-2); }
.rc-path { display: block; font-size: var(--fs-caption); color: var(--text-2); overflow-wrap: anywhere; }
.rc-row input { width: 20px; height: 20px; margin-top: 2px; }
@media (max-width: 767px) { .rc-row { grid-template-columns: auto 1fr; } .rc-row .btn { grid-column: 2; min-height: 44px; } .rc .lx-btns .btn { min-height: 44px; flex: 1; } }
`;
function styleOnce() {
  if (document.getElementById('rc-css')) return;
  const s = document.createElement('style'); s.id = 'rc-css'; s.textContent = CSS; document.head.appendChild(s);
}

function row(it, i) {
  const f = it.found || {}, n = it.now || {};
  const now = `${esc(n.artist || 'no artist')} – ${esc(n.title || 'no title')}`;
  return `<div class="rc-row"><input type="checkbox" id="rc-${i}" data-path="${esc(it.path)}" aria-label="Write these tags into ${esc(it.path)}"${it.doubt ? ' data-doubt' : ''}>
    <div><label for="rc-${i}"><b>${esc(f.artist || '?')} – ${esc(f.title || '?')}</b>${f.album ? ` <span class="muted">from ${esc(f.album)}</span>` : ''}${it.doubt ? ' <span class="pill warn">Listen first</span>' : ''}</label>
      ${it.doubt ? `<div class="rc-now">${esc(it.doubt)}</div>` : ''}
      <div class="rc-now">The file says now: ${now}. Match ${Math.round((f.score || 0) * 100)}%.</div>
      <span class="rc-path">${esc(it.path)}</span></div>
    <button type="button" class="btn" data-dismiss="${esc(it.path)}">Dismiss</button></div>`;
}

// What a scan needs, shown until all are there (roadmap 71). The program is fetched on a press; the keys are typed by the owner.
// 22 Dec 2026: the user key too, which AcoustID wants with every lookup from 1 January 2027.
function needsSection(n) {
  if (!n || (n.helper && n.key && n.user_key)) return '';
  const line = (ok, name, text, action) => `<div class="rc-row" style="grid-template-columns:auto 1fr auto"><span>${icon(ok ? 'circle-check' : 'triangle-alert')}</span>
      <div><b>${name}</b><div class="rc-now">${ok ? 'Ready.' : text}</div></div>${ok ? '<span></span>' : action}</div>`;
  const other = 'Install Chromaprint with your system\u2019s package manager (<code>libchromaprint-tools</code> on Debian and Ubuntu, <code>chromaprint</code> on Homebrew), then reload this page.';
  return section({ id: 'rc-needs', ic: 'list-checks', title: ['', 'One thing', 'Two things', 'Three things'][[n.helper, n.key, n.user_key].filter(x => !x).length] + ' first', cls: 'full', body: `<div class="rc-list">
    ${line(n.helper, 'fpcalc', n.can_get ? `A small free program from <a href="${esc(n.project)}" target="_blank" rel="noopener">Chromaprint</a> that listens to a song and makes its fingerprint.` : other,
      n.can_get ? '<button type="button" class="btn pri" data-helper>Get it</button>' : '<span></span>')}
    ${line(n.key, 'AcoustID key', 'Free. It lets Sonomill look a fingerprint up.', '<a class="btn" href="#/settings/keys">Add the key</a>')}
    ${line(n.user_key, 'AcoustID user key', 'Free, and your own. AcoustID needs it from 1 January 2027; scans stop finding songs without it.', '<a class="btn" href="#/settings/keys">Add the key</a>')}</div>` });
}

const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

function mixesSection(m, running, blocked, job) {
  if (!m || !m.mixes) return '';
  const items = m.items || [];
  const sub = !m.ready ? 'ready after the next nightly run' : !m.at ? 'not listened to yet' : (m.parts ? `${num(m.named)} of ${num(m.parts)} unnamed ${plural(m.parts, 'part', 'parts')} recognised` : 'nothing left to name');
  const rows = items.map(i => `<div class="rc-row" style="grid-template-columns:1fr"><details><summary><b>${esc(i.title)}</b> <span class="muted">${num(i.songs.length)} ${plural(i.songs.length, 'song', 'songs')}</span></summary>
      ${i.songs.map(s => `<div class="rc-now">${clock(s.start)} ${esc(s.artist)} – ${esc(s.title)}</div>`).join('')}</details></div>`).join('');
  return section({ id: 'rc-mixes', ic: 'music', title: 'Songs inside your mixes', cls: 'full', sub,
    body: `<p class="muted">You have ${num(m.mixes)} long ${plural(m.mixes, 'mix', 'mixes')} with many songs in one file. Chapters name most songs. For the rest, Sonomill can listen to each part and name it, so it counts toward your taste. It sends each part's audio fingerprint and length to AcoustID and changes no song. Songs a DJ cut short or blended together can't be recognised.</p>
      ${m.problem && !blocked ? `<p class="calm-line">${icon('triangle-alert')}${esc(m.problem)}</p>` : ''}${job === 'mixes' ? `<p class="calm-line">${icon('refresh-cw')}Listening to your mixes. This page updates by itself.</p>` : ''}
      <div class="lx-btns"><button type="button" class="btn" data-mixes ${running || blocked || !m.ready ? 'disabled' : ''}>Listen to mixes</button></div>
      ${rows ? `<div class="rc-list lx-gap">${rows}</div>` : ''}${m.more ? `<p class="muted">And ${num(m.more)} more mixes.</p>` : ''}` });
}

function recentSection(runs) {
  if (!runs || !runs.length) return '';
  const rows = runs.map(r => `<div class="rc-row" style="grid-template-columns:1fr auto"><div>Wrote tags into ${num(r.songs)} ${plural(r.songs, 'song', 'songs')}
      <span class="rc-path">${(r.paths || []).map(esc).join('<br>')}</span></div>
      ${r.undone ? '<span class="muted">Undone</span>' : `<button type="button" class="btn" data-undo="${esc(r.run)}">Undo</button>`}</div>`).join('');
  return section({ id: 'rc-recent', ic: 'refresh-cw', title: 'Recent changes', sub: 'each write can be undone', cls: 'full', body: `<div class="rc-list">${rows}</div>` });
}

export function mount(root) {
  styleOnce();
  let dead = false, timer = null;
  const grid = inner => `<div class="sys-grid lx rc">${inner}</div>`;
  const msg = body => grid(section({ id: 'rc', ic: 'headphones', title: 'Recognise songs', cls: 'full', body }));
  root.innerHTML = msg('<p class="calm-line">Loading...</p>');

  async function load() {
    clearTimeout(timer);
    let res;
    try { res = await getJSON(`/api/panel/${PID}?fresh=1`); }
    catch (e) { if (!dead) root.innerHTML = msg(`<p class="calm-line">${esc(e.message)}</p>`); return; }
    if (dead || !res.data) return;
    const d = res.data;
    const at = d.at ? ` Last scan: ${esc(new Date(d.at * 1000).toLocaleString())}.` : '';
    const sw = d.write_others ? '' : '<p class="muted">Only songs Sonomill added can get new tags while Library > Overview "Write tags into songs Sonomill didn\u2019t add" is off. Turn it on there for a library you brought in.</p>';
    const job = d.running && d.job !== 'mixes' ? `<p class="calm-line">${icon('refresh-cw')}Listening to songs. This page updates by itself.</p>` : '';
    const log = d.log && d.log.length ? `<details class="lx-gap"><summary>Scan log</summary><pre class="logview lx-out">${esc(d.log.join('\n'))}</pre></details>` : '';
    const need = needsSection(d.needs);
    const blocked = !!need && !(d.needs.helper && d.needs.key);      // the user key alone doesn't hold a scan back: AcoustID says when it does
    const problem = d.problem && !blocked ? `<p class="calm-line">${icon('triangle-alert')}${esc(d.problem)}</p>` : '';
    const intro = section({ id: 'rc', ic: 'headphones', title: 'Recognise songs', cls: 'full',
      sub: d.items.length ? `${num(d.items.length)} ${plural(d.items.length, 'song', 'songs')} recognised` : (d.scanned ? 'nothing to recognise' : 'no scan yet'),
      body: `<p class="muted">Songs with a missing or placeholder title or artist ("Track 01", "Unknown"), recognised from their sound with AcoustID and MusicBrainz. Scan now sends only each song's audio fingerprint and length to AcoustID and changes no song.${at}</p>
        ${sw}${problem}${job}<div class="lx-btns"><button type="button" class="btn" data-scan ${d.running || blocked ? 'disabled' : ''}>Scan now</button></div>${log}` });
    const list = d.items.length ? section({ id: 'rc-list', ic: 'list-checks', title: 'Found tags', cls: 'full',
      sub: 'tick the ones that are right',
      body: `<div class="rc-list">${d.items.map(row).join('')}</div>${d.more ? `<p class="muted">And ${num(d.more)} more after these.</p>` : ''}
        <div class="lx-btns lx-gap">${d.items.some(i => !i.doubt) ? `<button type="button" class="btn" data-all>${d.items.some(i => i.doubt) ? 'Tick all but Listen first' : 'Tick all'}</button>` : ''}<button type="button" class="btn pri" data-write disabled>Write tags</button></div>` }) : '';
    root.innerHTML = grid(need + intro + list + mixesSection(d.mixes, d.running, blocked, d.job) + recentSection(d.recent));
    wire();
    if (d.running) timer = setTimeout(load, POLL_MS);
  }

  async function send(action, body, title, label) {
    try { return await post(`/api/action/${PID}/${action}`, body); }
    catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        if (!(await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel: label }))) return null;
        return post(`/api/action/${PID}/${action}`, Object.assign({}, body, { confirmed: true }));
      }
      throw e;
    }
  }

  async function run(btn, action, body, title, label) {
    btn.disabled = true;                                // a button stays disabled while its own request runs
    try { const r = await send(action, body, title, label); if (r) toast(r.message || 'Done'); }
    catch (e) { toast(e.message || String(e)); }
    finally { if (!dead) load(); }
  }

  function wire() {
    const ticks = [...root.querySelectorAll('input[data-path]')];
    const write = root.querySelector('[data-write]');
    const sync = () => { if (write) { const n = ticks.filter(t => t.checked).length; write.disabled = !n; write.textContent = n ? `Write tags (${n})` : 'Write tags'; } };
    ticks.forEach(t => t.addEventListener('change', sync));
    const all = root.querySelector('[data-all]');
    if (all) all.addEventListener('click', () => { const sure = ticks.filter(t => !('doubt' in t.dataset)), on = !sure.every(t => t.checked); sure.forEach(t => { t.checked = on; }); sync(); });
    if (write) write.addEventListener('click', () => run(write, 'write', { paths: ticks.filter(t => t.checked).map(t => t.dataset.path) }, 'Write these tags?', 'Write tags'));
    const helper = root.querySelector('[data-helper]');
    if (helper) helper.addEventListener('click', () => { helper.textContent = 'Getting it\u2026'; run(helper, 'helper', {}, 'Get fpcalc?', 'Download'); });
    const scan = root.querySelector('[data-scan]');
    if (scan) scan.addEventListener('click', () => run(scan, 'scan', {}));
    const mixes = root.querySelector('[data-mixes]');
    if (mixes) mixes.addEventListener('click', () => run(mixes, 'mixes', {}));
    root.querySelectorAll('[data-dismiss]').forEach(b => b.addEventListener('click', () => run(b, 'dismiss', { path: b.dataset.dismiss })));
    root.querySelectorAll('[data-undo]').forEach(b => b.addEventListener('click', () => run(b, 'undo', { run: b.dataset.undo }, 'Put the old tags back?', 'Put them back')));
  }

  load();
  return () => { dead = true; clearTimeout(timer); };
}
