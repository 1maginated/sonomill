// toast.js - one ink pill at the bottom centre, 3 s (plan 4.8). role=status so screen readers hear it.
let el = null, timer = 0;

export function toast(msg, ms = 3000) {
  if (!el) {
    el = document.createElement('div');
    el.className = 'toast';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    el.hidden = true;
    document.body.appendChild(el);
  }
  el.textContent = String(msg == null ? '' : msg);
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { el.hidden = true; }, ms);
}
