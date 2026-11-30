// modal.js - dialog on a dimmed scrim (plan 4.8, 11.5): focus trap, Esc, scrim click, focus returns to the opener.
// On phones the CSS turns it into a bottom sheet with a grab handle. `body` is trusted HTML: callers escape their own text.
import { esc } from '../util.js';

let seq = 0;
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';

export function trapTab(container, e) {
  if (e.key !== 'Tab') return;
  const f = Array.from(container.querySelectorAll(FOCUSABLE)).filter(x => x.offsetParent !== null || x === document.activeElement);
  if (!f.length) { e.preventDefault(); return; }
  const first = f[0], last = f[f.length - 1];
  if (e.shiftKey && (document.activeElement === first || !container.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (document.activeElement === last || !container.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
}

// actions: [{label, primary, danger, value, onClick(close)}]; onClose(value) fires once, whichever way the dialog ends
export function openModal({ title = '', body = '', actions = [], onClose, className = '' } = {}) {
  const opener = document.activeElement;
  const id = 'dlg' + (++seq);
  const wrap = document.createElement('div');
  wrap.className = 'modal-wrap';
  wrap.innerHTML = `<div class="modal ${esc(className)}" role="dialog" aria-modal="true" aria-labelledby="${id}t" tabindex="-1"><span class="grab"></span><h2 id="${id}t">${esc(title)}</h2><div class="mbody">${body}</div><div class="macts"></div></div>`;
  const box = wrap.firstChild, acts = wrap.querySelector('.macts');
  let done = false;
  const app = document.getElementById('app');
  if (app) app.inert = true;

  function close(value) {
    if (done) return;
    done = true;
    document.removeEventListener('keydown', onKey, true);
    wrap.remove();
    if (app) app.inert = false;
    if (opener && document.contains(opener)) opener.focus();
    if (onClose) onClose(value);
  }
  const onKey = e => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(undefined); }
    else trapTab(box, e);
  };
  actions.forEach(a => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn' + (a.primary ? ' pri' : '');
    b.innerHTML = (a.danger ? '<svg class="i" aria-hidden="true"><use href="/app/icons.svg#triangle-alert"></use></svg>' : '') + esc(a.label);
    b.addEventListener('click', () => { if (a.onClick) a.onClick(close); else close(a.value); });
    acts.appendChild(b);
  });
  if (!actions.length) acts.remove();
  wrap.addEventListener('pointerdown', e => { if (e.target === wrap) close(undefined); });
  document.addEventListener('keydown', onKey, true);
  document.body.appendChild(wrap);
  const first = box.querySelector('input, .macts .btn.pri, .macts .btn') || box;
  first.focus();
  return { el: box, close };
}
