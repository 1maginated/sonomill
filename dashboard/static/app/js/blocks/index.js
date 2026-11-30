// blocks/index.js - the block registry (plan 11.3, 12.5). A new visual is one file plus one line here.
// Every renderer gets the block object and returns an HTML string built only from escaped values (plan X12).
import { esc } from '../util.js';
import stats from './stats.js';
import bars from './bars.js';
import table from './table.js';
import kv from './kv.js';
import text from './text.js';
import list from './list.js';
import spark from './spark.js';
import tiles from './tiles.js';
import timeline from './timeline.js';
import ring from './ring.js';
import line from './line.js';
import services from './services.js';
import tasks from './tasks.js';
import events from './events.js';
import actions from './actions.js';
import { widget, brainlists } from './later.js';

const R = {
  stats, bars, table, kv, text, list, spark, tiles, timeline,
  ring, line, services, tasks, events,
  widget, agent: widget, camera: widget, covreview: widget,
  actions, brainlists,
};

export const registerBlock = (type, fn) => { R[type] = fn; };
export const hasBlock = type => Object.prototype.hasOwnProperty.call(R, type);

export function renderBlock(b) {
  if (!b || typeof b !== 'object') return '';
  if (b.legacy) return '';   // kept in the data only for the old page, which cannot draw the newer block types (plan 12.6)
  const f = hasBlock(b.type) ? R[b.type] : null;
  let inner;
  try {
    inner = f ? f(b) : `<div class="empty">This block type (${esc(b.type)}) has no renderer yet.</div>`;
  } catch (e) {
    console.error('block', b.type, e);
    inner = `<div class="errstate"><div>Could not draw this ${esc(b.type)} block.</div></div>`;
  }
  return `<div class="blk" data-type="${esc(b.type)}">${b.title && !b.collapse ? `<div class="bt">${esc(b.title)}</div>` : ''}${inner}</div>`;
}

export const renderBlocks = blocks => (Array.isArray(blocks) ? blocks : []).map(renderBlock).join('');
