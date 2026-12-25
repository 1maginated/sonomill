// listeningtest.js - Settings > Mixes and Discovery > Blind listening test (#/settings/listeningtest), 25 Dec 2026 (roadmap 79b).
// Data and actions: panels/listening_test.py; the rules: sonomill/discovery/listening_test.py. Saved YouTube pages are read here, in
// the browser (mixpage.js). While a test runs the server sends no name, no side and no count of what was kept, so nothing here can show it.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { toast } from '../ui/toast.js';
import { icon } from '../ui/icon.js';
import { section, bodyOf, subOf, waiting, tickWaits, unavailable, plural } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';
import { readMix } from '../mixpage.js';

const URL_ = '/api/action/listening_test/', SITTINGS = 3;
const clock = s => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const mixLink = id => `https://www.youtube.com/watch?v=${encodeURIComponent(id)}&list=RD${encodeURIComponent(id)}`;
const btn = (act, label, pri = false, more = '') => `<button type="button" class="btn${pri ? ' pri' : ''}" data-lt="${act}"${more}>${label}</button>`;
const line = (ic, words) => `<p class="calm-line">${icon(ic)}${words}</p>`;

function jobHtml(j) {
  if (j.running) {
    const part = j.total ? Math.round((100 * j.done) / j.total) : null;
    return `<div class="lt-job" role="status">${waiting(j.text || 'Working')}${part == null ? '' : `<div class="bar"><span class="l">${j.done} of ${j.total}</span><span class="t"><span class="f" style="width:${part}%"></span></span><span class="v">${part}%</span></div>`}</div>
      <p class="sx-foot">This goes on by itself. You can leave the page.</p>`;
  }
  return j.error ? `${line('triangle-alert', esc(j.error))}<div class="lx-btns">${btn('go', 'Try again', true)}</div>` : '';
}

const intro = d => {
  const again = d.before && d.before.again;
  return `<p>Is Sonomill as good as YouTube at finding you new songs? You hear songs from both without knowing which is which, and say for each one whether you would let it play.</p>
    <ul class="lt-list"><li>You first save 18 of your own YouTube Mixes from this browser. That takes about 15 minutes.</li>
      <li>A sitting has about 36 songs, up to a minute each: about 40 minutes. There are up to ${SITTINGS}, on different days.</li>
      <li>Use the computer and headphones you normally listen with.</li>
      <li>Nothing goes into your library. The songs are deleted when the test ends.</li></ul>
    ${again ? line('info', 'The last test ended in between, so this one repeats it once, with songs you haven\'t heard.') : ''}
    <div class="lx-btns">${btn('start', again ? 'Start the repeat' : 'Start the test', true)}</div>`;
};

const STATE = { ok: ['circle-check', 'Ready'], saved: ['circle-check', 'Read'], '': ['', ''] };
export function saveHtml(d) {
  const left = d.seeds.filter(s => !s.state).length, busy = d.job && d.job.running;
  return `<ol class="lt-steps">
      <li>In YouTube, open <b>History</b> and pause your watch history, so this doesn't change what YouTube picks for you.</li>
      <li>Open a Mix from the list below, signed in as yourself. Each opens in a new tab. Wait until the list of songs shows beside the video.</li>
      <li>Press <b>Ctrl+S</b> (<b>Cmd+S</b> on a Mac), save the page as <b>Webpage, HTML only</b>, and close the tab.</li>
      <li>Drop the saved files here. Try it with the first one before you save the rest.</li>
      <li>When all are read, turn your watch history back on.</li></ol>
    <label class="lt-drop"><input type="file" accept=".html,.htm,text/html" multiple data-files${busy ? ' disabled' : ''}><span>${icon('file-text')}<b>Drop the saved pages here</b> or press to choose them</span></label>
    <p class="sx-foot">The pages are read in this browser. Only the songs' names, channels and lengths go to your server.</p>
    <div class="lt-said" role="status"></div>
    ${(d.aside || []).map(s => line('info', `<b>${esc(s.name)}</b> was replaced by another song. ${esc(s.why)}`)).join('')}
    <ul class="lt-seeds">${d.seeds.map(s => { const [ic, t] = STATE[s.state] || STATE['']; return `<li data-seed="${esc(s.id)}"><a href="${mixLink(s.id)}" target="_blank" rel="noopener noreferrer">${esc(s.name)}</a><span class="lt-st">${ic ? icon(ic) + t : 'To save'}</span></li>`; }).join('')}</ul>
    ${busy ? '' : `<div class="lx-btns">${btn('go', 'Make the lists', !left, left ? ' disabled' : '')}${btn('end', 'Stop the test')}</div>${left ? `<p class="sx-foot">${left} ${plural(left, 'Mix', 'Mixes')} to save.</p>` : ''}`}`;
}

const playerHtml = d => `<div class="lt-play">
    <div class="lt-left"><span class="lt-clock" data-clock>1:00</span><span>left to listen</span></div>
    <div class="lt-ctl"><button type="button" class="btn" data-lt="play" disabled>${icon('play')}<span>Play</span></button>
      <label class="lt-seek"><span class="sr-only">Place in the song</span><input type="range" min="0" max="100" step="1" value="0" data-seek disabled></label><span class="lt-at" data-at>0:00</span></div>
    <div class="lt-q" data-q tabindex="-1" role="group" aria-label="Your answer"></div></div>
  <div class="lt-under">${d.back ? btn('back', 'Take back my last answer') : ''}${btn('end', 'Stop the test')}</div>`;
const q1 = ready => `<h4>Would you let it play?</h4><div class="lt-two">${btn('keep', 'Let it play', false, ready ? '' : ' disabled')}${btn('skip', 'Skip it', false, ready ? '' : ' disabled')}</div>`;
const q2 = `<h4>Did you know it already?</h4><div class="lt-two">${btn('new', 'No, it was new')}${btn('known', 'Yes')}</div>`;

const VERDICT = { go: ['Go: build the player', "Sonomill's new songs are close enough to YouTube's."], stop: ['Stop: no player', "Sonomill's new songs aren't close enough to YouTube's."],
  between: ['In between', "This doesn't settle it. Improve the picks first, then repeat the test once with new songs."] };
export function doneHtml(r) {
  const you = r.sides.youtube, sono = r.sides.sonomill, bar = (name, s) => `<div class="bar"><span class="l">${name}</span><span class="t"><span class="f" style="width:${s.percent}%"></span></span><span class="v">${s.kept} of ${s.of}, ${s.percent}%</span></div>`;
  const typical = s => [s.year && 'from ' + s.year, s.views && Number(s.views).toLocaleString() + ' views'].filter(Boolean).join(', ');
  const far = r.ahead === 0 ? 'The two are level' : `Sonomill is ${Math.abs(r.ahead)} ${plural(Math.abs(r.ahead), 'point', 'points')} ${r.ahead < 0 ? 'behind' : 'ahead'}`;
  return `<h4 class="lt-verdict">${VERDICT[r.verdict][0]}</h4><p>${VERDICT[r.verdict][1]}</p>
    <div class="lt-bars" role="group" aria-label="Songs you would let play">${bar('Your YouTube', you)}${bar('Sonomill', sono)}</div>
    <ul class="lt-list"><li>${far}${r.at_least == null ? '' : `, and with 90% certainty ${r.at_least < 0 ? 'no more than ' + Math.abs(r.at_least) + ' points behind' : 'at least ' + r.at_least + ' points ahead'}`}.</li>
      ${r.sittings < SITTINGS ? '<li>It ended after the first sitting, because the gap was too wide to close.</li>' : ''}
      <li>${r.both} ${plural(r.both, 'song was', 'songs were')} on both sides. ${r.known} you knew already ${plural(r.known, 'was', 'were')} swapped.</li>
      ${typical(you) || typical(sono) ? `<li>A typical song: YouTube ${typical(you) || 'unknown'}; Sonomill ${typical(sono) || 'unknown'}.</li>` : ''}</ul>
    <details class="lx-more"><summary>Every song, and whose it was</summary><ul class="lt-seeds">${[...r.songs].sort((a, b) => b.keep - a.keep).map(s => `<li><a href="https://www.youtube.com/watch?v=${esc(s.vid)}" target="_blank" rel="noopener noreferrer">${esc(s.name)}</a><span class="lt-st">${s.side === 'youtube' ? 'YouTube' : 'Sonomill'}, ${s.keep ? 'kept' : 'skipped'}</span></li>`).join('')}</ul></details>
    <div class="lx-btns">${btn('end', 'Put this test away', true)}</div>`;
}

export function bodyHtml(d) {
  if (!d.on) return `<p>The test is off.</p><p class="sx-foot">Switch it on in <a href="#/settings/mixes">Mixes and Discovery</a>.</p>`;
  const j = d.job && (d.job.running || d.job.error) ? jobHtml(d.job) : '';
  if (d.phase === 'none') return intro(d);
  if (d.phase === 'save') return j + saveHtml(d);
  if (d.phase === 'done') return doneHtml(d.result);
  if (d.phase === 'sitting' && d.song) return playerHtml(d);     // a song they knew is being replaced meanwhile: that shows nowhere
  if (j) return j + (d.job.running ? '' : `<div class="lx-btns">${btn('end', 'Stop the test')}</div>`);
  if (d.phase === 'break') return `<p>That was sitting ${d.sitting}. The next one is best on another day.</p><p>How it stands isn't shown until the end, so it can't sway you.</p><div class="lx-btns">${btn('go', `Get sitting ${d.sitting + 1} ready`, true)}${btn('end', 'Stop the test')}</div>`;
  if (d.phase === 'sitting') return waiting('Getting one more song ready');
  return `<p>Nothing is being made ready.</p><div class="lx-btns">${btn('go', 'Go on', true)}${btn('end', 'Stop the test')}</div>`;
}
export const subHtml = d => (!d.on || d.phase === 'none' ? "Sonomill's new songs against YouTube's" : d.phase === 'sitting' ? `sitting ${d.sitting}, song ${Math.min(d.answered + 1, d.total)} of ${d.total}` : d.phase === 'done' ? 'the result' : `${d.who}'s test${d.round > 1 ? ', the repeat' : ''}`);

// one song: plays for d.listen_s seconds in all, whatever part of it that is. Returns { act(name), stop() }
function player(box, d, answered) {
  const audio = new Audio(), $ = s => box.querySelector(s), q = $('[data-q]'), seek = $('[data-seek]');
  let url = '', heard = 0, was = null, keep = null, gone = false;
  const left = () => Math.max(0, d.listen_s - heard);
  const show = () => {
    const at = audio.currentTime || 0, on = !audio.paused;
    $('[data-clock]').textContent = clock(Math.ceil(left())); $('[data-at]').textContent = clock(at); if (document.activeElement !== seek || on) seek.value = String(Math.floor(at));
    seek.setAttribute('aria-valuetext', clock(at));
    const b = $('[data-lt="play"]'); b.innerHTML = icon(on ? 'pause' : 'play') + `<span>${on ? 'Pause' : 'Play'}</span>`; b.disabled = !url || left() <= 0 || keep !== null; seek.disabled = b.disabled;
  };
  const step = () => {
    const t = audio.currentTime;
    if (was != null && t > was && t - was < 2) heard += t - was;      // jumping ahead costs nothing
    was = t;
    if (left() <= 0) audio.pause();
    show();
  };
  audio.addEventListener('timeupdate', step);
  audio.addEventListener('seeking', () => { was = null; });
  ['play', 'pause', 'ended'].forEach(e => audio.addEventListener(e, () => { was = null; show(); }));
  seek.addEventListener('input', () => { audio.currentTime = Number(seek.value); });
  q.innerHTML = q1(false);
  fetch('/api/listening-test/song?song=' + encodeURIComponent(d.song), { cache: 'no-store' }).then(r => { if (!r.ok) throw new Error('The song could not be opened.'); return r.blob(); }).then(b => {
    if (gone) return;
    url = URL.createObjectURL(b); audio.src = url;
    audio.addEventListener('loadedmetadata', () => { seek.max = String(Math.max(1, Math.floor(audio.duration) || 1)); });
    q.innerHTML = q1(true); show();
    audio.play().catch(() => show());                                 // the browser may want a press first
  }).catch(e => { if (!gone) q.innerHTML = line('triangle-alert', esc(e.message)) + btn('again', 'Try again'); });
  show();
  return {
    act(name) {
      if (name === 'play') { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); }
      else if (name === 'keep' || name === 'skip') { keep = name === 'keep'; audio.pause(); q.innerHTML = q2; q.focus(); show(); }
      else if (name === 'new' || name === 'known') answered({ song: d.song, keep, known: name === 'known', heard: Math.round(heard) });
    },
    stop() { gone = true; audio.pause(); audio.removeAttribute('src'); if (url) URL.revokeObjectURL(url); },
  };
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx lt">${section({ id: 'lt', ic: 'headphones', title: 'Blind listening test', cls: 'full', body: waiting('Loading') })}</div>`;
  const stop = tickWaits(root), box = bodyOf(root, 'lt');
  let gone = false, d = null, play = null, timer = 0, busy = false, drawn = '';

  const draw = next => {
    if (gone) return;
    d = next; clearTimeout(timer);
    const html = bodyHtml(d), key = d.phase + (d.song || '');
    if (html !== drawn || key !== box.dataset.key) {
      if (play) { play.stop(); play = null; }
      box.innerHTML = drawn = html; box.dataset.key = key;
      if (d.phase === 'sitting' && d.song) play = player(box, d, send);
    }
    subOf(root, 'lt').textContent = subHtml(d);
    const wait = d.on && d.phase === 'sitting' && !d.song;
    if (wait || (d.job && d.job.running)) timer = setTimeout(() => (wait && !(d.job && d.job.running) ? post(URL_ + 'go', {}).then(r => draw(r.data)).catch(load) : load()), 3000);
  };
  const load = () => getJSON('/api/panel/listening_test?fresh=1').then(r => { if (!r.data) throw new Error(r.summary || 'no data'); draw(r.data); })
    .catch(e => { if (gone) return; if (!d) box.innerHTML = unavailable('the listening test (' + (e.message || e) + ')'); else timer = setTimeout(load, 6000); });
  const call = async (action, body) => {
    if (busy) return;
    busy = true;
    try { const r = await ask(URL_ + action, body || {}, 'Stop the test', 'Yes, stop it'); if (r) draw(r.data); }
    catch (e) { toast(whyNot(e)); }
    busy = false;
  };
  const send = body => call('answer', body);

  const take = async files => {
    const said = box.querySelector('.lt-said'), out = [];
    said.innerHTML = waiting('Reading');
    for (const f of files) {
      try {
        const m = readMix(await f.text());
        if (!m.rows.length) throw new Error('There is no Mix in that page. Save it once the list of songs shows beside the video.');
        if (m.signedIn === false) throw new Error('That page was saved while signed out, so it isn\'t your own Mix. Sign in to YouTube and save it again.');
        const r = await post(URL_ + 'mix', { seed: m.seed, rows: m.rows, saved: Math.floor(f.lastModified / 1000) });
        const s = d.seeds.find(x => x.id === m.seed); if (s) s.state = 'saved';
        out.push(line('circle-check', `<b>${esc(s ? s.name : f.name)}</b>: ${r.songs} songs read.${m.signedIn === null ? ' The page doesn\'t say who was signed in, so check that it was you.' : ''}`));
      } catch (e) { out.push(line('triangle-alert', `<b>${esc(f.name)}</b>: ${esc(whyNot(e))}`)); }
    }
    if (gone || !d || d.phase !== 'save') return;
    draw(d);
    const now = box.querySelector('.lt-said'); if (now) now.innerHTML = out.join('');
  };
  const click = e => {
    const b = e.target.closest('[data-lt]'); if (!b || b.disabled) return;
    const a = b.dataset.lt;
    if (a === 'again') { drawn = ''; load(); }
    else if (['start', 'go', 'back', 'end'].includes(a)) call(a);
    else if (play) play.act(a);
  };
  const change = e => { if (e.target.matches('[data-files]') && e.target.files.length) take(Array.from(e.target.files)); };
  const over = e => { const z = e.target.closest('.lt-drop'); if (z) { e.preventDefault(); z.classList.toggle('on', e.type === 'dragover'); if (e.type === 'drop' && e.dataTransfer.files.length) take(Array.from(e.dataTransfer.files)); } };
  root.addEventListener('click', click); root.addEventListener('change', change);
  const drags = ['dragover', 'dragleave', 'drop']; drags.forEach(t => root.addEventListener(t, over));
  load();
  return () => { gone = true; stop(); clearTimeout(timer); if (play) play.stop(); root.removeEventListener('click', click); root.removeEventListener('change', change); drags.forEach(t => root.removeEventListener(t, over)); };
}
