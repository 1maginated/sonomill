// missingfiles.js - Library > File check, the last card (24 Dec 2026, roadmap 78h): songs Navidrome still lists though their file is gone.
// Data and actions: panels/nd_library.py. Nothing is drawn when nothing is missing.
import { esc } from '../util.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, num, plural } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';

export function missingHtml(m) {
  if (!m || !m.count) return '<p class="muted">Nothing is missing.</p>';
  return `<p>${num(m.count)} ${plural(m.count, 'song is', 'songs are')} still listed in Navidrome, but ${plural(m.count, 'its file is', 'their files are')} gone. If you moved or renamed files, press <b>Read every file again</b> on <a href="#/settings/library">Library</a> first, so they keep their stars and plays.</p>
    ${m.blocked ? `<p class="calm">${icon('triangle-alert')}<span>${esc(m.blocked)}</span></p>` : ''}
    ${m.files.length ? `<ul class="mf-list">${m.files.map(f => `<li><span>${esc(f.path)}</span>${m.blocked ? '' : `<button type="button" class="btn sm" data-forget="${esc(f.id)}" aria-label="Forget ${esc(f.path)}">Forget</button>`}</li>`).join('')}</ul>` : ''}
    ${m.more ? `<p class="muted">And ${num(m.more)} more.</p>` : ''}${m.listeners ? `<p class="muted">${num(m.listeners)} ${plural(m.listeners, 'is', 'are')} in people's own libraries.</p>` : ''}
    ${m.blocked ? '' : `<div class="lx-btns"><button type="button" class="btn" data-forget-all>Forget ${m.count === 1 ? 'it' : `all ${num(m.count)}`}</button></div>`}`;
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx">${section({ id: 'mf', ic: 'x', title: 'Missing files', sub: 'gone from the folder, still in Navidrome', cls: 'full', body: '<p class="muted">Looking.</p>' })}</div>`;
  let gone = false;
  const draw = m => { bodyOf(root, 'mf').innerHTML = missingHtml(m); };
  getJSON('/api/panel/nd_library?fresh=1').then(r => { if (!gone) { if (r.data && r.data.missing) draw(r.data.missing); else bodyOf(root, 'mf').innerHTML = '<p class="muted">Navidrome\'s list can\'t be read now.</p>'; } })
    .catch(e => { if (!gone) bodyOf(root, 'mf').innerHTML = `<p class="muted">${esc(e.message || e)}</p>`; });
  const click = async e => {
    const b = e.target.closest('[data-forget],[data-forget-all]'); if (!b || b.disabled) return;
    b.disabled = true;
    try { const r = await ask('/api/action/nd_library/missing', b.dataset.forget ? { id: b.dataset.forget } : { all: true }, 'Forget for good?', 'Yes, forget'); if (r) { toast(r.message); if (!gone) draw(r.data.missing); return; } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  root.addEventListener('click', click);
  return () => { gone = true; root.removeEventListener('click', click); };
}
