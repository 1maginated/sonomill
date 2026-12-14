// util.js - the one escape helper (plan X12), small DOM and format helpers, copy with a no-secure-context fallback (13.5)
export const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const $ = (sel, root = document) => root.querySelector(sel);
// 13 Dec 2026 (roadmap item 23, bug 3a): /legacy, the classic dashboard, only works on the dashboard itself. Through the
// listener page's Admin tab the proxy refuses it and the address lands on Navidrome, so there the link says Navidrome.
export const classicLink = () => (globalThis.SONO_ADMIN
  ? { label: 'Navidrome', href: '/', text: 'Open Navidrome' }
  : { label: 'Classic dashboard', href: '/legacy', text: 'Open the classic dashboard' });
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export function copyText(text) {
  // navigator.clipboard needs a secure context; the tailnet address is plain HTTP, so keep the textarea fallback.
  const fallback = () => {
    const ta = document.createElement('textarea');
    ta.value = text; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  };
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).then(() => true, () => fallback());
  }
  return Promise.resolve(fallback());
}

export const clock = ts => ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '';
export function age(sec) {
  if (sec == null || isNaN(sec)) return '';
  sec = Math.max(0, Math.round(sec));
  if (sec < 60) return sec + ' s';
  if (sec < 3600) return Math.round(sec / 60) + ' min';
  if (sec < 86400) return Math.round(sec / 3600) + ' h';
  return Math.round(sec / 86400) + ' d';
}

// normalise the many status words panels use into the six states of the status grammar (plan 4.3)
export function level(s) {
  s = String(s == null ? '' : s).toLowerCase();
  if (['ok', 'good', 'up', 'green', 'fine', 'done'].includes(s)) return 'ok';
  if (['warn', 'warning', 'stale', 'amber', 'low', 'attention'].includes(s)) return 'warn';
  if (['bad', 'down', 'fail', 'failed', 'error', 'red', 'crit', 'critical'].includes(s)) return 'bad';
  if (['run', 'running', 'busy', 'working', 'active'].includes(s)) return 'run';
  if (['off', 'idle', 'unknown', 'dim', 'stopped', ''].includes(s)) return 'off';
  return 'info';
}
