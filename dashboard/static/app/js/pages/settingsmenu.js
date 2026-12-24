// settingsmenu.js - Settings > New menu (preview) (#/settings/menu, and #/settings/menu/<row>), 24 Dec 2026, roadmap 78b.
// The 15 rows the 18 Settings tabs would become, each with its value in force (sonomill/settings/menu.py). Nothing has moved:
// a row lists the settings that belong to it and each one opens on the screen it is on today.
// Wide screens show the menu beside the open row; a phone shows one, then the other.
import { esc } from '../util.js';
import { store, prefs } from '../store.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { skeleton } from '../ui/skeleton.js';
import { rows as settingRows } from '../settingsearch.js';

const BASE = '#/settings/menu';
const cap = s => s[0].toUpperCase() + s.slice(1);
const rowNow = () => decodeURIComponent((location.hash.split('/')[3] || '').split('?')[0]);
const look = () => cap(prefs.theme()) + ', ' + prefs.density();

function itemHtml(x) {
  return `<li><a class="sm-set" href="${esc(x.href)}" data-find="${esc(JSON.stringify(x.find))}"><span class="sm-n"><b>${esc(x.label)}</b><span class="muted">${esc(x.sub)}</span></span>
    <span class="sm-v">${esc(x.value || '')}</span>${icon('chevron-right')}</a></li>`;
}
// settings under their headings, in the order they first come
function partsHtml(items) {
  const parts = new Map();
  items.forEach(e => { const x = settingRows([e])[0]; if (x) parts.set(e.part, (parts.get(e.part) || []).concat(x)); });
  return [...parts].map(([t, xs]) => `<h4 class="sx-gt">${esc(t)}</h4><ul class="sx-list">${xs.map(itemHtml).join('')}</ul>`).join('');
}

export function menuHtml(d, open, f) {
  const m = (f && f.metrics) || {}, up = m.nav_up && m.nav_up.value;
  const value = r => (r.id === 'appearance' ? look() : r.value);
  const sys = d.groups.flatMap(g => g.rows).find(r => r.id === 'system');
  return `<button type="button" class="cmdbar sm-find" data-act="search">${icon('search')}<span class="t">Search settings</span></button>
    <a class="sm-row sm-about" href="${BASE}/system"><span class="ico">${icon('server')}</span><span class="sx-t"><b>Sonomill ${esc(sys.value)}</b>
      <span class="muted">${up === false ? 'Navidrome does not answer' : up ? 'Navidrome is answering' : 'Checking Navidrome'}</span></span></a>
    ${d.setup_left ? `<a class="sm-row sm-about" href="#/settings/setup"><span class="ico">${icon('circle-check')}</span><span class="sx-t"><b>Finish setting up</b><span class="muted">${d.setup_left} ${d.setup_left === 1 ? 'step' : 'steps'} left</span></span></a>` : ''}
    ${d.groups.map((g, i) => `<section aria-labelledby="smg${i}"><h3 class="sx-gt" id="smg${i}">${esc(g.title)}</h3><ul class="sx-list">${g.rows.map(r =>
    `<li><a class="sm-row" href="${BASE}/${r.id}"${r.id === open ? ' aria-current="true"' : ''}><span class="ico">${icon(r.icon)}</span><span class="sx-t"><b>${esc(r.title)}</b>
      <span class="muted">${esc(value(r))}</span></span><span class="sx-go">${icon('chevron-right')}</span></a></li>`).join('')}</ul></section>`).join('')}`;
}

export function rowHtml(r) {
  const often = r.items.filter(x => !x.advanced), rare = r.items.filter(x => x.advanced);
  const names = rare.slice(0, 3).map(x => x.name).join(', ');
  // fewer than three aren't worth a fold
  const fold = rare.length > 2;
  return `<a class="btn sm sm-back" href="${BASE}">${icon('chevron-left')}All rows</a><h3 class="sm-h" tabindex="-1">${esc(r.title)}</h3>
    ${partsHtml(fold ? often : r.items)}
    ${fold ? `<details class="sm-adv"><summary><b>Advanced</b><span class="muted">${esc(names)}${rare.length > 3 ? ` and ${rare.length - 3} more` : ''}</span></summary>${partsHtml(rare)}</details>` : ''}`;
}

export function mount(root) {
  let gone = false;
  root.innerHTML = `<p class="calm-line sm-note">${icon('info')}A preview of the new settings menu. Nothing has moved: each setting opens on the screen it is on today.</p>
    <div class="smenu" data-open="${rowNow() ? 1 : 0}"><nav class="card sm-menu" aria-label="Settings menu">${skeleton(6)}</nav><section class="card sm-page">${skeleton(4)}</section></div>`;
  const menu = root.querySelector('.sm-menu'), page = root.querySelector('.sm-page');
  let d = null;
  const draw = () => {
    const all = d.groups.flatMap(g => g.rows), row = all.find(r => r.id === rowNow());
    const html = menuHtml(d, (row || all[0]).id, store.get('feed'));
    if (menu.__h !== html) { menu.innerHTML = html; menu.__h = html; }
    if (!page.__row) { page.innerHTML = rowHtml(row || all[0]); page.__row = true; if (row) page.querySelector('.sm-h').focus({ preventScroll: true }); }
  };
  getJSON('/api/panel/settings_menu').then(r => {
    if (gone) return;
    if (!r || !r.data) throw new Error('no data');
    d = r.data; draw();
  }).catch(e => { if (!gone) { menu.innerHTML = `<p class="calm bad">${icon('triangle-alert')}<span>The menu could not be read (${esc(e.message || e)}). Reload the page.</span></p>`; page.hidden = true; } });
  const off = store.on('feed', () => { if (d && !gone && !menu.contains(document.activeElement)) draw(); });
  return () => { gone = true; off(); };
}
