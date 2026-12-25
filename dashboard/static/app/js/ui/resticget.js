// resticget.js - "Get it" for restic, the program the backups run (25 Dec 2026, roadmap 71). One button on three pages: Get started,
// System > Backups and Settings > Storage and backups. Nothing is downloaded before the press and the question after it.
// The download runs on the server (sonomill/ops/resticget.py through panels/storage_settings.py); this follows it to its end.
import { esc } from '../util.js';
import { post } from '../api.js';
import { confirmDialog } from './confirm.js';

// r: resticget.status(). What is missing, and what a press would download, from where and how big it is.
export const resticWords = r => (r && r.can_get
  ? `Backups are made by restic, a separate free program that isn't on this computer yet. Get it downloads restic ${esc(r.version)} (${esc(r.mb)} MB)
      from <a href="${esc(r.project)}" target="_blank" rel="noopener noreferrer">the restic project on GitHub</a> into Sonomill's own folder.`
  : 'Backups are made by restic, a separate free program that isn\'t on this computer yet. Install it with your system\'s package manager (the package is called <code>restic</code>), then open this page again.');

export const resticButton = (r, cls = '') => (r && r.can_get ? `<button type="button" class="btn pri${cls}" data-get-restic>Get it</button>` : '');

// a whole notice, for the two pages that have no step around it
export const resticNotice = r => `<div class="rg-need"><p><b>One program is missing.</b> ${resticWords(r)}</p>
    ${r && r.can_get ? `<div class="cs-actions">${resticButton(r)}</div>` : ''}<p class="rg-msg" data-restic-msg role="status" hidden></p></div>`;

// the press: asks, starts, follows. say(text) shows a problem. -> true once restic is there.
export async function getRestic(btn, say) {
  let body = {};
  btn.disabled = true;
  say('');
  try {
    for (;;) {
      try {
        const r = await post('/api/action/storage_settings/get_restic', body);
        if (!r.running) return true;
        if (!btn.isConnected) return false;              // the page was left; the server carries on by itself
        const p = (r.restic || {}).percent || 0;
        btn.textContent = p < 100 ? `Getting it\u2026 ${p}%` : 'Checking it\u2026';
        body = { follow: true };
      } catch (e) {
        const q = e.status === 409 && e.data && e.data.needs_confirm;
        if (!q || body.confirmed) throw e;
        if (!await confirmDialog({ title: 'Get restic?', message: q, confirmLabel: 'Download' })) return false;
        btn.textContent = 'Getting it\u2026';
        body = { confirmed: true };
      }
    }
  } catch (e) {
    say(e.message || 'restic was not downloaded.');
    return false;
  } finally {
    btn.disabled = false;
    btn.textContent = 'Get it';
  }
}
