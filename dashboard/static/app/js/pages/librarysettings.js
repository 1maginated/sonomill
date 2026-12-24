// librarysettings.js - Settings > Library (#/settings/library), 24 Dec 2026 (roadmap 78h): make Navidrome look for songs now, and its
// libraries. Data and actions: panels/nd_library.py. The files Navidrome misses are on Library > File check (missingfiles.js).
import { esc, stamp } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, subOf, waiting, num, plural, unavailable } from '../ui/sections.js';
import { ask, whyNot, toggle } from './listenershared.js';

const POLL_MS = 3000;
const KIND = { listener: "A person's own, looked after by Sonomill", shared: 'A shared collection, looked after by Sonomill' };

export function scanHtml(d) {
  const s = d.scan, n = d.missing && d.missing.count;
  if (!s) return `<p class="calm">${icon('triangle-alert')}<span>${esc(d.error)}</span></p>`;
  return `<p>${s.running ? `Navidrome is looking for songs${s.count ? `, ${num(s.count)} files so far` : ''}.` : stamp(s.last) ? `Navidrome last looked ${esc(stamp(s.last))}.` : "Navidrome hasn't looked yet."}</p>
    ${s.error && !s.running ? `<p class="calm">${icon('triangle-alert')}<span>The last time ended with an error: ${esc(s.error)}</span></p>` : ''}
    <div class="lx-btns"><button type="button" class="btn pri" data-scan="0"${s.running ? ' disabled' : ''}>Look for new songs</button><button type="button" class="btn" data-scan="1"${s.running ? ' disabled' : ''}>Read every file again</button></div>
    <p class="sx-foot">Navidrome also looks by itself. Read every file again when tags look wrong, or after you moved a lot of files.${n ? ` ${num(n)} ${plural(n, 'song is', 'songs are')} missing: <a href="#/library/health">File check</a>.` : ''}</p>`;
}

const rowHtml = l => `<li class="ls-row" data-lib="${l.id}"><div class="ls-top"><div class="sm-n"><b>${esc(l.name)}</b><span class="muted">${l.own ? `<code>${esc(l.path)}</code>` : esc(KIND[l.kind])}</span></div><span class="sm-v">${num(l.songs)} ${plural(l.songs, 'song', 'songs')}</span></div>
    ${l.own ? `<div class="switchrow"><div><b>New accounts get it</b><div class="muted">${l.kind === 'main' ? 'Off is safer: a new account then sees nothing until you give it something.' : 'On gives it to every account made from now on.'}</div></div>${toggle('New accounts get ' + l.name, 'data-default', l.default)}</div>
    <details class="lx-more"><summary>Rename</summary><form class="ls-form" data-rename><label class="lx-num" for="ls-n-${l.id}"><span><b>Name</b></span><input class="inp plain" id="ls-n-${l.id}" name="name" type="text" maxlength="60" autocomplete="off" value="${esc(l.name)}"></label><button class="btn">Rename</button></form></details>` : ''}</li>`;

export function libsHtml(d) {
  if (!d.libraries.length) return `<p class="calm">${icon('triangle-alert')}<span>${esc(d.error || 'Navidrome has no library yet.')}</span></p>`;
  return `<ul class="kx-list ls-list">${d.libraries.map(rowHtml).join('')}</ul>
    <details class="lx-more ls-add"><summary>Add a library</summary><form class="ls-form" data-add>
      <label class="lx-num" for="ls-add-name"><span><b>Name</b></span><input class="inp plain" id="ls-add-name" name="name" type="text" maxlength="60" autocomplete="off"></label>
      <label class="lx-num" for="ls-add-path"><span><b>Folder</b><small>As Navidrome sees it. In Docker, mount it into the navidrome container first.</small></span><input class="inp plain" id="ls-add-path" name="path" type="text" autocomplete="off" spellcheck="false"></label>
      <button class="btn pri">Add library</button></form></details>
    <p class="sx-foot">Sonomill's mixes and Discovery only use the main library and the ones it made. Moving a library to another folder, or removing one, is done in <a href="#/settings/navidrome">Navidrome</a>.</p>`;
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx">${section({ id: 'ls-scan', ic: 'refresh-cw', title: 'New songs', sub: '', cls: 'full', body: waiting('Asking Navidrome') })}
    ${section({ id: 'ls-libs', ic: 'folder', title: 'Libraries', sub: 'the folders Navidrome plays from', cls: 'full', body: waiting('Asking Navidrome') })}</div>`;
  let gone = false, timer = null;
  const URL_ = '/api/action/nd_library/';
  // while a scan runs only its card and the song counts change, so a name that is being typed stays
  const draw = (d, all) => {
    bodyOf(root, 'ls-scan').innerHTML = scanHtml(d);
    subOf(root, 'ls-scan').textContent = !d.scan ? 'not readable now' : d.scan.running ? 'looking now' : '';
    if (all) bodyOf(root, 'ls-libs').innerHTML = libsHtml(d);
    else d.libraries.forEach(l => { const v = root.querySelector(`[data-lib="${l.id}"] .sm-v`); if (v) v.textContent = `${num(l.songs)} ${plural(l.songs, 'song', 'songs')}`; });
    clearTimeout(timer);
    if (d.scan && d.scan.running && !gone) timer = setTimeout(() => load(false), POLL_MS);
  };
  const load = all => getJSON('/api/panel/nd_library?fresh=1').then(r => { if (gone) return; if (!r.data) throw new Error(r.summary || 'no data'); draw(r.data, all); })
    .catch(e => { if (!gone && all) for (const id of ['ls-scan', 'ls-libs']) bodyOf(root, id).innerHTML = unavailable('Navidrome\'s libraries (' + (e.message || e) + ')'); });
  load(true);
  const run = async (b, action, body, label, all = true) => {
    if (b.disabled) return;
    b.disabled = true;
    try { const r = await ask(URL_ + action, body, 'Please confirm', label); if (r) { toast(r.message); if (!gone) draw(r.data, all); return; } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  const idOf = el => Number(el.closest('[data-lib]').dataset.lib);
  const click = e => {
    const s = e.target.closest('[data-scan]'), t = e.target.closest('[data-default]');
    if (s) run(s, 'scan', { full: s.dataset.scan === '1' }, 'Yes, read them all', false);
    else if (t && t.getAttribute('aria-pressed') !== 'true') run(t, 'library', { id: idOf(t), default: t.dataset.default === '1' }, 'Yes, change it');
  };
  const submit = e => {
    const f = e.target, b = f.querySelector('button');
    if (f.matches('[data-rename]')) { e.preventDefault(); run(b, 'library', { id: idOf(f), name: f.elements.name.value }, 'Yes, rename'); }
    if (f.matches('[data-add]')) { e.preventDefault(); run(b, 'add', { name: f.elements.name.value, path: f.elements.path.value }, 'Yes, add it'); }
  };
  root.addEventListener('click', click); root.addEventListener('submit', submit);
  return () => { gone = true; clearTimeout(timer); root.removeEventListener('click', click); root.removeEventListener('submit', submit); };
}
