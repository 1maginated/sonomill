// settingsmenu.js - Settings (#/settings, and #/settings/menu/<row>), 24 Dec 2026, roadmap 78b and 78c.
// 15 rows in five groups, each with its value in force (sonomill/settings/menu.py). A row lists the settings that belong to it,
// and each one opens the screen that holds it, on its control; app.js shows the way back to the row (data-row).
// Wide screens show the menu beside the open row, and the menu scrolls by itself, so the open row stays in sight however far the
// page is read (24 Dec 2026, Milique); a phone shows one, then the other, and only the page scrolls.
import { esc } from '../util.js';
import { store, prefs } from '../store.js';
import { getJSON } from '../api.js';
import { icon } from '../ui/icon.js';
import { skeleton } from '../ui/skeleton.js';
import { rows as settingRows } from '../settingsearch.js';
import { tabsFor } from '../pages.js';
import { fromTop, nudge } from '../spots.js';

const BASE = '#/settings/menu';
const cap = s => s[0].toUpperCase() + s.slice(1);
const rowNow = () => decodeURIComponent((location.hash.split('/')[3] || '').split('?')[0]);
const look = () => cap(prefs.theme()) + ', ' + prefs.density();

// where a setting is, told only when that isn't one of this row's own screens
const placeOf = (e, x, row) => ((tabsFor(e.page).find(t => t.id === e.tab) || {}).row === row ? '' : x.sub);

function itemHtml(x, row, place) {
  return `<li><a class="sm-set" href="${esc(x.href)}" data-row="${esc(row)}" data-find="${esc(JSON.stringify(x.find))}"><span class="sm-n"><b>${esc(x.label)}</b>${place ? `<span class="muted">${esc(place)}</span>` : ''}</span>
    <span class="sm-v">${esc(x.value || '')}</span>${icon('chevron-right')}</a></li>`;
}
// settings under their headings, in the order they first come. A heading that only repeats the row's title, or the name of the one
// setting under it, isn't drawn. When a whole part is on another page, its heading says where, once
function partsHtml(items, r) {
  const parts = new Map();
  items.forEach(e => { const x = settingRows([e])[0]; if (x) parts.set(e.part, (parts.get(e.part) || []).concat([[x, placeOf(e, x, r.id)]])); });
  return [...parts].map(([t, xs]) => {
    const away = xs.length > 1 && xs.every(x => x[1]) ? xs[0][1] : '';
    const same = (xs.length === 1 && xs[0][0].label === t) || (t === r.title && !away);
    return `${same ? '' : `<h4 class="sx-gt">${esc(t)}${away ? `<span class="muted">${esc(away)}</span>` : ''}</h4>`}<ul class="sx-list">${xs.map(([x, at]) => itemHtml(x, r.id, at === away ? '' : at)).join('')}</ul>`;
  }).join('');
}

// a row whose settings are all hidden from this person isn't drawn
const shown = r => r.id === 'system' || settingRows(r.items).length > 0;

export function menuHtml(d, open, f) {
  const m = (f && f.metrics) || {}, up = m.nav_up && m.nav_up.value;
  const value = r => (r.id === 'appearance' ? look() : r.value);
  const sys = d.groups.flatMap(g => g.rows).find(r => r.id === 'system');
  return `<button type="button" class="cmdbar sm-find" data-act="search">${icon('search')}<span class="t">Search settings</span></button>
    <div class="sm-list"><a class="sm-row sm-about" href="${BASE}/system"><span class="ico">${icon('server')}</span><span class="sx-t"><b>Sonomill ${esc(sys.value)}</b>
      <span class="muted">${up === false ? 'Navidrome does not answer' : up ? 'Navidrome is answering' : 'Checking Navidrome'}</span></span></a>
    ${d.setup_left ? `<a class="sm-row sm-about" href="#/settings/setup"><span class="ico">${icon('circle-check')}</span><span class="sx-t"><b>Finish setting up</b><span class="muted">${d.setup_left} ${d.setup_left === 1 ? 'step' : 'steps'} left</span></span></a>` : ''}
    ${d.groups.map((g, i) => `<section aria-labelledby="smg${i}"><h3 class="sx-gt" id="smg${i}">${esc(g.title)}</h3><ul class="sx-list">${g.rows.filter(shown).map(r =>
    `<li><a class="sm-row" href="${BASE}/${r.id}"${r.id === open ? ' aria-current="true"' : ''}><span class="ico">${icon(r.icon)}</span><span class="sx-t"><b>${esc(r.title)}</b>
      <span class="muted">${esc(value(r))}</span></span><span class="sx-go">${icon('chevron-right')}</span></a></li>`).join('')}</ul></section>`).join('')}</div>`;
}

export function rowHtml(r) {
  const often = r.items.filter(x => !x.advanced), rare = r.items.filter(x => x.advanced);
  const names = rare.slice(0, 3).map(x => x.name).join(', ');
  // fewer than three aren't worth a fold
  const fold = rare.length > 2;
  return `<a class="btn sm sm-back" href="${BASE}">${icon('chevron-left')}All settings</a><h3 class="sm-h" tabindex="-1">${esc(r.title)}</h3>
    ${partsHtml(fold ? often : r.items, r)}
    ${fold ? `<details class="sm-adv"><summary><b>Advanced</b><span class="muted">${esc(names)}${rare.length > 3 ? ` and ${rare.length - 3} more` : ''}</span></summary>${partsHtml(rare, r)}</details>` : ''}`;
}

/* ---------- the menu's own scroll (wide screens; refined.css has the rest) ---------- */
// the list ends at the bottom of the window whatever is above it: more of it fits once the page's own title has scrolled away
const fit = grid => grid.style.setProperty('--sm-top', Math.max(0, Math.round(fromTop(grid) - window.scrollY)) + 'px');

let last = null, listAt = 0, open = '';   // open: the row that was shown last, so that a phone goes back to it
export function mount(root) {
  let gone = false;
  root.innerHTML = `<div class="smenu" data-open="${rowNow() ? 1 : 0}"><nav class="card sm-menu" aria-label="Settings menu">${skeleton(6)}</nav><section class="card sm-page">${skeleton(4)}</section></div>`;
  const grid = root.firstElementChild, menu = root.querySelector('.sm-menu'), page = root.querySelector('.sm-page');
  const refit = () => fit(grid);
  // the open row, inside the list only: the page itself never moves for it
  const inSight = () => {
    const list = menu.querySelector('.sm-list'), row = menu.querySelector('.sm-row[aria-current]');
    if (list && row) list.scrollTop += nudge(list.getBoundingClientRect(), row.getBoundingClientRect());
  };
  // a phone that goes back from a row finds it again under its finger, also when the menu was never open before
  const back = rowNow() ? '' : open;
  const comeBack = () => {
    const row = back && page.offsetParent === null && menu.querySelector(`.sm-row[href="${BASE}/${CSS.escape(back)}"]`);
    if (!row) return;
    row.focus({ preventScroll: true });
    // after app.js has put the page where it was
    requestAnimationFrame(() => requestAnimationFrame(() => { if (!gone) row.scrollIntoView({ block: 'nearest' }); }));
  };
  let d = last;      // drawn at once with what was read before, then with fresh values
  const draw = () => {
    const all = d.groups.flatMap(g => g.rows), row = all.find(r => r.id === rowNow());
    const html = menuHtml(d, (row || all[0]).id, store.get('feed'));
    if (menu.__h !== html) {
      const list = menu.querySelector('.sm-list'), at = list ? list.scrollTop : listAt;
      menu.innerHTML = html; menu.__h = html;
      refit(); menu.querySelector('.sm-list').scrollTop = at;
      if (!list) inSight();
    }
    const h = rowHtml(row || all[0]), first = !page.__h;
    if (page.__h !== h && (first || !page.contains(document.activeElement) || document.activeElement.matches('.sm-h'))) {
      const rare = page.querySelector('.sm-adv');
      page.innerHTML = h;
      if (rare && rare.open && page.querySelector('.sm-adv')) page.querySelector('.sm-adv').open = true;
      page.__h = h;
    }
    if (first && row) { document.title = row.title + ' · Settings · Sonomill'; page.querySelector('.sm-h').focus({ preventScroll: true }); }
    if (first) { open = row ? row.id : ''; comeBack(); }
  };
  window.addEventListener('scroll', refit, { passive: true }); window.addEventListener('resize', refit);
  if (d) draw();
  getJSON('/api/panel/settings_menu').then(r => {
    if (gone) return;
    if (!r || !r.data) throw new Error('no data');
    last = d = r.data; draw();
  }).catch(e => { if (!gone && !d) { menu.innerHTML = `<p class="calm bad">${icon('triangle-alert')}<span>The menu could not be read (${esc(e.message || e)}). Reload the page.</span></p>`; page.hidden = true; } });
  const off = store.on('feed', () => { if (d && !gone && !menu.contains(document.activeElement)) draw(); });
  return () => {
    const list = menu.querySelector('.sm-list'); listAt = list ? list.scrollTop : listAt;
    gone = true; off(); window.removeEventListener('scroll', refit); window.removeEventListener('resize', refit);
  };
}
