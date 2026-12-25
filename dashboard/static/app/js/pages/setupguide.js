// setupguide.js - Settings > Get started (15 Dec 2026, roadmap 44c): the admin's first-run guide.
// The checks run on the server (admin_setup.py, read through the "setup" panel); this page only draws them and sends the guide's
// own small actions (skip, later, hide, "I've kept the password", "I got it"). Three steps act right here: "This is me" signs in
// to Navidrome once (listeners panel, link_me), "Your first playlist" saves the link (listeners panel, add_source, 21 Dec 2026:
// adding it on People left the guide) and "First sync" asks the scheduler to start the sync now (tasks panel, run_now).
// Every other step opens the screen that already does it, and that screen shows a way back here (app.js, guideback).
// "Preview as a new admin" (22 Dec 2026, roadmap 65b) walks the same page with made-up answers: every press goes to the panel's
// "preview" action, which reads and writes nothing, and no other address is called.
// Plan: docs/designs/admin-onboarding.md.
import { esc } from '../util.js';
import { plural } from '../ui/sections.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';
import { statusPill } from '../ui/pill.js';
import { pageDef, tabsFor } from '../pages.js';
import { hrefFor, go } from '../router.js';
import { previewLink, listenerUrl } from '../ui/previewlink.js';
import { resticWords, resticButton, getRestic } from '../ui/resticget.js';

const WORD = { done: 'Done', todo: 'Not yet', unknown: "Can't tell", skipped: 'Skipped', later: 'Later' };
const OPEN = {   // the button that opens a step's own screen
  me: 'Open People', music: 'Open Storage', playlist: 'Open People', sync: 'Open Schedule', backups: 'Open Storage and backups',
  alerts: 'Open Alerts', contact: 'Open Services and keys', phone: 'Open Connections', radar: 'Open Mixes and Discovery', browser: 'Open People',
};

// '#/listeners/people' for a step's "where", or '' when that screen is hidden here (the /sonomill/admin proxy hides some)
export function whereHref(where) {
  const [page, tab = ''] = String(where || '').split('/');
  if (!page || !pageDef(page)) return '';
  if (tab && !tabsFor(page).some(t => t.id === tab)) return '';
  return hrefFor(page, tab);
}

const mark = (s, n) => s.status === 'done'
  ? `<span class="sg-mark" data-s="done" aria-hidden="true">${icon('check')}</span>`
  : `<span class="sg-mark" data-s="${esc(s.status)}" aria-hidden="true">${n}</span>`;

function meForm() {
  const proxied = !!globalThis.SONO_ADMIN;   // through the listener page, the server already knows who is signed in
  // 21 Dec 2026 (onboarding testing, 11): the account comes from Navidrome; Sonomill can't make the first one
  return `<form class="sg-form" data-me>
      ${proxied ? '' : '<p class="sx-foot">Use the account you made in Navidrome. On a new Navidrome, open it once and create the first user there, then come back.</p>'}
      ${proxied ? '' : '<label class="sg-lab" for="sg-user">Your Navidrome user name</label><input class="inp plain" id="sg-user" name="username" autocomplete="username" required>'}
      <label class="sg-lab" for="sg-pass">Your Navidrome password</label>
      <input class="inp plain" id="sg-pass" name="password" type="password" autocomplete="current-password" required>
      <p class="sx-foot">Sonomill checks it with Navidrome and keeps it in a file only this computer's account can read, for its
        own jobs. It's never shown again or sent anywhere else.</p>
      <div class="sg-acts"><button type="submit" class="btn pri sm">This is me</button></div></form>`;
}

function playlistForm() {
  return `<form class="sg-form" data-playlist>
      <label class="sg-lab" for="sg-pl-link">YouTube playlist link</label>
      <input class="inp plain" id="sg-pl-link" name="youtube" type="url" inputmode="url" placeholder="https://www.youtube.com/playlist?list=…" required>
      <label class="sg-lab" for="sg-pl-name">Name <span class="sg-opt">(optional)</span></label>
      <input class="inp plain" id="sg-pl-name" name="name" maxlength="60" autocomplete="off">
      <p class="sx-foot">Any playlist works. You can add more later on Listeners &gt; People.</p>
      <details class="more-d"><summary>My playlist is on Spotify</summary>
        <ol class="sx-foot">
          <li>Make a free account at <a href="https://soundiiz.com/" target="_blank" rel="noopener noreferrer">Soundiiz</a> and connect Spotify and YouTube Music there. Spotify Premium isn't needed.</li>
          <li>Choose Sync. Pick your playlist, a new YouTube Music playlist, "replace" and daily.</li>
          <li>In YouTube Music, set the new playlist to Unlisted, copy its link and paste it above.</li>
        </ol>
        <p class="sx-foot">The free plan keeps one playlist of up to 200 songs in step.</p></details>
      <div class="sg-acts"><button type="submit" class="btn pri sm">Add playlist</button></div></form>`;
}

// 21 Dec 2026 (onboarding testing): a step's own screen shows "Back to Get started" (app.js reads this key)
export const GUIDE_BACK_KEY = 'sono.guideBack';
const markBack = () => { try { sessionStorage.setItem(GUIDE_BACK_KEY, String(Date.now())); } catch (e) { /* private mode */ } };

function stepHtml(s, n, st, steps) {
  const href = whereHref(s.where), open = !(s.status === 'done' || s.status === 'skipped');
  const acts = [];
  // 21 Dec 2026 (testing, 12): "Start it now" only once there is a playlist to sync
  const havePlaylist = (steps || []).some(x => x.id === 'playlist' && x.status === 'done');
  if (s.id === 'sync' && open && havePlaylist) acts.push('<button type="button" class="btn pri sm" data-run-sync>Start it now</button>');
  if (s.id === 'backups' && open && !st.kept_password) acts.push('<button type="button" class="btn sm" data-do="kept_password">I\'ve kept the password</button>');
  // 22 Dec 2026 (from the fresh-install test): first a topic, then a test, then "I got the test"
  if (s.id === 'alerts' && open && s.can_test) acts.push(`<button type="button" class="btn sm${s.tested ? '' : ' pri'}" data-test-alert>${s.tested ? 'Send it again' : 'Send a test'}</button>`);
  if (s.id === 'alerts' && open && s.tested && !st.alert_seen) acts.push('<button type="button" class="btn sm" data-do="alert_seen">I got the test</button>');
  if (s.id === 'sync' && s.youtube) acts.push('<a class="btn sm" data-guide-open href="#/settings/sources">YouTube sign-in</a>');
  // 23 Dec 2026 (roadmap 81): the steps are on the listener page, the same card every listener has
  const own = s.id === 'browser' && open && s.page ? `<a class="btn pri sm" data-guide-open href="${esc(s.page)}" target="_blank" rel="noreferrer">${icon('external-link')}Set it up</a>` : '';
  if (own) acts.push(own);
  else if (href && open && s.id !== 'me' && s.id !== 'playlist') acts.push(`<a class="btn sm" data-guide-open href="${esc(href)}">${esc(OPEN[s.id] || 'Open')}</a>`);
  if (s.kind === 'recommended' && s.status === 'skipped') acts.push(`<button type="button" class="btn sm" data-do="unskip" data-step="${esc(s.id)}">Undo skip</button>`);
  else if (s.kind === 'recommended' && open) acts.push(`<button type="button" class="btn sm sg-quiet" data-do="skip" data-step="${esc(s.id)}">Skip</button>`);
  if (s.id === 'backups' && open) {   // 21 Dec 2026 (onboarding testing, 14): Back up now makes the first backup and its
    const keep = acts.filter(a => s.key_ready !== false || !a.includes('data-do="kept_password"'));   // password; the
    acts.splice(0, acts.length, ...keep);                                     // "kept it" button waits until one exists
    if (s.restic) acts.unshift(resticButton(s.restic, ' sm'));          // 25 Dec 2026 (roadmap 71): first the program itself
    if (s.can_back_up) acts.unshift('<button type="button" class="btn pri sm" data-run-job="backup">Back up now</button>');
  }
  return `<li class="sg-step" data-s="${esc(s.status)}" id="sg-${esc(s.id)}">
      ${mark(s, n)}
      <div class="sg-main"><div class="sg-txt">
        <div class="sg-top"><h4 class="sg-t">${esc(s.title)}</h4><span class="sg-word">${esc(WORD[s.status] || s.status)}</span></div>
        ${open ? `<p class="sg-why">${esc(s.why)}</p>` : ''}
        ${s.restic && open ? `<p class="sg-now">${resticWords(s.restic)}</p>` : s.text ? `<p class="sg-now">${esc(s.text)}</p>` : ''}
        </div><div class="sg-side">
        ${s.id === 'me' && open ? meForm() : ''}
        ${s.id === 'playlist' && open ? playlistForm() : ''}
        ${acts.length ? `<div class="sg-acts">${acts.join('')}</div>` : ''}
        <p class="sg-msg" data-msg="${esc(s.id)}" role="status" hidden></p>
      </div></div></li>`;
}

function laterHtml(s) {
  const href = whereHref(s.where);
  // 15 Dec 2026: a Later step can carry a live state (the second computer: Connected, Switched off, Not reachable)
  const badge = s.badge ? statusPill(s.tone || 'info', s.badge) : '';
  return `<li class="sg-later"><div><b>${esc(s.title)}</b><span>${esc(s.why)}</span>${badge ? `<p class="sg-badge">${badge}</p>` : ''}</div>
    ${href ? `<a class="ib flat" data-guide-open href="${esc(href)}" aria-label="Open ${esc(s.title)}">${icon('arrow-right')}</a>` : ''}</li>`;
}

function previewHtml(d) {
  if (d.preview) {
    return `<div class="sg-preview" role="status"><p><b>Preview.</b> This is Get started on a brand-new install, with made-up answers. Press through the steps:
      nothing is saved, sent or started.</p><button type="button" class="btn sm" data-preview="close">Close preview</button></div>`;
  }
  return `<h3 class="sg-h">See what new people see</h3><p class="sx-foot">Nothing is saved in a preview.</p>
    <div class="sg-acts"><button type="button" class="btn sm" data-preview="open">Preview as a new admin</button>${previewLink(d.listener_page)}</div>`;
}

// 23 Dec 2026 (fresh-install test: "when does the setup tell me the user dash exists?")
function listenerPageHtml(d) {
  if (d.preview || !d.listener_page) return '';
  const u = listenerUrl(d.listener_page), on = d.listener_page.enabled;
  return `<h3 class="sg-h">Your listener page</h3>
    <p class="sg-lede">This page is for running Sonomill. The listener page is the one for listening: your mixes, your week, and a place to
      search and ask for songs. Everyone you invite gets their own. Sign in there with your Navidrome account.</p>
    ${u ? `<div class="sg-acts"><a class="btn sm" href="${esc(u)}" target="_blank" rel="noreferrer">${icon('external-link')}Open the listener page</a></div>`
      : `<p class="sx-foot">${on ? "To open it, use the server's own computer, or see Settings &gt; Connections for other devices." : 'It is switched off now: Settings &gt; Connections.'}</p>`}`;
}

export function guideHtml(d) {
  const sm = d.summary, st = d.state || {};
  const req = d.steps.filter(s => s.kind === 'required'), rec = d.steps.filter(s => s.kind === 'recommended');
  const later = d.steps.filter(s => s.kind === 'later');
  for (const s of rec) if (s.id === 'browser') s.page = d.listener_page ? listenerUrl(d.listener_page, undefined, undefined, '?youtube') : '';
  const track = req.map(s => `<span class="sg-seg" data-on="${s.status === 'done' ? 1 : 0}"></span>`).join('');
  const head = sm.done
    ? `<div class="sg-head"><div class="sg-fig">You're set</div><p class="sg-lede">Sonomill has your account, your music folder, your playlist and its first sync.
        What's below is up to you.</p></div>`
    : `<div class="sg-head"><div class="sg-fig" aria-label="${sm.required_done} of ${sm.required_total} required steps done">${sm.required_done}<span> of ${sm.required_total}</span></div>
        <div class="sg-track" aria-hidden="true">${track}</div>
        <p class="sg-lede">${plural(sm.required_total - sm.required_done, 'One step is', `${sm.required_total - sm.required_done} steps are`)} left before Sonomill plays. ${sm.next ? 'Next: ' + esc(sm.next.title) + '.' : ''}</p>
        <p class="sx-foot">New install: some checks on Home and System &gt; Health stay red until the first sync and the first night's backup.
          They turn green by themselves once these steps are done.</p></div>`;
  const dismiss = sm.done || d.preview ? '' : (st.hidden || st.later
    ? '<button type="button" class="btn sm sg-quiet" data-do="show">Show it on Home again</button>'
    : '<button type="button" class="btn sm" data-do="later">I\'ll do this later</button><button type="button" class="btn sm sg-quiet" data-do="hide">Don\'t show this again</button>');
  return `${d.preview ? previewHtml(d) : ''}${head}
    <h3 class="sg-h">Needed</h3><ol class="sg-list">${req.map((s, i) => stepHtml(s, i + 1, st, d.steps)).join('')}</ol>
    ${listenerPageHtml(d)}
    <h3 class="sg-h">Recommended</h3><ol class="sg-list" start="5">${rec.map((s, i) => stepHtml(s, i + 1 + req.length, st, d.steps)).join('')}</ol>
    <h3 class="sg-h">Later, when you want</h3><ul class="sg-laters">${later.map(laterHtml).join('')}</ul>
    ${dismiss ? `<div class="sg-acts sg-foot">${dismiss}</div>` : ''}
    ${d.preview ? '' : previewHtml(d)}`;
}

export function mount(root) {
  let alive = true, pv = null;      // pv: the preview's own made-up answers, or null on the real guide
  root.innerHTML = `<section class="card sg" aria-labelledby="sg-title"><div class="chead"><span class="ico">${icon('circle-check')}</span><div class="ct">
      <h3 id="sg-title">Get started</h3><div class="sum">The steps a new Sonomill needs, checked by themselves each time you open this.</div></div></div>
    <div id="sg-body"><p class="calm">Checking your setup…</p></div></section>`;
  const body = root.querySelector('#sg-body');
  let timer = 0;                    // while songs download, the page looks again by itself
  const typing = () => [...body.querySelectorAll('input')].some(i => i.value || i === document.activeElement);
  const again = d => {
    clearTimeout(timer);
    if (!alive || pv || !d.steps.some(s => s.id === 'sync' && s.busy && s.status !== 'done')) return;
    timer = setTimeout(() => (typing() ? again(d) : load()), 15000);
  };
  const draw = d => {
    if (!alive || !d || !d.steps || !!d.preview !== !!pv) return;      // a real answer that comes back late never replaces the preview
    again(d);
    body.innerHTML = guideHtml(d);
    // nobody should type a real password or link into a preview
    if (pv) body.querySelectorAll('input').forEach(i => { i.disabled = true; i.required = false; i.placeholder = 'Not needed in the preview'; });
  };
  const say = (id, msg) => { const p = body.querySelector(`[data-msg="${id}"]`); if (p) { p.textContent = msg; p.hidden = !msg; } };
  const backUpNow = async btn => {    // 21 Dec 2026 (onboarding testing, 14): the scheduler's backup job, now
    btn.disabled = true;
    try { say('backups', (await post('/api/action/tasks/run_now', { job: 'backup' })).message || 'Started.'); }
    catch (e) { say('backups', e.message || 'The backup did not start.'); }
    finally { btn.disabled = false; }
  };

  const fetchRestic = async btn => {
    if (!await getRestic(btn, msg => say('backups', msg)) || !alive) return;
    await load();
    say('backups', 'The backup program is ready. Press Back up now to make the first backup.');
  };

  const sendTest = async btn => {
    btn.disabled = true;
    say('alerts', 'Sending…');
    try {
      const m = (await post('/api/action/alert_settings/test', {})).message || 'Test sent.';
      await load();
      say('alerts', m);
    } catch (e) { say('alerts', e.message || 'The test was not sent.'); btn.disabled = false; }
  };

  async function load() {
    try { draw((await getJSON('/api/panel/setup?fresh=1')).data); }
    catch (e) { if (alive) body.innerHTML = `<p class="calm">Unavailable: ${esc(e.message || e)}</p>`; }
  }

  // one press in the preview: "finish" marks the step done, the guide's own small actions work on the made-up answers
  async function sample(what, step) {
    const top = !pv;
    pv = pv || { done: [], state: {} };
    try {
      const d = await post('/api/action/setup/preview', { done: pv.done, state: pv.state, do: what || '', step });
      if (!pv) return;
      pv = { done: d.done, state: d.sample_state };
      draw(d);
      if (top) root.scrollIntoView({ block: 'start' });
    } catch (e) { if (top) pv = null; toast(e.message || 'The preview did not open'); }
  }
  const stepOf = el => { const li = el.closest('.sg-step'); return li ? li.id.replace(/^sg-/, '') : ''; };
  function samplePress(ev, b, link) {
    if (link) {
      ev.preventDefault();
      if (stepOf(link)) sample('finish', stepOf(link));
      else toast('In the real guide this opens that screen.');
    } else if (b && b.dataset.do) sample(b.dataset.do, b.dataset.step);
    else if (b && b.type !== 'submit') sample('finish', stepOf(b));
  }

  async function guide(action, step) {
    try {
      draw(await post('/api/action/setup/' + action, step ? { step } : {}));
      if (action === 'later' || action === 'hide') { toast(action === 'later' ? 'The guide stays on Home until setup is done.' : 'Hidden. It stays here under Settings.'); go('overview', ''); }
    } catch (e) { toast(e.message || 'Not saved'); }
  }

  async function linkMe(form, confirmed) {
    const payload = { password: form.password.value };
    if (form.username) payload.username = form.username.value.trim();
    if (confirmed) payload.confirmed = true;
    const btn = form.querySelector('[type=submit]');
    btn.disabled = true;
    say('me', 'Checking with Navidrome…');
    try {
      const r = await post('/api/action/listeners/link_me', payload);
      form.password.value = '';
      say('me', r.message || 'Saved.');
      load();
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        say('me', '');
        if (await confirmDialog({ title: 'Is this your account?', message: e.data.needs_confirm, confirmLabel: 'This is me' })) return linkMe(form, true);
      } else say('me', e.message || 'Not saved');
    } finally { btn.disabled = false; }
  }

  async function addPlaylist(form, confirmed) {
    const payload = { uid: 'u1', youtube: form.youtube.value.trim(), name: form.name.value.trim() };   // u1: the owner (users.py)
    if (confirmed) payload.confirmed = true;
    const btn = form.querySelector('[type=submit]');
    btn.disabled = true;
    say('playlist', 'Saving…');
    try {
      const r = await post('/api/action/listeners/add_source', payload);
      form.youtube.value = ''; form.name.value = '';
      say('playlist', r.message || 'Saved.');
      load();
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        say('playlist', '');
        if (await confirmDialog({ title: 'Add this playlist?', message: e.data.needs_confirm, confirmLabel: 'Add playlist' })) return addPlaylist(form, true);
      } else say('playlist', e.message || 'Not saved');
    } finally { btn.disabled = false; }
  }

  async function runSync(btn) {
    btn.disabled = true;
    try {
      say('sync', (await post('/api/action/tasks/run_now', { job: 'library-sync' })).message || 'Started.');
      clearTimeout(timer);
      timer = setTimeout(() => { if (alive && !pv && !typing()) load(); }, 60000);      // it starts within a minute
    }
    catch (e) { say('sync', e.message || 'The sync did not start.'); }
    finally { btn.disabled = false; }
  }

  const onClick = ev => {
    const p = ev.target.closest('[data-preview]');
    if (p) { if (p.dataset.preview === 'open') sample(); else { pv = null; load(); } return; }
    if (pv && body.contains(ev.target)) return samplePress(ev, ev.target.closest('button'), ev.target.closest('a[data-guide-open]'));
    if (ev.target.closest('a[data-guide-open]')) { markBack(); return; }
    const b = ev.target.closest('button');
    if (!b || !body.contains(b)) return;
    if (b.dataset.do) guide(b.dataset.do, b.dataset.step);
    else if (b.hasAttribute('data-run-sync')) runSync(b);
    else if (b.hasAttribute('data-test-alert')) sendTest(b);
    else if (b.dataset.runJob === 'backup') backUpNow(b);
    else if (b.hasAttribute('data-get-restic')) fetchRestic(b);
  };
  const onSubmit = ev => {
    const f = ev.target.closest('form[data-me]'), pl = ev.target.closest('form[data-playlist]');
    if (pv && (f || pl)) { ev.preventDefault(); sample('finish', f ? 'me' : 'playlist'); }
    else if (f) { ev.preventDefault(); linkMe(f, false); }
    else if (pl) { ev.preventDefault(); addPlaylist(pl, false); }
  };
  root.addEventListener('click', onClick);
  root.addEventListener('submit', onSubmit);
  document.body.dataset.setupGuide = 'open';   // updatepopup.js waits while this is set
  try { sessionStorage.removeItem(GUIDE_BACK_KEY); } catch (e) { /* private mode */ }
  load();
  return () => { alive = false; clearTimeout(timer); delete document.body.dataset.setupGuide; root.removeEventListener('click', onClick); root.removeEventListener('submit', onSubmit); };
}
