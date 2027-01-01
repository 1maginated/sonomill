// schedulesettings.js - Settings > Schedule (14 Dec 2026, roadmap item 41a). When each timed job runs: on or off, how often
// (every few minutes or hours, daily, or on chosen weekdays), the time, and when it runs next.
// Data and actions: panels/schedule.py (list, save, reset). Rules live in sonomill/settings/schedule.py: heavy jobs may not start
// within a set number of minutes of each other, and the server refuses a change that would stack them.
import { esc } from '../util.js';
import { post } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { toast } from '../ui/toast.js';
import { confirmDialog } from '../ui/confirm.js';

const URL_ACT = a => '/api/action/schedule/' + a;
const DAY_NAMES = { mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun' };

// 26 Dec 2026: the server's own clock, as the card's heading says. The time comes with the server's offset ("...T03:30:00+00:00"), and
// reading that offset moved it into the browser's zone: "Next run 11:30 PM" beside "Usual time 03:30". So the offset is left out.
function when(iso) {
  if (!iso) return '';
  const d = new Date(String(iso).slice(0, 19));
  if (isNaN(d)) return '';
  return d.toLocaleString(undefined, { weekday: 'short', hour: '2-digit', minute: '2-digit' });
}

function usual(d) {
  if (!d.enabled) return 'off';
  if (d.kind === 'every') return 'every ' + d.value;
  if (d.kind === 'daily') return 'daily at ' + d.value;
  if (d.kind === 'weekly') { const [days, t] = d.value.split(' '); return days.split(',').map(x => DAY_NAMES[x] || x).join(', ') + ' at ' + t; }
  return d.kind + ' ' + d.value;
}

function row(j, days) {
  const id = esc(j.name);
  const kind = j.kind === 'cron' ? 'cron' : j.kind;
  const [wdays, wtime] = j.kind === 'weekly' ? j.value.split(' ') : ['', ''];
  const time = j.kind === 'daily' ? j.value : wtime || '03:00';
  const every = j.kind === 'every' ? j.value : '1h';
  const picked = new Set((wdays || 'mon').split(','));
  const changed = usual({ kind: j.kind, value: j.value, enabled: j.enabled }) !== usual(j.default);
  const opts = kind === 'cron' ? '' : `
    <div class="sc-how" role="group" aria-label="How often">
      <label class="sc-lab" for="sc-k-${id}">How often</label>
      <select class="inp plain" id="sc-k-${id}" data-f="kind">
        <option value="every"${kind === 'every' ? ' selected' : ''}>Every few minutes or hours</option>
        <option value="daily"${kind === 'daily' ? ' selected' : ''}>Daily</option>
        <option value="weekly"${kind === 'weekly' ? ' selected' : ''}>On chosen days</option>
      </select>
      <span class="sc-every"${kind === 'every' ? '' : ' hidden'}><label class="sc-lab" for="sc-e-${id}">Every</label>
        <input class="inp plain sc-short" id="sc-e-${id}" data-f="every" value="${esc(every)}" maxlength="6" spellcheck="false" placeholder="15m or 2h"></span>
      <span class="sc-days"${kind === 'weekly' ? '' : ' hidden'}>${days.map(d => `<label class="sc-day"><input type="checkbox" data-day="${d}"${picked.has(d) ? ' checked' : ''}> ${DAY_NAMES[d]}</label>`).join('')}</span>
      <span class="sc-time"${kind === 'every' ? ' hidden' : ''}><label class="sc-lab" for="sc-t-${id}">At</label>
        <input class="inp plain sc-short" id="sc-t-${id}" type="time" data-f="time" value="${esc(time)}"></span>
    </div>`;
  return `<li class="sc-row" data-job="${id}" data-kind="${esc(j.kind)}">
    <div class="sc-head"><label class="sc-on"><input type="checkbox" data-f="enabled"${j.enabled ? ' checked' : ''}> <b>${esc(j.title)}</b></label>
      ${j.heavy ? '<span class="faint">Heavy</span>' : ''}${j.enabled ? '' : statusPill('idle', 'Off')}</div>
    <p class="sx-foot">${j.enabled && j.next_run ? 'Next run ' + esc(when(j.next_run)) + '. ' : ''}Usual time: ${esc(usual(j.default))}.
      ${kind === 'cron' ? ' Runs on a cron line, so only on or off can be changed here.' : ''}</p>
    ${opts}
    <div class="sc-act"><button type="button" class="btn pri sm" data-save>Save</button>${changed ? '<button type="button" class="btn sm" data-reset>Usual time</button>' : ''}</div>
  </li>`;
}

// 28 Dec 2026: a server whose jobs are started by Windows scheduled tasks. Each job says when its task runs; the time is changed in
// Task Scheduler, so there is nothing to fill in here. tasks: this job's own, or null when Windows didn't answer.
function windowsRow(j, tasks) {
  const at = t => { const w = t.times.map(x => (x.kind === 'other' ? x.value : usual({ enabled: true, ...x }))).filter(Boolean); return w.length ? w.join(' and ') : 'at times only Task Scheduler shows'; };
  const line = t => `Windows task “${esc(t.name)}”${t.on ? '' : ' (switched off)'}: ${esc(at(t))}.${t.next ? ' Next run ' + esc(when(t.next)) + '.' : ''}`;
  const off = tasks && tasks.length && !tasks.some(t => t.on);
  return `<li class="sc-row sc-win" data-job="${esc(j.name)}">
    <div class="sc-head"><b>${esc(j.title)}</b>${off ? statusPill('idle', 'Off') : ''}</div>
    ${!tasks ? '' : tasks.length ? tasks.map(t => `<p class="sx-foot">${line(t)}</p>`).join('') : '<p class="sx-foot">No Windows task found for this job.</p>'}
  </li>`;
}

function read(li) {
  const out = { enabled: li.querySelector('[data-f=enabled]').checked };
  const k = li.querySelector('[data-f=kind]');
  if (!k) return out;
  if (k.value === 'every') out.every = li.querySelector('[data-f=every]').value.trim();
  else if (k.value === 'daily') out.daily = li.querySelector('[data-f=time]').value;
  else {
    const days = [...li.querySelectorAll('[data-day]:checked')].map(c => c.dataset.day);
    out.weekly = days.join(',') + ' ' + li.querySelector('[data-f=time]').value;
  }
  return out;
}

// what stands in a job's fields, and putting it back after the list is drawn again
const raw = li => JSON.stringify(Array.from(li.querySelectorAll('input, select')).map(x => (x.type === 'checkbox' ? x.checked : x.value)));
function show(li) {
  const k = li.querySelector('[data-f=kind]'); if (!k) return;
  li.querySelector('.sc-every').hidden = k.value !== 'every';
  li.querySelector('.sc-days').hidden = k.value !== 'weekly';
  li.querySelector('.sc-time').hidden = k.value === 'every';
}
function putBack(li, text) {
  const v = JSON.parse(text);
  li.querySelectorAll('input, select').forEach((x, i) => { if (x.type === 'checkbox') x.checked = v[i]; else x.value = v[i]; });
  show(li);
}

export function mount(root) {
  let alive = true, drawn = new Map();
  root.innerHTML = `<section class="card" aria-labelledby="sc-t"><div class="chead"><span class="ico">${icon('clock')}</span><div class="ct">
      <h3 id="sc-t">Job times</h3><div class="sum">When each job runs, and when it runs next. Times are this server’s local time.</div></div></div>
    <div id="sc-body"><p class="calm">Loading…</p></div></section>`;
  const body = root.querySelector('#sc-body');

  // saved: the job that was just saved or put back; changes to the others that aren't saved yet stay
  function draw(d, saved) {
    const jobs = () => Array.from(body.querySelectorAll('.sc-row:not(.sc-win)')), typed = jobs().filter(li => li.dataset.job !== saved && raw(li) !== drawn.get(li.dataset.job)).map(li => [li.dataset.job, raw(li)]);
    put(d);
    drawn = new Map(jobs().map(li => [li.dataset.job, raw(li)]));
    typed.forEach(([job, text]) => { const li = jobs().find(x => x.dataset.job === job); if (li) putBack(li, text); });
  }
  function put(d) {
    if (d.by_windows) {
      body.innerHTML = `<p class="calm sc-warn">${d.windows ? 'Windows starts these jobs on this server. To change a time, open Task Scheduler in Windows.'
        : 'Windows starts these jobs on this server, but it didn’t say when. Look in Task Scheduler in Windows, or open this page again.'}</p>
        <ul class="sc-list">${d.jobs.map(j => windowsRow(j, d.windows && (d.windows[j.name] || []))).join('')}</ul>`;
      return;
    }
    const warn = d.running ? '' : '<p class="calm sc-warn">Sonomill’s scheduler isn’t running, so none of these jobs start by themselves. These times apply once it runs.</p>';
    body.innerHTML = `${warn}<ul class="sc-list">${d.jobs.map(j => row(j, d.days)).join('')}</ul>
      <p class="sx-foot">Heavy jobs fill the library or the data drive, so they start at least ${esc(d.gap)} minutes apart. Changes are saved in
      <code>schedule.json</code> and used within a minute.</p>`;
  }

  async function load() {
    try {
      const d = await post(URL_ACT('list'), {});
      if (alive) draw(d);
    } catch (e) {
      if (alive) body.innerHTML = `<p class="calm">Unavailable: ${esc(e.message || e)}</p>`;
    }
  }

  async function act(name, payload) {
    try {
      const r = await post(URL_ACT(name), payload);
      toast(r.message || 'Saved');
      if (r.data && alive) draw(r.data, payload.job || Object.keys(payload.changes)[0]); else await load();
    } catch (e) {
      if (e.status === 409 && e.data && e.data.needs_confirm) {
        if (!await confirmDialog({ title: 'Change job times?', message: e.data.needs_confirm, confirmLabel: 'Save' })) return;
        return act(name, Object.assign({}, payload, { confirmed: true }));
      }
      toast(e.message || 'Not saved');
    }
  }

  const onChange = ev => {
    if (ev.target.closest('[data-f=kind]')) show(ev.target.closest('.sc-row'));
  };
  const onClick = ev => {
    const li = ev.target.closest('.sc-row');
    if (!li) return;
    if (ev.target.closest('[data-save]')) {
      const c = read(li);
      if (c.weekly !== undefined && c.weekly.startsWith(' ')) { toast('Pick at least one day.'); return; }
      act('save', { changes: { [li.dataset.job]: c } });
    } else if (ev.target.closest('[data-reset]')) act('reset', { job: li.dataset.job });
  };
  root.addEventListener('change', onChange);
  root.addEventListener('click', onClick);
  load();
  return () => { alive = false; root.removeEventListener('change', onChange); root.removeEventListener('click', onClick); };
}
