// project.js - Project (dashboard redesign, 21 Nov 2026): working on Sonomill itself.
//   Prompt box  the local-model prompt box widget
//   Git         commit and pull, with what is not committed or pushed yet
//   Lab         the ONLY place that still draws raw panel cards: trial panels (PAGE "workbench") and any panel that names no page this
//               app knows. A Lab panel gets a designed section elsewhere only when the owner promotes it (DEVELOPMENT.md, "Lab").
//   Map         every area of the project at a glance, the activity chart and the latest report updates
import { esc } from '../util.js';
import { store, ls } from '../store.js';
import { icon } from '../ui/icon.js';
import { mountCard } from '../ui/card.js';
import { hydrate } from '../blocks/hydrate.js';
import { isLab } from '../pages.js';
import { section, bodyOf, subOf, metaOf, put, text, unavailable, pick, block, blockTitled, statList, watchPanel, seg, wireSeg, freshness, tickWaits, waiting } from '../ui/sections.js';

function prompt(root) {
  root.innerHTML = `<div class="sys-grid">${section({ id: 'agent', ic: 'bot', title: 'Prompt box', sub: 'local models; nothing is written without your approval', cls: 'full', panel: 'agent', body: '<div data-widget="agent"></div>' })}</div>`;
  hydrate(root);
  const w = watchPanel(root, 'agent', 60, r => text(subOf(root, 'agent'), (r && r.summary) || ''));
  return () => w.stop();
}

function git(root) {
  root.innerHTML = `<div class="sys-grid">${section({ id: 'git', ic: 'git-branch', title: 'Git sync', sub: '', cls: 'full', panel: 'git_sync', body: waiting('Reading git') })}</div>`;
  const stopW = tickWaits(root);
  const w = watchPanel(bodyOf(root, 'git'), 'git_sync', 30, r => {
    text(subOf(root, 'git'), (r && r.summary) || '');
    text(metaOf(root, 'git'), freshness(r));
    const note = pick(r, 'text');
    put(bodyOf(root, 'git'), statList(pick(r, 'stats')) + block(pick(r, 'actions')) + (note ? `<p class="sx-foot">${esc(note.text)}</p>` : ''));
  }, () => put(bodyOf(root, 'git'), unavailable('Git status did not answer.')));
  root.querySelector('#sx-git').addEventListener('refresh-card', () => w.refresh());
  return () => { w.stop(); stopW(); };
}

const STALE_DAYS = 14;
function lab(root) {
  const panels = (store.get('panels') || []).filter(isLab);
  const topics = Array.from(new Set(panels.map(p => (p.page === 'workbench' || p.page === 'lab') && p.tab ? p.tab : 'other')));
  let cur = ls.get('navdash.ui.lab.topic', 'all');
  if (cur !== 'all' && !topics.includes(cur)) cur = 'all';
  const names = { covers: 'Covers', models: 'Models', design: 'Design', other: 'Unplaced' };
  root.innerHTML = `<div class="lab-intro"><p>Trial panels live here as raw cards until you decide. <b>Promote</b>: ask Claude to give one a designed place on a page.
      <b>Retire</b>: its file moves to <code>panels\\_retired\\</code>, and nothing is deleted. Cards untouched for ${STALE_DAYS} days are marked.</p>
      <div class="tabs" id="lab-t"></div></div><div class="grid lab-grid" id="lab-g"></div>`;
  const bar = root.querySelector('#lab-t'), grid = root.querySelector('#lab-g');
  bar.innerHTML = seg('Topic', [['all', 'All (' + panels.length + ')']].concat(topics.map(t => [t, (names[t] || t) + ' (' + panels.filter(p => ((p.page === 'workbench' || p.page === 'lab') && p.tab ? p.tab : 'other') === t).length + ')'])), cur, 'lt');
  let cards = [];
  function show() {
    cards.forEach(c => c.stop()); cards = []; grid.innerHTML = '';
    const mine = panels.filter(p => cur === 'all' || ((p.page === 'workbench' || p.page === 'lab') && p.tab ? p.tab : 'other') === cur);
    if (!mine.length) { grid.innerHTML = `<div class="calm full">${icon('circle-check')}<span>No trial panels right now.</span></div>`; return; }
    mine.forEach(p => {
      const c = mountCard(grid, { ...p, wide: false });
      if (p.mtime && c.el) {
        const d = Math.floor((Date.now() / 1000 - p.mtime) / 86400);
        const m = document.createElement('div');
        m.className = 'wb-age';
        m.innerHTML = `<span class="ls-tag" title="panels\\${esc(p.id)}.py">${d < 1 ? 'changed today' : 'changed ' + d + ' d ago'}</span>` + (d >= STALE_DAYS ? `<span class="ls-tag ink">untouched ${STALE_DAYS}+ days: promote or retire?</span>` : '');
        c.el.querySelector('.chead').after(m);
      }
      cards.push(c);
    });
  }
  wireSeg(bar.firstChild, 'lt', v => { cur = v; ls.set('navdash.ui.lab.topic', v); show(); });
  show();
  return () => cards.forEach(c => c.stop());
}

function map(root) {
  root.innerHTML = `<div class="sys-grid">
    ${section({ id: 'areas', ic: 'map', title: 'Every area, live', sub: '', cls: 'full', body: waiting('Reading the project') })}
    ${section({ id: 'act', ic: 'activity', title: 'Project activity', sub: 'scripts and docs touched per day', cls: 'wide', body: waiting('Loading') })}
    ${section({ id: 'self', ic: 'file-text', title: 'Self-documentation', sub: '', body: waiting('Loading') })}
    ${section({ id: 'tl', ic: 'clock', title: 'Latest report updates', sub: 'from the project report', cls: 'full', body: waiting('Loading') })}</div>`;
  const stopW = tickWaits(root);
  const w = watchPanel(root, 'overview', 120, r => {
    text(subOf(root, 'areas'), (r && r.summary) || '');
    put(bodyOf(root, 'areas'), block(pick(r, 'tiles')) || unavailable('No area tiles.'));
    put(bodyOf(root, 'act'), block(pick(r, 'spark')) || unavailable('No activity data.'));
    put(bodyOf(root, 'self'), block(pick(r, 'kv')) || unavailable('No data.'));
    put(bodyOf(root, 'tl'), block(pick(r, 'timeline')) || unavailable('No report updates found.'));
  }, () => put(bodyOf(root, 'areas'), unavailable('The project map did not answer.')));
  return () => { w.stop(); stopW(); };
}

export function mount(root, { tab }) {
  const views = { prompt, git, lab, map };
  return (views[tab] || prompt)(root);
}
