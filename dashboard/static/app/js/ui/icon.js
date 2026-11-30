// icon.js - one helper for the SVG sprite (plan 4.6). Ids come from static\app\icons.svg; a missing id simply draws nothing.
import { esc } from '../util.js';

export const icon = (id, cls = '') => `<svg class="i${cls ? ' ' + esc(cls) : ''}" aria-hidden="true" focusable="false"><use href="/app/icons.svg#${esc(id)}"></use></svg>`;
