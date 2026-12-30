// devices.js - "Where you're signed in" on the You page, and the "Keep me signed in" box of the sign-in form (30 Dec 2026,
// roadmap 79d). Server side: sonoweb/staying.py and /api/me/devices. Names and times only: no addresses.
"use strict";
(function () {
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const n = (x, one) => `${x} ${one}${x === 1 ? "" : "s"}`;
  const day = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const used = (t, now) => { const s = Math.max(0, now - t); return s < 5400 ? "Used in the last hour" : s < 86400 ? `Used ${n(Math.round(s / 3600), "hour")} ago` : `Used ${n(Math.round(s / 86400), "day")} ago`; };

  const row = (d, now) => `<li><div class="what"><b>${h(d.device)}</b><span>${[d.here ? "This device" : used(d.seen, now), `signed in ${h(day(d.since))}`, d.kept ? "kept signed in" : ""].filter(Boolean).join(", ")}</span></div>${
    d.here ? "" : `<button type="button" data-out="${h(d.id)}" aria-label="Sign out ${h(d.device)}, ${used(d.seen, now).toLowerCase()}">Sign out</button>`}</li>`;

  function html(list, now) {
    const others = list.filter((d) => !d.here).length;
    return `<div class="hhead"><h2 id="dvT" tabindex="-1">Where you're signed in</h2><span class="muted small">${n(list.length, "device")}</span></div>
      <ul class="list">${list.map((d) => row(d, now)).join("")}</ul>
      <p class="small muted">Lost a device, or see one you don't know? Sign it out, then change your password.</p>
      ${others > 1 ? `<div class="row end"><button type="button" data-others>Sign out all others</button></div>` : ""}`;
  }

  async function draw(card, ask, focus) {
    let d;
    try { d = await ask; } catch (e) { if (focus) toast(e.message); return; }
    card.innerHTML = html(d.devices, Date.now() / 1000);
    card.hidden = false;
    if (d.message) toast(d.message);
    if (focus) card.querySelector("h2").focus();
    const end = (body) => (e) => { e.target.disabled = true; draw(card, api("/api/me/devices", body), true).finally(() => { e.target.disabled = false; }); };
    card.querySelectorAll("[data-out]").forEach((b) => b.addEventListener("click", end({ id: b.dataset.out })));
    const all = card.querySelector("[data-others]");
    if (all) all.addEventListener("click", end({ others: true }));
  }

  window.SonoDevices = {
    html,
    // after = the Password card's <section>
    render(after) {
      let card = document.getElementById("dvCard");
      if (!card) {
        card = document.createElement("section");
        card.id = "dvCard"; card.className = "hcard glass thick rise dvcard"; card.setAttribute("aria-labelledby", "dvT"); card.hidden = true;
        after.insertAdjacentElement("afterend", card);
      }
      draw(card, api("/api/me/devices"));
    },
    // days: listener_web.keep_days, 0 = not offered. Never ticked beforehand on a new sign-in
    offer(days, ticked) {
      const box = document.getElementById("keepBox"), f = document.getElementById("loginForm");
      if (box.hidden || !days || ticked) f.keep.checked = !!days && !!ticked;       // a late answer from the page behind it doesn't undo a tick
      box.hidden = !days;
      if (days) document.getElementById("keepT").textContent = `Only tick this on your own device. You stay signed in until you haven't used it for ${n(days, "day")}.`;
    },
    // Admin sent somebody back here whose sign-in is kept but old: the password again, and then on to Admin
    again(me) {
      const f = document.getElementById("loginForm");
      f.username.value = me.user.username;
      this.offer(me.keep_days, true);
      document.getElementById("loginWhy").textContent = "Type your password again to open Admin. You're still signed in to your own pages.";
      const back = document.getElementById("againBack");
      back.hidden = false;
      back.onclick = () => location.replace(U("/"));
      show("login"); f.password.focus();
    },
  };
})();
