// app.js - boot: load /api/info and /api/panels, build the shell, start the router and the feed (plan 11.1)
import { esc } from './util.js';
import { store, ls } from './store.js';
import { getJSON, startFeed, post } from './api.js';
import { start as startRouter, go, hrefFor } from './router.js';
import { navGroups, pageDef, tabsFor, shownAt, resolve, SETTINGS_ROWS } from './pages.js';
import { icon } from './ui/icon.js';
import { dot, badge } from './ui/pill.js';
import { tabsHtml, wireTabs, sectionItems } from './ui/tabs.js';
import { openMenu, menuOpen } from './ui/menu.js';
import { openModal, trapTab } from './ui/modal.js';
import { confirmDialog } from './ui/confirm.js';
import { toast } from './ui/toast.js';
// Orbit-note mark, small cut, one colour (design-system/scripts/build_logo.py). App chrome stays monochrome.
const MARK = '<svg viewBox="1 5 93 83.5" width="33.4" height="30" aria-hidden="true" focusable="false"><defs><clipPath id="sm-dash-f"><rect x="-2" y="44" width="100" height="50"/></clipPath><mask id="sm-dash-n" maskUnits="userSpaceOnUse" x="-20" y="-20" width="140" height="140"><rect x="-20" y="-20" width="140" height="140" fill="#fff"/><path d="M2 44A46 13 0 1 0 94 44A46 13 0 1 0 2 44ZM7.5 44A40.5 6.8 0 1 0 88.5 44A40.5 6.8 0 1 0 7.5 44Z" transform="rotate(-18 48 44)" fill="#000" fill-rule="evenodd" stroke="#000" stroke-width="8" clip-path="url(#sm-dash-f)"/></mask><mask id="sm-dash-r" maskUnits="userSpaceOnUse" x="-20" y="-20" width="140" height="140"><rect x="-20" y="-20" width="140" height="140" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="8" stroke-linejoin="round"><ellipse cx="16.88" cy="76.5" rx="13" ry="9.4" transform="rotate(-24 16.88 76.5)"/><ellipse cx="51.68" cy="71.5" rx="13" ry="9.4" transform="rotate(-24 51.68 71.5)"/><path d="M28.1 27L72.1 17.5L63.55 71.5L55.05 71.5L61.24 32.4L34.84 38.1L28.76 76.5L20.26 76.5Z"/><path d="M34.84 38.1L61.24 32.4L55.05 71.5L28.76 76.5Z"/></g></mask></defs><path d="M2 44A46 13 0 1 0 94 44A46 13 0 1 0 2 44ZM7.5 44A40.5 6.8 0 1 0 88.5 44A40.5 6.8 0 1 0 7.5 44Z" transform="rotate(-18 48 44)" fill="currentColor" fill-rule="evenodd" mask="url(#sm-dash-r)"/><g fill="currentColor" mask="url(#sm-dash-n)"><ellipse cx="16.88" cy="76.5" rx="13" ry="9.4" transform="rotate(-24 16.88 76.5)"/><ellipse cx="51.68" cy="71.5" rx="13" ry="9.4" transform="rotate(-24 51.68 71.5)"/><path d="M28.1 27L72.1 17.5L63.55 71.5L55.05 71.5L61.24 32.4L34.84 38.1L28.76 76.5L20.26 76.5Z"/></g><path d="M2 44A46 13 0 1 0 94 44A46 13 0 1 0 2 44ZM7.5 44A40.5 6.8 0 1 0 88.5 44A40.5 6.8 0 1 0 7.5 44Z" transform="rotate(-18 48 44)" fill="currentColor" fill-rule="evenodd" clip-path="url(#sm-dash-f)"/><path d="M15 7Q16.92 17.08 27 19Q16.92 20.92 15 31Q13.08 20.92 3 19Q13.08 17.08 15 7Z" fill="currentColor"/></svg>';
const WORDMARK = '<svg viewBox="1.73 -42.5 221.95 45.06" width="78.8" height="16" aria-hidden="true" focusable="false"><path fill="currentColor" d="M13.27 0.56Q9.58 0.56 7.33 -0.8Q5.07 -2.17 4.24 -4.92Q3.42 -7.68 3.93 -11.91L11.11 -13.09Q10.79 -10.61 10.97 -8.95Q11.15 -7.29 11.87 -6.47Q12.6 -5.66 13.91 -5.66Q15.46 -5.66 16.18 -6.66Q16.91 -7.65 17.11 -8.95Q17.51 -11.47 16.58 -13.17Q15.66 -14.86 13.94 -16.58L10.36 -20.21Q8.45 -22.1 7.4 -24.46Q6.35 -26.82 6.9 -30.29Q7.68 -35.23 11.01 -37.87Q14.33 -40.5 19.34 -40.5Q22.37 -40.5 24.13 -39.51Q25.89 -38.53 26.69 -36.87Q27.48 -35.22 27.62 -33.27Q27.75 -31.32 27.53 -29.36L20.38 -28.35Q20.59 -30.17 20.58 -31.55Q20.57 -32.94 20.03 -33.72Q19.49 -34.49 18.15 -34.49Q16.74 -34.49 15.88 -33.44Q15.02 -32.39 14.82 -31.11Q14.48 -28.97 15.23 -27.61Q15.98 -26.25 17.4 -24.78L20.88 -21.23Q23.08 -19.06 24.43 -16.26Q25.77 -13.46 25.13 -9.4Q24.68 -6.55 23.04 -4.29Q21.41 -2.02 18.9 -0.73Q16.4 0.56 13.27 0.56ZM40.03 0.56Q35.63 0.56 33.3 -1.02Q30.98 -2.6 30.33 -5.56Q29.68 -8.51 30.33 -12.58L32.69 -27.51Q33.34 -31.62 34.92 -34.51Q36.5 -37.41 39.32 -38.96Q42.13 -40.5 46.53 -40.5Q50.97 -40.5 53.31 -38.95Q55.64 -37.4 56.31 -34.51Q56.97 -31.62 56.32 -27.51L53.95 -12.57Q53.31 -8.51 51.72 -5.56Q50.13 -2.61 47.3 -1.02Q44.46 0.56 40.03 0.56ZM40.96 -5.31Q42.52 -5.31 43.38 -6.05Q44.25 -6.79 44.68 -8Q45.11 -9.2 45.32 -10.57L48.32 -29.46Q48.54 -30.87 48.49 -32.04Q48.43 -33.22 47.8 -33.95Q47.17 -34.68 45.61 -34.68Q44.12 -34.68 43.26 -33.95Q42.39 -33.22 41.96 -32.04Q41.54 -30.87 41.31 -29.46L38.32 -10.57Q38.1 -9.2 38.13 -8Q38.16 -6.79 38.78 -6.05Q39.39 -5.31 40.96 -5.31ZM58.35 0 64.69 -40H70.39L75.97 -19.18L79.27 -40H86.01L79.67 0H74.21L68.82 -22.14L65.31 0ZM97.8 0.56Q93.4 0.56 91.08 -1.02Q88.75 -2.6 88.11 -5.56Q87.46 -8.51 88.11 -12.58L90.47 -27.51Q91.12 -31.62 92.7 -34.51Q94.28 -37.41 97.09 -38.96Q99.91 -40.5 104.31 -40.5Q108.75 -40.5 111.08 -38.95Q113.42 -37.4 114.08 -34.51Q114.75 -31.62 114.1 -27.51L111.73 -12.57Q111.09 -8.51 109.5 -5.56Q107.91 -2.61 105.08 -1.02Q102.24 0.56 97.8 0.56ZM98.73 -5.31Q100.29 -5.31 101.16 -6.05Q102.02 -6.79 102.45 -8Q102.88 -9.2 103.1 -10.57L106.09 -29.46Q106.32 -30.87 106.26 -32.04Q106.21 -33.22 105.58 -33.95Q104.95 -34.68 103.38 -34.68Q101.9 -34.68 101.03 -33.95Q100.17 -33.22 99.74 -32.04Q99.31 -30.87 99.09 -29.46L96.1 -10.57Q95.88 -9.2 95.91 -8Q95.94 -6.79 96.56 -6.05Q97.17 -5.31 98.73 -5.31ZM115.99 0 123.03 -40H131.66L132.63 -14.79L141.87 -40H150.22L144.58 0H138.69L142.31 -27.13L132.92 0H127.85L126.86 -27.29L121.97 0ZM151.54 0 157.88 -40H166L159.67 0ZM166.75 0 173.08 -40H181.23L175.77 -5.55H185.18L184.3 0ZM189.12 0 195.45 -40H203.6L198.14 -5.55H203.3L221.68 0Z"/></svg>';
import { applyPrefs } from './prefs.js';
import { spotOf, isPick, topOf, fromTop } from './spots.js';
import { updatedTo } from './newversion.js';
import { search as searchItems, load as loadSettings, known as knownSettings, land } from './settingsearch.js';

// Redesign (21 Nov 2026, review item 9): a number badge only where something waits for the owner (To do), and a dot only when a
// page has a real problem (never for normal running work, never for the dashboard's own wiring, which the feed keeps apart).
const host = document.getElementById('app');
let el = {}, cur = { page: 'overview', tab: '' }, disposer = null, seq = 0, pendingScroll = '', pendingFind = null;
const scrolls = new Map();
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';   // onRoute does it, once the page is drawn
let feedControl = null;

const feedOf = () => store.get('feed') || null;
let bootVersion = '';   // 16 Dec 2026: the Sonomill version this page was loaded with (newversion.js)
const isNarrow = () => window.matchMedia('(max-width: 1023px)').matches;

/* ---------- shell ---------- */
function buildShell() {
  host.innerHTML = `<div class="app"><button type="button" class="skip" id="skip">Skip to content</button>
    <div class="shell" id="shell">
      <aside class="side" id="side" aria-label="Sidebar">
        <a class="brand" href="#/" aria-label="Sonomill, Overview"><span class="logo">${MARK}</span><b>${WORDMARK}</b></a>
        <div class="navwrap" id="navwrap"><span class="nav-ind" id="navind" aria-hidden="true"></span><div id="nav"></div></div><div class="spacer"></div>
        <nav class="nav setnav" aria-label="Settings" id="setnav"></nav>
        <button type="button" class="ident" data-act="ident" aria-haspopup="menu" aria-expanded="false"><span class="av">${icon('server', 'lg')}</span>
          <span class="t"><b>Sonomill</b><span id="viewer"></span></span><span class="chev">${icon('chevron-down')}</span></button>
      </aside>
      <div class="scrim" id="scrim"></div>
      <div class="main">
        <header class="head"><button type="button" class="ib menubtn" data-act="drawer" aria-label="Open menu" aria-expanded="false" aria-controls="side">${icon('menu', 'lg')}</button>
          <div class="ttl"><h1 id="ptitle"></h1><span id="phealth"></span></div><div class="tools" id="tools"></div></header>
        <div id="tabs"></div>
        <div id="guideback" class="guideback" hidden></div>
        <main class="page" id="page" tabindex="-1" aria-labelledby="ptitle"></main>
      </div></div></div>`;
  ['shell', 'side', 'nav', 'navwrap', 'navind', 'tabs', 'guideback', 'page', 'tools', 'ptitle', 'phealth', 'viewer', 'scrim', 'skip'].forEach(i => { el[i] = document.getElementById(i); });
  el.skip.addEventListener('click', () => el.page.focus());
  el.scrim.addEventListener('click', () => closeDrawer());
  host.addEventListener('click', onAct);
  document.addEventListener('click', onPick, true);   // the search window too, which closes on the same click
  if ('ResizeObserver' in window) new ResizeObserver(() => moveInd()).observe(el.side);
}

/* ---------- the sliding pill behind the current page (8 Dec 2026, "Today refined": the nav moves, it does not blink) ---------- */
let indShown = false;
function moveInd() {
  const ind = el.navind, a = el.nav && el.nav.querySelector('a[aria-current="page"]');
  if (!ind) return;
  if (!a || !a.offsetHeight) { ind.classList.remove('on'); el.navwrap.classList.remove('has-ind'); indShown = false; return; }
  const w = el.navwrap.getBoundingClientRect(), r = a.getBoundingClientRect();
  if (!indShown) ind.classList.add('jump');   // first placement: no slide from the top
  ind.style.setProperty('--y', (r.top - w.top) + 'px');
  ind.style.setProperty('--x', (r.left - w.left) + 'px');
  ind.style.setProperty('--w', r.width + 'px');
  ind.style.setProperty('--h', r.height + 'px');
  ind.classList.add('on'); el.navwrap.classList.add('has-ind');
  if (!indShown) { void ind.offsetWidth; ind.classList.remove('jump'); indShown = true; }
}

/* ---------- chrome that follows the feed ---------- */
function navEnd(id, f) {
  const b = (f && f.badges) || {}, h = (f && f.health) || {};
  const bad = s => s === 'bad' || s === 'warn';
  if (id === 'system' && bad(h.state)) return dot(h.state, 'System: ' + (h.sentence || 'needs a look'));
  if (id === 'system' && bad(b.navidrome)) return dot(b.navidrome, 'Navidrome needs a look');
  return '';
}
// how many things wait on a tab (24 Dec 2026, roadmap 86e): the figure its panel puts in the feed
function waits(t) {
  const m = t.count && ((feedOf() || {}).metrics || {})[t.count];
  return (m && Number(m.value)) || 0;
}

function renderNav() {
  const f = feedOf();
  const row = id => {
    const d = pageDef(id); if (!d) return '';
    const active = cur.page === id;
    const tabs = active ? tabsFor(id) : [];
    // the current page's sections sit under it in the sidebar (wide screens hide the tab row under the title)
    const sub = tabs.length > 1 ? `<div class="subnav" aria-label="${esc(d.title)} sections">${tabs.map((t, i) =>
      `${t.group && t.group !== (tabs[i - 1] || {}).group ? `<div class="grp">${esc(t.group)}</div>` : ''}<a href="${esc(hrefFor(id, i ? t.id : ''))}"${t.id === cur.tab ? ' aria-current="true"' : ''}>${esc(t.title)}${waits(t) ? `<span class="end">${badge(waits(t))}</span>` : ''}</a>`).join('')}</div>` : '';
    return `<a href="${id === 'overview' ? '#/' : '#/' + esc(id)}"${active ? ' aria-current="page"' : ''} title="${esc(d.title)}">${icon(d.icon, 'lg')}<span class="nl">${esc(d.title)}</span><span class="end">${navEnd(id, f)}</span></a>${sub}`;
  };
  const html = navGroups().map(g => `${g.title ? `<div class="grp">${esc(g.title)}</div>` : ''}<nav class="nav" aria-label="${esc(g.title || 'Main')}">${g.pages.map(row).join('')}</nav>`).join('');
  if (el.nav.__h !== html) { el.nav.innerHTML = html; el.nav.__h = html; requestAnimationFrame(moveInd); }
  // Settings sits at the foot of the sidebar, apart from the groups. Its sections aren't listed under it since 24 Dec 2026
  // (roadmap 78c): the page itself is the menu, and every setting is on one of its rows.
  const sn = document.getElementById('setnav');
  if (sn) {
    const sh = `<a href="#/settings" id="setlink"${cur.page === 'settings' ? ' aria-current="page"' : ''}>${icon('settings', 'lg')}<span class="nl">Settings</span></a>`;
    if (sn.__h !== sh) { sn.innerHTML = sh; sn.__h = sh; }
  }
}

function renderChrome() {
  const f = feedOf(), info = store.get('info') || {}, n = f && f.badges ? f.badges.events : 0;
  el.viewer.textContent = info.viewer || '';
  // Redesign: the count appears once, on the bell. The title bar only says something when the feed itself is down.
  // 16 Dec 2026: after an update the open page still runs the old code; say so, with a Reload (newversion.js)
  const up = updatedTo(bootVersion, f && f.sonomill);
  const hh = up ? `<button type="button" class="pill warn" data-act="reload" aria-label="Sonomill ${esc(up)} is installed. Reload this page to use it" title="This page still runs the version it was opened with">${icon('refresh-cw')}Updated to ${esc(up)}. Reload</button>`
    : store.get('feedErr') && !f ? '<span class="pill warn">Status feed not answering</span>' : '';
  if (el.phealth.__h !== hh) { el.phealth.innerHTML = hh; el.phealth.__h = hh; }
  // 8 Dec 2026: one command bar does what Search and Quick actions did (Ctrl K or / opens it anywhere)
  const t = `<button type="button" class="cmdbar" data-act="search" aria-label="Search pages, settings and alerts, or run an action" aria-keyshortcuts="Control+K">${icon('search')}<span class="t">Search, or run an action like “sync now”</span><kbd>Ctrl K</kbd></button>
    <a class="ib" href="#/system/health" aria-label="Alerts, ${n ? n + ' open' : 'none open'}">${icon('bell', 'lg')}${n ? `<span class="cnt">${n > 99 ? '99+' : n}</span>` : ''}</a>
    <button type="button" class="ib h-folder" data-act="folder-menu" aria-label="Global folders" aria-haspopup="menu" aria-expanded="false">${icon('folder')}</button>
    <span class="ctl h-viewer">${icon('monitor')}${esc(info.viewer || '')}</span>
    <button type="button" class="ib h-more" data-act="pagemenu" aria-label="Page options" aria-haspopup="menu" aria-expanded="false">${icon('ellipsis')}</button>`;
  if (el.tools.__h !== t) { el.tools.innerHTML = t; el.tools.__h = t; }
  renderNav();
  renderTabs();
}

// the row under the title. Drawn again when a count changes, but never under an open menu or the keyboard focus
function renderTabs(fresh) {
  const tabs = (pageDef(cur.page) || {}).menu ? [] : tabsFor(cur.page), href = t => hrefFor(cur.page, t.id === tabs[0].id ? '' : t.id);
  const h = tabs.length > 1 ? tabsHtml(tabs, cur.tab, href, waits) : '';
  if (!fresh && (el.tabs.__h === h || menuOpen() || el.tabs.contains(document.activeElement))) return;
  el.tabs.innerHTML = h; el.tabs.__h = h;
  wireTabs(el.tabs, () => sectionItems(tabs, cur.tab, href, waits));
}

/* ---------- drawer ---------- */
function openDrawer() { el.shell.classList.add('nav-open'); const b = host.querySelector('.menubtn'); if (b) b.setAttribute('aria-expanded', 'true'); const a = el.side.querySelector('a[aria-current], a'); if (a) a.focus(); }
function closeDrawer(restore) {
  if (!el.shell || !el.shell.classList.contains('nav-open')) return;
  el.shell.classList.remove('nav-open');
  const b = host.querySelector('.menubtn'); if (b) { b.setAttribute('aria-expanded', 'false'); if (restore) b.focus(); }
}

/* ---------- menus and search ---------- */
// one action call used by Quick actions, the action buttons and the brain table: confirm first when the panel asked for it,
// and answer the server's own 409 "needs_confirm" (plan X4) with the same dialog
export async function runAction(panel, id, { confirm = '', danger = false, body = {} } = {}) {
  const url = `/api/action/${encodeURIComponent(panel)}/${encodeURIComponent(id)}`;
  if (confirm && !await confirmDialog({ message: confirm, danger, confirmLabel: 'Confirm' })) return null;
  try {
    return await post(url, Object.assign({}, body, { confirmed: !!confirm }));
  } catch (err) {
    if (err.status === 409 && err.data && err.data.needs_confirm) {
      if (!await confirmDialog({ message: err.data.needs_confirm, danger, confirmLabel: 'Confirm' })) return null;
      return post(url, Object.assign({}, body, { confirmed: true }));
    }
    throw err;
  }
}

async function quickRun(a) {
  try {
    const res = await runAction(a.panel, a.id, { confirm: a.confirm || '', danger: !!a.danger });
    if (res) toast(res.message || 'Done');
  } catch (err) { toast(err.message || 'Action failed'); }
}
function pageMenu(anchor) {
  const items = [{ label: 'Refresh status & alerts', icon: 'refresh-cw', onClick: () => feedControl && feedControl.refresh() }];
  if (window.matchMedia('(max-width: 767px)').matches) {
    const global = (store.get('info') || {}).global || [];
    if (global.length) items.push({ sep: true }, { header: 'Global folders' }, ...global.map(f => ({ label: f.label, icon: 'folder', onClick: () => { import('./widgets/folderbrowser.js').then(m => m.openBrowser(f.path)); } })));
  }
  openMenu(anchor, items);
}
function identMenu(anchor) {
  const info = store.get('info') || {};
  openMenu(anchor, [{ header: 'Viewing from ' + (info.viewer || 'unknown') }, { label: 'About this dashboard', icon: 'shield', href: '#/settings/access' },
    { label: 'Cover review', icon: 'image', href: '#/library/review' }], { alignLeft: true });
}

function searchIndex() {
  const panels = store.get('panels') || [], out = [];
  navGroups().flatMap(g => g.pages).concat(['settings']).forEach(id => {
    const d = pageDef(id); if (!d) return;
    out.push({ label: d.title, sub: 'Page', href: hrefFor(id, '') });
    tabsFor(id).slice(1).forEach(t => out.push({ label: d.title + ' / ' + t.title, sub: 'Tab', href: hrefFor(id, t.id) }));
  });
  const names = new Set(tabsFor('settings').map(t => t.title));
  Object.entries(SETTINGS_ROWS).forEach(([id, t]) => { if (!names.has(t)) out.push({ label: 'Settings / ' + t, sub: 'Settings', href: '#/settings/menu/' + id }); });
  out.push(...knownSettings());   // 24 Dec 2026 (roadmap 78a): every single setting, by the words people use for it
  panels.forEach(p => { const w = shownAt(p); out.push({ label: p.title || p.id, sub: w.label, href: w.href, key: p.id }); });
  const f = feedOf() || {};
  (f.quick || []).forEach((a, i) => out.push({ label: a.label || a.id, sub: 'Action', act: i, key: a.id + ' ' + (a.panel || '') + ' run do' }));
  (f.events || []).forEach(e => out.push({ label: e.text, sub: 'Alert', href: e.link || '#/events', key: e.source || '' }));
  (f.tasks || []).filter(t => t.state !== 'done').forEach(t => out.push({ label: t.title, sub: 'Task · ' + t.state, href: t.link || '#/tasks', key: t.source || '' }));
  return out;
}
function openSearch() {
  let all = searchIndex(); const quick = (feedOf() || {}).quick || [];
  const m = openModal({ title: 'Go to or run', className: 'cmdk', body: `<div class="inp-wrap">${icon('search')}<input class="inp" id="sq" type="search" placeholder="A page, a setting, or an action like sync now" aria-label="Search pages, settings and alerts, or run an action" autocomplete="off"></div><ul class="lst cmd-res" id="sres"></ul>` });
  const q = m.el.querySelector('#sq'), res = m.el.querySelector('#sres');
  const row = x => x.act != null
    ? `<li><button type="button" class="cmd-row" data-run="${x.act}">${icon('zap')}<span>${esc(x.label)}</span><span class="muted">Run</span></button></li>`
    : `<li><a class="cmd-row${x.setting ? ' set' : ''}" href="${esc(x.href)}" data-panel="${esc(x.panel || '')}"${x.setting ? ` data-find="${esc(JSON.stringify(x.find))}"` : ''}>${icon(x.setting ? 'sliders' : x.sub === 'Alert' ? 'bell' : x.sub === 'Action' ? 'zap' : 'arrow-right')}<span>${esc(x.label)}${x.value ? ` <small>${esc(x.value)}</small>` : ''}</span><span class="muted">${esc(x.sub)}</span></a></li>`;
  const draw = () => {
    const s = q.value.trim();
    // nothing typed: the actions first, then the pages; typed: everything that matches, actions included
    const hits = s ? searchItems(all, s) : all.filter(x => x.sub === 'Action').slice(0, 4).concat(all.filter(x => x.sub === 'Page')).slice(0, 10);
    res.innerHTML = hits.length ? hits.map(row).join('') : '<li class="muted">Nothing matches. Try another word for it, like password or wallpaper.</li>';
  };
  q.addEventListener('input', draw); draw();
  // the values may have changed since the last look, so the list is read again each time the search opens
  loadSettings().then(() => { if (!document.contains(q)) return; all = searchIndex(); if (q.value.trim() && !res.contains(document.activeElement)) draw(); }).catch(() => {});
  m.el.addEventListener('click', e => {
    const r = e.target.closest('[data-run]');
    if (r) { const a = quick[Number(r.dataset.run)]; m.close(); if (a) quickRun(a); return; }
    const a = e.target.closest('a[data-panel]'); if (!a) return;
    pendingScroll = a.dataset.panel; m.close();
    pendingFind = a.dataset.find ? JSON.parse(a.dataset.find) : null;
    if (pendingFind && a.getAttribute('href') === (location.hash || '#/')) goToSetting();   // already on that page: nothing will route
  });
  m.el.addEventListener('keydown', e => {
    const links = Array.from(res.querySelectorAll('a, button')); if (!links.length) return;
    let n = links.indexOf(document.activeElement);
    if (e.key === 'Enter' && document.activeElement === q) { e.preventDefault(); links[0].click(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); links[Math.min(links.length - 1, n + 1)].focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); if (n <= 0) q.focus(); else links[n - 1].focus(); }
  });
}

// scroll to the control a search result named, and mark it for a moment (settingsearch.js)
function goToSetting() {
  const find = pendingFind, my = seq; pendingFind = null;
  if (find) land(el.page, find, () => my === seq);
}

function onAct(e) {
  const to = e.target.closest('a[data-find]');   // a link to one setting, from a row of the Settings menu
  if (to) { pendingFind = JSON.parse(to.dataset.find); if (to.dataset.row) from = { row: to.dataset.row, at: '' }; }
  const b = e.target.closest('[data-act]'); if (!b) return;
  const a = b.dataset.act;
  if (a === 'drawer') openDrawer();
  else if (a === 'search') openSearch();
  else if (a === 'reload') location.reload();
  else if (a === 'pagemenu') pageMenu(b);
  else if (a === 'ident') identMenu(b);
  else if (a === 'folder-menu') {
    const global = (store.get('info') || {}).global || [];
    openMenu(b, [{ header: 'Global folders' }].concat(global.map(f => ({ label: f.label, icon: 'folder', onClick: () => { import('./widgets/folderbrowser.js').then(m => m.openBrowser(f.path)); } }))));
  }
}

/* ---------- routing ---------- */
// each new page or tab rises in, its cards one after another (motion.css; off for reduced motion and in calm mode)
let enterT = 0;
function enter() {
  const p = el.page, h = el.ptitle;
  p.classList.remove('enter'); h.classList.remove('enter');
  void p.offsetWidth;
  p.classList.add('enter'); h.classList.add('enter');
  clearTimeout(enterT);
  enterT = setTimeout(() => { p.classList.remove('enter'); h.classList.remove('enter'); }, 1600);
}
// the way back above a screen: to the setup steps for an hour after Get started opened it (21 Dec 2026), else to the row of the
// Settings menu it was opened from, else, on a settings screen, to the row it belongs to (24 Dec 2026, roadmap 78c)
let from = null;
function renderBack(def, tab, tabs) {
  if (!el.guideback) return;
  const at = def.id + '/' + tab, settings = def.id === 'settings';
  if (from) { if (!from.at) from.at = at; else if (from.at !== at) from = null; }
  let guide = 0;
  try { guide = Number(sessionStorage.getItem('sono.guideBack')) || 0; } catch (x) { guide = 0; }
  const row = (from && from.row) || (settings && (tabs.find(t => t.id === tab) || {}).row) || '';
  const [href, label] = guide && Date.now() - guide < 3600e3 && !(settings && tab === 'setup') ? ['#/settings/setup', 'Back to Get started']
    : row && SETTINGS_ROWS[row] ? ['#/settings/menu/' + row, 'Settings, ' + SETTINGS_ROWS[row]] : ['', ''];
  el.guideback.hidden = !href;
  el.guideback.innerHTML = href ? `<a class="btn sm" href="${href}">${icon('chevron-left')}${esc(label)}</a>` : '';
}
// a picked row of the Settings menu opens at its top, everything else where it was left (spots.js)
let picked = false;
const pageTop = y => topOf(y, fromTop(el.page), parseFloat(getComputedStyle(el.side).top) || 0, isNarrow());
function onPick(e) {
  if (!isPick(e, el.guideback)) return;
  if (e.target.closest('a').getAttribute('href') === location.hash) window.scrollTo(0, pageTop(window.scrollY));   // the open row again: nothing will route
  else picked = true;
}

async function onRoute(r) {
  const panels = store.get('panels') || [];
  const rr = resolve(r.page, r.tab);
  if (rr.page !== r.page || rr.tab !== r.tab) { go(rr.page, rr.tab, true); return; }   // an old address: rewrite it, then route again
  const def = pageDef(r.page);
  if (!def) { go('overview', '', true); return; }
  const tabs = tabsFor(r.page);
  const tab = tabs.length ? (tabs.some(t => t.id === r.tab) ? r.tab : tabs[0].id) : '';
  const y = window.scrollY, fresh = picked; picked = false;
  scrolls.set(spotOf(cur), y);
  const same = cur.page === r.page && cur.tab === tab && (cur.sub || '') !== (r.sub || '');   // another row of the same menu
  cur = { page: r.page, tab, sub: r.sub || '' };
  closeDrawer();
  if (disposer) { try { disposer(); } catch (x) { console.error(x); } disposer = null; }
  const top = def.menu && tab === tabs[0].id;
  const tt = tabs.length > 1 && !top ? (tabs.find(t => t.id === tab) || {}).title : '';
  document.title = (tt ? tt + ' · ' : '') + def.title + ' · Sonomill';
  const title = def.menu && tt ? tt : def.title;
  el.ptitle.textContent = title;
  el.ptitle.classList.toggle('long', title.length > 10);   // a settings screen has no tab row to say which one it is
  renderTabs(true);
  renderChrome();
  renderBack(def, tab, tabs);
  el.page.innerHTML = '';
  if (!same) enter();
  const my = ++seq;
  try {
    const mod = await def.load();
    if (my !== seq) return;
    disposer = mod.mount(el.page, { def, tab, route: r, panels, info: store.get('info') || {} });
  } catch (x) {
    console.error(x);
    el.page.innerHTML = `<div class="errstate"><div><b>This page could not load.</b><br>${esc(x && x.message)}</div><a class="btn sm" href="#/">Open Home</a></div>`;
  }
  const key = spotOf(cur);
  requestAnimationFrame(() => {
    if (pendingScroll) { const c = document.getElementById('card-' + pendingScroll); pendingScroll = ''; if (c) { c.scrollIntoView({ block: 'center' }); const h = c.querySelector('h3'); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); } return; } }
    window.scrollTo(0, fresh ? (same ? pageTop(y) : 0) : scrolls.get(key) || 0);
    goToSetting();
  });
}

document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && el.shell && el.shell.classList.contains('nav-open')) { e.preventDefault(); closeDrawer(true); return; }
  if (e.key === 'Tab' && el.shell && el.shell.classList.contains('nav-open')) trapTab(el.side, e);
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('[data-path]') && !e.target.matches('button') && !e.target.closest('#wb-wrap')) {
    e.preventDefault();
    import('./widgets/folderbrowser.js').then(m => m.openBrowser(e.target.dataset.path));
    return;
  }
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || '') || (document.activeElement && document.activeElement.isContentEditable);
  if (!el.shell || document.querySelector('.modal-wrap') || document.querySelector('#wb-wrap:not([hidden])')) return;
  if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !typing)) { e.preventDefault(); openSearch(); }
});
window.addEventListener('resize', () => { if (!isNarrow()) closeDrawer(); });

/* ---------- click-through: anything carrying data-path opens the folder browser (plan C70) ---------- */
document.addEventListener('click', e => {
  const dp = e.target.closest('[data-path]');
  if (!dp || e.target.closest('#wb-wrap')) return;
  e.preventDefault();
  import('./widgets/folderbrowser.js').then(m => m.openBrowser(dp.dataset.path));
});

/* ---------- action buttons (blocks/actions.js): one document-level handler, one dispatcher (Phase 7) ---------- */
document.addEventListener('click', async e => {
  const btn = e.target.closest('[data-act-id]');
  const card = btn && btn.closest('.card[data-panel]');
  if (!btn || !card || btn.disabled) return;
  btn.disabled = true;
  try {
    const res = await runAction(card.dataset.panel, btn.dataset.actId, { confirm: btn.dataset.confirm || '', danger: btn.dataset.danger === 'true' });
    if (res) { toast(res.message || 'Done'); card.dispatchEvent(new CustomEvent('refresh-card')); }
  } catch (err) { toast(err.message || 'Action failed'); }
  finally { btn.disabled = false; }
});
/* ---------- boot ---------- */
async function boot() {
  applyPrefs();
  try {
    const [info, panels] = await Promise.all([getJSON('/api/info'), getJSON('/api/panels')]);
    store.set('info', info); store.set('panels', panels);
  } catch (e) {
    host.innerHTML = `<div class="app"><div class="shell"><div class="main"><div class="errstate" style="margin:auto;max-width:480px"><div><b>The dashboard server did not answer.</b><br>${esc(e && e.message)}</div><button type="button" class="btn pri" id="retry">Retry</button></div></div></div></div>`;
    document.getElementById('retry').addEventListener('click', boot);
    return;
  }
  buildShell();
  renderChrome();
  const landed = !location.hash || location.hash === '#/' || location.hash === '#';   // opened without a deep link
  if (landed) {
    const home = resolve(ls.get('navdash.ui.home', 'overview'), '');
    if (pageDef(home.page)) history.replaceState(null, '', location.pathname + location.search + hrefFor(home.page, home.tab));
  }
  startRouter(onRoute);
  feedControl = startFeed((d, err) => { if (d) { if (!bootVersion) bootVersion = d.sonomill || ''; store.set('feed', d); store.set('feedErr', null); } else store.set('feedErr', err); renderChrome(); });
  // 14 Dec 2026 (roadmap 29): once per version, a popup when a newer Sonomill is out (updatepopup.js)
  setTimeout(() => import('./updatepopup.js').then(m => m.maybeShowUpdate()).catch(() => {}), 2500);
  // 15 Dec 2026 (roadmap 44c): on a new install the first-run guide (Settings > Get started) opens by itself, but only when the
  // dashboard was opened without a deep link, so a link to another page still lands there. admin_setup.is_new decides "new";
  // a read error counts as "not new", and "I'll do this later", "Don't show this again" or a finished setup stop it for good.
  if (landed) getJSON('/api/panel/setup').then(r => { if (r && r.data && r.data.new_install) go('settings', 'setup', true); }).catch(() => {});
}
boot();
