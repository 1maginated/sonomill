// menu.js - small dark popover (plan 4.8). Items: {label, icon, href, onClick, small, disabled, current, inset} | {sep:true} | {header:'text'}.
// Esc, outside click, scroll and resize close it; arrow keys move; focus goes back to the anchor unless opts.keepFocus.
import { esc } from '../util.js';
import { icon } from './icon.js';

let cur = null;

export function closeMenu(restore = true) {
  if (!cur) return;
  const { el, anchor, off, keep } = cur;
  cur = null;
  off();
  el.remove();
  if (anchor) anchor.setAttribute('aria-expanded', 'false');
  if (restore && !keep && anchor && document.contains(anchor)) anchor.focus();
}

export function openMenu(anchor, items, opts = {}) {
  closeMenu(false);
  const el = document.createElement('div');
  el.className = 'menu';
  el.setAttribute('role', 'menu');
  el.innerHTML = items.map((it, i) => {
    if (it.sep) return '<div class="msep" role="separator"></div>';
    if (it.header) return `<div class="mh" role="presentation">${esc(it.header)}</div>`;
    const tag = it.href ? 'a' : 'button';
    const attrs = it.href ? `href="${esc(it.href)}"` : 'type="button"';
    return `<${tag} class="mi${it.inset ? ' in' : ''}" role="menuitem" data-i="${i}" ${attrs}${it.disabled ? ' aria-disabled="true" tabindex="-1"' : ''}${it.current ? ' aria-current="page"' : ''}>${it.icon ? icon(it.icon) : ''}<span>${esc(it.label)}</span>${it.small ? `<small>${esc(it.small)}</small>` : ''}</${tag}>`;
  }).join('');
  document.body.appendChild(el);

  // position: below the anchor, right edges aligned, flipped above when there is no room
  const r = anchor.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight, vw = window.innerWidth, vh = window.innerHeight;
  let left = opts.alignLeft ? r.left : r.right - w;
  left = Math.max(8, Math.min(left, vw - w - 8));
  // no room for all of it on either side: the side with more room, and the rest scrolls inside the menu
  const below = vh - 8 - (r.bottom + 6), above = r.top - 6 - 8, up = h > below && above > below, room = Math.max(120, up ? above : below);
  if (h > room) el.style.maxHeight = room + 'px';
  const top = up ? r.top - 6 - Math.min(h, room) : r.bottom + 6;
  el.style.left = left + 'px';
  el.style.top = Math.max(8, Math.min(top, vh - 8 - Math.min(h, room))) + 'px';
  anchor.setAttribute('aria-expanded', 'true');

  const live = () => Array.from(el.querySelectorAll('.mi:not([aria-disabled="true"])'));
  const onDown = e => { if (!el.contains(e.target) && !anchor.contains(e.target)) closeMenu(false); };
  const onKey = e => {
    if (e.key === 'Escape') { e.preventDefault(); closeMenu(true); return; }
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Tab'].includes(e.key)) return;
    const l = live();
    if (!l.length) return;
    if (e.key === 'Tab') { closeMenu(false); return; }
    if (!el.contains(document.activeElement) && !opts.keepFocus) return;
    e.preventDefault();
    let n = l.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') n = n < 0 ? 0 : (n + 1) % l.length;
    else if (e.key === 'ArrowUp') n = n <= 0 ? l.length - 1 : n - 1;
    else if (e.key === 'Home') n = 0; else n = l.length - 1;
    l[n].focus();
  };
  const onClick = e => {
    const b = e.target.closest('.mi');
    if (!b || b.getAttribute('aria-disabled') === 'true') return;
    const it = items[Number(b.dataset.i)];
    closeMenu(!!(it && it.onClick));
    if (it && it.onClick) it.onClick(e);
  };
  const close = () => closeMenu(false);
  const onScroll = e => { if (!el.contains(e.target)) closeMenu(false); };   // scrolling inside the menu itself must not close it
  document.addEventListener('pointerdown', onDown, true);
  document.addEventListener('keydown', onKey, true);
  el.addEventListener('click', onClick);
  window.addEventListener('resize', close);
  window.addEventListener('scroll', onScroll, true);
  const off = () => {
    document.removeEventListener('pointerdown', onDown, true);
    document.removeEventListener('keydown', onKey, true);
    window.removeEventListener('resize', close);
    window.removeEventListener('scroll', onScroll, true);
  };
  cur = { el, anchor, off, keep: !!opts.keepFocus };
  if (!opts.keepFocus) { const f = live()[0]; if (f) f.focus(); }
  return { el, close: () => closeMenu(false), focusFirst: () => { const f = live()[0]; if (f) f.focus(); } };
}

export const menuOpen = () => !!cur;
