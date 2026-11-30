// table.js - clean table; below 640 px each row stacks into a card with the column name beside each value (CSS, data-h)
import { esc } from '../util.js';
import { arr, pa, cl, toneMark } from './shared.js';

export default b => {
  const cols = arr(b.cols);
  const head = cols.length ? `<tr>${cols.map(c => `<th scope="col">${esc(c)}</th>`).join('')}</tr>` : '';
  const list = arr(b.rows);
  if (!list.length) return '<div class="empty">Nothing to show yet.</div>';
  const rows = list.map((r, ri) => {
    const rp = b.paths && b.paths[ri];
    return `<tr class="${rp ? 'click' : ''}"${pa(rp)}>${arr(r).map((c, ci) => {
      const o = c && typeof c === 'object' ? c : { v: c };
      return `<td class="${(cl(o.path) + (o.dim ? ' dim' : '')).trim()}" data-h="${esc(cols[ci] || '')}"${o.tone ? ` data-tone="${esc(o.tone)}"` : ''}${pa(o.path)}>${toneMark(o.tone)}${esc(o.v)}</td>`;
    }).join('')}</tr>`;
  }).join('');
  const t = `<div class="tw"><table>${head}${rows}</table></div>`;
  return b.collapse ? `<details class="coll"><summary>${esc(b.title || 'Details')} (${list.length})</summary>${t}</details>` : t;
};
