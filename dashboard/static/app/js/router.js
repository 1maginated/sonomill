// router.js - hash router (#/page/tab), plan D8. Anything that does not start with #/ is the Overview.
// Only the page and tab (and in Settings the menu row, `sub`) are in the hash; other state stays in the page (the hash shows in history and copied links).
export function parse(hash = location.hash) {
  const m = /^#\/([^?]*)/.exec(hash || '');
  const parts = (m ? m[1] : '').split('/').filter(Boolean).map(s => { try { return decodeURIComponent(s); } catch (e) { return s; } });
  return { page: parts[0] || 'overview', tab: parts[1] || '', sub: parts[2] || '' };
}

// Home (overview) keeps the bare #/ for its first tab; its other tabs are #/overview/<tab>.
export const hrefFor = (page, tab) => (!page || (page === 'overview' && !tab)) ? '#/' : '#/' + page + (tab ? '/' + tab : '');

let handler = null, navs = 0;

export function start(fn) {
  handler = fn;
  const run = () => { navs++; handler({ ...parse(), navs }); };
  window.addEventListener('hashchange', run);
  run();
}

export function go(page, tab, replace = false) {
  const h = hrefFor(page, tab);
  if (replace) { history.replaceState(null, '', location.pathname + location.search + h); handler && handler({ ...parse(h), navs: ++navs }); }
  else location.hash = h;
}
