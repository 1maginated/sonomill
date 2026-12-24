// tabs.js - the segmented control under the page title (plan 5.2, 11.5, 14.2). Tabs are links, so the tab is part of the URL.
// One row that scrolls sideways inside its own track; the active tab scrolls into view; arrow keys move between tabs.
// 24 Dec 2026 (roadmap 86e): a page whose tabs have headings (Library) shows one button instead, named after the open tab. It opens
// the menu with every tab under its heading, so nothing has to be found by scrolling sideways.
import { esc } from '../util.js';
import { icon } from './icon.js';
import { badge } from './pill.js';
import { openMenu } from './menu.js';

let ro = null;

// waits(t): how many things wait on that tab (0 when nothing does)
export function tabsHtml(tabs, active, hrefFor, waits = () => 0, label = 'Page sections') {
  if (!tabs || !tabs.length) return '';
  if (tabs.some(t => t.group)) {
    const here = tabs.find(t => t.id === active) || tabs[0];
    const other = tabs.reduce((n, t) => n + (t.id === here.id ? 0 : waits(t)), 0);
    return `<button type="button" class="btn secbtn" aria-haspopup="menu" aria-expanded="false" aria-label="${esc(`${here.title}, open another section${other ? `, ${other} waiting` : ''}`)}">${esc(here.title)}${icon('chevron-down')}${badge(other)}</button>`;
  }
  return `<div class="tabs"><div class="seg" role="tablist" aria-label="${esc(label)}">${tabs.map(t =>
    `<a role="tab" id="tab-${esc(t.id)}" href="${esc(hrefFor(t))}" aria-selected="${t.id === active}" tabindex="${t.id === active ? 0 : -1}">${esc(t.title)}${badge(waits(t))}</a>`).join('')}</div></div>`;
}

// the menu behind the button: the tabs in order, each group under a line and its heading, its pages stepped in
export const sectionItems = (tabs, active, hrefFor, waits = () => 0) => tabs.flatMap((t, i) => [
  ...(t.group && t.group !== (tabs[i - 1] || {}).group ? [...(i ? [{ sep: true }] : []), { header: t.group }] : []),
  { label: t.title, href: hrefFor(t), current: t.id === active, inset: !!t.group, small: waits(t) ? waits(t) + ' waiting' : '' }]);

export function wireTabs(root, items) {
  if (ro) { ro.disconnect(); ro = null; }
  const pick = root.querySelector('.secbtn');
  if (pick) pick.addEventListener('click', () => openMenu(pick, items(), { alignLeft: true }));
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
