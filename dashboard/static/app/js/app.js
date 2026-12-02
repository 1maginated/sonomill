// app.js - boot: load /api/info and /api/panels, build the shell, start the router and the feed (plan 11.1)
import { esc } from './util.js';
import { store, ls } from './store.js';
import { getJSON, startFeed, post } from './api.js';
import { start as startRouter, go, hrefFor } from './router.js';
import { navGroups, pageDef, tabsFor, shownAt, resolve, isLab } from './pages.js';
import { icon } from './ui/icon.js';
import { dot, badge } from './ui/pill.js';
import { tabsHtml, wireTabs } from './ui/tabs.js';
import { openMenu } from './ui/menu.js';
import { openModal, trapTab } from './ui/modal.js';
import { confirmDialog } from './ui/confirm.js';
import { toast } from './ui/toast.js';
// the Sonomill mark (design-system/brand/mark-mono.svg): the ink disc is the .logo circle, grooves and label in its text colour
const MARK = '<svg viewBox="0 0 48 48" width="36" height="36" aria-hidden="true"><circle cx="24" cy="24" r="18.4" fill="none" stroke="currentColor" stroke-opacity=".16"/><circle cx="24" cy="24" r="14.3" fill="none" stroke="currentColor" stroke-opacity=".16"/><circle cx="24" cy="24" r="9.2" fill="currentColor"/><circle cx="24" cy="24" r="2.3" fill="var(--ink)"/></svg>';
import { applyPrefs } from './prefs.js';

// Redesign (21 Nov 2026, review item 9): a number badge only where something waits for the owner (To do), and a dot only when a
// page has a real problem (never for normal running work, never for the dashboard's own wiring, which the feed keeps apart).
const host = document.getElementById('app');
let el = {}, cur = { page: 'overview', tab: '' }, disposer = null, seq = 0, pendingScroll = '';
const scrolls = new Map();
let feedControl = null;

const feedOf = () => store.get('feed') || null;
const isNarrow = () => window.matchMedia('(max-width: 1023px)').matches;
const mid = () => window.matchMedia('(min-width: 768px)').matches;

/* ---------- shell ---------- */
function buildShell() {
  host.innerHTML = `<div class="app"><button type="button" class="skip" id="skip">Skip to content</button>
    <div class="shell" id="shell">
      <aside class="side" id="side" aria-label="Sidebar">
        <a class="brand" href="#/" aria-label="Sonomill, Overview"><span class="logo">${MARK}</span><b>sonomill</b></a>
        <div id="nav"></div><div class="spacer"></div>
        <nav class="nav" aria-label="Settings"><a href="#/settings" id="setlink">${icon('settings', 'lg')}<span class="nl">Settings</span></a></nav>
        <button type="button" class="ident" data-act="ident" aria-haspopup="menu" aria-expanded="false"><span class="av">${icon('server', 'lg')}</span>
          <span class="t"><b>Sonomill</b><span id="viewer"></span></span><span class="chev">${icon('chevron-down')}</span></button>
      </aside>
      <div class="scrim" id="scrim"></div>
      <div class="main">
        <header class="head"><button type="button" class="ib menubtn" data-act="drawer" aria-label="Open menu" aria-expanded="false" aria-controls="side">${icon('menu', 'lg')}</button>
          <div class="ttl"><h1 id="ptitle"></h1><span id="phealth"></span></div><div class="tools" id="tools"></div></header>
        <div id="tabs"></div>
        <main class="page" id="page" tabindex="-1" aria-labelledby="ptitle"></main>
      </div></div></div>`;
  ['shell', 'side', 'nav', 'tabs', 'page', 'tools', 'ptitle', 'phealth', 'viewer', 'scrim', 'skip'].forEach(i => { el[i] = document.getElementById(i); });
  el.skip.addEventListener('click', () => el.page.focus());
  el.scrim.addEventListener('click', () => closeDrawer());
  host.addEventListener('click', onAct);
}

/* ---------- chrome that follows the feed ---------- */
function navEnd(id, f) {
  const b = (f && f.badges) || {}, h = (f && f.health) || {};
  const m = f && f.metrics && f.metrics.next_counts && f.metrics.next_counts.value;
  const bad = s => s === 'bad' || s === 'warn';
  if (id === 'todo') return badge(m && m.waiting_you);
  if (id === 'system' && bad(h.state)) return dot(h.state, 'System: ' + (h.sentence || 'needs a look'));
  if (id === 'library' && bad(b.navidrome)) return dot(b.navidrome, 'Navidrome needs a look');
  if (id === 'photos' && bad(b.immich)) return dot(b.immich, 'Immich needs a look');
  return '';
}

function renderNav() {
  const f = feedOf();
  const row = id => {
    const d = pageDef(id); if (!d) return '';
    const active = cur.page === id;
    return `<a href="${id === 'overview' ? '#/' : '#/' + esc(id)}"${active ? ' aria-current="page"' : ''} title="${esc(d.title)}">${icon(d.icon, 'lg')}<span class="nl">${esc(d.title)}</span><span class="end">${navEnd(id, f)}</span></a>`;
  };
  const html = navGroups().map(g => `<div class="grp">${esc(g.title)}</div><nav class="nav" aria-label="${esc(g.title)}">${g.pages.map(row).join('')}</nav>`).join('');
  if (el.nav.__h !== html) { el.nav.innerHTML = html; el.nav.__h = html; }
  const sl = document.getElementById('setlink');
  if (sl) { if (cur.page === 'settings') sl.setAttribute('aria-current', 'page'); else sl.removeAttribute('aria-current'); }
}

function renderChrome() {
  const f = feedOf(), info = store.get('info') || {}, n = f && f.badges ? f.badges.events : 0;
  el.viewer.textContent = info.viewer || '';
  // Redesign: the count appears once, on the bell. The title bar only says something when the feed itself is down.
  const hh = store.get('feedErr') && !f ? '<span class="pill warn">Status feed not answering</span>' : '';
  if (el.phealth.__h !== hh) { el.phealth.innerHTML = hh; el.phealth.__h = hh; }
  const t = `<button type="button" class="ctl h-search" data-act="search" aria-label="Search pages, panels, tasks and alerts">${icon('search')}<span>Search</span></button>
    <button type="button" class="ctl ink h-quick" data-act="quick" aria-haspopup="menu" aria-expanded="false"><span>Quick actions</span><span class="plus">${icon('plus')}</span></button>
    <a class="ib" href="#/system/health" aria-label="Alerts, ${n ? n + ' open' : 'none open'}">${icon('bell', 'lg')}${n ? `<span class="cnt">${n > 99 ? '99+' : n}</span>` : ''}</a>
    <button type="button" class="ib h-folder" data-act="folder-menu" aria-label="Global folders" aria-haspopup="menu" aria-expanded="false">${icon('folder')}</button>
    <span class="ctl h-viewer">${icon('monitor')}${esc(info.viewer || '')}</span>
    <button type="button" class="ib h-more" data-act="pagemenu" aria-label="Page options" aria-haspopup="menu" aria-expanded="false">${icon('ellipsis')}</button>`;
  if (el.tools.__h !== t) { el.tools.innerHTML = t; el.tools.__h = t; }
  renderNav();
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

function quickItems() {
  const q = (feedOf() || {}).quick || [];
  if (!q.length) return [{ header: 'Quick actions' }, { label: 'None available', disabled: true }];
  return [{ header: 'Quick actions' }].concat(q.map(a => ({
    label: a.label || a.id,
    icon: a.icon,
    onClick: async () => {
      try {
        const res = await runAction(a.panel, a.id, { confirm: a.confirm || '', danger: !!a.danger });
        if (res) toast(res.message || 'Done');
      } catch (err) { toast(err.message || 'Action failed'); }
    },
  })));
}
function pageMenu(anchor) {
  const items = [{ label: 'Refresh status & alerts', icon: 'refresh-cw', onClick: () => feedControl && feedControl.refresh() }];
  if (isNarrow()) {
    items.push({ sep: true });
    if (mid()) items.push({ label: 'Search', icon: 'search', onClick: openSearch });
    items.push({ label: 'Quick actions', icon: 'plus', onClick: () => openMenu(anchor, quickItems()) });
  }
  items.push({ sep: true }, { label: 'Classic dashboard', icon: 'external-link', href: '/legacy' });
  openMenu(anchor, items);
}
function identMenu(anchor) {
  const info = store.get('info') || {};
  openMenu(anchor, [{ header: 'Viewing from ' + (info.viewer || 'unknown') }, { label: 'Access & devices', icon: 'shield', href: '#/settings/access' },
    { label: 'Classic dashboard', icon: 'external-link', href: '/legacy' }, { label: 'Cover review page', icon: 'image', href: '/review' }], { alignLeft: true });
}

function searchIndex() {
  const panels = store.get('panels') || [], out = [];
  navGroups().flatMap(g => g.pages).concat(['settings']).forEach(id => {
    const d = pageDef(id); if (!d) return;
    out.push({ label: d.title, sub: 'Page', href: hrefFor(id, '') });
    tabsFor(id).slice(1).forEach(t => out.push({ label: d.title + ' / ' + t.title, sub: 'Tab', href: hrefFor(id, t.id) }));
  });
  panels.forEach(p => { const w = shownAt(p); out.push({ label: p.title || p.id, sub: isLab(p) ? 'Lab' : w.label, href: w.href, key: p.id }); });
  const f = feedOf() || {};
  (f.events || []).forEach(e => out.push({ label: e.text, sub: 'Alert', href: e.link || '#/events', key: e.source || '' }));
  (f.tasks || []).filter(t => t.state !== 'done').forEach(t => out.push({ label: t.title, sub: 'Task · ' + t.state, href: t.link || '#/tasks', key: t.source || '' }));
  return out;
}
function openSearch() {
  const all = searchIndex();
  const m = openModal({ title: 'Search', body: `<div class="inp-wrap">${icon('search')}<input class="inp" id="sq" type="search" placeholder="Page, panel, task or alert" aria-label="Search pages, panels, tasks and alerts" autocomplete="off"></div><ul class="lst" id="sres" style="margin-top:12px"></ul>` });
  const q = m.el.querySelector('#sq'), res = m.el.querySelector('#sres');
  const draw = () => {
    const s = q.value.trim().toLowerCase();
    const hits = (s ? all.filter(x => (x.label + ' ' + (x.key || '')).toLowerCase().includes(s)) : all.filter(x => x.sub === 'Page')).slice(0, 8);
    res.innerHTML = hits.length ? hits.map(x => `<li><a href="${esc(x.href)}" data-panel="${esc(x.panel || '')}" style="display:flex;width:100%;gap:8px;justify-content:space-between"><span>${esc(x.label)}</span><span class="muted">${esc(x.sub)}</span></a></li>`).join('') : '<li class="muted">Nothing matches.</li>';
  };
  q.addEventListener('input', draw); draw();
  m.el.addEventListener('click', e => { const a = e.target.closest('a[data-panel]'); if (a) { pendingScroll = a.dataset.panel; m.close(); } });
  m.el.addEventListener('keydown', e => {
    const links = Array.from(res.querySelectorAll('a')); if (!links.length) return;
    let n = links.indexOf(document.activeElement);
    if (e.key === 'Enter' && document.activeElement === q) { e.preventDefault(); links[0].click(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); links[Math.min(links.length - 1, n + 1)].focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); if (n <= 0) q.focus(); else links[n - 1].focus(); }
  });
}

function onAct(e) {
  const b = e.target.closest('[data-act]'); if (!b) return;
  const a = b.dataset.act;
  if (a === 'drawer') openDrawer();
  else if (a === 'search') openSearch();
  else if (a === 'quick') openMenu(b, quickItems());
  else if (a === 'pagemenu') pageMenu(b);
  else if (a === 'ident') identMenu(b);
  else if (a === 'folder-menu') {
    const global = (store.get('info') || {}).global || [];
    openMenu(b, [{ header: 'Global folders' }].concat(global.map(f => ({ label: f.label, icon: 'folder', onClick: () => { import('./widgets/folderbrowser.js').then(m => m.openBrowser(f.path)); } }))));
  }
}

/* ---------- routing ---------- */
async function onRoute(r) {
  const panels = store.get('panels') || [];
  const rr = resolve(r.page, r.tab);
  if (rr.page !== r.page || rr.tab !== r.tab) { go(rr.page, rr.tab, true); return; }   // an old address: rewrite it, then route again
  const def = pageDef(r.page);
  if (!def) { go('overview', '', true); return; }
  const tabs = tabsFor(r.page);
  const tab = tabs.length ? (tabs.some(t => t.id === r.tab) ? r.tab : tabs[0].id) : '';
  scrolls.set(cur.page + '/' + cur.tab, window.scrollY);
  cur = { page: r.page, tab };
  closeDrawer();
  if (disposer) { try { disposer(); } catch (x) { console.error(x); } disposer = null; }
  const tt = tabs.length > 1 ? (tabs.find(t => t.id === tab) || {}).title : '';
  document.title = (tt ? tt + ' · ' : '') + def.title + ' · Sonomill';
  el.ptitle.textContent = def.title;
  el.tabs.innerHTML = tabsHtml(tabs, tab, t => hrefFor(r.page, t.id === tabs[0].id ? '' : t.id));
  wireTabs(el.tabs);
  renderChrome();
  el.page.innerHTML = '';
  const my = ++seq;
  try {
    const mod = await def.load();
    if (my !== seq) return;
    disposer = mod.mount(el.page, { def, tab, route: r, panels, info: store.get('info') || {} });
  } catch (x) {
    console.error(x);
    el.page.innerHTML = `<div class="errstate"><div><b>This page could not load.</b><br>${esc(x && x.message)}</div><a class="btn sm" href="/legacy">Classic dashboard</a></div>`;
  }
  const key = cur.page + '/' + cur.tab;
  requestAnimationFrame(() => {
    if (pendingScroll) { const c = document.getElementById('card-' + pendingScroll); pendingScroll = ''; if (c) { c.scrollIntoView({ block: 'center' }); const h = c.querySelector('h3'); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); } return; } }
    window.scrollTo(0, scrolls.get(key) || 0);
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
  // phone link: #agtok=... is captured here, before the router sees the hash (it would take it for a page name); the token is stored, then removed from the address
  const tm = /agtok=([^&]+)/.exec(location.hash);
  if (tm) { try { ls.set('navdash.agtok', decodeURIComponent(tm[1])); } catch (e) { /* ignore */ } history.replaceState(null, '', location.pathname + location.search + '#/'); }
  applyPrefs();
  try {
    const [info, panels] = await Promise.all([getJSON('/api/info'), getJSON('/api/panels')]);
    store.set('info', info); store.set('panels', panels);
  } catch (e) {
    host.innerHTML = `<div class="app"><div class="shell"><div class="main"><div class="errstate" style="margin:auto;max-width:480px"><div><b>The dashboard server did not answer.</b><br>${esc(e && e.message)}</div><button type="button" class="btn pri" id="retry">Retry</button><a class="btn" href="/legacy">Classic dashboard</a></div></div></div></div>`;
    document.getElementById('retry').addEventListener('click', boot);
    return;
  }
  buildShell();
  renderChrome();
  if (!location.hash || location.hash === '#/' || location.hash === '#') {
    const home = resolve(ls.get('navdash.ui.home', 'overview'), '');
    if (pageDef(home.page)) history.replaceState(null, '', location.pathname + location.search + hrefFor(home.page, home.tab));
  }
  startRouter(onRoute);
  feedControl = startFeed((d, err) => { if (d) { store.set('feed', d); store.set('feedErr', null); } else store.set('feedErr', err); renderChrome(); });
}
boot();
