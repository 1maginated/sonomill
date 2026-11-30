// hydrate.js - blocks that need a little script after their markup is in the page (the line chart). Safe to call again: mounted boxes are skipped.
import { mountLine } from './line.js';

export function hydrate(root) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll('.linebox:not([data-mounted])').forEach(el => { el.dataset.mounted = '1'; mountLine(el); });
  // interactive widgets (Phase 8): loaded on demand and mounted ONCE into their empty placeholder, which owns its own DOM and timers afterwards
  const WIDGETS = {
    covreview: () => import('../widgets/covreview.js').then(m => m.mountCovReview),
    camera: () => import('../widgets/camera.js').then(m => m.mountCamera),
    agent: () => import('../widgets/agent.js').then(m => m.mountAgent),
  };
  root.querySelectorAll('[data-widget]:not([data-mounted])').forEach(el => {
    const load = WIDGETS[el.dataset.widget];
    if (!load) return;
    el.dataset.mounted = '1';
    load().then(mount => mount(el)).catch(err => {
      console.error('widget', el.dataset.widget, err);
      el.innerHTML = '<div class="errstate"><div>This module could not load.</div><a class="btn sm" href="/review">Open the big page</a></div>';
    });
  });
}
