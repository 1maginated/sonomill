// pages.js - the page registry. Dashboard redesign, 21 Nov 2026: seven fixed pages, each hand-built. Panels no longer create pages,
// tabs or cards; they are data sources that the pages read. The one exception is Project > Lab, where trial panels (PAGE =
// "workbench", or no page at all) are still drawn as raw cards until the owner promotes one into a designed section.
// Old addresses (#/events, #/server/..., #/navidrome, #/workbench/... and so on) still work: ALIASES sends them to their new home.
// `load` imports the page module lazily so the first paint needs only the shell. A page module exports mount(root, ctx) -> dispose().
export const PAGES = {
  overview: { title: 'Today', icon: 'layout-dashboard', load: () => import('./pages/overview.js') },
  todo: { title: 'To do', icon: 'list-checks', load: () => import('./pages/todo.js') },
  listening: { title: 'Listening', icon: 'headphones', load: () => import('./pages/listening.js') },
  library: {
    title: 'Library', icon: 'disc-3', load: () => import('./pages/library.js'),
    tabs: [{ id: 'tagging', title: 'Tagging' }, { id: 'covers', title: 'Covers' }, { id: 'navidrome', title: 'Navidrome' }, { id: 'talk', title: 'Talk' }],
  },
  photos: { title: 'Photos', icon: 'image', load: () => import('./pages/photos.js') },
  system: {
    title: 'System', icon: 'server', load: () => import('./pages/system.js'),
    tabs: [{ id: 'health', title: 'Health' }, { id: 'jobs', title: 'Jobs' }, { id: 'machines', title: 'Machines' }, { id: 'backups', title: 'Backups' },
      { id: 'logs', title: 'Logs' }, { id: 'camera', title: 'Camera' }],
  },
  project: {
    title: 'Project', icon: 'layers', load: () => import('./pages/project.js'),
    tabs: [{ id: 'prompt', title: 'Prompt box' }, { id: 'git', title: 'Git' }, { id: 'lab', title: 'Lab' }, { id: 'map', title: 'Map' }],
  },
  listeners: {
    title: 'Listeners', icon: 'users', load: () => import('./pages/listeners.js'),
    tabs: [{ id: 'people', title: 'People' }, { id: 'add', title: 'Add someone' }, { id: 'access', title: 'Access' }],
  },
  settings: {
    title: 'Settings', icon: 'settings', load: () => import('./pages/settings.js'),
    tabs: [{ id: 'config', title: 'Appearance' }, { id: 'access', title: 'Access & devices' }, { id: 'modules', title: 'Data sources' }],
  },
};

export const GROUPS = [
  // 25 Nov 2026 (owner, UI-01 brief question 1): Listening sits in the main group, right under Overview.
  { id: 'today', title: 'Today', pages: ['overview', 'listening', 'todo'] },
  { id: 'music', title: 'Music', pages: ['library', 'photos'] },
  { id: 'system', title: 'System', pages: ['system', 'listeners', 'project'] },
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
  next: { '': ['todo', ''] },
  project: { next: ['todo', ''], models: ['project', 'lab'] },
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
export const navGroups = () => GROUPS;
export const tabsFor = id => ((PAGES[id] && PAGES[id].tabs) || []).slice();

// Lab panels: trial panels (PAGE "workbench" or "lab") and any panel that names no page this app knows
const KNOWN = new Set(['tasks', 'listening', 'library', 'covers', 'navidrome', 'immich', 'server', 'project', 'events', 'overview', 'listeners']);
export const isLab = p => !!p && (p.page === 'workbench' || p.page === 'lab' || !p.page || !KNOWN.has(p.page));

// where a data source is shown, for Settings > Data sources and search
const SHOWN = {
  next: ['#/todo', 'To do'], overview: ['#/project/map', 'Project, Map'], review: ['#/library/covers', 'Library, Covers'], covers: ['#/library/covers', 'Library, Covers'],
  serverhealth: ['#/', 'Today; System'], history: ['#/system/machines', 'System, Machines'], agent: ['#/project/prompt', 'Project, Prompt box'],
  server_storage: ['#/system/machines', 'System, Machines'], camera: ['#/system/camera', 'System, Camera'], git_sync: ['#/project/git', 'Project, Git'],
  immich: ['#/photos', 'Photos'], navidrome: ['#/library/navidrome', 'Library, Navidrome'], tasks: ['#/system/jobs', 'System, Jobs'],
  server_power: ['#/system/machines', 'System, Machines'], pipeline: ['#/library', 'Library, Tagging'], listening_now: ['#/listening', 'Listening'],
  listening: ['#/listening', 'Listening'], brain_slate: ['#/listening', 'Listening'], laptop: ['#/system/machines', 'System, Machines'],
  laptop_power: ['#/system/machines', 'System, Machines'], listeners: ['#/listeners', 'Listeners'],
};
export function shownAt(p) {
  if (SHOWN[p.id]) return { href: SHOWN[p.id][0], label: SHOWN[p.id][1] };
  return { href: '#/project/lab', label: 'Project, Lab' };
}
export const panelHref = p => shownAt(p).href;
