// ask.js - the Ask box (7 Dec 2026): read-only questions about the state of things, answered from the dashboard's own data
// (dashboard/askbox.py). Mounted once by blocks/hydrate.js into <div data-widget="ask">. Nothing here can change the server.
// The conversation lives in this browser tab only (sessionStorage); the last 3 turns go back with each question for follow-ups.
import { esc } from '../util.js';
import { post } from '../api.js';

const KEY = 'navdash.ui.ask';
const TURNS = 3;
const STARTERS = ['Did everything run last night?', 'What needs my attention?', 'How many songs came in this week?',
  'How full are the drives?', 'Is the AI model loaded?'];

const load = () => { try { return JSON.parse(sessionStorage.getItem(KEY) || '[]').slice(-20); } catch (e) { return []; } };
const save = t => { try { sessionStorage.setItem(KEY, JSON.stringify(t.slice(-20))); } catch (e) { /* private mode */ } };

// answers are plain text; the facts list uses "## Title" and "- line". Escape first, then shape lines; never raw HTML.
function shape(text) {
  const out = []; let list = null;
  const flush = () => { if (list) { out.push('<ul>' + list.join('') + '</ul>'); list = null; } };
  for (const raw of String(text || '').split('\n')) {
    const ln = raw.replace(/\*\*(.+?)\*\*/g, '$1').trimEnd();
    if (!ln.trim()) { flush(); continue; }
    const h = /^#{1,4}\s+(.*)$/.exec(ln), li = /^\s*[-*•]\s+(.*)$/.exec(ln);
    if (h) { flush(); out.push(`<p class="ask-h">${esc(h[1])}</p>`); }
    else if (li) { (list = list || []).push(`<li>${esc(li[1])}</li>`); }
    else { flush(); out.push(`<p>${esc(ln)}</p>`); }
  }
  flush();
  return out.join('');
}

// one conversation per tab: leaving the page while an answer is on its way and coming back shows that question, still waiting
let thread = null, busy = false, show = () => {};

export function mountAsk(el) {
  thread = thread || load();
  let tick = null;
  el.className = 'ask';
  el.innerHTML = `
    <div class="ask-thread" data-thread aria-live="polite"></div>
    <form class="ask-form" data-form>
      <label class="sr-only" for="ask-q">Your question</label>
      <textarea id="ask-q" class="inp plain ask-q" data-q rows="2" maxlength="500" placeholder="Ask about jobs, plays, new songs, models or disk space"></textarea>
      <div class="ask-bar">
        <span class="ask-hint" data-hint>Enter to ask, Shift+Enter for a new line</span>
        <button type="button" class="btn sm" data-clear hidden>Clear</button>
        <button type="submit" class="btn pri" data-send>Ask</button>
      </div>
    </form>`;
  const $ = s => el.querySelector(s);
  const box = $('[data-thread]'), q = $('[data-q]'), send = $('[data-send]'), clear = $('[data-clear]');

  function turnHtml(t, i) {
    const src = (t.sources || []).map(s => `<a class="more" href="${esc(s.href)}">${esc(s.title)}</a>`).join('');
    const facts = t.mode === 'model' && t.facts ? `<details class="ask-facts"><summary>What it looked at</summary><pre>${esc(t.facts)}</pre></details>` : '';
    const body = t.error
      ? `<p class="ask-err">${esc(t.error)}</p>`
      : t.pending
        ? `<div class="ask-wait"><span class="skel"></span><span class="skel short"></span><span class="ask-time" data-time>Reading the dashboard…</span></div>`
        : `<div class="ask-text${t.mode === 'facts' ? ' facts' : ''}">${shape(t.a)}</div>
           ${t.note ? `<p class="ask-note">${esc(t.note)}</p>` : ''}
           ${src ? `<div class="ask-src"><span>Open</span>${src}</div>` : ''}${facts}`;
    return `<article class="ask-turn" data-i="${i}"><p class="ask-you">${esc(t.q)}</p><div class="ask-ans">${body}</div></article>`;
  }

  function draw() {
    if (!thread.length) {
      box.innerHTML = `<div class="ask-empty"><p>Ask what is going on with jobs, plays, new songs, AI models or disk space. Try one of these:</p><div class="ask-try">${STARTERS.map(s => `<button type="button" class="btn sm" data-try>${esc(s)}</button>`).join('')}</div></div>`;
    } else {
      box.innerHTML = thread.map(turnHtml).join('');
      box.lastElementChild.scrollIntoView({ block: 'nearest' });
    }
    clear.hidden = !thread.length || busy;
    send.disabled = busy;
    send.textContent = busy ? 'Asking…' : 'Ask';
  }

  async function ask(text) {
    const question = String(text || '').trim();
    if (!question || busy) return;
    const history = thread.filter(t => t.a && !t.error).slice(-TURNS).map(t => ({ q: t.q, a: String(t.a).slice(0, 600) }));
    const turn = { q: question, pending: true };
    thread.push(turn); busy = true; q.value = ''; draw();
    const t0 = Date.now();
    tick = setInterval(() => { const n = box.querySelector('[data-time]'); if (n) n.textContent = `Reading the dashboard… ${Math.round((Date.now() - t0) / 1000)} s`; }, 1000);
    try {
      const r = await post('/api/ask', { q: question, history });
      Object.assign(turn, { a: r.answer, mode: r.mode, note: r.note, sources: r.sources, facts: r.facts });
    } catch (e) {
      turn.error = e.status === 429 ? 'Another question is still being answered. Ask again in a moment.'
        : e.status === 404 ? 'The Ask box is switched off in dashboard config.json ("assistant": {"enabled": true} turns it on).'
          : (e.message || 'The dashboard did not answer.');
    } finally {
      clearInterval(tick); delete turn.pending; busy = false;
      save(thread.filter(t => !t.pending)); show(); if (el.isConnected) q.focus();
    }
  }

  $('[data-form]').addEventListener('submit', e => { e.preventDefault(); ask(q.value); });
  q.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(q.value); } });
  box.addEventListener('click', e => { const b = e.target.closest('[data-try]'); if (b) ask(b.textContent); });
  clear.addEventListener('click', () => { thread = []; save(thread); draw(); q.focus(); });
  show = draw;
  draw();
}
