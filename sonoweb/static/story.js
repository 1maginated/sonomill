// story.js - a look back as a click-through (25 Dec 2026, roadmap 83b): the year, and since 83d a month, a half year and all time. The
// banner and the card on Home and "Play the story" on the look back page open it; the last step lands on that page (lookback.js).
// Numbers: sonoweb/lookbackweb.py. Design and storyboard: docs/designs/look-back-story-83b.md and look-back-more-83d.md.
//
// One picture that keeps changing, not a row of slides. Four actors stay on the stage from the first card to the last and only move:
//   covers   the listener's own, 300 px, 800 px for the few that get big
//   grains   one for every day of the year (a month's days are cut into slices, a long history into weeks): they are the months' bars, then the calendar, then the clock, then a hundred squares
//   the mill a disc that turns with every step: a wheel, a clock face, the record behind the most played song
//   ground   one colour, taken from the covers
// They are drawn on a canvas from each card's scene(); the words are ordinary HTML. scene() and words() also make the picture that
// "Save this card" saves, so what is saved is what was on screen. Nothing plays by itself: every step is a tap, a click, a swipe or a key.
"use strict";
(() => {
  const H = window.SonoHome;
  if (!H) return;
  const { h, nf, pct, q, qa, call, periodName, periodTitle } = H;
  const fmt = (iso, o) => new Date(iso + "T12:00").toLocaleDateString(undefined, o);
  const dayMonth = (iso) => fmt(iso, { day: "numeric", month: "long" });
  const plural = (n, one, many) => `${nf(n)} ${n === 1 ? one : many || one + "s"}`;
  const time = (m) => (m >= 120 ? [Math.round(m / 60), "hours"] : [m, m === 1 ? "minute" : "minutes"]);
  const hours = (m) => { const [n, u] = time(m); return `${nf(n)} ${u}`; };
  const clockName = (hr) => new Date(2026, 0, 1, hr).toLocaleTimeString(undefined, { hour: "numeric" });
  const and = (l) => (l.length < 2 ? l.join("") : l.slice(0, -1).join(", ") + " and " + l[l.length - 1]);
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const TAU = 2 * Math.PI, DAY = 864e5, utc = (iso) => Date.parse(iso + "T00:00Z"), addDays = (iso, n) => new Date(utc(iso) + n * DAY).toISOString().slice(0, 10);

  // ---------------------------------------------------------------------------------------------- motion
  // A cubic-bezier as a table of 200 steps. MOVE starts at once, covers most of the way early and settles for long.
  function bezier(x1, y1, x2, y2) {
    const f = (a, b, t) => 3 * a * (1 - t) ** 2 * t + 3 * b * (1 - t) * t * t + t ** 3, lut = [];
    for (let i = 0, t = 0; i <= 200; i++) { while (t < 1 && f(x1, x2, t) < i / 200) t += .0005; lut.push(f(y1, y2, Math.min(1, t))); }
    return (p) => { if (p <= 0) return 0; if (p >= 1) return 1; const k = p * 200, i = k | 0; return lut[i] + (lut[i + 1] - lut[i]) * (k - i); };
  }
  const MOVE = bezier(.62, 0, .08, 1), SPREAD = bezier(.4, .02, .14, 1), OUT = bezier(.16, 1, .3, 1), mix = (a, b, e) => a + (b - a) * e;

  // ---------------------------------------------------------------------------------------------- colour, from the covers alone
  const lin = (v) => (v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4), gam = (v) => (v <= .0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - .055);
  function oklch(r, g, b) {
    [r, g, b] = [r, g, b].map((v) => lin(v / 255));
    const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
    const A = 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, B = .0259040371 * l + .7827717662 * m - .808675766 * s;
    return [.2104542553 * l + .793617785 * m - .0040720468 * s, Math.hypot(A, B), (Math.atan2(B, A) * 180 / Math.PI + 360) % 360];
  }
  function rgb(L, C, hue) {
    const a = C * Math.cos(hue * Math.PI / 180), b = C * Math.sin(hue * Math.PI / 180);
    const l = (L + .3963377774 * a + .2158037573 * b) ** 3, m = (L - .1055613458 * a - .0638541728 * b) ** 3, s = (L - .0894841775 * a - 1.291485548 * b) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s, -.0041960863 * l - .7034186147 * m + 1.707614701 * s].map((v) => Math.round(255 * clamp(gam(Math.max(0, v)), 0, 1)));
  }
  const css = (c, a = 1) => `rgb(${c[0]} ${c[1]} ${c[2]} / ${a})`;
  // The strongest hue of a cover and the strongest one well away from it. A grey cover gives a grey ground.
  function tone(img) {
    const el = document.createElement("canvas"); el.width = el.height = 20;
    const x = el.getContext("2d", { willReadFrequently: true }); x.drawImage(img, 0, 0, 20, 20);
    const px = x.getImageData(0, 0, 20, 20).data, bins = Array.from({ length: 24 }, () => [0, 0, 0]);
    for (let i = 0; i < px.length; i += 4) {
      const [L, C, hu] = oklch(px[i], px[i + 1], px[i + 2]); if (C < .03 || L < .15 || L > .97) continue;
      const b = bins[(hu / 15) | 0]; b[0] += C; b[1] += C * C; b[2] += C * hu;
    }
    const best = bins.map((b, i) => [b[0], i]).sort((a, b) => b[0] - a[0]), one = bins[best[0][1]];
    if (one[0] < .8) return { h: 0, c: 0, h2: 0, c2: 0 };
    const away = best.find(([w, i]) => { const d = Math.abs(i - best[0][1]); return w > .5 && Math.min(d, 24 - d) >= 4; }), two = away ? bins[away[1]] : one;
    return { h: one[2] / one[0], c: clamp(one[1] / one[0], .05, .13), h2: two[2] / two[0], c2: clamp(two[1] / two[0], .07, .15) };
  }
  const MODES = { deep: .29, vivid: .43, pale: .91 };
  function look(t, mode) {
    const pale = mode === "pale", c = mode === "deep" ? t.c * .8 : pale ? t.c * .32 : t.c;
    return { ground: rgb(MODES[mode], c, t.h), ink: pale ? rgb(.2, t.c * .25, t.h) : [255, 255, 255], spark: pale ? rgb(.5, t.c2 * 1.1, t.h2) : rgb(.86, t.c2, t.h2), pale };
  }

  // ---------------------------------------------------------------------------------------------- the mill
  // A disc whose rim breaks up into printed dots, set in curved furrows like the ones cut into a millstone, so its turning can be seen.
  // Drawn once in white and once in ink; the grounds show through.
  const MILL = {};
  function mill(kind) {
    if (MILL[kind]) return MILL[kind];
    const el = document.createElement("canvas"), S = el.width = el.height = 1100, x = el.getContext("2d");
    x.translate(S / 2, S / 2); x.fillStyle = kind === "ink" ? "#000" : "#fff";
    x.beginPath(); x.arc(0, 0, S * .30, 0, TAU); x.fill();
    const rings = 17, n = 72;
    for (let k = 0; k < rings; k++) {
      const f = k / (rings - 1), r = S * (.31 + .185 * f), size = S * .0135 * (1.12 - f * .92);
      for (let i = 0; i < n; i++) {
        const a = (i / n) * 2 * Math.PI + k * .068, furrow = .72 + .28 * Math.cos(6 * ((i / n) * 2 * Math.PI) + k * .12);
        x.beginPath(); x.arc(Math.cos(a) * r, Math.sin(a) * r, Math.max(.4, size * furrow), 0, TAU); x.fill();
      }
    }
    return (MILL[kind] = el);
  }

  // ---------------------------------------------------------------------------------------------- the cards
  // words(me): {lead, big: [number, unit], title, sub}; me = the saved picture speaks for the listener ("I"), the screen to them ("you").
  // scene(box, R): where every actor goes inside box. R.u scales things that shouldn't follow the box, R.port = taller than wide.
  // A month is the small one: no clock, places or guess, and a calendar of covers instead of the months. A half year has all the year has.
  // All time starts with the first song and has a bar a year; nothing is "new" in it.
  const mine = (d) => (d.kind === "all" ? "All my music" : d.kind === "year" ? `My ${d.id}` : periodTitle(d).replace(/^Your /, "My "));
  const WHOLE = { year: "See your whole year", half: "See all six months", month: "See your whole month", all: "See everything" };
  const monthOnly = (id) => fmt(id + "-15", { month: "long" });
  function build(d, x) {
    const small = d.kind === "month", all = d.kind === "all", full = (iso) => fmt(iso, { day: "numeric", month: "long", year: "numeric" }), dm = all ? full : dayMonth;
    const from = d.since || d.from, tops = d.top_songs, covers = [...new Set(tops.map((s) => s.cover).filter(Boolean))], out = [];
    const days = x.minutes.length, first = Math.round((utc(from) - utc(d.from)) / DAY), last = Math.round((utc(d.counted_to) - utc(d.from)) / DAY), counted = last - first + 1;
    const at = (i) => covers[i % Math.max(1, covers.length)], me_ = (me, y, m) => (me ? m : y);
    const add = (key, mode, cover, o) => out.push(Object.assign({ key, mode, tone: cover }, o));
    // The marks: one a day, or a week or four of them when there are more days than marks can show, and several slices a day when there are
    // so few that a hundred squares couldn't be made of them. unit = a day or a week, slice = one of its marks.
    const step = days <= 500 ? 1 : days <= 3500 ? 7 : 28, units = Math.ceil(days / step), per = Math.ceil(200 / units), n = units * per;
    const U = Array.from({ length: units }, (_, u) => x.minutes.slice(u * step, (u + 1) * step).reduce((s, v) => s + v, 0)), dateOf = Array.from({ length: units }, (_, u) => addDays(d.from, u * step));
    const uFirst = Math.floor(first / step), uLast = Math.floor(last / step), slices = (f) => Array.from({ length: n }, (_, i) => f(Math.floor(i / per), i % per));
    const gone = (R, w) => Array.from({ length: n }, (_, i) => ({ x: w.x + Math.cos(i * 2.4) * w.R * .2, y: w.y + Math.sin(i * 2.4) * w.R * .2, w: 1, h: 1, a: 0 }));
    const maxMin = Math.max(1, ...U);

    // the year's covers as a leaning wall
    const wall = (B, R) => {
      const per = R.port ? 4 : 5, s = Math.max(B.w / (per - .7), B.h / 4.1), g = s * .07, t = [], rows = Math.ceil(B.h / (s + g)) + 1, lean = .12, mx = B.x + B.w * (R.port ? .5 : .56), my = B.y + B.h * (R.port ? .33 : .46);
      let k = 0;
      for (let r = 0; r < rows; r++) for (let c = 0; c < per + 1; c++) {
        const px = (c - per / 2) * (s + g) + (r % 2 ? s * .4 : 0), py = (r - (rows - 1) / 2) * (s + g);
        t.push({ c: at(k++), x: mx + px * Math.cos(lean) - py * Math.sin(lean), y: my + px * Math.sin(lean) + py * Math.cos(lean), s, r: lean });
      }
      return covers.length ? t.slice(0, 26) : [];
    };
    add("open", "deep", at(2), {
      words: () => ({ title: all ? "All your music" : small ? `Your ${monthOnly(d.id)}` : d.kind === "half" ? periodName(d.id).replace(/ \d+$/, "") : `Your ${d.id}`,
        sub: `${plural(d.plays, "play")} from ${dm(from)} to ${(d.kind === "year" ? dayMonth : full)(d.counted_to)}.`, hint: true }),
      scene: (B, R) => { const w = { x: B.x + B.w * .5, y: B.y + B.h * .5, R: Math.max(B.w, B.h) * .62 }; return { wheel: w, tiles: wall(B, R), grains: gone(R, w) }; },
    });

    if (all && x.first) add("first", "vivid", x.first.cover || at(3), {
      save: true,
      words: (me) => ({ lead: "It began with", title: x.first.title,
        sub: `${x.first.artist ? x.first.artist + ", " : ""}${full(x.first.day)}. ${x.first.plays > 1 ? `${me_(me, "You've", "I've")} played it ${plural(x.first.plays, "time")} by now.` : `${me_(me, "You", "I")} never played it again.`}` }),
      scene: (B, R) => {
        // everything since, as a skyline under the first cover
        const H_ = Math.min(B.h * .3, 120 * R.u), cw = B.w / units, s = Math.min(B.w * .62, B.h - H_ - 26 * R.u), X = B.x + B.w / 2, Y = B.y + (B.h - H_ - 26 * R.u) / 2, hh = (u) => U[u] / maxMin * H_;
        return { wheel: { x: X, y: Y, R: s * .72 }, tiles: x.first.cover ? [{ c: x.first.cover, s, x: X, y: Y, r: -.04, hi: true }] : [],
          grains: slices((u, j) => ({ x: B.x + (u + .5) * cw, y: B.y + B.h - (j + .5) * hh(u) / per, w: cw * (cw > 3 ? .74 : .9), h: hh(u) / per, a: U[u] ? (u === uFirst ? 1 : .5) : 0, k: u === uFirst ? 1 : 0 })) };
      },
    });

    const wheelAt = (B, k = 1) => ({ x: B.x + B.w / 2, y: B.y + B.h / 2, R: Math.min(B.w, B.h) / 2 * k });
    const b = d.before, more = b && b.minutes ? Math.round(100 * (d.minutes - b.minutes) / b.minutes) : 0;
    add("time", "vivid", at(1), {
      save: true,
      words: (me) => ({ big: time(d.minutes), unit: "of music", sub: [d.minutes >= 2880 ? `That's ${plural(Math.floor(d.minutes / 1440), "day")} and ${plural(Math.round(d.minutes % 1440 / 60), "hour")} from start to finish.` : "",
        more && Math.abs(more) < 200 ? `${Math.abs(more)}% ${more > 0 ? "more" : "less"} than ${d.done ? "" : "at the same point of "}${small ? monthOnly(b.id) : periodName(b.id)}.` : ""].filter(Boolean).join(" ") || `${plural(d.songs, "song")} by ${plural(d.artists, "artist")}.` }),
      scene: (B) => {
        const w = wheelAt(B, .74), l = covers.slice(0, 12), s = Math.min(w.R * .5, 2 * Math.PI * w.R / Math.max(6, l.length) * .84);
        return { wheel: w, grains: gone(0, w), tiles: l.map((c, i) => ({ c, s, orbit: { R: w.R * 1.02, a: i / l.length * 2 * Math.PI - Math.PI / 2 }, r: 0 })) };
      },
    });

    // the fullest month, or the fullest year of a longer history
    const byYear = !!d.years, parts = (d.years || d.months || []).map((m, i) => Object.assign({ i }, m)), active = parts.filter((m) => m.plays), top = active.length ? active.reduce((a, m) => (m.minutes > a.minutes ? m : a)) : null;
    const y0 = +d.from.slice(0, 4), m0_ = +d.from.slice(5, 7), monthAt = dateOf.map((t) => (+t.slice(0, 4) - y0) * 12 + +t.slice(5, 7) - m0_), partAt = byYear ? dateOf.map((t) => +t.slice(0, 4) - y0) : monthAt;
    if (active.length >= (byYear ? 2 : 3)) add("months", "pale", top.song && top.song.cover || at(3), {
      save: true,
      words: (me) => ({ lead: `${me_(me, "Your", "My")} fullest ${byYear ? "year" : "month"}`, title: byYear ? top.id : monthOnly(top.id), sub: `${hours(top.minutes)}${top.artist ? `, and most of all ${top.artist}` : ""}.` }),
      scene: (B, R) => {
        // a history that starts in October gets three broad bars, not nine empty places
        const m0 = partAt[uFirst], cnt = partAt[uLast] - m0 + 1, gap = B.w / cnt * .2, bw = Math.min((B.w - gap * (cnt - 1)) / cnt, 64 * R.u), X0 = B.x + (B.w - bw * cnt - gap * (cnt - 1)) / 2, mid = (i) => X0 + (i - m0) * (bw + gap) + bw / 2, cap = Math.min(bw, 54 * R.u), big = clamp(B.w * .2, 60, 150), base = B.y + B.h - 24 * R.u, room = base - B.y - big - 6;
        const total = Array(parts.length).fill(0); U.forEach((v, u) => { total[partAt[u]] += v; });        // a week that runs over New Year counts where it began
        const sum = Array(parts.length).fill(0), scale = room / Math.max(1, ...total);
        const g = slices((u, j) => {
          const m = partAt[u], hh = U[u] / per * scale, y = base - sum[m] - hh / 2;
          sum[m] += hh;
          return { x: mid(m), y, w: bw, h: Math.max(.2, hh - (hh > 2.4 && j === per - 1 ? .8 : 0)), a: U[u] ? (m === top.i ? 1 : .34) : 0, k: 0 };
        });
        const tiles = parts.filter((m) => m.song && m.song.cover && m !== top).map((m) => ({ c: m.song.cover, s: cap, x: mid(m.i), y: base - sum[m.i] - cap / 2 - 5, r: 0 }));
        if (top.song && top.song.cover) tiles.push({ c: top.song.cover, s: big, x: clamp(mid(top.i), B.x + big / 2, B.x + B.w - big / 2), y: base - sum[top.i] - big / 2 - 6, r: 0, hi: true });
        return { wheel: { x: B.x + B.w * (top.i - m0 >= cnt / 2 ? .16 : .84), y: B.y + B.h * .12, R: Math.min(B.w, B.h) * .42 }, grains: g, tiles,
          labels: parts.slice(m0, m0 + cnt).map((m) => ({ t: byYear ? m.id : fmt(m.id + "-15", { month: cnt > 6 ? "narrow" : "short" }), x: mid(m.i), y: base + 17 * R.u, size: 12.5 * R.u, align: "center", bold: m === top })) };
      },
    });

    // a month: one square a day with the cover of the song that was played most, the fullest day largest and ringed
    const busy = d.moments && d.moments.busiest, dayName = (r) => new Date(2024, 0, 1 + r).toLocaleDateString(undefined, { weekday: "short" });
    if (small && counted >= 7 && d.days >= 4) add("calendar", "deep", at(4), {
      save: true,
      words: (me) => ({ lead: me_(me, "You had music on", "I had music on"), big: [d.days, "days"], unit: `of ${nf(counted)}`,
        sub: `The fullest was ${fmt(busy.day, { weekday: "long", day: "numeric", month: "long" })}, with ${plural(busy.plays, "play")} in ${hours(busy.minutes)}.` }),
      scene: (B, R) => {
        const wd0 = (new Date(utc(d.from)).getUTCDay() + 6) % 7, rows = Math.ceil((wd0 + days) / 7), head = 28 * R.u, c = Math.min(B.w / 7, (B.h - head) / rows), X = B.x + (B.w - c * 7) / 2, Y = B.y + (B.h - head - c * rows) / 2 + head, best = Math.round((utc(busy.day) - utc(d.from)) / DAY);
        const mid = (i) => ({ x: X + ((wd0 + i) % 7 + .5) * c, y: Y + (Math.floor((wd0 + i) / 7) + .5) * c }), big = c * 1.04, tiles = [];
        x.day_covers.forEach((id, i) => { if (id && i !== best) tiles.push(Object.assign({ c: id, s: c * .86, r: 0, still: true }, mid(i))); });
        if (x.day_covers[best]) tiles.push(Object.assign({ c: x.day_covers[best], s: big, r: 0, still: true, hi: true }, mid(best)));
        // the slices of a day lie on each other: only the first one is seen
        const g = slices((i, j) => Object.assign(mid(i), { w: i === best ? big + 5 * R.u : c * .86, h: i === best ? big + 5 * R.u : c * .86, a: j || i < first || i > last ? 0 : i === best ? 1 : x.minutes[i] ? .45 : .1, k: i === best ? 1 : 0 }));
        return { wheel: { x: B.x + B.w * (R.port ? .9 : .98), y: B.y + B.h * .1, R: Math.min(B.w, B.h) * .42 }, grains: g, tiles, labels: [0, 1, 2, 3, 4, 5, 6].map((r) => ({ t: dayName(r), x: X + (r + .5) * c, y: Y - 12 * R.u, size: 11.5 * R.u, align: "center" })) };
      },
    });

    const st = d.moments && d.moments.streak, s0 = st ? Math.round((utc(st.from) - utc(d.from)) / DAY) : -1, s1 = st ? s0 + st.days : -1;
    const shade = (u, j) => { const run = u * step < s1 && (u + 1) * step > s0; return { a: j || u < uFirst || u > uLast ? 0 : run ? 1 : U[u] ? .3 + .5 * Math.sqrt(U[u] / maxMin) : .1, k: run && !j ? 1 : 0 }; };
    // under three months: weeks side by side with a row for each weekday; otherwise a row for each month, and of a long history one for each year
    const weeks = (B, R) => {
      const wd0 = (new Date(utc(d.from) + first * DAY).getUTCDay() + 6) % 7, cols = Math.ceil((wd0 + counted) / 7), names = 36 * R.u, c = Math.min((B.w - names) / cols, B.h / 7.4, 46 * R.u), X = B.x + (B.w - names - c * cols) / 2 + names, Y = B.y + (B.h - c * 7) / 2;
      const g = slices((i, s) => { const j = clamp(i, first, last) - first + wd0; return Object.assign({ x: X + (Math.floor(j / 7) + .5) * c, y: Y + (j % 7 + .5) * c, w: c * .84, h: c * .84 }, shade(i, s)); });
      return { g, labels: [0, 2, 4, 6].map((r) => ({ t: dayName(r), x: X - 9 * R.u, y: Y + (r + .5) * c + 4 * R.u, size: 11.5 * R.u, align: "right" })) };
    };
    const calendar = (B, R) => {
      if (step === 1 && monthAt[uLast] - monthAt[uFirst] < 3) return weeks(B, R);
      const yearly = step > 1, dayOfYear = (t) => Math.round((utc(t) - utc(t.slice(0, 4) + "-01-01")) / DAY), rowAt = yearly ? dateOf.map((t) => +t.slice(0, 4) - y0) : monthAt, colAt = dateOf.map((t) => (yearly ? Math.floor(dayOfYear(t) / step) : +t.slice(8) - 1));
      const r0 = rowAt[uFirst], count = rowAt[uLast] - r0 + 1, cols = yearly ? Math.ceil(366 / step) : 31, twoYears = !yearly && dateOf[uFirst].slice(0, 4) !== dateOf[uLast].slice(0, 4), names = (yearly || twoYears ? 58 : 30) * R.u;
      const c = Math.min((B.w - names) / cols, (B.h - 8) / Math.max(7, count)), p = Math.min(c * (yearly ? (R.port ? 11 : 8) : R.port ? 2.1 : 1.35), B.h / (yearly ? Math.max(3, count) : Math.max(9, count))), X = B.x + (B.w - names - c * cols) / 2 + names, Y = B.y + (B.h - count * p) / 2;
      const g = slices((u, j) => Object.assign({ x: X + (colAt[u] + .5) * c, y: Y + (rowAt[u] - r0 + .5) * p, w: c * .78, h: p - c * .24 - (yearly ? p * .12 : 0) }, shade(u, j)));
      const label = (r) => { const t = dateOf[rowAt.indexOf(r + r0)]; return yearly ? t.slice(0, 4) : fmt(t.slice(0, 7) + "-15", Object.assign({ month: "short" }, twoYears && (!r || t.slice(5, 7) === "01") ? { year: "numeric" } : {})); };
      return { g, labels: Array.from({ length: count }, (_, r) => ({ t: label(r), x: X - 9 * R.u, y: Y + (r + .5) * p + 4 * R.u, size: 11.5 * R.u, align: "right" })) };
    };
    if (!small && counted >= 14 && d.days >= 7) add("days", "deep", at(4), {
      save: true,
      words: (me) => ({ lead: me_(me, "You had music on", "I had music on"), big: [d.days, d.days === 1 ? "day" : "days"], unit: `of ${nf(counted)}`,
        sub: st && st.days > 2 ? `The longest run was ${plural(st.days, "day")} in a row, ${dm(st.from)} to ${dm(st.to)}.` : "" }),
      scene: (B, R) => { const c = calendar(B, R); return { wheel: { x: B.x + B.w * (R.port ? .9 : .98), y: B.y + B.h * .1, R: Math.min(B.w, B.h) * .42 }, grains: c.g, labels: c.labels, tiles: [] }; },
    });

    const byHour = Array.from({ length: 24 }, (_, hr) => d.grid.reduce((a, r) => a + r[hr], 0)), byDay = d.grid.map((r) => r.reduce((a, v) => a + v, 0)), peak = byHour.indexOf(Math.max(...byHour)), wd = byDay.indexOf(Math.max(...byDay));
    // as many grains for an hour as its share of the plays (largest remainders, so they add up)
    const share = byHour.map((v) => v / d.plays * n), dealt = share.map(Math.floor);
    share.map((v, i) => [v - dealt[i], i]).sort((a, b) => b[0] - a[0]).slice(0, n - dealt.reduce((a, v) => a + v, 0)).forEach(([, i]) => dealt[i]++);
    if (!small && d.plays >= 40) add("clock", "vivid", at(0), {
      save: true,
      words: (me) => ({ lead: me_(me, "You press play most around", "I press play most around"), title: clockName(peak),
        sub: `${new Date(2024, 0, 1 + wd).toLocaleDateString(undefined, { weekday: "long" })}s had the most plays of any day.${d.night_share >= .15 ? ` ${pct(d.night_share)} of ${me_(me, "your", "my")} plays came between midnight and 6 AM.` : ""}` }),
      scene: (B, R) => {
        const full = Math.min(B.w, B.h) / 2, w = { x: B.x + B.w / 2, y: B.y + B.h / 2, R: full * .48 }, r0 = full * .42, len = full - r0, th = len / Math.max(...dealt), g = [];
        dealt.forEach((u, hr) => { const a = hr / 24 * 2 * Math.PI - Math.PI / 2; for (let j = 0; j < u; j++) { const r = r0 + (j + .5) * th; g.push({ x: w.x + Math.cos(a) * r, y: w.y + Math.sin(a) * r, w: 2 * Math.PI * r / 24 * .74, h: th * .8, r: a + Math.PI / 2, a: hr === peak ? 1 : .55, k: hr === peak ? 1 : 0 }); } });
        return { wheel: w, grains: g, tiles: [], labels: [0, 6, 12, 18].map((hr) => { const a = hr / 24 * 2 * Math.PI - Math.PI / 2, r = r0 - 12 * R.u; return { t: clockName(hr), x: w.x + Math.cos(a) * r, y: w.y + Math.sin(a) * r + 4 * R.u, size: 11.5 * R.u, align: hr === 6 ? "right" : hr === 18 ? "left" : "center", nudge: hr === 6 ? 5 : hr === 18 ? -5 : 0 }; }) };
      },
    });

    const fresh = d.new, fc = fresh ? fresh.top.map((s) => s.cover).filter(Boolean) : [];
    if (fresh && fresh.songs >= 3) add("fresh", "pale", fc[0] || at(5), {
      save: true,
      words: (me) => ({ lead: me_(me, "New to you", "New to me"), big: [fresh.songs, fresh.songs === 1 ? "song" : "songs"], unit: "for the first time",
        sub: [fresh.stuck ? `${nf(fresh.stuck)} stuck, and came back on other days.` : "", fresh.top[0] ? `${me_(me, "You", "I")} kept ${fresh.top[0].title} most.` : ""].filter(Boolean).join(" ") }),
      scene: (B, R) => {
        const strip = 26 * R.u, A = { x: B.x, y: B.y, w: B.w, h: B.h - strip - 14 }, m = Math.max(1, fc.length), s = Math.min(A.h * .62, A.w * (R.port ? .52 : .4)), cols = Math.ceil(n / 4), cw = B.w / cols, lit = Math.round(fresh.share * n), g = [];
        for (let i = 0; i < n; i++) { const c = (i / 4) | 0; g.push({ x: B.x + (c + .5) * cw, y: B.y + B.h - strip + (i % 4 + .5) * strip / 4, w: cw * .72, h: strip / 4 * .72, a: i < lit ? 1 : .16, k: i < lit ? 1 : 0 }); }
        // dealt from the back: the one that was kept most lies on top
        const tiles = fc.map((c, i) => { const f = m === 1 ? 0 : i / (m - 1); return { c, s: s * (1 - f * .3), x: A.x + A.w * (m === 1 ? .5 : mix(.32, .84, f)), y: A.y + A.h * (m === 1 ? .5 : mix(.6, .3, f)), r: mix(-.07, .16, f), hi: i === 0 }; }).reverse();
        return { wheel: { x: A.x + A.w * .4, y: A.y + A.h * .52, R: Math.min(A.w, A.h) * .5 }, grains: g, tiles };
      },
    });

    const waffle = (B, X, Y, c, lit, from_, g) => { for (let i = 0; i < 100; i++) g[from_ + i] = { x: X + (i % 10 + .5) * c, y: Y + (9 - ((i / 10) | 0) + .5) * c, w: c * .8, h: c * .8, a: i < lit ? 1 : .15, k: i < lit ? 1 : 0 }; };
    const sh = d.shifts, up = sh && (sh.more.find((s) => s.what === "genre") || sh.more[0]), down = sh && up && (sh.less.find((s) => s.what === up.what) || sh.less[0]), one = d.genres[0];
    // where it was played, once plays from elsewhere are in (roadmap 83c): one row a place, its marks out of a hundred
    const pl = d.places && d.places[1].plays >= .03 * d.plays ? d.places.slice(0, 4).map((p) => ({ name: p.id === "sonomill" ? "My music apps" : p.place, share: p.plays / d.plays })) : null;
    if (pl && !small) add("places", "vivid", at(7), {
      save: true,
      words: (me) => {
        const mine = me_(me, "your music apps", "my music apps"), nm = (p) => (p.name === "My music apps" ? mine : p.name === "Other apps" ? "other apps" : p.name), big = nm(pl[0]);
        return { lead: `${me_(me, "You", "I")} played most ${/ apps$/.test(big) ? "in" : "on"}`, title: big[0].toUpperCase() + big.slice(1),
          sub: `${pct(pl[0].share)} of the plays. ${and(pl.slice(1).map((p, i_) => { const t = i_ ? nm(p) : nm(p)[0].toUpperCase() + nm(p).slice(1); return `${t}${i_ ? "" : " had"} ${pct(p.share)}`; }))}.` };
      },
      scene: (B, R) => {
        // rows of fifty marks, two deep; the biggest place fills its rows, the others keep the same scale
        const m = pl.length, name = 26 * R.u, H_ = Math.min(B.h / m, 118 * R.u), Y = B.y + (B.h - H_ * m) / 2, w = { x: B.x + B.w * .88, y: B.y + B.h * .12, R: Math.min(B.w, B.h) * .42 }, g = gone(R, w);
        const top_ = pl[0].share, cols = 25, cw = Math.min(B.w, 620 * R.u) / cols, X = B.x + (B.w - cw * cols) / 2, rowH = Math.min((H_ - name - 16 * R.u) / 2, cw * 1.5);
        let k = 0;
        pl.forEach((p, r) => { const lit = Math.max(1, Math.round(50 * p.share / top_)); for (let i = 0; i < lit && k < n; i++) g[k++] = { x: X + (Math.floor(i / 2) + .5) * cw, y: Y + r * H_ + name + (i % 2 + .5) * rowH, w: cw * .74, h: rowH * .78, a: r ? .5 : 1, k: r ? 0 : 1 }; });
        return { wheel: w, grains: g, tiles: [], labels: pl.flatMap((p, r) => [{ t: p.name === "My music apps" ? "Music apps" : p.name, x: X, y: Y + r * H_ + 16 * R.u, size: 15 * R.u, w: cw * cols * .7 }, { t: pct(p.share), x: X + cw * cols, y: Y + r * H_ + 17 * R.u, size: 20 * R.u, face: "Oswald", align: "right" }]) };
      },
    });

    if (up) add("changed", "deep", at(6), {
      save: true,
      words: (me) => ({ lead: me_(me, "What changed in your music", "What changed in my music"), title: `More ${up.name}`, sub: down ? `${down.name} went the other way, from ${pct(down.before)} to ${pct(down.after)}.` : "" }),
      scene: (B, R) => {
        const head = 46 * R.u, foot = 24 * R.u, gap = B.w * .1, c = Math.min((B.w - gap) / 20, (B.h - head - foot) / 10), W = c * 20 + gap, X = B.x + (B.w - W) / 2, Y = B.y + (B.h - head - foot - c * 10) / 2 + head, g = gone(R, { x: X + c * 5, y: Y + c * 5, R: c * 5 });
        waffle(B, X, Y, c, Math.round(up.before * 100), 0, g); waffle(B, X + c * 10 + gap, Y, c, Math.round(up.after * 100), 100, g);
        const day = (s) => fmt(s, { day: "numeric", month: "short" }), span = (s) => (all && days > 330 ? s.map((t) => fmt(t, { month: "short", year: "numeric" })) : s.map(day)).join(" to "), two = [[sh.early, up.before, X], [sh.late, up.after, X + c * 10 + gap]];
        return { wheel: { x: B.x + B.w / 2, y: Y + c * 5, R: Math.min(B.w, B.h) * .52 }, grains: g, tiles: [],
          labels: two.flatMap(([s, v, X_]) => [{ t: pct(v), x: X_, y: Y - 13 * R.u, size: 36 * R.u, face: "Oswald" }, { t: span(s), x: X_, y: Y + c * 10 + 19 * R.u, size: 12.5 * R.u }]) };
      },
    });
    else if (one && one.share >= .15) add("changed", "deep", at(6), {
      save: true,
      words: () => ({ lead: "It sounded mostly like", title: one.genre, sub: d.genres.length > 1 ? `${pct(one.share)} of the plays. After that ${and(d.genres.slice(1, 4).map((g) => g.genre))}.` : `${pct(one.share)} of the plays.` }),
      scene: (B) => { const c = Math.min(B.w, B.h) / 10 * .92, X = B.x + (B.w - c * 10) / 2, Y = B.y + (B.h - c * 10) / 2, w = { x: X + c * 5, y: Y + c * 5, R: c * 6.4 }, g = gone(0, w); waffle(B, X, Y, c, Math.round(one.share * 100), 0, g); return { wheel: w, grains: g, tiles: [] }; },
    });

    const a = d.top_artists[0], ac = x.artist_covers;
    if (a && a.plays >= 3) add("artist", "vivid", ac[0] || at(0), {
      save: true,
      words: (me) => ({ lead: me_(me, "You played nobody more than", "I played nobody more than"), title: a.artist,
        sub: `${plural(a.plays, "play")} of ${plural(a.songs, "song")}.${d.loyal && d.loyal.artist === a.artist && d.loyal.months === d.loyal.of ? " There every single month." : ""}${d.top_artists.length > 3 ? ` Then came ${and(d.top_artists.slice(1, 4).map((r) => r.artist))}.` : ""}` }),
      scene: (B, R) => {
        const m = ac.length, w = wheelAt(B, .98), s = Math.min(B.w, B.h) * (m > 1 ? .56 : .7);
        const spots = m === 1 ? [[0, 0, 1, -.04]] : [[-.1, .06, 1, -.06], [.27, -.17, .72, .1], [-.31, -.25, .56, -.13], [.31, .26, .5, .15], [-.35, .3, .42, .08]].slice(0, m);
        return { wheel: w, grains: gone(R, w), tiles: ac.map((c, i) => ({ c, s: s * spots[i][2], x: w.x + spots[i][0] * w.R * 2, y: w.y + spots[i][1] * w.R * 2, r: spots[i][3], hi: i < 2 })).reverse() };
      },
    });

    const song = x.song, gs = x.guess && x.guess.every((s) => s.cover) && new Set(x.guess.map((s) => s.cover)).size === 3 ? x.guess : null;
    // the same order every time, and not always the first one
    const turn = (d.plays + d.songs) % 3, picks = gs ? [gs[turn], gs[(turn + 1) % 3], gs[(turn + 2) % 3]] : null;
    const answer = gs ? picks.indexOf(gs[0]) : -1;
    const spots = (B, R) => (R.port ? picks.map((_, i) => { const s = Math.min((B.h - 24) / 3, 124 * R.u), y = B.y + (B.h - s * 3 - 24) / 2 + i * (s + 12); return { x: B.x + s / 2, y: y + s / 2, s, box: { x: B.x - 8, y: y - 6, w: B.w + 16, h: s + 12, pad: s + 20 } }; })
      : picks.map((_, i) => { const s = Math.min((B.w - 48) / 3, B.h - 90), x_ = B.x + (B.w - s * 3 - 48) / 2 + i * (s + 24), y = B.y + (B.h - s - 70) / 2; return { x: x_ + s / 2, y: y + s / 2, s, box: { x: x_ - 8, y: y - 8, w: s + 16, h: s + 86, top: s + 14 } }; }));
    if (gs && song.plays >= 5 && !small) add("guess", "deep", at(3), {
      picks, answer, spots,
      words: () => ({ title: "Which one did you play most?", sub: "Take a guess, or go on to see." }),
      scene: (B, R) => { const w = { x: B.x + B.w * .5, y: B.y + B.h * .5, R: Math.max(B.w, B.h) * .5 }; return { wheel: w, grains: gone(R, w), tiles: spots(B, R).map((p, i) => ({ c: picks[i].cover, x: p.x, y: p.y, s: p.s, r: 0, still: true })) }; },
    });

    if (song.plays >= 3) add("song", "vivid", song.cover || at(0), {
      save: true, burst: true,
      words: (me, S) => ({ lead: me ? "My most played song" : S.guess == null ? "Your most played song" : S.guess === answer ? "You knew it" : "It was this one", title: song.title,
        sub: `${song.artist ? song.artist + ". " : ""}${plural(song.plays, "play")} on ${plural(song.days, "day")}${utc(song.first) - utc(from) > 7 * DAY ? `, the first on ${dm(song.first)}` : ""}.` }),
      scene: (B, R) => {
        // the mill is the record half out of its sleeve; under it one mark for every play, in tens
        const mark = 22 * R.u, s = Math.min(B.w * .74, (B.h - mark - 16) * .94), X = B.x + (B.w - s * 1.32) / 2 + s / 2, Y = B.y + (B.h - mark - 16) / 2, w = { x: song.cover ? X + s * .36 : B.x + B.w / 2, y: Y, R: s * .5, solid: true }, g = gone(R, w), p = Math.min(n, song.plays);
        if (song.plays <= n) for (let i = 0; i < p; i++) { const tens = Math.floor((p - 1) / 10), cw = Math.min(B.w / (p + tens * 2), 7 * R.u); g[i] = { x: B.x + (B.w - cw * (p + tens * 2)) / 2 + (i + .5 + 2 * Math.floor(i / 10)) * cw, y: B.y + B.h - mark / 2, w: Math.max(.8, cw * .5), h: mark, a: .92, k: 1 }; }
        return { wheel: w, grains: g, tiles: song.cover ? [{ c: song.cover, s, x: X, y: Y, r: 0, hi: true }] : [] };
      },
    });

    const five = tops.slice(0, 5);
    if (five.length >= 3) add("five", "deep", song.cover || at(0), {
      save: true, last: true,
      words: (me) => ({ title: `${me_(me, "Your", "My")} top ${{ 3: "three", 4: "four", 5: "five" }[five.length]}`, sub: d.songs > 5 ? `Out of ${plural(d.songs, "song")} by ${plural(d.artists, "artist")}.` : "" }),
      scene: (B, R) => {
        const gap = 10 * R.u, s = Math.min((B.h - gap * (five.length - 1)) / five.length, 92 * R.u), W = Math.min(B.w, 520 * R.u), X = B.x + (R.port ? 0 : (B.w - W) / 2), Y = B.y + (B.h - s * five.length - gap * (five.length - 1)) / 2, w = { x: B.x + B.w * .86, y: B.y + B.h * .16, R: Math.min(B.w, B.h) * .42 };
        const tx = X + s + 16 * R.u, room = W - s - 16 * R.u;
        return { wheel: w, grains: gone(R, w), tiles: five.map((t, i) => ({ c: t.cover || `none-${i}`, s, x: X + s / 2, y: Y + i * (s + gap) + s / 2, r: 0 })),
          labels: five.flatMap((t, i) => { const y = Y + i * (s + gap) + s / 2; return [{ t: t.title, x: tx, y: y - 1 * R.u, size: 21 * R.u, face: "Oswald", w: room }, { t: `${t.artist ? t.artist + ", " : ""}${plural(t.plays, "play")}`, x: tx, y: y + 19 * R.u, size: 13.5 * R.u, w: room, soft: true }]; }) };
      },
    });
    return out;
  }

  // ---------------------------------------------------------------------------------------------- drawing
  const face = (l) => (l.face === "Oswald" ? `600 ${l.size}px Oswald, sans-serif` : `${l.bold ? 700 : 600} ${l.size}px Manrope, sans-serif`);
  function fit(c, text, width) {
    let t = String(text); if (!width || c.measureText(t).width <= width) return t;
    while (t && c.measureText(t + "…").width > width) t = t.slice(0, -1);
    return t.trim() + "…";
  }
  function drawMill(c, w, rot, L) {
    if (w.R < 1) return;
    c.save(); c.translate(w.x, w.y); c.rotate(rot); c.globalAlpha = L.pale ? .1 : .13 + .27 * w.solid; c.drawImage(mill(L.pale ? "ink" : "white"), -w.R, -w.R, 2 * w.R, 2 * w.R); c.restore();
    // the record: a hole for the spindle
    if (w.solid > .01) { c.save(); c.globalAlpha = w.solid * .5; c.fillStyle = css(L.ground); c.beginPath(); c.arc(w.x, w.y, w.R * .055, 0, TAU); c.fill(); c.restore(); }
  }
  function drawGrain(c, g, ink, spark) {
    if (g.a < .01) return;
    c.globalAlpha = g.a; c.fillStyle = g.k > .5 ? spark : ink;
    if (g.r) { c.save(); c.translate(g.x, g.y); c.rotate(g.r); }
    const X = g.r ? 0 : g.x, Y = g.r ? 0 : g.y, m = Math.min(g.w, g.h);
    if (m > 4) { c.beginPath(); c.roundRect(X - g.w / 2, Y - g.h / 2, g.w, g.h, Math.min(3, m * .28)); c.fill(); } else c.fillRect(X - g.w / 2, Y - g.h / 2, g.w, g.h);
    if (g.r) c.restore();
  }
  // Blurs and clips are what makes a canvas slow on a phone, so a cover is rounded once and the shadow is one small picture.
  const ROUND = new WeakMap();
  let SHADOW = null;
  function rounded(img) {
    let el = ROUND.get(img); if (el) return el;
    const m = Math.min(img.width, img.height), s = Math.min(800, m); el = document.createElement("canvas"); el.width = el.height = s;
    const x = el.getContext("2d"); x.beginPath(); x.roundRect(0, 0, s, s, s * .085); x.clip(); x.drawImage(img, (img.width - m) / 2, (img.height - m) / 2, m, m, 0, 0, s, s);
    ROUND.set(img, el); return el;
  }
  function shadow() {
    if (SHADOW) return SHADOW;
    const el = SHADOW = document.createElement("canvas"); el.width = el.height = 160;                 // the cover is 100 of these 160
    const x = el.getContext("2d"); x.shadowColor = "rgb(0 0 0 / .34)"; x.shadowBlur = 15; x.shadowOffsetX = 200; x.shadowOffsetY = 6; x.fillStyle = "#000"; x.beginPath(); x.roundRect(-169, 31, 98, 98, 8); x.fill();
    return el;
  }
  // a song without a picture gets a record in its place, in the ink of the card, as large as a cover would be
  function blank(c, s, L) {
    c.fillStyle = css(L.ink, L.pale ? .12 : .16); c.beginPath(); c.roundRect(-s / 2, -s / 2, s, s, s * .085); c.fill();
    const a = c.globalAlpha, disc = (r, al, fill) => { c.globalAlpha = a * al; c.fillStyle = css(fill); c.beginPath(); c.arc(0, 0, s * r, 0, TAU); c.fill(); };
    disc(.34, .5, L.ink); c.globalAlpha = a * .5; c.strokeStyle = css(L.ground); c.lineWidth = Math.max(.6, s * .008);
    for (const r of [.29, .245, .2]) { c.beginPath(); c.arc(0, 0, s * r, 0, TAU); c.stroke(); }
    disc(.13, 1, L.spark); disc(.028, 1, L.ground);
  }
  function drawTile(c, img, t, L, a = 1, shade = true) {
    if (t.s < 1 || t.a * a < .01) return;
    const s = t.s;
    c.save(); c.globalAlpha = t.a * a; c.translate(t.x, t.y); c.rotate(t.r);
    if (img && shade && s > 40) c.drawImage(shadow(), -s * .8, -s * .8, s * 1.6, s * 1.6);
    if (img) c.drawImage(rounded(img), -s / 2, -s / 2, s, s); else blank(c, s, L);
    c.restore();
  }
  function drawLabel(c, l, ink, a) {
    c.globalAlpha = a * (l.soft ? .78 : 1); c.fillStyle = ink; c.font = face(l); c.textAlign = l.align || "left";
    c.fillText(fit(c, l.t, l.w), l.x + (l.nudge || 0), l.y); c.textAlign = "left"; c.globalAlpha = 1;
  }

  // ---------------------------------------------------------------------------------------------- pictures of the covers
  const IMG = new Map(), BIG = new Map(), TONE = new Map();
  const load = (src) => new Promise((ok) => { const i = new Image(); i.decoding = "async"; i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
  async function cover(id) {
    if (!IMG.has(id)) { const i = await load(H.coverUrl(id)); IMG.set(id, i); if (i) try { TONE.set(id, tone(i)); } catch (e) { /* a picture the canvas may not read */ } }
    return IMG.get(id);
  }
  async function sharp(id) { if (!BIG.has(id)) { BIG.set(id, null); BIG.set(id, await load(H.coverUrl(id) + "?size=800")); } return BIG.get(id); }
  const pic = (id) => BIG.get(id) || IMG.get(id);
  const NONE = { h: 0, c: 0, h2: 0, c2: 0 };
  // neighbours never share a ground: two hues that are close get the second hue of their cover, or a turn of the wheel
  function paint(cards) {
    let prev = null;
    for (const k of cards) {
      let t = TONE.get(k.tone) || NONE;
      const near = (x) => prev && prev.c && x.c && prev.mode === k.mode && Math.min(Math.abs(prev.h - x.h), 360 - Math.abs(prev.h - x.h)) < 30;
      if (near(t)) t = { h: t.h2, c: t.c2 * .8, h2: t.h, c2: t.c };
      k.look = look(t, k.mode); prev = { h: t.h, c: t.c, mode: k.mode };
    }
  }

  // ---------------------------------------------------------------------------------------------- the stage
  let S = null, clock = () => performance.now();
  const calm = () => document.documentElement.hasAttribute("data-calm") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const T = { tile: 1050, grain: 1000, wheel: 1300, ground: 900, words: 400 };        // every length in one place, in ms

  const DLG = `<canvas aria-hidden="true"></canvas><button type="button" class="stprev" data-st="prev" aria-label="Back"></button><button type="button" class="stnext" data-st="next" aria-label="Next"></button>
    <div class="stbar"><ol class="stdots" aria-hidden="true"></ol><p class="sr" id="stWhere"></p><button type="button" class="stx" data-st="close" aria-label="Close"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
    <div class="stguess"></div><div class="stwords" aria-live="polite"></div>
    <div class="stacts"><button type="button" data-st="save">Save this card</button><button type="button" class="stgo" data-st="next">See your whole year</button></div>`;

  // the same words, twice: as HTML on the stage and as lines on the saved picture
  function wordsHtml(w) {
    let i = 0;
    const word = (t) => `<span class="stw"><span data-i="${i++}">${h(t)}</span></span>`, line = (t) => String(t).split(/\s+/).map(word).join(" ");
    const digits = (n) => { const s = nf(n); return `<span class="sr">${h(s)}</span><span class="stnum" aria-hidden="true">${[...s].map((c) => (/\d/.test(c) ? `<span class="stroll" data-d="${c}"><span data-to="${c}">${"0123456789".repeat(2).split("").map((x) => `<i>${x}</i>`).join("")}</span></span>` : `<span class="stsep">${h(c)}</span>`)).join("")}</span>`; };
    return `${w.lead ? `<p class="stlead">${h(w.lead)}</p>` : ""}
      ${w.big ? `<h2 class="stbig">${digits(w.big[0])} <span class="stunit">${line(`${w.big[1]}${w.unit ? " " + w.unit : ""}`)}</span></h2>` : ""}
      ${w.title ? `<h2 class="sttitle${String(w.title).length > 24 ? " long" : ""}">${line(w.title)}</h2>` : ""}
      ${w.sub ? `<p class="stsub">${h(w.sub)}</p>` : ""}${w.hint ? `<p class="sthint"><span class="t">Tap to go on, swipe to go back.</span><span class="k">Click to go on, or use the arrow keys.</span></p>` : ""}`;
  }

  // what is left of the stage for the picture once the words have their place
  function boxes() {
    const W = innerWidth, HT = innerHeight, port = W < HT * 1.05 || W < 700, el = q(".stwords.now", S.el), wd = el.getBoundingClientRect(), top = q(".stbar", S.el).getBoundingClientRect().bottom;
    const m = port ? 24 : Math.max(40, W * .05), B = port ? { x: m, y: top + 20, w: W - 2 * m, h: wd.top - 28 - top - 20 } : { x: wd.right + W * .05, y: top + HT * .04, w: W - m - wd.right - W * .05, h: HT - top - HT * .13 };
    if (port) { const w = Math.min(B.w, 560); B.x += (B.w - w) / 2; B.w = w; }
    B.h = Math.max(80, B.h);
    return { B, R: { port, u: port ? clamp(Math.min(W / 375, HT / 740), .8, 1.35) : clamp(Math.min(B.w / 560, B.h / 560), .8, 1.7) } };
  }

  const spin = (t) => (S.calm ? 0 : t * .00007);
  function tileAt(a, t) {
    const p = S.calm ? 1 : clamp((t - a.t0 - a.delay) / T.tile, 0, 1), e = MOVE(p), to = a.to, f = a.from;
    let x = to.x, y = to.y;
    if (to.orbit) { const w = wheelAtTime(t), an = to.orbit.a + spin(t - S.t0); x = w.x + Math.cos(an) * to.orbit.R; y = w.y + Math.sin(an) * to.orbit.R; }
    else if (!S.calm && !to.still && to.s > 60) { x += Math.sin(t / 2300 + a.n) * 2.2; y += Math.cos(t / 2700 + a.n * 1.7) * 2.8; }     // never quite still
    if (e >= 1) return { x, y, s: to.s, r: to.r, a: to.a };
    const dx = x - f.x, dy = y - f.y, bow = Math.sin(Math.PI * e) * .13 * (a.n % 2 ? 1 : -1);           // a slight curve instead of a straight line
    return { x: f.x + dx * e - dy * bow, y: f.y + dy * e + dx * bow, s: mix(f.s, to.s, e), r: mix(f.r, to.r, e), a: mix(f.a, to.a, OUT(p)) };
  }
  function wheelAtTime(t) {
    const w = S.wheel, e = S.calm ? 1 : MOVE(clamp((t - w.t0) / T.wheel, 0, 1)), o = {};
    for (const k of ["x", "y", "R", "solid", "turn"]) o[k] = mix(w.from[k], w.to[k], e);
    return o;
  }
  function grainAt(g, i, t, o) {
    const e = S.calm ? 1 : MOVE(clamp((t - S.g0 - g.delay) / T.grain, 0, 1)), f = g.from, to = g.to;
    if (e >= 1) return Object.assign(o, to);
    o.x = mix(f.x, to.x, e); o.y = mix(f.y, to.y, e); o.w = mix(f.w, to.w, e); o.h = mix(f.h, to.h, e); o.a = mix(f.a, to.a, e); o.r = mix(f.r, to.r, e); o.k = e < .5 ? f.k : to.k;
    return o;
  }

  function frame() {
    if (!S) return;
    const t = clock(), c = S.c, W = innerWidth, HT = innerHeight, k = S.dpr, diag = Math.hypot(W, HT), wh = wheelAtTime(t);
    c.setTransform(k, 0, 0, k, 0, 0); c.clearRect(0, 0, W, HT); c.globalAlpha = 1;
    // the hole in the page: grows out of the banner, and shrinks into the look back page at the end
    const g = S.gate, ge = S.calm ? 1 : clamp((t - g.t0) / g.dur, 0, 1), gr = g.open ? mix(g.R, diag * 1.05, MOVE(ge)) : mix(diag * 1.05, 0, MOVE(ge));
    c.save();
    if (gr < diag) { c.beginPath(); c.arc(g.x, g.y, Math.max(0, gr), 0, TAU); c.clip(); }
    c.fillStyle = css(S.under.ground); c.fillRect(0, 0, W, HT);
    // the next ground comes in as a disc whose edge breaks up into dots
    for (const w of S.wipes) {
      const e = SPREAD(clamp((t - w.t0) / T.ground, 0, 1)), R = w.R = e * diag * 1.12;
      c.fillStyle = css(w.look.ground);
      if (S.calm || e >= 1) { c.fillRect(0, 0, W, HT); w.done = true; continue; }
      c.beginPath(); c.arc(w.x, w.y, R, 0, TAU); c.fill();
      c.beginPath();
      for (let r = 0; r < 4; r++) { const rr = R * (1.022 + r * .04), n = 110; for (let i = 0; i < n; i++) { const a = (i + (r % 2) / 2) / n * 2 * Math.PI, X = w.x + Math.cos(a) * rr, Y = w.y + Math.sin(a) * rr, z = R * (.027 - r * .006); if (X > -z && Y > -z && X < W + z && Y < HT + z) { c.moveTo(X + z, Y); c.arc(X, Y, z, 0, TAU); } } }
      c.fill();
    }
    const done = S.wipes.map((w) => !!w.done).lastIndexOf(true);
    if (done >= 0) { S.under = S.wipes[done].look; S.wipes.splice(0, done + 1); }
    // the mill and the grains, in the colours of the ground they are over: while a new one spreads, once inside it and once outside
    const now_ = S.grains.map((x, i) => grainAt(x, i, t, {})), w = S.wipes[S.wipes.length - 1], turn = wh.turn + spin(t - S.t0);
    const actors = (L) => { drawMill(c, wh, turn, L); const ink = css(L.ink), spark = css(L.spark); for (const x of now_) drawGrain(c, x, ink, spark); };
    if (w) {
      const under = S.wipes.length > 1 ? S.wipes[S.wipes.length - 2].look : S.under;
      c.save(); c.beginPath(); c.rect(0, 0, W, HT); c.arc(w.x, w.y, w.R * 1.03, 0, TAU, true); c.clip(); actors(under); c.restore();
      c.save(); c.beginPath(); c.arc(w.x, w.y, w.R * 1.03, 0, TAU); c.clip(); actors(w.look); c.restore();
    } else actors(S.look);
    c.restore();
    const ink = css(S.look.ink);
    const lt = S.calm ? 1 : clamp((t - S.t1 - 620) / 420, 0, 1);
    for (const a of S.tiles) {
      const now = tileAt(a, t), img = pic(a.c);
      if (!S.calm && !S.slow && t - a.t0 - a.delay < T.tile) {                                        // a fast cover leaves a trail, like a shutter that is open a little longer
        const b = tileAt(a, t - 16), v = Math.hypot(now.x - b.x, now.y - b.y);
        if (v > 9) for (let j = 4; j >= 1; j--) drawTile(c, img, tileAt(a, t - j * 9), S.look, .13, false);
      }
      drawTile(c, img, now, S.look);
    }
    if (S.gate.open) for (const l of S.labels) drawLabel(c, l, ink, OUT(lt));
    S.tiles = S.tiles.filter((a) => !(a.out && (S.calm || t - a.t0 - a.delay > T.tile)));
  }
  function loop(now) {
    if (!S || S.manual) return;
    // a device that can't keep up gets fewer pixels and no trails, not a stutter
    if (now && S.last) { S.lag = (S.lag || 16) * .92 + Math.min(100, now - S.last) * .08; if (S.lag > 30 && !S.slow) { S.slow = true; if (S.dpr > 1) size(); } }
    S.last = now; frame(); S.raf = requestAnimationFrame(loop);
  }

  // Give every actor its place on this card. Covers keep their identity: one that is on both cards travels, one that is needed twice splits.
  function cast(sc, card, o = {}) {
    const t = clock(), inst = o.instant, L = card.look, free = S.tiles.filter((a) => !a.out), used = new Set(), next = [];
    const wnow = wheelAtTime(t), W = innerWidth, HT = innerHeight;
    S.wheel = { t0: inst ? -1e9 : t, from: wnow, to: { x: sc.wheel.x, y: sc.wheel.y, R: sc.wheel.R, solid: sc.wheel.solid ? 1 : 0, turn: (inst ? S.wheel.to.turn : S.wheel.to.turn + (o.dir || 1) * 1.15) } };
    sc.tiles.forEach((p, i) => {
      let a = free.find((f) => f.c === p.c && !used.has(f));
      if (a) used.add(a);
      const src = a || S.tiles.find((f) => f.c === p.c), from = src ? tileAt(src, t) : { x: wnow.x, y: wnow.y, s: 0, r: 0, a: 0 };
      a = a || { c: p.c, n: S.n++ };
      if (!src && card.key === "fresh") Object.assign(from, { x: W + p.s, y: p.y, s: p.s, a: 1, r: .6 });     // new songs come in from outside
      Object.assign(a, { from, to: { x: p.x, y: p.y, s: p.s, r: p.r || 0, a: 1, orbit: p.orbit, still: p.still }, t0: inst ? -1e9 : t, delay: (sc.tiles.length - 1 - i) * (sc.tiles.length > 12 ? 14 : 38), out: false });
      if (p.hi) sharp(p.c).then(() => {});
      next.push(a);
    });
    // the ones this card doesn't need: thrown off the stage by the reveal, otherwise taken in by the mill
    const left = S.tiles.filter((a) => !next.includes(a) && !a.out);
    left.forEach((a, i) => {
      const from = tileAt(a, t), dx = from.x - sc.wheel.x, dy = from.y - sc.wheel.y, m = Math.hypot(dx, dy) || 1, far = Math.max(W, HT);
      a.from = from; a.t0 = inst ? -1e9 : t; a.delay = i * 12; a.out = true;
      a.to = card.burst ? { x: from.x + dx / m * far, y: from.y + dy / m * far, s: from.s * 1.25, r: from.r + (i % 2 ? 1 : -1) * .9, a: 1 } : { x: sc.wheel.x, y: sc.wheel.y, s: 0, r: from.r + .8, a: 1 };
    });
    S.tiles = inst ? next : left.concat(S.tiles.filter((a) => a.out && !left.includes(a)), next);
    // grains leave in order, first day first (last day first on the way back)
    const N = sc.grains.length, tmp = S.grains.map((g, i) => Object.assign({}, grainAt(g, i, t, {})));
    S.grains = sc.grains.map((to, i) => ({ from: tmp[i] || { x: to.x, y: to.y, w: to.w, h: to.h, r: 0, a: 0, k: 0 }, to: Object.assign({ r: 0, k: 0 }, to), delay: (o.dir < 0 ? N - i : i) / N * 420 }));
    S.g0 = inst ? -1e9 : t;
    if (inst) { S.under = L; S.wipes = []; } else S.wipes.push({ look: L, R: 0, t0: t, x: o.x ?? wnow.x, y: o.y ?? wnow.y });
    S.look = L; S.labels = sc.labels || []; S.t1 = inst ? -1e9 : t;
  }

  function place(o) {
    const { B, R } = boxes(), card = S.cards[S.i], sc = card.scene(B, R);
    cast(sc, card, o);
    const box = q(".stguess", S.el);
    if (card.picks) card.spots(B, R).forEach((p, i) => {
      const b = box.children[i], s = b.style; s.left = p.box.x + "px"; s.top = p.box.y + "px"; s.width = p.box.w + "px"; s.height = p.box.h + "px";
      s.paddingLeft = p.box.pad ? p.box.pad + "px" : ""; s.paddingTop = p.box.top ? p.box.top + "px" : ""; b.classList.toggle("under", !p.box.pad);
    });
  }

  function go(i, o = {}) {
    if (!S || S.ending) return;
    if (i >= S.cards.length) return finish();
    if (i < 0) return;
    const card = S.cards[i], dir = o.dir || (i >= S.i ? 1 : -1), old = q(".stwords.now", S.el);
    S.i = i;
    const el = document.createElement("div"); el.className = "stwords now";
    el.innerHTML = wordsHtml(card.words(false, S));
    qa("[data-i]", el).forEach((x) => x.style.setProperty("--i", x.dataset.i));
    if (old) { old.classList.remove("now"); old.classList.add("gone"); old.removeAttribute("aria-live"); old.setAttribute("aria-hidden", "true"); setTimeout(() => old.remove(), 260); }
    el.setAttribute("aria-live", "polite");
    el.style.setProperty("--wait", (o.instant || S.calm ? 0 : o.wait || T.words) + "ms");
    q(".stguess", S.el).after(el);
    S.el.classList.toggle("pale", card.look.pale);
    S.el.classList.toggle("onopen", !i);
    S.el.style.setProperty("--spark", css(card.look.spark)); S.el.style.setProperty("--ground", css(card.look.ground)); S.el.style.setProperty("--stink", css(card.look.ink));
    const box = q(".stguess", S.el);
    box.innerHTML = card.picks ? card.picks.map((s, k) => `<button type="button" data-guess="${k}"><b>${h(s.title)}</b><span>${h(s.artist)}</span></button>`).join("") : "";
    q('[data-st="save"]', S.el).hidden = !card.save;
    q(".stgo", S.el).hidden = !card.last;
    q(".stprev", S.el).disabled = i === 0;
    qa(".stdots li", S.el).forEach((li, k) => { li.className = k < i ? "was" : k === i ? "is" : ""; });
    q("#stWhere", S.el).textContent = `Card ${i + 1} of ${S.cards.length}`;
    place(Object.assign({ dir }, o));
    // the counter: each figure rolls once round and on to its number
    qa("[data-to]", el).forEach((x, k) => { x.style.setProperty("--k", k); x.style.setProperty("--to", 10 + +x.dataset.to); });
    void el.offsetWidth; el.classList.add("in");
    if (S.calm) frame();
  }

  function rectOf(img) { const r = img.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, s: r.width, r: 0, a: 1 }; }
  function size() {
    const k = S.dpr = S.slow ? 1 : Math.min(2, devicePixelRatio || 1), el = S.c.canvas;
    el.width = Math.round(innerWidth * k); el.height = Math.round(innerHeight * k);
  }

  // pid: "2026", "2026-H1", "2026-11" or "all". from: the element it grows out of (the banner, or the page's button). keys: it was opened from the keyboard. The story
  // puts the focus on "Next", which is most of the screen; a phone's browser would draw its focus ring there although nobody uses a
  // keyboard, so the ring on the two halves of the screen waits for somebody who moves with Tab (.keys, style.css).
  async function open(pid, from, keys) {
    if (S) return;
    const el = document.createElement("dialog"); el.className = keys ? "story keys" : "story"; el.setAttribute("aria-label", periodTitle({ id: pid, done: true })); el.innerHTML = DLG;
    const back = document.activeElement;
    let v;
    try { v = await call("/api/home/lookback?period=" + encodeURIComponent(pid)); } catch (e) { H.say(e.message); return; }
    if (!v.look || !v.story) return window.SonoLookback.open(pid);
    const cards = build(v.look, v.story), ids = [...new Set(v.look.top_songs.map((s) => s.cover).concat(v.story.artist_covers, v.story.day_covers || [], v.story.first ? v.story.first.cover : [], (v.look.years || v.look.months || []).map((m) => m.song && m.song.cover), v.look.new ? v.look.new.top.map((s) => s.cover) : []).filter(Boolean))];
    // the first ones have to be there; the rest may arrive while the first card is up
    const faces = [document.fonts.load("600 40px Oswald"), document.fonts.load("600 16px Manrope")].map((p) => p.catch(() => {}));
    await Promise.race([Promise.all(ids.map(cover).concat(faces)), new Promise((ok) => setTimeout(ok, 2500))]);
    if (S) return;
    paint(cards); mill("white"); mill("ink");
    const t = clock(), r = from ? from.getBoundingClientRect() : { x: innerWidth / 2, y: innerHeight / 2, width: 0, height: 0 }, x = r.x + r.width / 2, y = r.y + r.height / 2;
    S = { el, cards, pid, mine: mine(v.look), back, i: 0, n: 1, c: null, tiles: [], grains: [], labels: [], wipes: [], calm: calm(), guess: null, t0: t, t1: t, g0: t, under: cards[0].look, look: cards[0].look,
      gate: { open: true, x, y, R: 0, t0: t, dur: 900 }, wheel: { t0: t, from: null, to: { x, y, R: 10, solid: 0, turn: 0 } } };
    S.wheel.from = S.wheel.to;
    q(".stdots", el).innerHTML = cards.map(() => "<li></li>").join("");
    q(".stwords", el).remove(); q(".stgo", el).textContent = WHOLE[v.look.kind];
    document.body.append(el); S.c = q("canvas", el).getContext("2d"); size();
    // the banner's own covers fly in; the others come out of the middle
    S.tiles = (from ? qa("img", from) : []).map((img) => ({ c: decodeURIComponent((img.getAttribute("src") || "").split("/").pop().split("?")[0]), img })).filter((a) => IMG.get(a.c)).map((a) => { const p = rectOf(a.img); return { c: a.c, n: S.n++, from: p, to: p, t0: -1e9, delay: 0 }; });
    el.showModal(); document.documentElement.classList.add("storyon");
    wire(el);
    go(0, { wait: 420 });
    S.wipes = [];
    q(".stnext", el).focus({ preventScroll: true });
    if (v.look.kind === "year") call("/api/home/lookback/story", { period: pid, state: "watched" }).then(() => { const b_ = q("#hStory"); if (b_ && q(`[data-story="${pid}"]`, b_)) { b_.classList.add("watched"); q("[data-story]", b_).textContent = "Play it again"; } }).catch(() => {});
    loop();
  }

  function shut() {
    if (!S) return;
    const { el, back } = S; for (const f of S.fan || []) f.style.visibility = "";      // also when it is closed halfway down
    cancelAnimationFrame(S.raf); removeEventListener("resize", S.onsize); S = null;
    document.documentElement.classList.remove("storyon"); el.close(); el.remove();
    if (back && back.isConnected) back.focus({ preventScroll: true });
  }
  // the last step: the covers land in the places they have on the look back page, and the ground closes behind them
  async function finish() {
    if (!S || S.ending) return;
    S.ending = true;
    const me = S;
    await window.SonoLookback.open(S.pid);
    if (S !== me) return;
    S.back = q("#lookbackTitle");
    const fan = qa("#lookbackBody .lbfan img"), ids = fan.map((i) => decodeURIComponent(i.getAttribute("src").split("/").pop().split("?")[0]));
    if (S.calm || !fan.length) return shut();
    const t = clock(), hero = q("#lookbackBody .lbhero").getBoundingClientRect();
    S.el.classList.add("ending"); S.labels = [];
    S.fan = fan; for (const f of fan) f.style.visibility = "hidden";
    S.tiles = S.tiles.filter((a) => !a.out);
    const land = [];
    ids.forEach((id, k) => { let a = S.tiles.find((x) => x.c === id && !land.includes(x)); if (!a) { a = { c: id, n: S.n++, from: { x: innerWidth / 2, y: innerHeight / 2, s: 0, r: 0, a: 0 }, to: null, t0: 0, delay: 0 }; a.to = a.from; } a.from = tileAt(a, t); a.to = Object.assign(rectOf(fan[k]), { still: true }); a.t0 = t; a.delay = k * 40; land.push(a); });
    S.tiles.filter((a) => !land.includes(a)).forEach((a) => { a.from = tileAt(a, t); a.to = Object.assign({}, a.from, { s: 0, a: 0 }); a.t0 = t; a.delay = 0; });
    S.tiles = S.tiles.filter((a) => !land.includes(a)).concat(land.reverse());
    S.gate = { open: false, x: hero.x + hero.width / 2, y: hero.y + Math.min(hero.height, innerHeight) / 2, t0: t, dur: 900 };
    if (!S.manual) setTimeout(() => { if (S === me) shut(); }, T.tile + 40 * ids.length + 30);
  }

  // ---------------------------------------------------------------------------------------------- the saved picture: 1080 x 1920
  async function picture(card) {
    const el = document.createElement("canvas"), W = 360, HT = 640, k = 3, M = 28, c = el.getContext("2d"), L = card.look, w = card.words(true, S), ink = css(L.ink);
    el.width = W * k; el.height = HT * k;
    c.setTransform(k, 0, 0, k, 0, 0); c.fillStyle = css(L.ground); c.fillRect(0, 0, W, HT);
    const wrap = (text, font, width) => { c.font = font; const out = [""]; for (const x of String(text).split(/\s+/)) { const j = out[out.length - 1] ? out[out.length - 1] + " " + x : x; if (c.measureText(j).width > width && out[out.length - 1]) out.push(x); else out[out.length - 1] = j; } return out.map((l) => fit(c, l, width)); };
    const lines = [], put = (text, size, lh, font, a, gap) => wrap(text, font(size), W - 2 * M).forEach((l, i) => lines.push({ l, font: font(size), a, up: i ? lh : lh + gap }));
    const osw = (s) => `600 ${s}px Oswald, sans-serif`, man = (s) => `600 ${s}px Manrope, sans-serif`;
    if (w.lead) put(w.lead, 16, 22, man, .85, 0);
    if (w.big) { put(nf(w.big[0]), 82, 82, osw, 1, 6); put(`${w.big[1]}${w.unit ? " " + w.unit : ""}`, 26, 32, osw, 1, 4); }
    if (w.title) { const s = w.title.length > 24 ? 32 : w.title.length > 14 ? 42 : 54; put(w.title, s, s * 1.12, osw, 1, 4); }
    if (w.sub) put(w.sub, 14.5, 21, man, .85, 8);
    let y = HT - 62;
    const hgt = lines.reduce((a, l) => a + l.up, 0), top = y - hgt, B = { x: M, y: 74, w: W - 2 * M, h: top - 74 - 22 }, sc = card.scene(B, { port: true, u: .95 });
    await Promise.all(sc.tiles.filter((p) => p.s > 90).map((p) => sharp(p.c)));
    const wh = Object.assign({}, sc.wheel, { solid: sc.wheel.solid ? 1 : 0 });
    drawMill(c, wh, .3, L);
    for (const g of sc.grains) drawGrain(c, g, ink, css(L.spark));
    c.globalAlpha = 1;
    for (const p of sc.tiles) drawTile(c, pic(p.c), p.orbit ? { x: wh.x + Math.cos(p.orbit.a) * p.orbit.R, y: wh.y + Math.sin(p.orbit.a) * p.orbit.R, s: p.s, r: 0, a: 1 } : Object.assign({ a: 1, r: 0 }, p), L);
    for (const l of sc.labels || []) drawLabel(c, l, ink, 1);
    y = top; for (const l of lines) { y += l.up; c.font = l.font; c.globalAlpha = l.a; c.fillStyle = ink; c.fillText(l.l, M, y - 4); }
    c.globalAlpha = .85; c.font = man(13); c.fillText(S.mine, M, 46); c.textAlign = "right"; c.fillText("Sonomill", W - M, 46); c.textAlign = "left"; c.globalAlpha = 1;
    return el;
  }
  async function save(b) {
    const card = S.cards[S.i];
    await window.SonoLookback.give(b, () => picture(card), `sonomill-${S.pid}-${card.key}.png`, (m) => { const p = q(".stsaid", S && S.el) || document.createElement("p"); p.className = "stsaid"; p.setAttribute("role", "status"); p.textContent = m; if (S) { S.el.append(p); clearTimeout(save.t); save.t = setTimeout(() => p.remove(), 3500); } });
  }

  // ---------------------------------------------------------------------------------------------- taps, keys, swipes
  function wire(el) {
    let down = null, swiped = false;
    el.addEventListener("click", (e) => {
      if (swiped) { swiped = false; return; }
      const b = e.target.closest("button"); if (!b || !S) return;
      if (b.dataset.guess != null) { S.guess = +b.dataset.guess; const s = S.tiles.find((a) => a.c === S.cards[S.i].picks[S.cards[S.i].answer].cover), p = s ? tileAt(s, clock()) : null; return go(S.i + 1, p ? { x: p.x, y: p.y } : {}); }
      const k = b.dataset.st;
      if (k === "next") go(S.i + 1); else if (k === "prev") go(S.i - 1); else if (k === "close") shut(); else if (k === "save") save(b);
    });
    el.addEventListener("cancel", (e) => { e.preventDefault(); shut(); });                  // Escape
    el.addEventListener("keydown", (e) => {
      if (e.key === "Tab") el.classList.add("keys");
      const s = { ArrowRight: 1, ArrowDown: 1, PageDown: 1, ArrowLeft: -1, ArrowUp: -1, PageUp: -1 }[e.key];
      if (s && S) { e.preventDefault(); go(S.i + s); }
    });
    el.addEventListener("pointerdown", (e) => { el.classList.remove("keys"); swiped = false; down = e.pointerType === "mouse" ? null : [e.clientX, e.clientY]; });
    el.addEventListener("pointerup", (e) => {
      if (!down || !S) return;
      const dx = e.clientX - down[0], dy = e.clientY - down[1]; down = null;
      if (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) * 1.4) { swiped = true; go(S.i + (dx < 0 ? 1 : -1)); } else if (dy > 90 && dy > Math.abs(dx) * 1.6) { swiped = true; shut(); }
      if (swiped) setTimeout(() => { swiped = false; }, 60);
    });
    let was = "";
    S.onsize = () => { const now = innerWidth + "x" + innerHeight; if (!S || S.ending || now === was) return; was = now; size(); place({ instant: true }); frame(); };
    addEventListener("resize", S.onsize);
  }

  // ---------------------------------------------------------------------------------------------- the banner on Home (home.js puts it on top)
  function banner(s) {
    if (!s) return "";
    if (s.needed) return `<section class="glass thick panel rise stwait" id="hStory"><h2>Your ${h(s.id)}</h2><p class="muted">Your year in songs opens after ${nf(s.needed)} plays, counted each night. You have ${nf(s.plays)} so far.</p></section>`;
    return `<section class="glass rise stcard${s.watched ? " watched" : ""}" id="hStory" aria-labelledby="hStoryT">
      ${s.covers.length > 2 ? `<div class="stfan" aria-hidden="true">${s.covers.map((c) => H.art(c, "lbart")).join("")}</div>` : ""}
      <div class="sttext"><h2 id="hStoryT">Your ${h(s.id)}</h2><p>The songs, the artists and the days that made it, one card at a time.</p></div>
      <div class="acts"><button type="button" class="primary" data-story="${h(s.id)}">${s.watched ? "Play it again" : "Play it"}</button><button type="button" data-storyhide="${h(s.id)}">Hide</button></div></section>`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("button"); if (!b) return;
    if (b.dataset.story) { if (b.disabled) return; b.disabled = true; open(b.dataset.story, b.closest("#hStory, #hLook, .lbhero") || b, e.detail === 0).finally(() => { b.disabled = false; }); }
    else if (b.dataset.storyhide) { const c = q("#hStory"); if (c) c.remove(); call("/api/home/lookback/story", { period: b.dataset.storyhide, state: "hidden" }).catch(() => {}); H.say("Hidden. Look back is still there under More about your listening."); }
  });

  window.SonoStory = { open, banner, _build: build, _mine: mine, _go: go, _picture: (i) => picture(S.cards[i]), _state: () => S, _tone: tone, _look: look,
    // for recordings and tests: stop the clock and draw single moments
    _clock: (ms) => { clock = () => ms; if (S) { S.manual = true; frame(); } } };
})();
