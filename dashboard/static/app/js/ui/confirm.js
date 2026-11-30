// confirm.js - confirmation dialog (plan X4). Resolves true only on the primary button. Danger buttons carry the ! icon.
import { esc } from '../util.js';
import { openModal } from './modal.js';

export function confirmDialog({ title = 'Are you sure?', message = '', confirmLabel = 'Confirm', cancelLabel = 'Cancel', danger = false } = {}) {
  return new Promise(resolve => {
    openModal({
      title,
      body: message ? `<p>${esc(message)}</p>` : '',
      actions: [{ label: cancelLabel, value: false }, { label: confirmLabel, primary: true, danger, value: true }],
      onClose: v => resolve(v === true),
    });
  });
}

export function promptDialog({ title = 'Enter value', message = '', defaultValue = '', confirmLabel = 'OK', cancelLabel = 'Cancel' } = {}) {
  return new Promise(resolve => {
    const m = openModal({
      title,
      body: (message ? `<p style="margin-bottom:12px">${esc(message)}</p>` : '') + `<input type="text" class="inp" id="prompt-inp" value="${esc(defaultValue)}" style="width:100%">`,
      actions: [{ label: cancelLabel, value: null }, { label: confirmLabel, primary: true, value: 'confirm' }],
      onClose: v => {
        if (v === 'confirm') {
          const inp = m.el.querySelector('#prompt-inp');
          resolve(inp ? inp.value : null);
        } else {
          resolve(null);
        }
      },
    });
    const inp = m.el.querySelector('#prompt-inp');
    if (inp) {
      inp.focus();
      inp.select();
      inp.addEventListener('keydown', e => {
        if (e.key === 'Enter') {
          e.preventDefault();
          m.close('confirm');
        }
      });
    }
  });
}
