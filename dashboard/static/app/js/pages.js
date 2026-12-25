// pages.js - the page registry. Dashboard redesign, 21 Nov 2026: seven fixed pages, each hand-built. Panels no longer create pages,
// tabs or cards; they are data sources that the pages read. A panel that names no page this app knows is drawn nowhere and
// is listed only in Settings > Data sources (18 Dec 2026: the Project page and its Lab, the owner's workbench, were removed).
// Old addresses (#/events, #/server/..., #/navidrome, #/workbench/... and so on) still work: ALIASES sends them to their new home.
// `load` imports the page module lazily so the first paint needs only the shell. A page module exports mount(root, ctx) -> dispose().
export const PAGES = {
  // 14 Dec 2026: the To do tab (the owner's own backlog) was removed; Home is one page again. #/todo lands on Home (ALIASES).
  overview: { title: 'Home', icon: 'layout-dashboard', load: () => import('./pages/overview.js') },
  listening: { title: 'Listening', icon: 'headphones', load: () => import('./pages/listening.js') },
  // 24 Dec 2026 (roadmap 86d, owner's pick): eleven tabs in one flat list became three headed groups, ordered by what people come
  // for. `group` is the heading above a tab, and `count` the feed figure drawn beside it when something waits.
  library: {
    title: 'Library', icon: 'disc-3', load: () => import('./pages/library.js'),
    tabs: [{ id: 'tagging', title: 'Overview' },
      { id: 'review', title: 'Cover review', group: 'To check', count: 'covers_to_review' }, { id: 'health', title: 'File check', group: 'To check' }, { id: 'recognise', title: 'Recognise', group: 'To check' }, { id: 'talk', title: 'Talk', group: 'To check' },
      { id: 'follow', title: 'Following', group: 'Add and make' }, { id: 'playlist', title: 'Playlist box', group: 'Add and make' }, { id: 'tags', title: 'Activity tags', group: 'Add and make' },
      { id: 'covers', title: 'Covers', group: 'Tidy up' }, { id: 'names', title: 'Tidy names', group: 'Tidy up' }],
  },
  system: {
    title: 'System', icon: 'server', load: () => import('./pages/system.js'),
    tabs: [{ id: 'health', title: 'Health' }, { id: 'machines', title: 'Machines' }, { id: 'navidrome', title: 'Navidrome' }, { id: 'jobs', title: 'Jobs' }, { id: 'backups', title: 'Backups' },
      { id: 'logs', title: 'Logs' }, { id: 'ask', title: 'Ask' }],
  },
  listeners: {
    title: 'Listeners', icon: 'users', load: () => import('./pages/listeners.js'),
    tabs: [{ id: 'people', title: 'People' }, { id: 'requests', title: 'Requests', count: 'requests_waiting' }, { id: 'add', title: 'Add someone' }, { id: 'collections', title: 'Collections' }],
  },
  settings: {
    title: 'Settings', icon: 'settings', load: () => import('./pages/settings.js'),
    // 24 Dec 2026 (roadmap 78c, owner's yes): the menu of 15 rows in five groups (pages/settingsmenu.js) is the Settings page. The
    // screens it opens keep their addresses, but no longer show as a row of tabs (`menu`). `row` is the menu row a screen goes back
    // to when it was opened some other way: SCREEN_ROW in sonomill/settings/menu.py, tests/test_settings_menu.py keeps them the same.
    menu: true,
    tabs: [{ id: 'menu', title: 'Settings' },
      { id: 'setup', title: 'Get started', row: 'system' }, { id: 'sources', title: 'Music sources', row: 'sources' }, { id: 'config', title: 'Appearance', row: 'appearance' }, { id: 'server', title: 'Server config', row: 'system' },
      { id: 'covers', title: 'Covers', row: 'covers' }, { id: 'worker', title: 'Worker', row: 'ai' }, { id: 'schedule', title: 'Schedule', row: 'system' },
      { id: 'storage', title: 'Storage and backups', row: 'storage' }, { id: 'lyrics', title: 'Lyrics', row: 'lyrics' }, { id: 'library', title: 'Library', row: 'library' }, { id: 'mixes', title: 'Mixes and Discovery', row: 'mixes' }, { id: 'listeningtest', title: 'Blind listening test', row: 'mixes' }, { id: 'connect', title: 'Connections', row: 'connections' },
      { id: 'people', title: 'People', row: 'people' }, { id: 'security', title: 'Sign-in and security', row: 'security' },
      { id: 'alerts', title: 'Alerts', row: 'notifications' }, { id: 'keys', title: 'Services and keys', row: 'services' }, { id: 'updates', title: 'Updates', row: 'system' },
      { id: 'startup', title: 'Startup', row: 'system' }, { id: 'navidrome', title: 'Navidrome', row: 'navidrome' }, { id: 'models', title: 'AI models', row: 'ai' },
      { id: 'access', title: 'About this dashboard', row: 'system' }, { id: 'modules', title: 'Data sources', row: 'system' }],
  },
};

export const GROUPS = [
  // 25 Nov 2026 (owner, UI-01 brief question 1): Listening sits in the main group, right under Overview.
  // 8 Dec 2026 ("Today refined"): fewer, plainer groups. The first group has no heading; Settings stays at the foot of the sidebar.
  { id: 'home', title: '', pages: ['overview', 'listening'] },
  { id: 'music', title: 'Music', pages: ['library'] },
  { id: 'people', title: 'People', pages: ['listeners'] },
  { id: 'server', title: 'Server', pages: ['system'] },
];

// old page/tab -> new page/tab. A tab of '*' keeps whatever tab was asked for.
const ALIASES = {
  events: { live: ['system', 'health'], history: ['system', 'health'], logs: ['system', 'logs'], '': ['system', 'health'] },
  tasks: { '': ['system', 'jobs'] },
  server: { '': ['system', 'machines'] },
  navidrome: { '': ['system', 'navidrome'], listening: ['listening', ''] },
  library: { navidrome: ['system', 'navidrome'] },   // 24 Dec 2026 (roadmap 86d): the other Library tabs keep their addresses
  covers: { '': ['library', 'covers'] },
  immich: { '': ['overview', ''] },   // 14 Dec 2026: the Photos page was removed (roadmap item 35); old links open Today
  photos: { '': ['overview', ''] },
  workbench: { '': ['overview', ''] },   // 18 Dec 2026: the Project page (Lab) was removed; old links open Home
  todo: { '': ['overview', ''] },
  listeners: { access: ['settings', 'security'] },   // 24 Dec 2026 (roadmap 78d): Listeners > Access became two Settings screens
  settings: { all: ['settings', ''], bridge: ['settings', 'navidrome'] },   // 24 Dec 2026 (roadmap 78c): All settings became the menu itself; 78g: the plugin's page became Navidrome's
  setup: { '': ['settings', 'setup'] },   // 15 Dec 2026 (roadmap 44c): the admin's first-run guide is Settings > Get started
  next: { '': ['overview', ''] },
  project: { prompt: ['system', 'ask'], '': ['overview', ''] },   // 7 Dec 2026: the prompt box became System > Ask; 18 Dec 2026: the Project page was removed
};

// the canonical page and tab for any address, old or new
export function resolve(page, tab) {
  const a = ALIASES[page];
  if (a) {
    const hit = a[tab] || a[''];
    if (hit && !(PAGES[page] && a[tab] === undefined)) return { page: hit[0], tab: hit[1] };
  }
  return { page, tab };
}

export const titleize = s => String(s || '').replace(/[-_]+/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
export const pageDef = id => (PAGES[id] ? { id, ...PAGES[id] } : null);
// 30 Nov 2026 (admin split): opened through the listener page (/sonomill/admin/), the page sets globalThis.SONO_ADMIN and the
// owner-only pages and tabs are left out (the server refuses their data anyway).
const SA = globalThis.SONO_ADMIN;
if (SA) {
  for (const p of SA.hidePages || []) {
    if (p === 'todo') continue;   // older proxies still name the To do page, removed 14 Dec 2026
    delete PAGES[p];
  }
  for (const [p, t] of Object.entries(SA.hideTabs || {})) if (PAGES[p] && PAGES[p].tabs) PAGES[p].tabs = PAGES[p].tabs.filter(x => !t.includes(x.id));
}
export const navGroups = () => GROUPS.map(g => ({ ...g, pages: g.pages.filter(p => PAGES[p]) })).filter(g => g.pages.length);
// the 15 rows' names, for the way back from a screen (sonomill/settings/menu.py GROUPS)
export const SETTINGS_ROWS = { sources: 'Music sources', people: 'People', connections: 'Connections', library: 'Library', covers: 'Covers', lyrics: 'Lyrics', mixes: 'Mixes and Discovery',
  notifications: 'Notifications', appearance: 'Appearance', security: 'Sign-in and security', storage: 'Storage and backups', ai: 'AI and Worker', system: 'System', navidrome: 'Navidrome', services: 'Services and keys' };
export const tabsFor = id => ((PAGES[id] && PAGES[id].tabs) || []).slice();

// unplaced panels: any panel that names no page this app knows (they show only in Settings > Data sources)
const KNOWN = new Set(['tasks', 'listening', 'library', 'covers', 'navidrome', 'server', 'events', 'overview', 'listeners', 'settings', 'system']);
export const isUnplaced = p => !!p && (!p.page || !KNOWN.has(p.page));

// where a data source is shown, for Settings > Data sources and search
const SHOWN = {
  covers: ['#/library/covers', 'Library, Covers'],
  cover_review_ai: ['#/library/review', 'Library, Cover review'], cover_settings: ['#/settings/covers', 'Settings, Covers'], exposure: ['#/settings/connect', 'Settings, Connections'], two_step: ['#/settings/security', 'Settings, Sign-in and security'],
  serverhealth: ['#/', 'Today; System'], history: ['#/system/machines', 'System, Machines'],
  server_storage: ['#/system/machines', 'System, Machines'],
  navidrome: ['#/system/navidrome', 'System, Navidrome'], tasks: ['#/system/jobs', 'System, Jobs'],
  server_power: ['#/system/machines', 'System, Machines'], pipeline: ['#/library', 'Library, Overview'], listening_now: ['#/listening', 'Listening'], activity: ['#/library/tags', 'Library, Activity tags'],
  listening: ['#/listening', 'Listening'], brain_slate: ['#/listening', 'Listening'], laptop: ['#/system/machines', 'System, Machines'],
  laptop_power: ['#/system/machines', 'System, Machines'], listeners: ['#/listeners', 'Listeners'], nd_people: ['#/listeners', 'Listeners'],
  schedule: ['#/settings/schedule', 'Settings, Schedule'],
  alert_settings: ['#/settings/alerts', 'Settings, Alerts'],
  updates: ['#/settings/updates', 'Settings, Updates'],
  startup: ['#/settings/startup', 'Settings, Startup'],
  bridge: ['#/settings/navidrome', 'Settings, Navidrome'],
  navidrome_settings: ['#/settings/navidrome', 'Settings, Navidrome'], nd_plugins: ['#/settings/navidrome', 'Settings, Navidrome'],
  setup: ['#/settings/setup', 'Settings, Get started'],
  settings_menu: ['#/settings', 'Settings'],
  music_sources: ['#/settings/sources', 'Settings, Music sources'],
  nd_radio: ['#/settings/sources', 'Settings, Music sources'],
  nd_shares: ['#/settings/people', 'Settings, People'],
  nd_library: ['#/settings/library', 'Settings, Library'],
  mix_settings: ['#/settings/mixes', 'Settings, Mixes and Discovery'],
  listening_test: ['#/settings/listeningtest', 'Settings, Blind listening test'],
  storage_settings: ['#/settings/storage', 'Settings, Storage and backups'],
  model_presets: ['#/settings/models', 'Settings, AI models'],
  sound_data: ['#/settings/models', 'Settings, AI models'],
};
export function shownAt(p) {
  if (SHOWN[p.id]) return { href: SHOWN[p.id][0], label: SHOWN[p.id][1] };
  if (isUnplaced(p)) return { href: '#/settings/modules', label: 'Not on a page' };
  const { page: pg, tab: tb } = resolve(p.page, p.tab || '');
  const d = pageDef(pg), t = d && tb && tabsFor(pg).find(x => x.id === tb);
  return { href: (pg === 'overview' && !tb) ? '#/' : '#/' + pg + (tb ? '/' + tb : ''), label: (d ? d.title : titleize(pg)) + (t ? ', ' + t.title : '') };
}
export const panelHref = p => shownAt(p).href;
