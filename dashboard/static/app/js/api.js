// api.js - fetch helper (adds X-Dash on writes) and the one polling scheduler (plan 13.5)
export async function getJSON(url) {
  const r = await fetch(url, { cache: 'no-store' });
  let d = null;
  try { d = await r.json(); } catch (e) { /* non-JSON body */ }
  if (!r.ok) { const e = new Error((d && d.error) || ('HTTP ' + r.status)); e.status = r.status; e.data = d; throw e; }
  return d;
}

export async function post(url, body) {
  const r = await fetch(url, { method: 'POST', headers: { 'X-Dash': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  let d = null;
  try { d = await r.json(); } catch (e) { /* ignore */ }
  if (!r.ok) { const e = new Error((d && (d.error || d.needs_confirm || d.message)) || ('HTTP ' + r.status)); e.status = r.status; e.data = d; throw e; }
  return d;
}

// watch(el, fn, everySec, opts): runs fn now and every max(10, everySec) s, but only while `el` is on screen,
// the tab is visible and (optionally) the card is not collapsed. stop() releases everything (used when a page unmounts).
export function watch(el, fn, everySec = 30, opts = {}) {
  const period = Math.max(10, everySec || 30) * 1000;
  let timer = 0, visible = false, stopped = false, running = false, again = false;
  const skip = opts.skip || (() => false);
  async function tick() {
    clearTimeout(timer);
    if (stopped) return;
    if (visible && !document.hidden && !skip()) {
      if (running) { again = true; return; }          // asked while a load is in flight (a second filter pick): run once more when it ends, never drop it
      running = true;
      try {
        do { again = false; try { await fn(); } catch (e) { /* the caller shows its own error state */ } } while (again && !stopped);
      } finally { running = false; }
    }
    if (!stopped) timer = setTimeout(tick, period);
  }
  const io = ('IntersectionObserver' in window) ? new IntersectionObserver(entries => {
    const v = entries.some(e => e.isIntersecting);
    const was = visible;
    visible = v;
    if (v && !was) tick();
  }, { rootMargin: '160px' }) : null;
  if (io) io.observe(el); else { visible = true; tick(); }
  const onVis = () => { if (!document.hidden && visible) tick(); };
  document.addEventListener('visibilitychange', onVis);
  return {
    refresh() { return tick(); },
    stop() { stopped = true; clearTimeout(timer); if (io) io.disconnect(); document.removeEventListener('visibilitychange', onVis); },
  };
}

// the feed: one call every 15 s while the tab is visible (plan 13.2)
export function startFeed(cb) {
  let timer = 0, active = null, stopped = false;
  async function run() {
    clearTimeout(timer);
    if (active) return active;
    if (stopped) return;
    let next = 15000;
    active = (async () => {
      if (!document.hidden) {
        try {
          const d = await getJSON('/api/feed');
          cb(d, null);
          if (d && d.refreshing) next = 3000;   // 21 Nov 2026: the server answered from cache and is refreshing; ask again soon
        } catch (e) { cb(null, e); next = 5000; }
      }
    })();
    try { await active; } finally {
      active = null;
      if (!stopped) timer = setTimeout(run, next);
    }
  }
  const onVis = () => { if (!document.hidden) run(); };
  document.addEventListener('visibilitychange', onVis);
  run();
  return {
    refresh: run,
    stop() { stopped = true; clearTimeout(timer); document.removeEventListener('visibilitychange', onVis); },
  };
}
