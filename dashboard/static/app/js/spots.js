// spots.js - where a page is scrolled to when it opens (24 Dec 2026, Milique: rows picked low in the Settings menu opened out of
// sight). Going back, or a link back, finds a page where it was left. A row of the Settings menu that was picked opens at its top.
const MENU = '#/settings/menu/';

// the Settings menu and each of its rows count as pages of their own
export const spotOf = c => c.page + '/' + c.tab + (c.sub ? '/' + c.sub : '');

// was this click a plain one on a link to a row of the menu: in the menu itself, in the search window or anywhere else?
// `back` is the box with the link back to the row, which isn't a pick
export function isPick(e, back) {
  const a = e.target.closest && e.target.closest('a[href]');
  return !!a && a.getAttribute('href').startsWith(MENU) && !e.button && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && !(back && back.contains(a));
}

// the top of a picked row, coming from a page scrolled to y. A wide screen keeps the title and the menu where they are and moves
// only as far as the menu's own top (page: where the content starts, stick: where the menu stops under the window's edge)
export const topOf = (y, page, stick, narrow) => (narrow ? 0 : Math.min(y, Math.max(0, page - stick)));

// how far an element is from the top of the document. offsetTop, because a page that is still rising in (enter() in app.js) would answer
// getBoundingClientRect with where it is just now
export function fromTop(el) {
  let top = 0;
  for (let e = el; e; e = e.offsetParent) top += e.offsetTop;
  return top;
}

// how far to move a scrolled box so that one row of it is in sight, with about a row's worth of room
export function nudge(box, row, room = 56) {
  if (row.top - room < box.top) return row.top - room - box.top;
  if (row.bottom + room > box.bottom) return row.bottom + room - box.bottom;
  return 0;
}
