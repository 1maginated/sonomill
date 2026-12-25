// lookback.js - the look back page (25 Dec 2026, roadmap 83): your year, half year or month, or all time, from the plays Sonomill keeps for you.
// Server side: sonoweb/lookbackweb.py. Home opens it from a card (home.js) and any button with data-lookback="<period>". The charts,
// the numbers and the calls are Home's own (window.SonoHome). "Save a picture" draws on a canvas here; it is never sent anywhere.
"use strict";
(() => {
  const H = window.SonoHome;
  if (!H) return;
  const { q, qa, h, nf, pct, call, say, art, periodName: label, periodTitle: title } = H;
  const at = (iso) => new Date(iso + "T12:00");
  const fmt = (iso, o) => at(iso).toLocaleDateString(undefined, o);
  let YEARS = false;                                    // all time: a day says its year too
  const dayMonth = (iso) => fmt(iso, { day: "numeric", month: "long", ...(YEARS ? { year: "numeric" } : {}) });
  const month = (iso, o = "long") => fmt(iso.length === 7 ? iso + "-15" : iso, { month: o });
  const short = (iso) => fmt(iso, { day: "numeric", month: "short", ...(YEARS ? { year: "numeric" } : {}) });
  const plural = (n, one, many) => `${nf(n)} ${n === 1 ? one : many || one + "s"}`;
  // under two hours in minutes, so a quiet month doesn't read as "0 hours"
  const time = (m) => (m >= 120 ? [nf(Math.round(m / 60)), "hours"] : [nf(m), m === 1 ? "minute" : "minutes"]);
  const hours = (m) => time(m).join(" ");
  const KIND = { year: "Year", half: "Six months", month: "Month", all: "All time" };

  // ---------------------------------------------------------------------------------------------- the parts
  const card = (cls, name, sub, body) => `<section class="glass thick panel rise ${cls}"><div class="hhead"><h2>${h(name)}</h2>${sub ? `<span class="muted small">${h(sub)}</span>` : ""}</div>${body}</section>`;

  function versus(d) {
    const b = d.before;
    if (!b || !b.minutes) return "";
    const p = Math.round(100 * (d.minutes - b.minutes) / b.minutes), than = label(b.id) + (d.done ? "" : ` up to ${dayMonth(b.to)}`);
    return p === 0 ? `As much as ${than}.` : Math.abs(p) >= 200 ? `${than}: ${hours(b.minutes)}.` : `${Math.abs(p)}% ${p > 0 ? "more" : "less"} than ${than}.`;
  }
  function hero(d, play) {
    const [n, unit] = time(d.minutes), covers = d.top_songs.filter((s) => s.cover).slice(0, 5);
    const from = d.since || d.from;
    return `<section class="glass rise lbhero" aria-label="${h(title(d))}">
      <div><p class="live">${h(dayMonth(from))} to ${h(dayMonth(d.counted_to))}</p>
        <p class="lbnum"><b data-count="${h(n.replace(/\D/g, ""))}">${h(n)}</b> <span>${h(unit)} of music</span></p>
        <p class="lblead">${plural(d.plays, "play")} of ${plural(d.songs, "song")} by ${plural(d.artists, "artist")}, on ${plural(d.days, "day")}. ${h(versus(d))}</p>
        ${d.since && at(d.since) - at(d.from) > 7 * 864e5 ? `<p class="small muted">Sonomill has your plays from ${h(dayMonth(d.since))}, so anything before that isn't in here.</p>` : ""}
        <div class="acts"><button type="button" class="primary" data-lbsave>Save my top songs as a playlist</button>${play ? `<button type="button" data-story="${h(d.id)}">Play the story</button>` : ""}<button type="button" data-lbpic>Save a picture</button></div></div>
      ${covers.length > 2 ? `<div class="lbfan" aria-hidden="true">${covers.map((s) => art(s.cover, "lbart")).join("")}</div>` : ""}</section>`;
  }

  const songRow = (s, i) => `<li><span class="lbrank">${i + 1}</span>${art(s.cover, "cover")}<div class="what"><b>${h(s.title)}</b><span>${h(s.artist)}</span></div><span class="lbn">${plural(s.plays, "play")}</span></li>`;
  function songs(d) {
    const s = d.top_songs, one = s[0];
    if (!one) return "";
    return card("lb-a", "Top songs", d.songs > 30 && d.top10_share >= .2 ? `your top 10 were ${pct(d.top10_share)} of all plays` : "",
      `<div class="lbone">${art(one.cover, "lbart")}<div><span class="muted small">Most played</span><p class="lbname">${h(one.title)}</p><p class="muted">${h(one.artist)} · ${plural(one.plays, "play")}</p></div></div>
      <ol class="lbrows" start="2">${s.slice(1, 5).map((x, i) => songRow(x, i + 1)).join("")}</ol>
      ${s.length > 5 ? `<details><summary>Show all ${s.length}</summary><ol class="lbrows" start="6">${s.slice(5).map((x, i) => songRow(x, i + 5)).join("")}</ol></details>` : ""}`);
  }
  function artists(d) {
    const a = d.top_artists;
    if (!a.length) return "";
    const l = d.loyal;
    return card("lb-b", "Top artists", "", `<div class="lbone"><div><span class="muted small">Most played</span><p class="lbname">${h(a[0].artist)}</p>
        <p class="muted">${plural(a[0].plays, "play")} of ${plural(a[0].songs, "song")}</p></div></div>
      ${H.hbars(a.slice(1, 8), (x) => x.artist, (x) => x.plays, (x) => nf(x.plays))}
      ${l ? `<p class="callout">${l.months === l.of ? `<b>${h(l.artist)}</b> was there every month.` : `<b>${h(l.artist)}</b> was there in ${l.months} of ${l.of} months.`}</p>` : ""}`);
  }

  function months(d, ids) {
    const all = d.years || d.months.filter((m) => m.plays || !d.since || m.id >= d.since.slice(0, 7)).filter((m) => m.id <= d.counted_to.slice(0, 7));
    const max = Math.max(1, ...all.map((m) => m.minutes));
    return card("lb-full", d.years ? "Year by year" : "Month by month", "time, and what led each one", `<ul class="lbmonths">${all.map((m) => {
      const [n, unit] = time(m.minutes), open = ids.has(m.id);
      const lead = m.plays ? `${m.artist ? `<b>${h(m.artist)}</b>` : ""}${m.song ? `<span>${h(m.song.title)}</span>` : ""}${m.genre ? `<span>${h(m.genre.name)} ${pct(m.genre.share)}</span>` : ""}` : `<span>No plays</span>`;
      const in_ = `<span class="lbm">${h(d.years ? m.id : month(m.id))}</span><span class="track"><i data-w="${m.minutes / max}"></i></span><span class="lbn">${n} ${unit}</span><span class="lblead2">${lead}</span>`;
      return `<li>${open ? `<button type="button" data-lookback="${h(m.id)}">${in_}</button>` : `<div>${in_}</div>`}</li>`;
    }).join("")}</ul>`);
  }
  function days(d) {
    const l = d.by_day.map(([x]) => fmt(x, { weekday: "short", day: "numeric", month: "short" })), v = d.by_day.map((x) => x[1]);
    return card("lb-full", "Day by day", "plays", H.columns("lbDays", l, v, "plays", [dayMonth(d.from), dayMonth(d.to)]));
  }

  function genres(d) {
    if (!d.genres.length) return "";
    return card("lb-b", "What it sounded like", "share of plays; a song can count for more than one",
      H.hbars(d.genres, (g) => g.genre, (g) => g.share, (g) => pct(g.share)));
  }
  function shifts(d) {
    const s = d.shifts;
    if (!s) return "";
    const span = (x) => `${short(x[0])} to ${short(x[1])}`;
    const row = (x, max) => `<li><b>${h(x.name)}</b>
      <span class="lbpair"><span class="track was"><i data-w="${x.before / max}"></i></span><span class="lbn">${pct(x.before)}</span><span class="track"><i data-w="${x.after / max}"></i></span><span class="lbn">${pct(x.after)}</span></span></li>`;
    const max = Math.max(...s.more.concat(s.less).flatMap((x) => [x.before, x.after]));
    const part = (t, l) => (l.length ? `<div><h3 class="mo-h">${t}</h3><ul class="lbshift">${l.map((x) => row(x, max)).join("")}</ul></div>` : "");
    return card("lb-full", "What changed", "share of your plays", `<p class="small muted lbkey"><span><i class="was"></i>${h(span(s.early))}</span><span><i></i>${h(span(s.late))}</span></p>
      <div class="lbtwo">${part("You played more of", s.more)}${part("And less of", s.less)}</div>`);
  }

  // 25 Dec 2026 (roadmap 83c): Spotify, YouTube and so on, once the listener added them (static/taste.js)
  function places(d) {
    if (!d.places) return "";
    return card("lb-full", "Where you played", "plays; one that reached Sonomill two ways is counted once",
      H.hbars(d.places, (p) => (p.id === "sonomill" ? "Your music apps" : p.place), (p) => p.plays, (p) => `${nf(p.plays)}, ${hours(p.minutes)}`));
  }

  function when(d) {
    const night = d.night_share >= .15 ? `<p class="small muted">${pct(d.night_share)} of your plays were between midnight and 6 AM.</p>` : "";
    return places(d) + card("lb-full", "When you listened", "plays by weekday and hour", H.heatmap(d.grid) + night);
  }

  function fresh(d) {
    const n = d.new;
    if (!n || !n.songs) return "";
    const list = n.top.length ? `<h3 class="mo-h">The ones you kept playing</h3><ol class="ranked">${n.top.map((s) => `<li><span>${h(s.title)}</span><span class="muted small">${h(s.artist)} · ${plural(s.plays, "play")}</span></li>`).join("")}</ol>` : "";
    return card("lb-a", "New to you", n.since ? `from ${dayMonth(n.since)}, once Sonomill knew your usual songs` : "",
      `<div class="weekbig"><b class="big" data-count="${n.songs}">${nf(n.songs)}</b><span class="muted">${n.songs === 1 ? "song" : "songs"} you heard for the first time,<br>${pct(n.share)} of what you played</span></div>
      ${n.stuck ? `<p>${n.stuck === 1 ? "One of them stuck" : `${nf(n.stuck)} of them stuck`}: played three times or more, on different days.</p>` : ""}${list}`);
  }

  function moments(d) {
    const m = d.moments, rows = [];
    const song = (s) => `<b>${h(s.title)}</b>${s.artist ? ` by ${h(s.artist)}` : ""}`;
    if (d.kind !== "month" && d.since !== m.first.day) rows.push(["First song", `${song(m.first)}, on ${h(dayMonth(m.first.day))}`]);
    rows.push(["Fullest day", `<b>${h(fmt(m.busiest.day, { weekday: "long", day: "numeric", month: "long" }))}</b>, ${plural(m.busiest.plays, "play")} and ${h(hours(m.busiest.minutes))}`]);
    if (m.streak) rows.push(["Longest run", `<b>${plural(m.streak.days, "day")}</b> in a row with music, ${h(dayMonth(m.streak.from))} to ${h(dayMonth(m.streak.to))}`]);
    if (m.loop) rows.push(["On repeat", `${song(m.loop)}, ${nf(m.loop.plays)} times on ${h(dayMonth(m.loop.day))}`]);
    if (m.back) rows.push(["Came back", `${song(m.back)}, after ${m.back.away >= 60 ? plural(Math.round(m.back.away / 30.4), "month") : plural(m.back.away, "day")} away`]);
    return card("lb-full", "Moments", "", `<dl class="lbmoments">${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>`);
  }

  function foot(d) {
    const s = [`Counted from your plays in your music apps${d.places ? " and everything you added from elsewhere" : " and your matched browser plays"}. A play counts the song's full length.`];
    if (d.mix) s.push(`Long YouTube mixes count in the time (${hours(d.mix.all_minutes)}), not in the top songs. The one you played most was ${d.mix.title}.`);
    if (d.talk_minutes) s.push(`Another ${hours(d.talk_minutes)} of podcasts and talk isn't counted here.`);
    s.push("Only you can see this page.");
    return `<section class="glass thick panel rise lb-full"><p class="small muted lbfoot">${s.map(h).join(" ")}</p>${d.places ? "" : `<button type="button" class="linkbtn" data-elsewhere>Add what you play on Spotify or YouTube</button>`}</section>`;
  }

  // two cards share a row; when one of them has nothing to say the other gets the whole row
  const row = (a, b) => (a && b ? a + b : (a || b).replace(/ lb-[ab]"/, ' lb-full"'));
  function page(v) {
    const d = v.look, ids = new Set(v.periods.map((p) => p.id));
    YEARS = d.kind === "all";
    return hero(d, v.story) + row(songs(d), artists(d)) + (d.months || d.years ? months(d, ids) : days(d)) + shifts(d) + row(fresh(d), genres(d)) + when(d) + moments(d) + foot(d);
  }
  function picker(v) {
    const kinds = Object.keys(KIND).filter((k) => v.periods.some((p) => p.kind === k)), same = v.periods.filter((p) => p.kind === v.look.kind);
    return `${kinds.length > 1 ? `<div class="seg" role="radiogroup" aria-label="How long">${kinds.map((k) => `<button type="button" role="radio" aria-checked="${k === v.look.kind}" tabindex="${k === v.look.kind ? 0 : -1}" data-lbkind="${k}">${KIND[k]}</button>`).join("")}</div>` : ""}
      ${same.length > 1 ? `<select aria-label="Which one" id="lbPick">${same.map((p) => `<option value="${h(p.id)}" ${p.id === v.look.id ? "selected" : ""}>${h(label(p.id))}</option>`).join("")}</select>` : ""}`;
  }

  // ---------------------------------------------------------------------------------------------- the picture
  // A tall picture for a story or a chat. The background is the most played cover, drawn tiny and stretched (a blur every browser can do).
  const load = (id) => new Promise((ok) => { if (!id) return ok(null); const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = H.coverUrl(id); });
  function fit(c, text, width) {
    let t = String(text);
    if (c.measureText(t).width <= width) return t;
    while (t && c.measureText(t + "…").width > width) t = t.slice(0, -1);
    return t.trim() + "…";
  }
  function square(c, img, x, y, s, r) {
    c.save(); c.beginPath(); c.roundRect(x, y, s, s, r); c.clip();
    if (img) { const m = Math.min(img.width, img.height); c.drawImage(img, (img.width - m) / 2, (img.height - m) / 2, m, m, x, y, s, s); } else { c.fillStyle = "rgb(255 255 255 / .12)"; c.fillRect(x, y, s, s); }
    c.restore();
  }
  async function picture(d) {
    const top = d.top_songs.slice(0, 5), imgs = await Promise.all(top.map((s) => load(s.cover)));
    const face = (w, s, f) => `${w} ${s}px ${f}, sans-serif`;
    await Promise.all([document.fonts.load(face(600, 40, "Oswald")), document.fonts.load(face(600, 40, "Manrope")), document.fonts.load(face(700, 40, "Manrope"))]).catch(() => {});
    const el = document.createElement("canvas"), W = el.width = 1080, HT = el.height = 1920, c = el.getContext("2d"), M = 84;
    c.fillStyle = "#141416"; c.fillRect(0, 0, W, HT);
    if (imgs[0]) {
      const s = document.createElement("canvas"); s.width = s.height = 6; s.getContext("2d").drawImage(imgs[0], 0, 0, 6, 6);
      c.imageSmoothingEnabled = true; c.imageSmoothingQuality = "high"; c.drawImage(s, -200, -200, W + 400, HT + 400);
      c.fillStyle = "rgb(12 12 14 / .66)"; c.fillRect(0, 0, W, HT);
    }
    const put = (text, x, y, font, color = "#fff", width = W - 2 * M) => { c.font = font; c.fillStyle = color; c.fillText(fit(c, text, width), x, y); };
    const soft = "rgb(255 255 255 / .74)", [n, unit] = time(d.minutes);
    put(title(d).replace(/^Your /, "My "), M, 190, face(600, 64, "Oswald"));
    put(n, M, 420, face(600, 216, "Oswald"));
    const nw = c.measureText(n).width;
    put(unit, M + nw + 28, 420, face(600, 72, "Oswald"), "#fff", W - 2 * M - nw - 28);
    put(`${plural(d.songs, "song")} by ${plural(d.artists, "artist")}`, M, 494, face(600, 40, "Manrope"), soft);
    put("Top songs", M, 640, face(700, 36, "Manrope"), soft);
    top.forEach((s, i) => {
      const y = 680 + i * 152;
      square(c, imgs[i], M, y, 124, 20);
      put(s.title, M + 156, y + 56, face(700, 42, "Manrope"), "#fff", W - 2 * M - 156);
      put(s.artist, M + 156, y + 104, face(600, 34, "Manrope"), soft, W - 2 * M - 156);
    });
    const y = 680 + top.length * 152 + 76;
    if (d.top_artists.length) {
      put("Top artists", M, y, face(700, 36, "Manrope"), soft);
      d.top_artists.slice(0, 3).forEach((a, i) => put(a.artist, M, y + 74 + i * 68, face(600, 52, "Oswald")));
    }
    put("Sonomill", M, HT - 84, face(700, 32, "Manrope"), soft);
    return el;
  }
  // make: draws the canvas. A phone gets its share sheet (save it, send it), a computer a download. tell: where a line about it goes.
  async function give(b, make, file, tell = say) {
    b.disabled = true;
    try {
      const el = await make(), blob = await new Promise((ok) => el.toBlob(ok, "image/png"));
      const touch = matchMedia("(pointer: coarse)").matches;
      const f = touch && typeof File === "function" ? new File([blob], file, { type: "image/png" }) : null;
      if (f && navigator.canShare && navigator.canShare({ files: [f] })) { await navigator.share({ files: [f] }).catch(() => {}); return; }   // a phone: save or send it
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file; document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      tell("Saved the picture. It's in your downloads.");
    } catch (e) { tell("The picture couldn't be made in this browser."); }
    finally { b.disabled = false; }
  }

  // ---------------------------------------------------------------------------------------------- open and wire
  let VIEW = null, asked = 0;
  function draw(v) {
    VIEW = v;
    const root = q("#lookbackBody"), head = q("#lookbackPick");
    if (!v.look) {
      q("#lookbackTitle").textContent = "Look back"; head.innerHTML = "";
      root.innerHTML = `<div class="glass thick panel"><p class="calm">Your first look back opens after ${nf(v.needed)} plays, counted each night. You have ${nf(v.plays)} so far.</p></div>`;
      return;
    }
    q("#lookbackTitle").textContent = title(v.look);
    head.innerHTML = picker(v);
    root.innerHTML = page(v);
    H.applySizes(root); H.wireTips(root); H.countUp(root);
    if (window.replay) window.replay(root);
    const ks = qa("[data-lbkind]", head), go = (k) => { const p = VIEW.periods.find((x) => x.kind === k); if (p && k !== VIEW.look.kind) open(p.id, `[data-lbkind="${k}"]`); };
    ks.forEach((b, i) => {
      b.addEventListener("click", () => go(b.dataset.lbkind));
      b.addEventListener("keydown", (e) => { const s = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]; if (s) { e.preventDefault(); go(ks[(i + s + ks.length) % ks.length].dataset.lbkind); } });
    });
    const pick = q("#lbPick", head);
    if (pick) pick.addEventListener("change", () => open(pick.value, "#lbPick"));
    q("[data-lbpic]", root).addEventListener("click", (e) => give(e.currentTarget, () => picture(VIEW.look), `sonomill-${VIEW.look.id}.png`));
    q("[data-lbsave]", root).addEventListener("click", async (e) => {
      const b = e.currentTarget; b.disabled = true;
      try { say((await call("/api/home/lookback/playlist", { period: VIEW.look.id })).message); }
      catch (x) { say(x.message); } finally { b.disabled = false; }
    });
  }
  // focus: what to focus once it is drawn; the title when it is opened from somewhere else
  async function open(id, focus) {
    const mark = ++asked, root = q("#lookbackBody");
    if (typeof show === "function") show("lookback");
    if (!VIEW) root.innerHTML = `<div class="glass thick panel">${typeof skel === "function" ? skel(5) : ""}</div>`;
    try {
      const v = await call("/api/home/lookback" + (id ? "?period=" + encodeURIComponent(id) : ""));
      if (mark !== asked) return;                       // another one was picked meanwhile
      draw(v);
      if (v.look) put(v.look.id);
    } catch (e) { if (mark === asked) { VIEW = null; q("#lookbackTitle").textContent = "Look back"; q("#lookbackPick").innerHTML = ""; root.innerHTML = `<p class="err glass thick panel" role="alert">${h(e.message)}</p>`; } }
    const to = q(focus || "#lookbackTitle"); if (to) to.focus({ preventScroll: !!focus });
    if (!focus) window.scrollTo({ top: 0, behavior: "instant" });
  }
  // opened or put away: the card on Home goes
  function put(id) {
    const c = q(`#hLook[data-period="${CSS.escape(id)}"]`); if (!c) return;
    c.remove(); call("/api/home/lookback/seen", { period: id }).catch(() => {});
  }
  // a cover that doesn't come: the same record as a song without one
  document.addEventListener("error", (e) => {
    const i = e.target;
    if (i && i.tagName === "IMG" && i.closest("#lookbackBody, #hStory, #hLook")) i.outerHTML = art("", i.className);
  }, true);
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("button"); if (!b) return;
    if (b.hasAttribute("data-lookback")) open(b.dataset.lookback || "");
    else if (b.hasAttribute("data-lbaway")) { put(b.dataset.lbaway); say("Put away. Look back is still there under More about your listening."); }
    else if (b.id === "lookbackBack") { const t = q("#homeTab"); if (t) { t.click(); t.focus({ preventScroll: true }); } }
  });
  window.SonoLookback = { open, give, _page: page, _picker: picker, _picture: picture };
})();
