// util.js - the one escape helper (plan X12), small DOM and format helpers, copy with a no-secure-context fallback (13.5)
export const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// help text from the server marks commands with `backticks`: escaped first, then drawn as <code>
export const codeText = s => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>');
export const $ = (sel, root = document) => root.querySelector(sel);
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

// 21 Dec 2026: a date and time as "2026-12-19 14:06" in this browser's time zone, from Unix seconds (a number or digits) or
// an ISO string; '' when it can't be read. File check showed the scan time as raw seconds ("Last scan: 1797646766").
export function stamp(at) {
  if (at === null || at === undefined || at === '') return '';
  const n = typeof at === 'number' ? at : (/^\d+(\.\d+)?$/.test(String(at)) ? Number(at) : NaN);
  const d = Number.isFinite(n) ? new Date(n * 1000) : new Date(String(at));
  if (Number.isNaN(d.getTime())) return '';
  const p = v => String(v).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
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
