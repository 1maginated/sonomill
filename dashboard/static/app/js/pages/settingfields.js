// settingfields.js - switches, choices and boxes for the Settings pages that save one card at a time (Music sources, Mixes and
// Discovery), 24 Dec 2026 (roadmap 78f). `d` is what the panel sends: values, choices {setting: [[value, words]]} and
// locked {setting: environment variable}. `text` is {setting: [name, help]}; help may be a function of d.
import { esc } from '../util.js';

export const fieldId = (prefix, k) => prefix + k.replace(/\./g, '-');

function field(k, d, { text, prefix }) {
  const [name, help] = text[k], v = d.values[k], env = d.locked[k], id = fieldId(prefix, k);
  const at = `id="${id}" data-k="${k}"${env ? ' disabled' : ''}`, note = env ? `Set by the environment variable <code>${esc(env)}</code>.` : typeof help === 'function' ? help(d) : help;
  if (typeof v === 'boolean') return `<label class="lx-feat${env ? ' lock' : ''}" for="${id}"><input ${at} type="checkbox" ${v ? 'checked' : ''}><span><b>${name}</b><small>${note}</small></span></label>`;
  const list = d.choices[k], known = list && list.some(([o]) => o === v);
  const input = list ? `<select class="inp" ${at}>${(known ? list : [[v, v === 'own' ? 'Your own numbers, from the file' : v], ...list]).map(([o, t]) => `<option value="${esc(o)}" ${o === v ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select>`
    : `<input class="inp plain" ${at} ${typeof v === 'number' ? 'inputmode="numeric" ' : ''}autocomplete="off" value="${esc(v)}">`;
  return `<label class="lx-num" for="${id}"><span><b>${name}</b><small>${note}</small></span>${input}</label>`;
}

// switches first, then choices and boxes
export function fieldsHtml(keys, d, how) {
  const sw = keys.filter(k => typeof d.values[k] === 'boolean'), rest = keys.filter(k => !sw.includes(k)), draw = k => field(k, d, how);
  return `${sw.length ? `<div class="lx-feats">${sw.map(draw).join('')}</div>` : ''}${rest.length ? `<div class="lx-nums${sw.length ? ' lx-gap' : ''}">${rest.map(draw).join('')}</div>` : ''}`;
}

// {setting: value} of a card, the locked ones left out
export function readFields(el) {
  const changes = {};
  el.querySelectorAll('[data-k]:not(:disabled)').forEach(i => { changes[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value; });
  return changes;
}
