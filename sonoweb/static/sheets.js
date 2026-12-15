// sheets.js - a click or tap on the dimmed space around an open sheet closes it, like Esc and the Close button
// (15 Dec 2026, bug report on the mix songs sheet). Covers every <dialog class="addsheet">: "Add to" (addto.js) and a
// mix's songs (mixes.js). The press has to start and end outside the sheet, so dragging out of a text field or a
// scrollbar doesn't close it, and a press inside the sheet's own padding never does. With "Add to" open on top of a mix,
// only the top sheet closes.
"use strict";
(() => {
  const outside = (r, x, y) => x < r.left || x > r.right || y < r.top || y > r.bottom;
  function sheetAround(e) {
    const d = e.target;
    if (!d || d.tagName !== "DIALOG" || !d.open || !d.classList.contains("addsheet")) return null;
    if (e.detail === 0 && !e.clientX && !e.clientY) return null;   // a keyboard "click" has no position
    return outside(d.getBoundingClientRect(), e.clientX, e.clientY) ? d : null;
  }
  let pressed = null;
  document.addEventListener("pointerdown", (e) => { pressed = sheetAround(e); });
  document.addEventListener("click", (e) => {
    const d = sheetAround(e);
    if (d && d === pressed) d.close();
    pressed = null;
  });
})();
