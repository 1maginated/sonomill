// tabs.js - the segmented control under the page title (plan 5.2, 11.5, 14.2). Tabs are links, so the tab is part of the URL.
// One row that scrolls sideways inside its own track; the active tab scrolls into view; arrow keys move between tabs.
import { esc } from '../util.js';

let ro = null;

export function tabsHtml(tabs, active, hrefFor, label = 'Page sections') {
  if (!tabs || !tabs.length) return '';
  return `<div class="tabs"><div class="seg" role="tablist" aria-label="${esc(label)}">${tabs.map(t =>
    `<a role="tab" id="tab-${esc(t.id)}" href="${esc(hrefFor(t))}" aria-selected="${t.id === active}" tabindex="${t.id === active ? 0 : -1}">${esc(t.title)}</a>`).join('')}</div></div>`;
}

export function wireTabs(root) {
  if (ro) { ro.disconnect(); ro = null; }
  const seg = root.querySelector('.seg');
  if (!seg) return;
  const fit = () => seg.classList.toggle('fits', seg.scrollWidth <= seg.clientWidth + 1);
  fit();
  const cur = seg.querySelector('[aria-selected="true"]');
  if (cur && cur.scrollIntoView) cur.scrollIntoView({ inline: 'center', block: 'nearest' });
  if ('ResizeObserver' in window) { ro = new ResizeObserver(fit); ro.observe(seg); }
  seg.addEventListener('keydown', e => {
    const all = Array.from(seg.querySelectorAll('[role="tab"]'));
    let n = all.indexOf(document.activeElement);
    if (n < 0) return;
    if (e.key === 'ArrowRight') n = (n + 1) % all.length;
    else if (e.key === 'ArrowLeft') n = (n - 1 + all.length) % all.length;
    else if (e.key === 'Home') n = 0;
    else if (e.key === 'End') n = all.length - 1;
    else return;
    e.preventDefault();
    all[n].focus();
    all[n].click();     // activating a tab changes the hash, which the router picks up
  });
}
