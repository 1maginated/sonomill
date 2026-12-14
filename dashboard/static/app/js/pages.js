// pages.js - the page registry. Dashboard redesign, 21 Nov 2026: seven fixed pages, each hand-built. Panels no longer create pages,
// tabs or cards; they are data sources that the pages read. The one exception is Project > Lab, where trial panels (PAGE =
// "workbench", or no page at all) are still drawn as raw cards until the owner promotes one into a designed section.
// Old addresses (#/events, #/server/..., #/navidrome, #/workbench/... and so on) still work: ALIASES sends them to their new home.
// `load` imports the page module lazily so the first paint needs only the shell. A page module exports mount(root, ctx) -> dispose().
export const PAGES = {
  // 8 Dec 2026 (owner pick "Today refined"): Today and To do are one Home page with two tabs. #/todo still works (ALIASES).
  overview: {
    title: 'Home', icon: 'layout-dashboard', load: () => import('./pages/overview.js'),
    tabs: [{ id: 'today', title: 'Today' }, { id: 'todo', title: 'To do' }],
  },
  listening: { title: 'Listening', icon: 'headphones', load: () => import('./pages/listening.js') },
  library: {
    title: 'Library', icon: 'disc-3', load: () => import('./pages/library.js'),
    tabs: [{ id: 'tagging', title: 'Tagging' }, { id: 'covers', title: 'Covers' }, { id: 'review', title: 'Cover review' }, { id: 'navidrome', title: 'Navidrome' }, { id: 'talk', title: 'Talk' }, { id: 'playlist', title: 'Playlist box' }, { id: 'tags', title: 'Activity tags' }],
  },
  photos: { title: 'Photos', icon: 'image', load: () => import('./pages/photos.js') },
  system: {
    title: 'System', icon: 'server', load: () => import('./pages/system.js'),
    tabs: [{ id: 'health', title: 'Health' }, { id: 'ask', title: 'Ask' }, { id: 'jobs', title: 'Jobs' }, { id: 'machines', title: 'Machines' }, { id: 'backups', title: 'Backups' },
      { id: 'logs', title: 'Logs' }, { id: 'camera', title: 'Camera' }],
  },
  project: {
    title: 'Project', icon: 'layers', load: () => import('./pages/project.js'),
    tabs: [{ id: 'git', title: 'Git' }, { id: 'lab', title: 'Lab' }, { id: 'map', title: 'Map' }],
  },
  listeners: {
    title: 'Listeners', icon: 'users', load: () => import('./pages/listeners.js'),
    tabs: [{ id: 'people', title: 'People' }, { id: 'requests', title: 'Requests' }, { id: 'add', title: 'Add someone' }, { id: 'access', title: 'Access' }],
  },
  settings: {
    title: 'Settings', icon: 'settings', load: () => import('./pages/settings.js'),
    // 9 Dec 2026 (owner: "some settings are hidden, I had to search for covers"): the first tab is an index of every setting,
    // wherever it lives, so nothing is reachable only through the command bar.
    tabs: [{ id: 'all', title: 'All settings' }, { id: 'config', title: 'Appearance' }, { id: 'server', title: 'Server config' }, { id: 'covers', title: 'Covers' }, { id: 'worker', title: 'Worker' }, { id: 'lyrics', title: 'Lyrics' }, { id: 'connect', title: 'Connections' }, { id: 'keys', title: 'Services & keys' }, { id: 'access', title: 'Access & devices' }, { id: 'modules', title: 'Data sources' }],
  },
};

export const GROUPS = [
  // 25 Nov 2026 (owner, UI-01 brief question 1): Listening sits in the main group, right under Overview.
  // 8 Dec 2026 ("Today refined"): fewer, plainer groups. The first group has no heading; Settings stays at the foot of the sidebar.
  { id: 'home', title: '', pages: ['overview', 'listening'] },
  { id: 'music', title: 'Music', pages: ['library', 'photos'] },
  { id: 'people', title: 'People', pages: ['listeners'] },
  { id: 'server', title: 'Server', pages: ['system', 'project'] },
];

// old page/tab -> new page/tab. A tab of '*' keeps whatever tab was asked for.
const ALIASES = {
  events: { live: ['system', 'health'], history: ['system', 'health'], logs: ['system', 'logs'], '': ['system', 'health'] },
  tasks: { '': ['system', 'jobs'] },
  server: { camera: ['system', 'camera'], '': ['system', 'machines'] },
  navidrome: { '': ['library', 'navidrome'], listening: ['listening', ''] },
  covers: { '': ['library', 'covers'] },
  immich: { '': ['photos', ''] },
  workbench: { '': ['project', 'lab'] },
  todo: { '': ['overview', 'todo'] },
  next: { '': ['overview', 'todo'] },
  project: { next: ['overview', 'todo'], models: ['project', 'lab'], prompt: ['system', 'ask'] },   // 7 Dec 2026: the prompt box became System > Ask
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
    if (p === 'todo') { PAGES.overview.tabs = PAGES.overview.tabs.filter(x => x.id !== 'todo'); continue; }   // older proxies still name the old page
    delete PAGES[p];
  }
  for (const [p, t] of Object.entries(SA.hideTabs || {})) if (PAGES[p] && PAGES[p].tabs) PAGES[p].tabs = PAGES[p].tabs.filter(x => !t.includes(x.id));
}
export const navGroups = () => GROUPS.map(g => ({ ...g, pages: g.pages.filter(p => PAGES[p]) })).filter(g => g.pages.length);
export const tabsFor = id => ((PAGES[id] && PAGES[id].tabs) || []).slice();

// Lab panels: trial panels (PAGE "workbench" or "lab") and any panel that names no page this app knows
const KNOWN = new Set(['tasks', 'listening', 'library', 'covers', 'navidrome', 'immich', 'server', 'project', 'events', 'overview', 'listeners', 'settings']);
export const isLab = p => !!p && (p.page === 'workbench' || p.page === 'lab' || !p.page || !KNOWN.has(p.page));

// where a data source is shown, for Settings > Data sources and search
const SHOWN = {
  next: ['#/overview/todo', 'Home, To do'], overview: ['#/project/map', 'Project, Map'], review: ['#/library/covers', 'Library, Covers'], covers: ['#/library/covers', 'Library, Covers'],
  cover_review_ai: ['#/library/review', 'Library, Cover review'], cover_settings: ['#/settings/covers', 'Settings, Covers'], exposure: ['#/settings/connect', 'Settings, Connections'],
  serverhealth: ['#/', 'Today; System'], history: ['#/system/machines', 'System, Machines'],
  server_storage: ['#/system/machines', 'System, Machines'], camera: ['#/system/camera', 'System, Camera'], git_sync: ['#/project/git', 'Project, Git'],
  immich: ['#/photos', 'Photos'], navidrome: ['#/library/navidrome', 'Library, Navidrome'], tasks: ['#/system/jobs', 'System, Jobs'],
  server_power: ['#/system/machines', 'System, Machines'], pipeline: ['#/library', 'Library, Tagging'], listening_now: ['#/listening', 'Listening'], activity: ['#/library/tags', 'Library, Activity tags'],
  listening: ['#/listening', 'Listening'], brain_slate: ['#/listening', 'Listening'], laptop: ['#/system/machines', 'System, Machines'],
  laptop_power: ['#/system/machines', 'System, Machines'], listeners: ['#/listeners', 'Listeners'],
};
export function shownAt(p) {
  if (SHOWN[p.id]) return { href: SHOWN[p.id][0], label: SHOWN[p.id][1] };
  return { href: '#/project/lab', label: 'Project, Lab' };
}
export const panelHref = p => shownAt(p).href;
