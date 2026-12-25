// storagesettings.js - Settings > Storage and backups (14 Dec 2026, roadmap item 41c). Where music, Sonomill's data and
// the backups live with their free space (read only), the storage guard's levels (users.json "storage_guard") and what the
// backup keeps (config.json "backup"). Data and actions: panels/storage_settings.py (save asks first). The backup's time
// is the "backup" job in Settings > Schedule; its location and password are in Services and keys.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { resticNotice, getRestic } from '../ui/resticget.js';
import { section, bodyOf, waiting, tickWaits, unavailable } from '../ui/sections.js';

const URL_ACT = a => '/api/action/storage_settings/' + a;
const DAYS = [['mon', 'Monday'], ['tue', 'Tuesday'], ['wed', 'Wednesday'], ['thu', 'Thursday'], ['fri', 'Friday'], ['sat', 'Saturday'], ['sun', 'Sunday']];
const AREAS = [['library', 'Music drive'], ['data', "Sonomill's data drive"]];
const LEVELS = [['warn', 'Show a warning below'], ['stop', 'Hold jobs that write there below'], ['resume', 'Let them run again above']];
const KEEP = [['daily', 'Daily', 1, 60], ['weekly', 'Weekly', 0, 52], ['monthly', 'Monthly', 0, 60]];
const gb = v => (v == null ? 'unknown' : `${Number(v).toLocaleString()} GB free`);

function foldersHtml(list) {
  return `<ul class="st-folders">${list.map(f => `<li>
      <b>${esc(f.name)}</b>
      <span class="num st-path">${esc(f.path)}</span>
      <span class="muted">${f.offsite ? 'set in Services and keys' : esc(gb(f.free_gb))}</span></li>`).join('')}</ul>
    <p class="sx-foot">Sonomill never moves files by itself. To move the music folder, change it in <a href="#/settings/server">Server config</a>
      and in Navidrome's own settings together (INSTALL.md shows how). Choose where backups go under Backups. The backup password
      is in <a href="#/settings/keys">Services and keys</a>.</p>`;
}

// 22 Dec 2026 (from the fresh-install test): the backup folder can be picked here, not only typed in Services and keys
export function placeHtml(p) {
  if (!p) return '';
  const online = `An online drive (Google Drive, OneDrive, S3 and more) is set in <a href="#/settings/keys">Services and keys</a>, Backup location.`;
  if (p.fixed) {
    return `<div class="cs-block"><h4>Where backups go</h4><p class="sx-foot">${p.fixed === 'docker'
      ? 'Docker sets the folder: change <b>SONO_BACKUP_DIR</b> in .env to one on another drive, then start Sonomill again.'
      : 'The environment variable <b>SONO_BACKUP_REPOSITORY</b> sets this. Change it there.'} ${online}</p></div>`;
  }
  const others = p.drives.filter(d => !d.music), mine = p.drives.find(d => p.folder.toLowerCase().startsWith(d.name.toLowerCase()));
  const pick = p.drives.length ? `<label class="wk-inline" for="st-bk-drive"><span>Drive</span><select class="inp plain" id="st-bk-drive">
      ${mine ? '' : '<option value="">Choose a drive</option>'}${p.drives.map(d => `<option value="${esc(d === mine ? p.folder : d.folder)}"${d === mine ? ' selected' : ''}>${esc(d.name)} ${esc(gb(d.free_gb))}${d.music ? ', your music is here' : ''}</option>`).join('')}
    </select></label>` : '';
  const now = p.online ? 'Backups go to an online drive now. Saving a folder here changes that.'
    : p.same_disk ? 'Backups are on the same disk as your music now, so one broken disk loses both.' : 'Backups go to another disk than your music.';
  return `<div class="cs-block"><h4>Where backups go</h4><p class="sx-foot">${now}</p>${pick}
    <label class="wk-inline" for="st-bk-folder"><span>Folder</span><input class="inp plain st-bk-folder" id="st-bk-folder" type="text" maxlength="400" spellcheck="false"
      autocomplete="off" value="${esc(p.folder)}"></label>
    <p class="sx-foot">${p.drives.length && !others.length ? 'This computer has no other drive right now. Plug one in and open this page again. ' : ''}${online}</p>
    <div class="cs-actions"><button type="button" class="btn" data-save="folder">Save the backup folder</button></div></div>`;
}

function guardHtml(g) {
  return `<label class="cs-check"><input type="checkbox" id="st-guard-on" ${g.enabled ? 'checked' : ''}>
      <span><b>Watch free space</b><small>Jobs that write to a drive wait while it's too full, and you get an alert. Nothing is deleted.</small></span></label>
    ${AREAS.map(([a, name]) => `<div class="cs-block"><h4>${esc(name)}</h4><div class="wk-grid">${LEVELS.map(([k, label]) =>
      `<label for="st-${a}-${k}"><span>${esc(label)}</span><span class="wk-num"><input class="inp plain" id="st-${a}-${k}" type="number"
        inputmode="decimal" min="0.5" max="100000" step="0.5" value="${esc(g[a][k])}" data-area="${a}" data-level="${k}"><span class="faint">GB free</span></span></label>`).join('')}
      </div></div>`).join('')}
    <div class="cs-actions"><button type="button" class="btn pri" data-save="guard">Save the storage guard</button></div>`;
}

export function backupHtml(b, place, restic) {
  return `${restic && !restic.here ? resticNotice(restic) : ''}${placeHtml(place)}<label class="cs-check"><input type="checkbox" id="st-bk-on" ${b.enabled ? 'checked' : ''}>
      <span><b>Back up every night</b><small>Settings, logins, play history and taste. The time is the backup job in <a href="#/settings/schedule">Schedule</a>.</small></span></label>
    <label class="cs-check"><input type="checkbox" id="st-bk-covers" ${b.covers ? 'checked' : ''}>
      <span><b>Include covers</b><small>Your cover art, with the originals that Redo covers rebuilds from.</small></span></label>
    <label class="cs-check"><input type="checkbox" id="st-bk-music" ${b.music ? 'checked' : ''}>
      <span><b>Include the music files</b><small>Most songs can be downloaded again from their playlists, so this is off unless the backup location has room.</small></span></label>
    <div class="cs-block"><h4>How many to keep</h4><div class="wk-grid">${KEEP.map(([k, label, lo, hi]) =>
      `<label for="st-keep-${k}"><span>${esc(label)}</span><span class="wk-num"><input class="inp plain" id="st-keep-${k}" type="number" inputmode="numeric"
        min="${lo}" max="${hi}" step="1" value="${esc(b.keep[k])}" data-keep="${k}"><span class="faint">backups</span></span></label>`).join('')}</div>
      <p class="sx-foot">Backups only store what changed, so keeping more costs little space.</p></div>
    <label class="wk-inline" for="st-check"><span>Check the backup is readable every</span>
      <select class="inp plain" id="st-check">${DAYS.map(([v, t]) => `<option value="${v}"${v === b.check_day ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
    <div class="cs-actions"><button type="button" class="btn pri" data-save="backup">Save backups</button></div>`;
}

export function mount(root) {
  root.innerHTML = `<div class="cs st sys-grid duo">
    ${section({ id: 'st-folders', ic: 'folder', title: 'Folders', sub: 'where things live, and the room left', cls: 'full', body: waiting('Loading') })}
    ${section({ id: 'st-guard', ic: 'hard-drive', title: 'Storage guard', sub: 'keeps jobs from filling a drive', body: waiting('Loading') })}
    ${section({ id: 'st-backup', ic: 'shield', title: 'Backups', sub: 'what goes in, and how many are kept', body: waiting('Loading') })}
  </div>`;
  tickWaits(root);
  let gone = false;

  const draw = d => {
    bodyOf(root, 'st-folders').innerHTML = foldersHtml(d.folders);
    bodyOf(root, 'st-guard').innerHTML = guardHtml(d.guard);
    bodyOf(root, 'st-backup').innerHTML = backupHtml(d.backup, d.place, d.restic);
  };
  const load = async () => {
    try {
      const res = await getJSON('/api/panel/storage_settings?fresh=1');
      if (gone) return;
      if (!res.data) throw new Error(res.summary || 'no data');
      draw(res.data);
    } catch (e) {
      if (gone) return;
      for (const id of ['st-folders', 'st-guard', 'st-backup']) bodyOf(root, id).innerHTML = unavailable(e);
    }
  };

  const readGuard = () => {
    const g = { enabled: root.querySelector('#st-guard-on').checked };
    root.querySelectorAll('[data-area]').forEach(i => { (g[i.dataset.area] = g[i.dataset.area] || {})[i.dataset.level] = Number(i.value); });
    return g;
  };
  const readBackup = () => {
    const keep = {};
    root.querySelectorAll('[data-keep]').forEach(i => { keep[i.dataset.keep] = parseInt(i.value, 10); });
    return { enabled: root.querySelector('#st-bk-on').checked, covers: root.querySelector('#st-bk-covers').checked,
             music: root.querySelector('#st-bk-music').checked, keep, check_day: root.querySelector('#st-check').value };
  };

  const save = async (payload, title) => {
    try {
      const r = await post(URL_ACT('save'), payload);
      toast(r.message || 'Saved');
      if (r.data && !gone) draw(r.data);
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        if (!await confirmDialog({ title, message: e.data.needs_confirm, confirmLabel: 'Save' })) return;
        return save(Object.assign({}, payload, { confirmed: true }), title);
      }
      toast(e.message || 'Not saved');
    }
  };

  const fetchRestic = async btn => {
    const p = root.querySelector('[data-restic-msg]');
    if (!await getRestic(btn, msg => { p.textContent = msg; p.hidden = !msg; }) || gone) return;
    toast('The backup program is ready. The next backup runs tonight.');
    const n = btn.closest('.rg-need');       // only the notice goes: what was typed on the page stays
    if (n) n.remove();
  };

  const onClick = ev => {
    const g = ev.target.closest('[data-get-restic]');
    if (g) { if (!g.disabled) fetchRestic(g); return; }
    const b = ev.target.closest('[data-save]');
    if (!b || b.disabled) return;
    if (b.dataset.save === 'folder') save({ backup_folder: root.querySelector('#st-bk-folder').value }, 'Change where backups go?');
    else if (b.dataset.save === 'guard') save({ guard: readGuard() }, 'Change the storage guard?');
    else save({ backup: readBackup() }, 'Change the backups?');
  };
  const onChange = ev => { if (ev.target.id === 'st-bk-drive' && ev.target.value) root.querySelector('#st-bk-folder').value = ev.target.value; };
  root.addEventListener('click', onClick);
  root.addEventListener('change', onChange);
  load();
  return () => { gone = true; root.removeEventListener('click', onClick); root.removeEventListener('change', onChange); };
}
