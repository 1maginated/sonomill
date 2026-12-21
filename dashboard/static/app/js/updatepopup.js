// updatepopup.js - once per version, tell the admin that a newer Sonomill is out (14 Dec 2026, roadmap 29). Reads the updates
// panel (panels\updates.py, which never contacts GitHub itself), so opening the dashboard costs no network call. "Later" and
// closing both count as seen; the version is kept in localStorage (navdash.update.seen), so the next version asks again.
// The same news stays on System > Health and Settings > Updates.
import { esc } from './util.js';
import { getJSON } from './api.js';
import { ls } from './store.js';
import { openModal } from './ui/modal.js';
import { go } from './router.js';

const SEEN = 'navdash.update.seen';

export async function maybeShowUpdate() {
  // 15 Dec 2026 (roadmap 44c): wait while the first-run guide is open (pages/setupguide.js sets this), then ask as usual
  if (document.body.dataset.setupGuide) { setTimeout(maybeShowUpdate, 5000); return; }
  let d;
  try { d = (await getJSON('/api/panel/updates')).data; } catch { return; }
  if (!d || !d.newer || !d.latest) return;
  // 15 Dec 2026 (Beta channel): a Beta the updater installs by itself in the window needs no popup; Settings > Updates still lists it
  if (d.auto && d.latest.prerelease) return;
  // 15 Dec 2026: nothing to announce while Install now is queued or running (Settings > Updates shows its progress)
  if (d.updater && d.updater.progress && d.updater.progress.state) return;
  const v = d.latest.version;
  if (ls.get(SEEN, '') === v) return;
  ls.set(SEEN, v);
  openModal({
    title: `Sonomill ${v} is out`,
    body: `<p>You have ${esc(d.installed)}.${d.latest.prerelease ? ' This is a Beta version, for testing.' : ''} The release page says what changed and how to update.</p>`,
    actions: [
      { label: 'Later', value: 'later' },
      { label: 'Update settings', value: 'settings' },
      { label: "See what's new", primary: true, onClick: close => { window.open(d.latest.url, '_blank', 'noopener,noreferrer'); close('open'); } },
    ],
    onClose: v2 => { if (v2 === 'settings') go('settings', 'updates'); },
  });
}
