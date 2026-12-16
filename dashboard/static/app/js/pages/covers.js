// covers.js - the Covers page (UI-01 phase 2, 20 Nov 2026; docs/UI-01_DESIGN_BRIEF.md). A hand-built permanent page.
// Top: the outpaint run's status flow (to outpaint -> outpainted), from the covers panel's "data"; nothing is computed here.
// Below: the Outpaint run card, mounted as it is. 15 Dec 2026 (owner's decision): the classic Review and apply card was removed;
// covers are reviewed and written in Library, Cover review (#/library/review).
// Pilots and experiments live on the Workbench (#/workbench/covers).
import { esc } from '../util.js';
import { getJSON, watch } from '../api.js';
import { icon } from '../ui/icon.js';
import { hydrate } from '../blocks/hydrate.js';
import { section, bodyOf, subOf, metaOf, put, text, pick, block, unavailable, watchPanel, freshness } from '../ui/sections.js';
import { skeleton } from '../ui/skeleton.js';

const num = n => (n == null || !Number.isFinite(Number(n)) ? 'n/a' : Number(n).toLocaleString());

function step(n, label, value, sub, src, opts = {}) {
  const inner = `<span class="cv-n">${n}</span><b class="fig" data-src="${esc(src)}" title="Source: ${esc(src)}">${num(value)}</b><span class="cv-l">${esc(label)}</span>${sub ? `<i>${esc(sub)}</i>` : ''}`;
  const cls = 'cv-step' + (opts.attn && value > 0 ? ' attn' : '');
  return opts.href ? `<a class="${cls}" href="${opts.href}">${inner}</a>` : `<div class="${cls}">${inner}</div>`;
}

function flowHtml(cv) {
  if (!cv) return `<div class="errstate"><div><b>Unavailable</b><br>The covers panel did not answer.</div></div>`;
  const c = cv;
  const arrow = `<span class="cv-arrow" aria-hidden="true">${icon('chevron-right')}</span>`;
  return `<div class="cv-flow" role="list">
    <div role="listitem">${step(1, 'To outpaint', c.to_outpaint, `${num(c.square)} already square · ${num(c.leave_as_is)} left as they are`, 'covers panel (data.to_outpaint)', { href: '#sx-run' })}</div>${arrow}
    <div role="listitem">${step(2, 'Outpainted', c.made, 'finished pictures, not in the MP3s yet', 'covers panel (data.made)', { href: '#sx-run' })}</div>${arrow}
    <div role="listitem"><a class="cv-step" href="#/library/review"><span class="cv-n">3</span><span class="cv-l">Review</span><i>approve or skip, then write into the MP3s, in Library, Cover review</i></a></div>
  </div>`;
}

export function mount(root, ctx) {
  const panels = ctx.panels || [];
  root.innerHTML = `<section class="card full" aria-labelledby="cv-flow-t"><div class="chead"><span class="ico">${icon('image')}</span>
      <div class="ct"><h3 id="cv-flow-t">From thumbnail to MP3</h3><div class="sum" id="cv-flow-sum">every square cover goes through these steps</div></div>
      <a class="btn sm" href="#/settings/covers">${icon('settings')}<span>Cover settings</span></a></div>
      <div id="cv-flow">${skeleton(2)}</div></section>
    <div class="sys-grid cv-cards">
      ${section({ id: 'run', ic: 'sparkles', title: 'Outpaint run', sub: '', cls: 'full', panel: 'covers' })}
    </div>
    <p class="ls-src ls-foot">Pilots and experiments (rect outpaints, v7, redo, inset pass) are in <a href="#/project/lab">Project, Lab</a>. Nothing on this page writes to music files; covers are written from <a href="#/library/review">Library, Cover review</a>.</p>`;
  const flow = root.querySelector('#cv-flow');
  hydrate(root);
  // in-page jumps to the cards (the router owns the hash, so these links scroll instead of navigating)
  root.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#card-"]');
    if (!a) return;
    e.preventDefault();
    const c = root.querySelector(a.getAttribute('href'));
    if (c) { c.scrollIntoView({ block: 'start', behavior: 'smooth' }); const h = c.querySelector('h3'); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); } }
  });
  const run = watchPanel(bodyOf(root, 'run'), 'covers', 30, r => {
    text(subOf(root, 'run'), (r && r.summary) || '');
    text(metaOf(root, 'run'), freshness(r));
    const notes = (r.blocks || []).filter(b => b.type === 'text').map(b => `<p class="sx-foot">${esc(b.text)}</p>`).join('');
    const ev = pick(r, 'table', 'Recent runner events');
    put(bodyOf(root, 'run'), block(pick(r, 'stats')) + block(pick(r, 'kv')) + notes + (ev ? `<details class="more-d"><summary>Recent runner events</summary>${block(ev)}</details>` : ''));
  }, () => put(bodyOf(root, 'run'), unavailable('The covers panel did not answer.')));

  let html = '';
  const w = watch(flow, async () => {
    const cv = await getJSON('/api/panel/covers').catch(() => null);
    const h = flowHtml(cv && cv.data);
    if (h !== html) { flow.innerHTML = h; html = h; }
  }, 30);
  return () => { w.stop(); run.stop(); };
}
