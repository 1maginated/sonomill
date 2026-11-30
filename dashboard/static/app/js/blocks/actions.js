// actions.js - standard action buttons mapping to the generic dispatcher.
import { esc } from '../util.js';
import { arr } from './shared.js';
import { icon } from '../ui/icon.js';

export default b => {
  const items = arr(b.items).map(i => {
    const icn = i.icon ? icon(i.icon) : (i.danger ? icon('triangle-alert') : '');
    const btnClass = 'btn' + (i.danger ? ' pri' : '');
    let aria = i.toggle ? ` aria-pressed="${!!i.state}"` : '';
    let data = ` data-act-id="${esc(i.id)}"`;
    if (i.confirm) data += ` data-confirm="${esc(i.confirm)}"`;
    if (i.danger) data += ` data-danger="true"`;
    return `<button type="button" class="${btnClass}"${data}${aria}>${icn}${esc(i.label)}</button>`;
  }).join('');

  return `<div class="acts acts-blk" style="display:flex;gap:var(--s2);flex-wrap:wrap;">${items}</div>`;
};
