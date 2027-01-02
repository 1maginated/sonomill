// love.js - loving a song, wherever its heart stands: in the player, in every list and on Home (2 Jan 2027, roadmap 79l).
// A heart is one thing: the song is among the listener's loved songs (a star in Navidrome, so every music app shows it). What steers the
// station ("Play more like this") and the mixes never wears a heart.
//
// Any <button data-love="<song id>" aria-pressed> is a heart. Pressed, all hearts of that song on the page change at once; the server hears
// the last press, one at a time, and a "no" puts the hearts back to what it has. data-say: a small message says what the press did.
//   SonoLove.set(id, on, say)    SonoLove.heard(id, on, turn) what the server says, unless a heart was pressed since (turn)
//   SonoLove.is(song)            SonoLove.on((id, on) => ...) for lists that are kept: their songs carry .loved
"use strict";
(() => {
  const JOBS = new Map(), listeners = [];                           // JOBS: song id -> {want, sent, say} while the server is asked
  let turn = 0;
  const is = (s) => !!(s && (s.loved ?? s.starred));
  function show1(id, on, pressed) {
    document.querySelectorAll(`[data-love="${CSS.escape(id)}"]`).forEach((b) => {
      b.setAttribute("aria-pressed", String(on));
      const words = b.querySelector("[data-words]"); if (words) words.textContent = on ? "Loved" : "Love"; else if (b.title) b.title = on ? "Loved" : "Love";
      b.classList.toggle("given", on && !!pressed);                 // the small movement of a heart that was just given (style.css)
    });
    if (window.SonoShelf) window.SonoShelf.loved(id, on);
    for (const f of listeners) f(id, on);
  }
  async function set(id, on, say) {
    turn++; show1(id, on, true);
    const at = JOBS.get(id); if (at) { at.want = on; at.say = say; return; }
    const job = { want: on, sent: !on, say }; JOBS.set(id, job); let said = "";
    try { while (job.want !== job.sent) { const to = job.want; said = (await api("/api/home/love", { id, on: to })).message; job.sent = to; } if (job.say) toast(said); }
    catch (e) { show1(id, job.sent); toast(e.message); }
    finally { JOBS.delete(id); }
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-love]"); if (!b || !b.dataset.love) return;
    set(b.dataset.love, b.getAttribute("aria-pressed") !== "true", b.hasAttribute("data-say"));
  });
  window.SonoLove = { set, is, on: (f) => listeners.push(f), turn: () => turn, heard: (id, on, was) => { if (was === turn) show1(id, on); } };
})();
