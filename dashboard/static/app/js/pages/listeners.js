// listeners.js - Listeners (21 Nov 2026, multi-user): who uses Sonomill, what each person gets, and the switches that keep
// your own music, dashboard and devices yours. Data and every write come from panels\listeners.py; each write asks first
// (the server answers 409 with a sentence, this page shows it, then sends the same call with confirmed: true).
// Tabs: People (each listener, their features and budgets), Requests and Collections (own modules), Add someone, Access
// (switches, your devices, security checklist).
import { esc, copyText } from '../util.js';
import { icon } from '../ui/icon.js';
import { getJSON, post } from '../api.js';
import { confirmDialog } from '../ui/confirm.js';
import { toast } from '../ui/toast.js';
import { previewLink } from '../ui/previewlink.js';
import { section, bodyOf, subOf, metaOf, put, text, num, unavailable, watchPanel, waiting, tickWaits, freshness, ago, checkRow } from '../ui/sections.js';

const PID = 'listeners';

// one write: ask the server, show its confirmation sentence if it wants one, then send again with confirmed: true
async function act(action, body) {
  try { return await post(`/api/action/${PID}/${action}`, body); }
  catch (e) {
    if (e.status === 409 && e.data && e.data.needs_confirm) {
      const ok = await confirmDialog({ title: 'Please confirm', message: e.data.needs_confirm, confirmLabel: 'Yes, go ahead' });
      if (!ok) return null;
      return post(`/api/action/${PID}/${action}`, Object.assign({}, body, { confirmed: true }));
    }
    throw e;
  }
}

const when = t => (t ? ago(Date.now() / 1000 - t) : 'never');
// 10 Dec 2026: what this install has (panels\listeners.py _setup), so boxes that cannot apply stay hidden. An older server sends
// no "setup": fall back to the fields it does send.
const setupOf = d => d.setup || { tailscale: !!d.tailscale, public_link: !!d.public_url, shared_in: (d.tailnet || []).filter(t => !t.mine).length,
  fast_path: !!d.direct, grant: !!d.tailscale && (!d.public_url || (d.tailnet || []).some(t => !t.mine)) };
const outBox = lines => (lines && lines.length ? `<pre class="logview lx-out">${esc(lines.join('\n'))}</pre>` : '');
const toggle = (label, attr, on) => `<div class="toggle" role="group" aria-label="${esc(label)}"><button type="button" ${attr}="1" aria-pressed="${!!on}">On</button><button type="button" ${attr}="0" aria-pressed="${!on}">Off</button></div>`;

// ---------------------------------------------------------------- People
// 22 Nov 2026 (multi-user readiness, item 19): with many listeners every card's long part (playlists, activity, settings,
// buttons) folds into a <details>. Open by default for up to 3 people, so today's page looks the same; folded beyond that.
// The page redraws every 30 s, so what you opened or closed is kept here, per uid, for as long as the dashboard tab is open.
const FOLD_OVER = 3;
const cardOpen = new Map();
const isOpen = (uid, d) => (cardOpen.has(uid) ? cardOpen.get(uid) : d.people.length <= FOLD_OVER);

function personCard(p, d) {
  const b = p.budgets || {}, a = p.account || {};
  const cap = b.max_songs;
  const tags = [p.owner ? '<span class="tag solid">You</span>' : '', !p.enabled ? '<span class="tag">Paused</span>' : '',
    a.found === false ? '<span class="tag solid">No Navidrome account</span>' : '', !p.owner && a.admin ? '<span class="tag solid">Admin: make them a normal user</span>' : ''].join(' ');
  const kpis = `<div class="kpis">
    <div class="kpi"><b>${p.owner ? 'all' : p.songs_on_disk != null ? num(p.songs_on_disk) : num(p.songs)}</b><span>${p.owner || p.songs_on_disk == null ? 'songs held' : 'songs on disk'}</span><i>${p.owner ? 'your folders' : (p.songs_on_disk != null && p.songs > p.songs_on_disk ? num(p.songs - p.songs_on_disk) + ' waiting · ' : '') + (cap ? 'cap ' + num(cap) : 'no cap')}</i></div>
    <div class="kpi"><b>${num(a.plays14)}</b><span>Navidrome plays, last 14 × 24 h</span><i>${a.plays_all != null ? num(a.plays_all) + ' all time · ' : ''}last ${esc(when(a.last_play))}</i></div>
    <div class="kpi"><b>${num(a.playlists)}</b><span>playlists</span><i>${p.owner ? 'brain cap ' + num(b.playlist_cap) : 'given to them'}</i></div>
    <div class="kpi"><b>${p.sources.filter(s => s.has_link).length}/${p.sources.length}</b><span>sources linked</span><i>${p.owner ? 'read with your cookies' : 'no cookies'}</i></div></div>`;
  const health = p.health ? `<p class="calm-line lx-gap">${icon(p.health.level === 'warn' ? 'triangle-alert' : 'info')}${esc(p.health.text)}</p>` : '';
  // 22 Dec 2026 (from the fresh-install test): the playlist reads, but YouTube holds every download back
  const yt = p.youtube ? `<p class="calm-line lx-gap">${icon('triangle-alert')}<span>${esc(p.youtube)} <a href="#/settings/keys">Open Services and keys</a></span></p>` : '';
  // 21 Nov 2026: a listener can have several YouTube playlists; each row has its own buttons, and the form below adds one
  // 3 Dec 2026: the owner can change main and Gym playlist links here; sync.ps1 still performs their scheduled reads.
  const srcBtns = s => `<td data-h="">
      <button type="button" class="btn sm" data-do="srclink" data-sid="${esc(s.id)}">Change link</button>
      <button type="button" class="btn sm" data-do="srcremove" data-sid="${esc(s.id)}">Stop reading</button></td>`;
  const srcs = `<h4 class="lx-h">${p.owner ? 'Sources' : 'YouTube playlists'}</h4><div class="tw lx-gap"><table><thead><tr><th>${p.owner ? 'Source' : 'Playlist'}</th><th>Link</th><th>Last accepted read</th><th>Songs</th><th></th></tr></thead><tbody>${p.sources.map(s =>
    `<tr><td data-h="Source"><span><b>${esc(s.name || s.id)}</b> <span class="faint">${esc(s.platform)} · ${esc(s.role || s.id)}</span></span></td><td data-h="Link">${s.has_link ? 'set' : '<b>missing</b>'}</td>` +
    // 21 Dec 2026 (item 21, server check): the main and Gym rows show the main sync's last read and song count too; the
    // panel sent them (owner_counts) but this cell only said who reads them
    (s.managed ? `<td data-h="Last accepted read">${s.accepted ? '<span>' + esc(when(s.accepted)) + ' <span class="faint">by the main playlist sync</span></span>' : '<span class="faint">read by the main playlist sync</span>'}</td><td data-h="Songs">${s.count != null ? num(s.count) : ''}</td><td data-h=""><button type="button" class="btn sm" data-do="srclink" data-owner="1" data-sid="${esc(s.id)}">Change link</button> <button type="button" class="btn sm" data-do="srcremove" data-sid="${esc(s.id)}">Stop reading</button></td></tr>`
      : `<td data-h="Last accepted read">${s.accepted ? esc(when(s.accepted)) : '<span class="faint">waiting for the first read</span>'}</td><td data-h="Songs">${num(s.count)}</td>${srcBtns(s)}</tr>`)).join('') || `<tr><td colspan="5">No playlists yet: they only get Discovery songs.</td></tr>`}</tbody></table></div>` +
    `<div class="lx-form lx-gap lx-addsrc">
      <label class="lx-num"><span><b>Add a YouTube playlist</b><small>${p.owner ? 'Read with your cookies, so private ones work too. Songs you add to it later on YouTube arrive by themselves.' : 'Public or unlisted, with at least one song. Songs they add to it later on YouTube arrive by themselves.'}</small></span><input class="inp plain" data-newyt type="url" inputmode="url" autocomplete="off" placeholder="https://www.youtube.com/playlist?list=..." aria-label="YouTube playlist link"></label>
      <label class="lx-num"><span><b>${p.owner ? 'Its name in your app' : 'Its name in their app'}</b><small>Optional; for example "My songs".${p.owner ? ' Shown as "YouTube - &lt;name&gt;".' : ''}</small></span><input class="inp plain" data-newname type="text" maxlength="60" autocomplete="off" aria-label="Playlist name"></label>
      <div class="lx-btns"><button type="button" class="btn" data-do="srcadd">Add playlist</button></div></div>`;
  const act = p.activity || {}, nd = act.nd || {};
  const lists = (act.lists || []).length
    ? `<p class="lx-gap"><b>Their lists:</b> ${act.lists.map(l => `<span class="tag">${esc(l.name)}${l.kind === 'mix' ? '' : ' · brain'}</span>`).join(' ')}</p>` : '';
  const lastRows = (act.last || []).map(l => `<li><span class="faint">${esc(l.when || '')}</span> ${esc(l.text)}</li>`).join('');
  const players = (nd.players || []).map(x => `${esc(x.client)} <span class="faint">(${esc(x.last_seen || '?')})</span>`).join(', ');
  const activity = `<h4 class="lx-h">Activity</h4>
    <div class="kpis"><div class="kpi"><b>${act.added7 == null ? '?' : num(act.added7)}</b><span>songs added, 7 days</span><i>${p.owner ? 'in your folders' : 'from their sources'}</i></div>
    <div class="kpi"><b>${num(act.lists_n || 0)}</b><span>lists in Navidrome</span><i>${p.owner ? 'mixes, smart and brain lists' : 'mixes and brain lists'}</i></div></div>
    ${lists}
    <div class="kvgrid lx-gap"><span>Last Navidrome login</span><b>${esc(nd.last_login || 'never')}</b><span>Last seen</span><b>${esc(nd.last_access || 'never')}</b>
      <span>Player apps</span><b>${players || 'none yet'}</b></div>
    ${lastRows ? `<p class="muted lx-gap">Latest results from the logs</p><ul class="lx-last">${lastRows}</ul>` : `<p class="muted lx-gap">No sync or digest results for them yet.</p>`}
    <div class="lx-btns">${(act.logs || []).map(l => `<button type="button" class="btn" data-do="log" data-log="${esc(l.id)}" ${l.exists ? '' : 'disabled'}>${esc(l.label)}</button>`).join('')}</div>`;
  const feats = d.features.map(f => {
    const on = !!(p.features || {})[f.id], lock = p.owner || f.owner_only;
    return `<label class="lx-feat${lock ? ' lock' : ''}"><input type="checkbox" data-feat="${esc(f.id)}" ${on ? 'checked' : ''} ${lock ? 'disabled' : ''}>
      <span><b>${esc(f.label)}</b><small>${esc(f.help)}</small></span></label>`;
  }).join('');
  const buds = d.budgets.filter(x => !p.owner || b[x.id] != null).filter(x => p.owner || x.id !== 'gym_per_run').map(x =>
    `<label class="lx-num"><span><b>${esc(x.label)}</b><small>${esc(x.help)}</small></span>
      <input class="inp plain" type="number" inputmode="numeric" min="${x.min}" max="${x.max}" data-bud="${esc(x.id)}" value="${b[x.id] == null ? '' : esc(b[x.id])}" ${p.owner ? 'disabled' : ''} placeholder="none" aria-label="${esc(x.label)}"></label>`).join('');
  const edit = p.owner ? `<p class="muted lx-gap">Your own record keeps everything on and today's budgets. Nothing here changes what runs for you.</p>`
    : `<div class="switchrow lx-gap"><div><b>Active</b><div class="muted">Paused listeners keep their songs (protected from prune) but nothing runs for them.</div></div>${toggle('Active', 'data-en', p.enabled)}</div>
       <label class="lx-num"><span><b>Display name</b><small>Shown only on this dashboard and in their list names.</small></span><input class="inp plain" type="text" maxlength="40" data-disp value="${esc(p.display)}" aria-label="Display name"></label>`;
  const btns = p.owner ? '' : `<div class="lx-btns">
      <button type="button" class="btn pri" data-do="save">Save changes</button>
      <button type="button" class="btn" data-do="check">Check setup</button>
      <button type="button" class="btn" data-do="checkread">Check and read playlist</button>
      <button type="button" class="btn" data-do="library">Set up their library</button>
      <button type="button" class="btn" data-do="preview">Preview playlist read</button>
      <button type="button" class="btn" data-do="welcome">Setup message</button>
      <button type="button" class="btn" data-do="password">New password</button>
      <button type="button" class="btn" data-do="token">Show listen token</button>
      ${p.token_file ? '<button type="button" class="btn" data-do="forget">Delete token file</button>' : ''}
      <button type="button" class="btn" data-do="remove">Remove listener</button></div>`;
  return section({ id: 'p-' + p.uid, ic: p.owner ? 'shield' : 'users', title: p.display + (p.owner ? '' : ' (' + p.uid + ')'), cls: 'full lx-person',
    sub: (p.owner ? 'owner' : 'listener') + ' · state in ' + p.state_dir,
    body: `<div data-uid="${esc(p.uid)}">${tags ? `<p class="lx-tags">${tags}</p>` : ''}${kpis}${health}
      <details class="lx-more" data-more="${esc(p.uid)}" data-drawn="${isOpen(p.uid, d) ? 1 : 0}"${isOpen(p.uid, d) ? ' open' : ''}><summary>${p.owner ? 'Sources, activity and your record' : 'Playlists, activity, settings and actions'}</summary>
      ${yt}${srcs}${activity}${edit}
      <h4 class="lx-h">What they get</h4><div class="lx-feats">${feats}</div>
      <h4 class="lx-h">Budgets</h4><div class="lx-nums">${buds}</div>${btns}</details><div class="lx-res" aria-live="polite"></div></div>` });
}

function people(root, d) {
  const on = d.multiuser, others = d.people.filter(p => !p.owner);
  const head = `<div class="kpis"><div class="kpi"${on ? '' : ' data-tone="warn"'}><b>${on ? 'On' : 'Off'}</b><span>multi-user</span><i>${on ? 'loops run for everyone enabled' : 'only you; nothing runs for others'}</i></div>
    <div class="kpi"><b>${others.length}</b><span>other listeners</span><i>${others.filter(p => p.enabled).length} active</i></div>
    ${d.tailscale || d.devices.length ? `<div class="kpi"><b>${d.devices.length || 'any'}</b><span>dashboard devices</span><i>${d.devices.length ? (d.enforcing ? 'enforced' : 'needs a dashboard restart') : 'any tailnet device'}</i></div>` : ''}
    <div class="kpi"><b>${d.pool_rule ? 'On' : 'Off'}</b><span>your music kept separate</span><i>smart-list folder rule</i></div></div>
    ${d.load_error ? `<div class="calm bad lx-gap">${icon('triangle-alert')}<span><b>users.json was ignored.</b> ${esc(d.load_error)}</span></div>` : ''}
    ${d.nd_error ? `<p class="calm-line lx-gap">${icon('info')}Navidrome snapshot unavailable: ${esc(d.nd_error)}</p>` : ''}
    ${d.people.length > FOLD_OVER ? `<div class="lx-index lx-gap" role="list" aria-label="Jump to a person">${d.people.map(p =>
      `<button type="button" class="btn sm" role="listitem" data-jump="${esc(p.uid)}">${esc(p.display)}${p.owner ? '' : ' <span class="faint">' + esc(p.uid) + '</span>'}${
        !p.enabled ? ' <span class="tag">Paused</span>' : ''}${p.health && p.health.level === 'warn' ? ' ' + icon('triangle-alert') : ''}</button>`).join('')}</div>` : ''}
    ${!others.length ? `<p class="calm-line lx-gap">${icon('info')}No other listeners yet. <a href="#/listeners/add">Add someone</a>: Sonomill makes their Navidrome account for you.</p>` : ''}
    <div class="switchrow lx-gap"><div><b>What a new listener sees</b><div class="muted">Walk through the welcome steps of a first sign-in with sample music. Nothing is saved.</div></div>
      ${previewLink(d.listener_page, 'Preview')}</div>
    ${on ? `<div class="switchrow lx-gap"><div><b>Pause everyone</b><div class="muted">Stops every sync, mix, digest and Discovery run for other listeners at once (multi-user off). Your own runs carry on exactly as before. Their songs, lists and accounts stay; they can still log in and play. Turn it back on under Access.</div></div>
      <button type="button" class="btn" data-do="pauseall">Pause everyone</button></div><div class="lx-res" aria-live="polite"></div>` : ''}`;
  return resetCard(d) + section({ id: 'sum', ic: 'users', title: 'Listeners', sub: on ? 'multi-user is on' : 'multi-user is off', cls: 'full', body: head }) +
    d.people.map(p => personCard(p, d)).join('');
}

// 14 Dec 2026 (item 27): "Forgot password?" requests from the sign-in page. Approve only if you know it was them; that browser
// then sets the new password itself within 24 hours. No link or code is ever sent anywhere.
function resetCard(d) {
  const rows = d.resets || [];
  if (!rows.length) return '';
  const when = t => new Date(t * 1000).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const body = rows.map(r => `<div class="switchrow lx-gap"><div><b>${esc(r.login)}</b> asked ${esc(when(r.created))}
      <div class="muted">From ${esc(r.device)}.${r.other_device === 'yes' ? ' Their signed-in device said it was them.' : ''}</div></div>
      <div class="lx-btns"><button type="button" class="btn pri" data-do="reset_approve" data-rid="${esc(r.id)}">Approve</button>
      <button type="button" class="btn" data-do="reset_deny" data-rid="${esc(r.id)}">Deny</button></div></div>`).join('') +
    '<div class="lx-res" aria-live="polite"></div>';
  return section({ id: 'resets', ic: 'lock', title: 'Password resets', sub: `${rows.length} waiting`, cls: 'full', body });
}

function collect(card) {
  const body = {};
  const disp = card.querySelector('[data-disp]'); if (disp) body.display = disp.value;
  const en = card.querySelector('[data-en][aria-pressed="true"]'); if (en) body.enabled = en.dataset.en === '1';
  body.features = {}; card.querySelectorAll('[data-feat]:not([disabled])').forEach(x => { body.features[x.dataset.feat] = x.checked; });
  body.budgets = {}; card.querySelectorAll('[data-bud]:not([disabled])').forEach(x => { body.budgets[x.dataset.bud] = x.value === '' ? null : Number(x.value); });
  return body;
}

// ---------------------------------------------------------------- Add someone
// 22 Nov 2026 (one-step onboarding): by default Sonomill makes their Navidrome account too (service admin, in panels\listeners.py
// _add_create), so the owner never visits Navidrome's Users page. "They already have an account" keeps the old path.
const PRE_NAME = { SERVICE_KEY: 'Service admin key', SERVICE_LOGIN: 'Service admin signs in', SERVICE_ADMIN: 'Service admin is an admin',
  SERVICE_NOT_OWNER: 'Service admin is not your account', LOGIN_FORMAT: 'Login', LOGIN_FREE: 'Login is free',
  NO_DEFAULT_LIBRARY: 'New accounts see no music', ONE_ADMIN: 'One Navidrome admin' };
const preRow = r => checkRow({ id: r.code, name: PRE_NAME[r.code] || r.code, level: r.ok ? 'ok' : r.block ? 'bad' : 'warn', text: r.text });
const loginFrom = s => String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9._-]+/g, '').replace(/^[._-]+/, '').slice(0, 32);

function preBox(d, st) {
  const keep = ['funnel', 'sharing', 'devices', 'pool'];
  const rows = st.pre ? st.pre.map(preRow).join('') : `<div class="ck" data-l="off"><span class="dot" data-s="off" aria-hidden="true"></span><span class="ck-n">Navidrome checks</span><span class="ck-t">checking…</span></div>`;
  return rows + d.checks.filter(c => keep.includes(c.id)).map(c => checkRow(c)).join('') +
    checkRow({ id: 'mu', name: 'Multi-user', level: d.multiuser ? 'ok' : 'info', text: d.multiuser ? 'on: their runs start with the next sync' : 'off: you switch it on at the end (Access tab)' });
}

function welcomeBox(r) {
  return `<div class="lx-gap"><div class="kvgrid"><span>Server</span><b><code>${esc(r.url)}</code></b><span>Username</span><b><code>${esc(r.login)}</code></b>${r.password ? `<span>Password</span><b><code>${esc(r.password)}</code></b>` : ''}</div>
    ${r.password ? `<p class="muted lx-gap">${icon('lock')} Shown once and not stored anywhere. If it is lost, press <b>New password</b> on their card.</p>` : ''}
    <h4 class="lx-h">Message to send them (privately)</h4><pre class="logview lx-out">${esc(r.welcome || '')}</pre>
    <div class="lx-btns"><button type="button" class="btn pri" data-copymsg="${esc(r.welcome || '')}">Copy message</button>${r.password ? `<button type="button" class="btn" data-copy="${esc(r.password)}" data-what="Password">Copy password</button>` : ''}<button type="button" class="btn" data-hide>Hide</button></div></div>`;
}

// The app the welcome message is written for (config.json "players" "onboarding_player"); '' = any Subsonic app.
const playerOf = d => d.player || { app: '', rows: [] };
function ampTable(d) {
  const p = playerOf(d);
  return `<div class="tw"><table><thead><tr><th>${p.app ? esc(p.app) + ' setting' : 'Setting'}</th><th>Set to</th><th>Why</th></tr></thead><tbody>${p.rows.map(a =>
    `<tr><td data-h="Setting"><b>${esc(a.setting)}</b>${a.must ? ' <span class="tag solid">important</span>' : ''}</td><td data-h="Set to">${esc(a.value)}</td><td data-h="Why"><span class="muted">${esc(a.why)}</span></td></tr>`).join('')}</tbody></table></div>
    <p class="muted lx-gap">The welcome message lists these for them. ${p.app ? 'Other Subsonic apps have the same switches under other names' : 'Any Subsonic app works (AmpSonic, Symfonium, play:Sub, Substreamer, Feishin), and each names its switches differently'}; the play-reporting one matters in every app.</p>`;
}

function addTab(d, st) {
  const used = new Set(d.people.map(p => p.uid));
  let n = 2; while (used.has('u' + n)) n++;
  const nd = `http://${d.server_ip}:4533/app/#/user`;
  const create = st.mode !== 'existing';
  const { app, rows } = playerOf(d);
  const report = (rows.filter(r => r.must)[1] || { setting: 'reporting plays to the server (scrobbling)' }).setting;   // row 1 is the server itself
  const overview = `<ol class="lx-steps" style="list-style:none;padding-left:0">
    <li><b>1. Before you start:</b> every line under <i>Safety checks</i> should be green. Red ones stop the add and say what to fix.</li>
    <li><b>2. Fill in the form</b> and press ${create ? '<b>Create account and add</b>' : '<b>Add listener</b>'}. It asks first and lists what it will do. ${create
      ? 'Sonomill backs up navidrome.db, makes their Navidrome account (a normal user, not admin), registers them and gives them their own library, so they never see your music.'
      : 'Their account must already exist in Navidrome as a normal user.'}</li>
    <li><b>3. Send them the welcome message</b> it shows (server link, login, password, app settings): copy it into a private chat. The password is shown only once.</li>
    <li><b>4. They set up ${app ? esc(app) : 'their music app'}</b> with the settings below. The one that matters: <b>${esc(report)}</b>.</li>
    <li><b>5. Check:</b> after they have played a few songs, press <b>Check setup</b> on their card; every line should be ok. ${d.multiuser ? '' : 'Then switch <b>Multi-user</b> on (Access tab): their songs arrive over the next sync runs, their lists after the 3:30 digest.'}</li></ol>`;
  const pick = d.candidates.length
    ? `<select class="inp" id="lx-login" aria-label="Their Navidrome account">${d.candidates.map(c => `<option value="${esc(c.login)}">${esc(c.login)}${c.name && c.name !== c.login ? ' (' + esc(c.name) + ')' : ''}</option>`).join('')}</select>`
    : `<input class="inp plain" id="lx-login" type="text" autocomplete="off" placeholder="their Navidrome login" aria-label="Their Navidrome login">`;
  const conn = d.public_url
    ? `<p class="muted lx-gap"><b>How they connect:</b> no VPN needed. In any Subsonic player app (or a browser) the server is <code>${esc(d.public_url)}</code> with their own login. <button type="button" class="btn sm" data-copyurl="${esc(d.public_url)}">Copy link</button></p>` +
      // 24 Nov 2026 (MU-08): no direct link to copy any more. Songs from this address already go the fast way (Access tab, Fast song path).
      (d.direct ? `<p class="muted lx-gap"><b>Fast songs:</b> give them only this link. Songs from it are sent the fast direct way by themselves whenever that path is up (Access tab, Fast song path).</p>` : '')
    : setupOf(d).tailscale
      ? `<p class="calm-line lx-gap">${icon('triangle-alert')}The public link is off, so they need Tailscale: first lock it down (Access tab, Tailscale grant), then share only this PC with them.</p>`
      : `<p class="calm-line lx-gap">${icon('info')}They reach Navidrome the way you set it up: your LAN address, or your own domain if you added one. <a href="https://github.com/1maginated/sonomill/blob/main/docs/EXPOSURE.md" target="_blank" rel="noopener">Ways to reach it</a>.</p>`;
  const extras = `<p class="muted lx-gap"><b>Optional, later:</b> more YouTube playlists on their card; <b>Show listen token</b> for Web Scrobbler browser listens${setupOf(d).tailscale
    ? ` (custom ListenBrainz URL <code>http://${esc(d.server_ip)}:8766/</code>, works only for someone on Tailscale)` : ' (the token card shows the address to use)'}.</p>`;
  const modeSw = `<div class="switchrow"><div><b>Their Navidrome account</b><div class="muted">${create
      ? 'Sonomill makes it for you, signed in as the service admin.' : 'Pick an account you already made in Navidrome.'}</div></div>
    <div class="toggle" role="group" aria-label="Their Navidrome account"><button type="button" data-mode="create" aria-pressed="${create}">Make it for me</button><button type="button" data-mode="existing" aria-pressed="${!create}">They already have one</button></div></div>`;
  const acct = create
    ? `<label class="lx-num"><span><b>Their login</b><small>3 to 32 lowercase letters, digits, dot, dash or underscore. Filled in from the display name; change it if you like.</small></span><input class="inp plain" id="lx-login" type="text" maxlength="32" autocomplete="off" autocapitalize="none" spellcheck="false" aria-label="Their login"></label>
       <label class="lx-num"><span><b>Password</b><small>Leave empty for a strong generated one (recommended). If you type one: at least ${num(d.min_password || 12)} characters, because the login page is public.</small></span><input class="inp plain" id="lx-pw" type="text" autocomplete="new-password" spellcheck="false" placeholder="generate one for me" aria-label="Password"></label>`
    : `<label class="lx-num"><span><b>Their Navidrome account</b><small>${d.candidates.length ? 'Normal accounts not set up here yet.' : 'No unregistered normal account found in the latest Navidrome snapshot; type the login if you just made it.'}</small></span>${pick}</label>`;
  const form = `${modeSw}<div class="lx-form lx-gap">
    <label class="lx-num"><span><b>Display name</b><small>For you, and in their list names.</small></span><input class="inp plain" id="lx-disp" type="text" maxlength="40" autocomplete="off" aria-label="Display name"></label>
    ${acct}
    <label class="lx-num"><span><b>Short id</b><small>Lowercase letters and digits; used in folder names.</small></span><input class="inp plain" id="lx-uid" type="text" maxlength="16" value="u${n}" autocomplete="off" aria-label="Short id"></label>
    <label class="lx-num"><span><b>YouTube playlist link</b><small>https://www.youtube.com/playlist?list=... (public or unlisted)</small></span><input class="inp plain" id="lx-yt" type="url" inputmode="url" autocomplete="off" aria-label="YouTube playlist link"></label>
    <label class="lx-num"><span><b>Playlist name</b><small>Optional: what their playlist is called in their app.</small></span><input class="inp plain" id="lx-name" type="text" maxlength="80" autocomplete="off" aria-label="Playlist name"></label>
    <div class="lx-btns"><button type="button" class="btn pri" data-do="add">${create ? 'Create account and add' : 'Add listener'}</button></div><div class="lx-res" aria-live="polite"></div></div>
    ${create ? '' : `<p class="muted lx-gap">To make the account yourself: sign in to <a href="${esc(nd)}" target="_blank" rel="noopener">Navidrome, Users</a> as the <b>service admin</b> (your own account is not an admin), then +, with Is admin off.</p>`}`;
  return section({ id: 'steps', ic: 'list-checks', title: 'How to add someone', sub: 'five steps, in this order', cls: 'wide', body: overview + conn + extras }) +
    section({ id: 'newdef', ic: 'info', title: 'What a new listener gets', sub: 'change it per person afterwards',
      body: `<ul class="lx-list">${d.features.filter(f => d.new_user.features[f.id]).map(f => `<li>${esc(f.label)}</li>`).join('')}</ul>
        <p class="muted">Song cap ${num(d.new_user.budgets.max_songs)}, ${num(d.new_user.budgets.downloads_per_run)} downloads per sync run, ${num(d.new_user.budgets.trial_per_week)} Discovery songs a week.</p>` }) +
    section({ id: 'pre', ic: 'shield', title: 'Safety checks', sub: 'step 1: read-only, run again before anything is written', cls: 'full',
      body: `<div class="cks" id="lx-pre">${preBox(d, st)}</div><div class="lx-btns"><button type="button" class="btn" data-do="precheck">Check again</button></div>` }) +
    section({ id: 'form', ic: 'plus', title: 'Add someone', sub: 'step 2: shows what it will do, then asks', cls: 'full', body: form }) +
    section({ id: 'amp', ic: 'headphones', title: `${app || 'Music app'} settings`, sub: 'step 4: what they turn on in the app', cls: 'full', body: ampTable(d) });
}

// ---------------------------------------------------------------- Access
// 24 Nov 2026 (MU-08 DX check-back): the fast song path and its outside port. The ISP moves the port now and then; the owner
// types the router's new External Port here instead of editing C:\caddy\public-port.txt (panels\listeners.py set_port).
function fastPath(d) {
  const f = d.direct;
  if (!f) return '';
  const now = f.port == null ? { l: 'info', t: `Could not read the fast path state (${f.error || '?'}); the port can still be saved below.` }
    : !f.service ? { l: 'bad', t: 'Caddy service stopped: the Funnel address is down for listeners too. Start it on the server (Start-Service Caddy, admin).' }
    : !f.https_ok ? { l: 'warn', t: `Outside port ${f.port} does not answer from outside (${f.error || '?'}). The ISP has probably moved it: enter the new one below. Songs play through Funnel (slower) meanwhile.` }
    : f.redirect && f.to_port === f.port ? { l: 'ok', t: `Songs go direct on outside port ${f.port}.` }
    : { l: 'info', t: `Port ${f.port} answers; the redirect turns on at the next sync.` };
  const sync = f.sync_age_min == null ? 'no sync reported yet' : `last sync ${f.sync_age_min < 1 ? 'under a minute' : Math.round(f.sync_age_min) + ' min'} ago`;
  const steps = `<ol class="lx-steps lx-gap"><li>Open your router's port mapping page (its name differs per router, for example <b>Forward Rules &gt; PCP Configuration</b>), and read the outside or <b>External Port</b> on the row for this PC's LAN address and internal port ${esc(String(f.local_port || 8443))}.</li>
    <li>Type it below and press <b>Save port</b>. It is checked from outside and songs switch to it at once; nothing to restart.</li>
    <li>Listeners change nothing: they only ever use the Funnel address.</li></ol>`;
  return section({ id: 'fast', ic: 'zap', title: 'Fast song path', sub: `outside port ${f.port}; ${sync}`, cls: 'full',
    body: `<div class="cks">${checkRow({ id: 'fastnow', name: 'Now', level: now.l, text: now.t })}</div>${steps}
      <div class="lx-form lx-gap"><label class="lx-num"><span><b>Outside port</b><small>External Port from the router's PCP row (1024 to 65535).</small></span>
      <input class="inp plain" id="lx-port" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="5" autocomplete="off" value="${esc(String(f.port || ''))}" aria-label="Outside port"></label></div>
      <div class="lx-btns"><button type="button" class="btn pri" data-do="setport">Save port</button></div><div class="lx-res" aria-live="polite"></div>` });
}

// 21 Dec 2026 (roadmap 66, A5): "Logins that may never sign in here" moved here from Settings > Connections, next to the other
// sign-in settings. The value is still listener_web.blocked_logins, read and saved through the Connections panel
// (panels\exposure.py), which asks first and tells the owner when it changes from anywhere but this PC.
const BLK = 'listener_web.blocked_logins';
const blk = { names: null, help: '', locked: '', err: '' };
function blockedBody() {
  if (blk.err) return unavailable('the sign-in settings (' + blk.err + ')');
  if (blk.names === null) return waiting('Reading the sign-in settings');
  return `<label class="cx-field" for="lx-blk"><span><b>Navidrome usernames, separated by commas</b></span>
      <input class="inp plain" id="lx-blk" type="text" value="${esc(blk.names.join(', '))}" spellcheck="false" autocapitalize="off" autocomplete="off"
        ${blk.locked ? 'disabled' : ''} aria-describedby="lx-blk-h">
      <small id="lx-blk-h">${esc(blk.help)}${blk.locked ? ' ' + esc(blk.locked) : ''}</small></label>
    <div class="lx-btns"><button type="button" class="btn" data-do="blocked" ${blk.locked ? 'disabled' : ''}>Save</button></div>
    <div class="lx-res" aria-live="polite"></div>`;
}
async function loadBlocked() {
  try {
    const r = await getJSON('/api/panel/exposure?fresh=1');
    const d = r && r.data;
    if (!d || !d.settings) throw new Error('no data');
    const f = (d.fields || []).find(x => x.key === BLK) || {};
    const v = d.settings[BLK];
    blk.names = Array.isArray(v) ? v : []; blk.help = f.help || ''; blk.err = '';
    blk.locked = d.locked && d.locked[BLK] ? `Set by ${d.locked[BLK]} in the ${d.docker ? '.env file' : 'environment'}; change it there.` : '';
  } catch (e) { blk.err = e.message || String(e); }
}

// 22 Dec 2026 (roadmap 56): who has two-step sign-in on, the "require it for admins" switch, and turning it off for a lost
// phone. Data and actions: panels\two_step.py; the listener page enforces the switch.
const TWO = { d: null, err: '' };
function twoStepBody() {
  if (TWO.err) return unavailable('two-step sign-in (' + TWO.err + ')');
  if (!TWO.d) return waiting('Reading who has it on');
  const d = TWO.d;
  const people = d.people.map(p => {
    const since = p.on && p.since ? ` since ${new Date(p.since * 1000).toLocaleDateString()}` : '';
    const text = p.on ? `On${since}. ${num(p.recovery_left)} recovery ${p.recovery_left === 1 ? 'code' : 'codes'} left.`
      : p.admin && d.required ? 'Off. The Admin tab stays closed for them until they turn it on.' : 'Off.';
    return `<div class="switchrow lx-gap"><div><b>${esc(p.name)}${p.admin ? ' (admin)' : ''}</b><div class="muted">${esc(text)}</div></div>${p.on
      ? `<button type="button" class="btn" data-two-off="${esc(p.id)}" aria-label="Turn off two-step sign-in for ${esc(p.name)}">Lost phone</button>` : ''}</div>`;
  }).join('');
  return `<div class="switchrow"><div><b>Require it for admins</b><div class="muted">On: the Admin tab opens only for admins who have two-step sign-in on. They can still use the listener page, where they turn it on under You. This dashboard's own address on the server isn't affected.${d.locked ? ` Set by ${esc(d.locked)}; change it there.` : ''}</div></div>${d.locked ? '' : toggle('Require two-step sign-in for admins', 'data-two', d.required)}</div>
    ${d.error ? unavailable('the account list (' + d.error + ')') : people}
    <p class="muted lx-gap">Everyone turns it on for themselves, on the listener page under You. Lost phone turns it off for someone who can't get a code any more.</p>`;
}
async function loadTwoStep() {
  try {
    const r = await getJSON('/api/panel/two_step?fresh=1');
    if (!r || !r.data) throw new Error('no data');
    TWO.d = r.data; TWO.err = '';
  } catch (e) { TWO.err = e.message || String(e); }
}

function accessTab(d) {
  const setup = setupOf(d);
  const allow = new Set(d.devices);
  const seen = new Set(d.tailnet.map(t => t.ip));
  const rows = d.tailnet.map(t => `<label class="lx-feat${t.mine ? '' : ' lock'}"><input type="checkbox" data-ip="${esc(t.ip)}" ${allow.has(t.ip) ? 'checked' : ''} ${t.mine ? '' : 'disabled'}>
      <span><b>${esc(t.name)}${t.self ? ' (this PC)' : ''}</b><small>${esc(t.ip)} · ${esc(t.os)} · ${t.mine ? (t.online ? 'online' : 'offline') : "someone else's device: cannot be allowed"}</small></span></label>`).join('') +
    d.devices.filter(ip => !seen.has(ip)).map(ip => `<label class="lx-feat"><input type="checkbox" data-ip="${esc(ip)}" checked><span><b>${esc(ip)}</b><small>in the list, not seen on the tailnet now</small></span></label>`).join('');
  const sw = `<div class="switchrow"><div><b>Multi-user</b><div class="muted">On: the 8-minute sync, the 3:30 digest and Monday Discovery also work for every active listener. Off: only you, exactly as before; their songs stay protected.</div></div>${toggle('Multi-user', 'data-mu', d.multiuser)}</div>
    ${d.env_override ? `<p class="calm-line">${icon('info')}SONO_MULTIUSER=${esc(d.env_override)} is set in this process's environment and wins over the file.</p>` : ''}
    <div class="switchrow lx-gap"><div><b>Keep my music separate</b><div class="muted">Your smart lists and Mood mixes include only files under your main playlist folder and Discovery Trial. Other listeners' songs download into library\\_store, which your Navidrome library skips (library\\.ndignore); each listener plays them from their own library.</div></div>${toggle('Keep my music separate', 'data-pool', d.pool_rule)}</div>
    <div class="switchrow lx-gap"><div><b>Gentle start for new listeners</b><div class="muted">On: for someone's first 3 days, at most 3 of their songs download per 8-minute run (normally 6), so a big first playlist does not crowd the night jobs.</div></div>${toggle('Gentle start for new listeners', 'data-ramp', d.ramp)}</div>
    <div class="switchrow lx-gap"><div><b>Hide listeners' song titles from admins</b><div class="muted">Off: admin pages such as Library, Talk list every song on the server, whoever's library it is in, and listeners are told that admins can see their titles. On: other listeners' songs show only as a count.</div></div>${toggle("Hide listeners' song titles from admins", 'data-hide', d.hide_titles)}</div>`;
  const checks = d.checks.map(c => checkRow(c)).join('');
  const grant = `<p class="muted">Tailscale admin console, Access controls: replace any allow-all rule (<code>"src": ["*"]</code>) with this, keeping your ssh and tagOwners sections. Then Machines, this PC, Share, with their e-mail.</p>
    <pre class="logview lx-out">${esc(d.grant)}</pre><div class="lx-btns"><button type="button" class="btn" data-do="copygrant">Copy grant</button></div>
    <p class="muted lx-gap">Test from their device: <code>Test-NetConnection ${esc(d.server_ip)} -Port 4533</code> and <code>-Port 8766</code> must work; ${Number(d.dash_port) || 4540}, 2283, 22, 445, 3389 and 8085 must fail.</p>`;
  return section({ id: 'sw', ic: 'power', title: 'Switches', sub: 'each one asks before it changes anything', cls: 'full', body: sw + '<div class="lx-res" aria-live="polite"></div>' }) +
    fastPath(d) +
    // 9 Dec 2026: without Tailscale there is no tailnet to pick devices from. 10 Dec 2026: the box is left out then (the
    // checklist's "Dashboard limited to your devices" row says who can open the dashboard); it comes back with Tailscale.
    (!d.tailscale && !d.devices.length ? ''
      : section({ id: 'dev', ic: 'lock', title: 'Your devices', sub: d.devices.length ? `${d.devices.length} allowed; ${d.enforcing ? 'enforced' : 'saved, enforced after a dashboard restart'}` : 'none set: every device on your tailnet can open it', cls: 'full',
      body: `<p class="muted">Only ticked devices (and this PC) can use the dashboard.</p><div class="lx-feats lx-gap">${rows || unavailable('tailscale status did not answer.')}</div>
        <div class="lx-btns"><button type="button" class="btn pri" data-do="devices">Save devices</button></div><div class="lx-res" aria-live="polite"></div>` })) +
    section({ id: 'blk', ic: 'lock', title: 'Logins that may never sign in here', sub: 'listener page and Admin tab', cls: 'full', body: blockedBody() }) +
    section({ id: 'two', ic: 'shield', title: 'Two-step sign-in', sub: 'a code from a phone after the password, on the listener page and Admin tab', cls: 'full', body: twoStepBody() }) +
    section({ id: 'chk', ic: 'shield', title: 'Security checklist', sub: 'before you share this PC', cls: 'full', body: `<div class="cks">${checks}</div>` }) +
    // 10 Dec 2026: only when guests come in over Tailscale (no public link) or someone from another tailnet is shared in already
    (setup.grant ? section({ id: 'grant', ic: 'network', title: 'Tailscale grant', sub: setup.shared_in ? `${setup.shared_in} shared-in device(s); only Navidrome and the listen receiver for them` : 'only Navidrome and the listen receiver for shared-in people', cls: 'full', body: grant }) : '');
}

// ---------------------------------------------------------------- page
export function mount(root, ctx) {
  const tab = ctx.tab || 'people';
  // 30 Nov 2026 (admin split): song request approvals and limits live in their own module (pages/requests.js, panels\song_requests.py)
  if (tab === 'requests') { let d = null, dead = false; import('./requests.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  // 17 Dec 2026 (item 48d): shared collections have their own module (pages/collections.js, panels\collections.py)
  if (tab === 'collections') { let d = null, dead = false; import('./collections.js').then(m => { if (!dead) d = m.mount(root, ctx); }); return () => { dead = true; if (d) d(); }; }
  root.innerHTML = `<div class="sys-grid lx" id="lx">${section({ id: 'load', ic: 'users', title: 'Listeners', cls: 'full', body: waiting('Reading users.json') })}</div>`;
  const grid = root.querySelector('#lx');
  const stopW = tickWaits(root);
  let last = null;
  const st = { mode: 'create', pre: null };            // Add someone: account mode and the last safety-check rows
  const fillPre = () => { const box = grid.querySelector('#lx-pre'); if (box && last && last.data) box.innerHTML = preBox(last.data, st); };
  const precheck = async login => {                    // read-only, needs no confirmation
    try { const r = await post(`/api/action/${PID}/preflight`, login ? { nd_login: login } : {}); st.pre = r.rows || []; }
    catch (e) { st.pre = [{ ok: false, block: true, code: 'SERVICE_LOGIN', text: 'checks could not run: ' + (e.message || e) }]; }
    fillPre();
  };
  const draw = res => {
    last = res;
    const d = res && res.data;
    if (!d) { put(grid, section({ id: 'load', ic: 'users', title: 'Listeners', cls: 'full', body: unavailable('The listeners source sent no data.') })); return; }
    if (grid.querySelector('.lx-dirty') || grid.__busy) return;          // never wipe a form you are editing
    put(grid, tab === 'add' ? addTab(d, st) : tab === 'access' ? accessTab(d) : people(grid, d));
    if (tab === 'access' && blk.names === null && !blk.err && !grid.__blkLoading) {
      grid.__blkLoading = true;
      loadBlocked().then(() => { grid.__blkLoading = false; const b = bodyOf(grid, 'blk'); if (b && !b.closest('.lx-dirty')) b.innerHTML = blockedBody(); });
    }
    if (tab === 'access' && !grid.__twoAsked) {
      grid.__twoAsked = true;
      loadTwoStep().then(() => { const b = bodyOf(grid, 'two'); if (b) b.innerHTML = twoStepBody(); });
    }
    const m = metaOf(grid, tab === 'add' ? 'steps' : tab === 'access' ? 'sw' : 'sum'); if (m) text(m, freshness(res));
  };
  const w = watchPanel(root, PID, 30, draw, () => { if (!last) put(grid, section({ id: 'load', ic: 'users', title: 'Listeners', cls: 'full', body: unavailable('The listeners source did not answer.') })); });
  const again = () => { grid.querySelectorAll('.lx-dirty').forEach(x => x.classList.remove('lx-dirty')); w.refresh(); };
  if (tab === 'add') precheck();

  async function run(btn, action, body, res) {
    grid.__busy = true; btn.disabled = true;
    const box = res || btn.closest('.sx-body').querySelector('.lx-res');
    if (box) box.innerHTML = waiting('Working');
    try {
      const r = await act(action, body);
      if (!r) { if (box) box.innerHTML = ''; return null; }
      if (box) box.innerHTML = `<p class="calm-line">${icon(r.ok === false ? 'triangle-alert' : 'circle-check')}${esc(r.message || 'Done')}</p>${outBox(r.lines)}`;
      toast(r.message || 'Done');
      return r;
    } catch (e) {
      if (box) box.innerHTML = `<p class="calm-line">${icon('triangle-alert')}${esc(e.message || e)}</p>`;
      toast(e.message || String(e));
      return null;
    } finally { btn.disabled = false; grid.__busy = false; }
  }

  const onInput = e => {
    const card = e.target.closest('.sx'); if (card && e.target.matches('input, select')) card.classList.add('lx-dirty');
    // Add someone, "Make it for me": suggest a login from the display name until the owner types one
    if (e.target.id === 'lx-disp') { const lg = grid.querySelector('input#lx-login'); if (lg && !lg.dataset.typed) lg.value = loginFrom(e.target.value); }
    if (e.target.id === 'lx-login' && e.type === 'input') e.target.dataset.typed = '1';
  };
  // 10 Dec 2026: the browser-listens steps for a listener who isn't technical, with their API URL and token filled in
  // (docs/BROWSER-LISTENS.md#for-listeners). Copied only; never logged or saved.
  const listenMessage = r => [
    'To count the songs you play on YouTube in your browser:',
    '',
    '1. Install Web Scrobbler in Chrome, Edge, Firefox, Brave or Opera: https://github.com/web-scrobbler/web-scrobbler#installation',
    '2. Open Web Scrobbler\'s settings (puzzle-piece icon next to the address bar, then Web Scrobbler, then the gear) and go to Accounts.',
    '3. Under ListenBrainz choose "Use local instance". You do not need a ListenBrainz account.',
    '4. Paste these two and save:',
    '   API URL: ' + r.url,
    '   Token: ' + r.token,
    '5. Play a song on YouTube or YouTube Music past the halfway point. Your plays show in Home on the listener page the next morning.',
    '',
    'Keep the token to yourself. Help: https://github.com/1maginated/sonomill/blob/main/docs/BROWSER-LISTENS.md#for-listeners',
  ].join('\n');
  const showWelcome = (card, r) => {                   // keep it on screen through the 30 s refresh, until Hide
    const sx = card.closest('.sx'); sx.classList.add('lx-dirty');
    const box = card.querySelector('.lx-res');
    box.insertAdjacentHTML('beforeend', welcomeBox(r));
  };
  const onClick = async e => {
    const sb = e.target.closest('[data-do="blocked"]');
    if (sb) {
      const names = (grid.querySelector('#lx-blk').value || '').split(',').map(x => x.trim()).filter(Boolean);
      const body = { changes: { [BLK]: names } };
      sb.disabled = true; grid.__busy = true;
      const box = sb.closest('.sx-body').querySelector('.lx-res');
      try {
        let r;
        try { r = await post('/api/action/exposure/save', body); }
        catch (err) {
          if (!(err.status === 409 && err.data && err.data.needs_confirm)) throw err;
          if (!(await confirmDialog({ title: 'Save the logins that may never sign in?', message: err.data.needs_confirm, confirmLabel: 'Save' }))) return;
          r = await post('/api/action/exposure/save', Object.assign({ confirmed: true }, body));
        }
        toast((r && r.message) || 'Saved');
        sb.closest('.sx').classList.remove('lx-dirty');
        blk.names = null; await loadBlocked();
        const b = bodyOf(grid, 'blk'); if (b) b.innerHTML = blockedBody();
      } catch (err) {
        const msg = (err.data && err.data.error) || err.message || String(err);
        if (box) box.innerHTML = `<p class="calm-line">${icon('triangle-alert')}${esc(msg)}</p>`;
        toast('Not saved: ' + msg);
      } finally { sb.disabled = false; grid.__busy = false; }
      return;
    }
    const two = e.target.closest('[data-two], [data-two-off]');
    if (two) {                                         // 22 Dec 2026 (roadmap 56): saved through panels\two_step.py
      if (two.dataset.two !== undefined && two.getAttribute('aria-pressed') === 'true') return;
      const off = two.dataset.twoOff !== undefined;
      const action = off ? 'off' : 'require', body = off ? { id: two.dataset.twoOff } : { on: two.dataset.two === '1' };
      two.disabled = true;
      try {
        let r;
        try { r = await post('/api/action/two_step/' + action, body); }
        catch (err) {
          if (!(err.status === 409 && err.data && err.data.needs_confirm)) throw err;
          const title = off ? 'Turn off two-step sign-in?' : body.on ? 'Require it for admins?' : 'Stop requiring it?';
          if (!(await confirmDialog({ title, message: err.data.needs_confirm, confirmLabel: off ? 'Turn it off' : body.on ? 'Require it' : 'Stop requiring it' }))) return;
          r = await post('/api/action/two_step/' + action, Object.assign({ confirmed: true }, body));
        }
        toast((r && r.message) || 'Saved');
        await loadTwoStep();
        const b = bodyOf(grid, 'two'); if (b) b.innerHTML = twoStepBody();
      } catch (err) { toast((err.data && err.data.error) || err.message || String(err)); }
      finally { two.disabled = false; }
      return;
    }
    const tg = e.target.closest('[data-en], [data-mu], [data-pool], [data-ramp], [data-hide]');
    if (tg) {
      const grp = tg.parentElement;
      if (tg.dataset.en !== undefined) { grp.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === tg))); tg.closest('.sx').classList.add('lx-dirty'); return; }
      const key = tg.dataset.mu !== undefined ? 'multiuser' : tg.dataset.ramp !== undefined ? 'new_listener_ramp' : tg.dataset.hide !== undefined ? 'hide_listener_titles' : 'owner_pool_rule';
      const on = (tg.dataset.mu || tg.dataset.pool || tg.dataset.ramp || tg.dataset.hide) === '1';
      if (tg.getAttribute('aria-pressed') === 'true') return;
      const r = await run(tg, 'switch', { key, on });
      if (r) again();
      return;
    }
    const mb = e.target.closest('[data-mode]');
    if (mb && last && last.data) {                     // Add someone: make the account / they already have one
      if (mb.dataset.mode === st.mode) return;
      const keep = ['#lx-disp', '#lx-uid', '#lx-yt', '#lx-name'].map(id => [id, (grid.querySelector(id) || {}).value || '']);
      st.mode = mb.dataset.mode;
      put(grid, addTab(last.data, st));
      keep.forEach(([id, v]) => { const x = grid.querySelector(id); if (x && v) x.value = v; });
      const lg = grid.querySelector('input#lx-login'), dp = grid.querySelector('#lx-disp');
      if (lg && dp && dp.value) lg.value = loginFrom(dp.value);
      if (keep.some(([, v]) => v)) { const f = grid.querySelector('#lx-disp'); if (f) f.closest('.sx').classList.add('lx-dirty'); }
      return;
    }
    const b = e.target.closest('[data-do]'); if (!b) return;
    const d = last && last.data; if (!d) return;
    const card = b.closest('[data-uid]'), uid = card && card.dataset.uid;
    const k = b.dataset.do;
    if (k === 'copygrant') { copyText(d.grant); toast('Grant copied'); return; }
    if (k === 'setport') {                              // 24 Nov 2026: the outside port of the fast song path
      const inp = grid.querySelector('#lx-port');
      const r = await run(b, 'set_port', { port: (inp && inp.value || '').trim() });
      if (r) { if (inp) inp.closest('.sx').classList.remove('lx-dirty'); w.refresh(); }
      return;
    }
    if (k === 'pauseall') { if (await run(b, 'switch', { key: 'multiuser', on: false })) again(); return; }
    if (k === 'reset_approve' || k === 'reset_deny') { if (await run(b, k, { id: b.dataset.rid })) again(); return; }
    if (k === 'log') {
      const r = await run(b, 'log', { uid, log: b.dataset.log });
      if (r) {                                                  // keep it on screen through the 30 s refresh, until Hide
        card.closest('.sx').classList.add('lx-dirty');
        card.querySelector('.lx-res').insertAdjacentHTML('beforeend', '<div class="lx-btns"><button type="button" class="btn" data-hide>Hide</button></div>');
      }
      return;
    }
    if (k === 'save') { if (await run(b, 'update', Object.assign({ uid }, collect(card)))) again(); return; }
    if (k === 'check' || k === 'checkread') { await run(b, 'check', { uid, read: k === 'checkread' }); return; }
    if (k === 'library') { await run(b, 'library', { uid }); return; }   // 22 Nov 2026: retry Add's library step (dry run, then confirm)
    if (k === 'preview') { await run(b, 'preview', { uid }); return; }
    if (k === 'link' || k === 'srclink') {
      const { promptDialog } = await import('../ui/confirm.js');
      const v = await promptDialog({ title: 'New playlist link', message: b.dataset.owner === '1' ? 'YouTube playlist link. Owner playlists use your saved cookies if needed.' : 'Public or unlisted YouTube playlist link.', confirmLabel: 'Next' });
      if (v) { if (await run(b, 'link', { uid, sid: b.dataset.sid || '', youtube: v.trim() })) again(); }
      return;
    }
    if (k === 'srcremove') { if (await run(b, 'remove_source', { uid, sid: b.dataset.sid })) again(); return; }
    if (k === 'srcadd') {
      const yt = card.querySelector('[data-newyt]'), nm = card.querySelector('[data-newname]');
      const r = await run(b, 'add_source', { uid, youtube: (yt.value || '').trim(), name: (nm.value || '').trim() });
      if (r) { yt.value = ''; nm.value = ''; again(); }
      return;
    }
    if (k === 'precheck') {
      const lg = grid.querySelector('input#lx-login');
      b.disabled = true; st.pre = null; fillPre();
      await precheck(st.mode === 'create' && lg && lg.value.trim() ? lg.value.trim() : null);
      b.disabled = false; return;
    }
    if (k === 'welcome' || k === 'password') {         // 22 Nov 2026: the setup message again, or a new password with it
      const r = await run(b, k, { uid });
      if (r && r.welcome) showWelcome(card, r);
      return;
    }
    if (k === 'token') {
      const r = await run(b, 'token', { uid });
      if (r && r.token) {
        const box = card.querySelector('.lx-res');
        card.closest('.sx').classList.add('lx-dirty');          // keep it on screen until Hide
        box.innerHTML = `<div class="lx-gap"><p><b>Connect Web Scrobbler.</b> Install <a href="https://github.com/web-scrobbler/web-scrobbler#installation" target="_blank" rel="noopener">Web Scrobbler</a> in that browser, then open its account settings and choose <b>ListenBrainz &gt; Use local instance</b>. Paste the API URL and token below. Check that the API URL works from where they listen (home Wi-Fi, tailnet or HTTPS <code>/listen/</code>): <a href="https://github.com/1maginated/sonomill/blob/main/docs/BROWSER-LISTENS.md#2-make-sure-their-browser-can-reach-the-server" target="_blank" rel="noopener">browser listens guide</a>. <b>Copy setup message</b> gives them plain steps with both filled in; send it privately.</p></div>
          <div class="kvgrid lx-gap"><span>API URL</span><b><code>${esc(r.url)}</code></b><span>Token</span><b><code>${esc(r.token)}</code></b></div>
          <div class="lx-btns"><button type="button" class="btn pri" data-copymsg="${esc(listenMessage(r))}">Copy setup message</button><button type="button" class="btn" data-copy="${esc(r.url)}" data-what="API URL">Copy API URL</button><button type="button" class="btn" data-copy="${esc(r.token)}">Copy token</button><button type="button" class="btn" data-hide>Hide</button></div>`;
      }
      return;
    }
    if (k === 'forget') { if (await run(b, 'forget_token_file', { uid })) again(); return; }
    if (k === 'remove') { if (await run(b, 'remove', { uid })) again(); return; }
    if (k === 'devices') {
      const ips = Array.from(grid.querySelectorAll('[data-ip]:checked')).map(x => x.dataset.ip);
      if (await run(b, 'devices', { ips })) again();
      return;
    }
    if (k === 'add' && st.mode === 'create') {
      const v = id => (grid.querySelector(id) || {}).value || '';
      const r = await run(b, 'add', { create: true, uid: v('#lx-uid').trim(), display: v('#lx-disp').trim(), nd_login: v('#lx-login').trim().toLowerCase(),
        password: v('#lx-pw'), youtube: v('#lx-yt').trim(), name: v('#lx-name').trim() });
      if (r && r.welcome) {                            // the password is shown here once: stay on this page until Hide
        const pw = grid.querySelector('#lx-pw'); if (pw) pw.value = '';
        showWelcome(b.closest('.sx-body'), r);
        b.closest('.sx-body').querySelector('.lx-res').insertAdjacentHTML('beforeend', `<p class="lx-gap"><a href="#/listeners">Go to their card on People</a> (copy the message first).</p>`);
      }
      return;
    }
    if (k === 'add') {
      const v = id => (grid.querySelector(id) || {}).value || '';
      const r = await run(b, 'add', { uid: v('#lx-uid').trim(), display: v('#lx-disp').trim(), nd_login: v('#lx-login').trim(), youtube: v('#lx-yt').trim(), name: v('#lx-name').trim() });
      if (r) grid.querySelectorAll('.lx-dirty').forEach(x => x.classList.remove('lx-dirty'));
      // 21 Nov 2026 (review fix): ok:false means they were added but their own library is not set up; stay so the command stays readable
      if (r && r.ok !== false) setTimeout(() => { location.hash = '#/listeners'; }, 1800);
    }
  };
  const onCopy = e => {
    const c = e.target.closest('[data-copy]'); if (c) { copyText(c.dataset.copy); toast((c.dataset.what || 'Token') + ' copied'); return; }
    const m = e.target.closest('[data-copymsg]'); if (m) { copyText(m.dataset.copymsg); toast('Message copied'); return; }
    const u = e.target.closest('[data-copyurl]'); if (u) { copyText(u.dataset.copyurl); toast('Link copied'); return; }
    const h = e.target.closest('[data-hide]'); if (h) { const sx = h.closest('.sx'); h.closest('.lx-res').innerHTML = ''; sx.classList.remove('lx-dirty'); }
  };
  // 22 Nov 2026: remember each card's fold (toggle does not bubble, so listen in the capture phase) and jump from the index
  // A <details> drawn with `open` fires toggle too; that one matches data-drawn and is not a choice, so it is not kept
  // (otherwise the default would freeze at whatever the first draw showed).
  const onFold = e => {
    const m = e.target.closest && e.target.closest('details.lx-more'); if (!m) return;
    if (String(+m.open) === m.dataset.drawn && !cardOpen.has(m.dataset.more)) return;
    cardOpen.set(m.dataset.more, m.open);
  };
  const onJump = e => {
    const j = e.target.closest('[data-jump]'); if (!j) return;
    const m = grid.querySelector(`details.lx-more[data-more="${CSS.escape(j.dataset.jump)}"]`); if (!m) return;
    m.open = true; cardOpen.set(j.dataset.jump, true);
    m.closest('.sx').scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  };
  grid.addEventListener('input', onInput);
  grid.addEventListener('change', onInput);
  grid.addEventListener('click', onClick);
  grid.addEventListener('click', onCopy);
  grid.addEventListener('click', onJump);
  grid.addEventListener('toggle', onFold, true);
  return () => { w.stop(); stopW(); grid.removeEventListener('input', onInput); grid.removeEventListener('change', onInput); grid.removeEventListener('click', onClick); grid.removeEventListener('click', onCopy);
    grid.removeEventListener('click', onJump); grid.removeEventListener('toggle', onFold, true); };
}
