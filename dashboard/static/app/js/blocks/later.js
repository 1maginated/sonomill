// later.js - blocks whose real interface arrives in a later phase (plan 11.3), plus the brain-playlist table (Phase 7: its buttons use the dispatcher).
import { esc } from '../util.js';
import { arr } from './shared.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { post } from '../api.js';
import { confirmDialog, promptDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';

const note = (title, text, extra = '') =>
  `<div class="empty later">${icon('monitor', 'lg')}<div><b>${esc(title)}</b><br>${esc(text)}<div class="acts"><a class="btn sm" href="/legacy">Open the classic dashboard</a>${extra}</div></div></div>`;

const NAMES = { agent: 'Prompt box', camera: 'Security camera', covreview: 'Cover review' };

// agent, camera, covreview and the generic {type:'widget', name} block
export const widget = b => {
  const name = b.name || b.type;
  if (name === 'covreview' || name === 'camera' || name === 'agent') return `<div data-widget="${name}"></div>`;   // mounted once by blocks/hydrate.js (Phase 8b, 8c)
  const extra = '';
  return note(NAMES[name] || 'Interactive module', 'This runs in the classic dashboard until Phase 8.', extra);
};

// playlist brain: the table is shown, with the Keep / Drop / Rename buttons fully wired up
export const brainlists = b => {
  const lists = arr(b.lists);
  const bt = (act, key, label, danger = false, name = '') => `<button type="button" class="btn sm" data-brain-act="${esc(act)}" data-key="${esc(key)}" data-name="${esc(name)}"${danger ? ' data-danger="true"' : ''}>${danger ? icon('triangle-alert') : ''}${esc(label)}</button>`;

  const rows = lists.map(l => `<tr><td data-h="#">${esc(l.rank || '')}</td><td data-h="Playlist"><b>${esc(l.name)}</b>${l.pinned ? ' <span class="pill">kept</span>' : ''}${l.locked ? ' <i>(your name)</i>' : ''}<br><small class="muted">${esc(l.kind)} · ${esc(l.songs)} songs</small></td><td data-h="Why">${esc(l.why)}<br><small class="muted">${esc(l.outcome || '')}</small></td>
    <td data-h="Actions"><div style="display:flex;gap:4px;flex-wrap:wrap;">${l.pinned ? bt('unkeep', l.key, 'Unkeep') : bt('keep', l.key, 'Keep')}${bt('drop', l.key, 'Drop', true)}${bt('rename', l.key, 'Rename', false, l.name)}</div></td>
  </tr>`).join('');

  const frozen = b.frozen ? `<div class="txt" style="margin-bottom:12px">${statusPill('warn', 'Brain is frozen')}</div>` : '';
  const absent = arr(b.kept_absent).length ? `<div class="txt" style="margin-top:12px">Kept, but not on today's slate: ${arr(b.kept_absent).map(x => esc(x.name) + ' ' + bt('unkeep', x.key, 'Unkeep')).join('; ')}</div>` : '';
  const dropped = arr(b.dropped).length ? `<div class="txt" style="margin-top:12px">Dropped until the date shown: ${arr(b.dropped).map(x => esc(x.name) + ' until ' + esc(x.until) + ' ' + bt('undrop', x.key, 'Undrop')).join('; ')}</div>` : '';

  const table = lists.length ? `<div class="tw"><table><tr><th scope="col">#</th><th scope="col">Playlist</th><th scope="col">Why / how it did</th><th scope="col">Actions</th></tr>${rows}</table></div>` : '<div class="empty">No playlists on today\'s slate.</div>';

  return frozen + table + absent + dropped;
};

document.addEventListener('click', async e => {
  const b = e.target.closest('[data-brain-act]');
  if (!b) return;
  const card = b.closest('.card[data-panel="brain_slate"]');
  if (!card) return;
  const act = b.dataset.brainAct;
  const key = b.dataset.key;
  const name = b.dataset.name;

  const body = { key, confirmed: true };
  if (act === 'drop') {
    if (!await confirmDialog({ message: 'Drop this playlist idea? The brain will not propose it again for 14 days.', danger: true, confirmLabel: 'Drop' })) return;
  } else if (act === 'rename') {
    const newName = await promptDialog({ title: 'Rename Playlist', message: 'Name for this playlist (3 to 34 characters; leave empty to let the brain name it again):', defaultValue: name, confirmLabel: 'Rename' });
    if (newName === null) return;
    body.name = newName;
  }

  b.disabled = true;
  try {
    const res = await post('/api/action/brain_slate/' + encodeURIComponent(act), body);
    toast(res.message || 'Done');
    card.dispatchEvent(new CustomEvent('refresh-card'));
  } catch (err) {
    if (err.status === 409 && err.data && err.data.needs_confirm) {
      if (await confirmDialog({ message: err.data.needs_confirm, danger: b.dataset.danger === 'true', confirmLabel: 'Confirm' })) {
        try {
          const res2 = await post('/api/action/brain_slate/' + encodeURIComponent(act), body);
          toast(res2.message || 'Done');
          card.dispatchEvent(new CustomEvent('refresh-card'));
        } catch (e2) { toast(e2.message || 'Action failed'); }
      }
    } else {
      toast(err.message || 'Failed');
    }
  } finally {
    b.disabled = false;
  }
});
