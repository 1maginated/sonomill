// player.js - playing music on this page: one <audio> element, three lists and an honest report of every play (30 Dec 2026, roadmap
// 79d). It draws nothing; playerview.js does, and listens to SonoPlayer.on(). Server side: sonoweb/playweb.py and stationweb.py.
//
// Four lists that are never mixed: the song playing (now), Up next (next: what the listener put there), the rest of the playlist or mix a
// song was pressed in (list), and the station (station). They play in that order. Only the last is ever refilled, and only while keep, the
// "Keep playing" switch, is on. It starts on (31 Dec 2026): a song pressed by itself is followed by songs like it, a playlist by its own songs
// in their order and then by the station. With it off, music stops after what was pressed. Shuffle and repeat are about the list.
//
// One <audio> element for everything: a phone allows sound only on the element that was touched. No Web Audio, which an iPhone
// stops in the background. A play has a name of its own and is reported when it starts to sound, every half minute, and at its end
// with the reason; time counts only while it is really heard. What is playing and both lists are kept in this browser, per listener,
// so a reload brings them back, paused.
"use strict";
(() => {
  const WANT = 20, IDLE = 6, STAY = 5, KEPT = 50, EVERY = 30, OLD = 12 * 3600e3, SAME_PLAY = 3600e3, GIVE_UP = 3, AGAIN = [1, 2, 4, 8, 15, 15, 15], NO_ANSWER = 60e3, MORE_WAIT = 2000, MORE_TRIES = 30;
  const audio = new Audio(); audio.preload = "auto";
  const LOUD = (() => { const a = new Audio(); a.volume = .5; return a.volume === .5; })();      // an iPhone keeps the volume to its own buttons
  const empty = () => ({ now: null, at: 0, from: "", next: [], list: [], done: [], of: null, station: [], keep: true, shuffle: false, repeat: "", rate: 1, v: 2, start: null, begun: 0, ask: [], state: "", play: "", heard: 0, past: [], t: 0 });
  let S = empty(), who = "", mine = { orbit: true, share: "balanced", even: true }, live = false;
  let loaded = false, want = false, waiting = false, told = 0, last = 0, clock = 0, tries = 0, failed = 0, since = 0, filling = null, round = 0, sleep = 0, sent = Promise.resolve();
  let vol = 1, muted = false;
  // the song is the name of the tab, and of the window on a taskbar; paused, it is Sonomill again
  const titled = () => { const t = live && want && S.now ? S.now.title + (S.now.artist ? " by " + S.now.artist : "") : "Sonomill"; if (document.title !== t) document.title = t; };
  const listeners = [titled];
  const tellAll = (what) => { for (const f of listeners) f(what); };
  const name = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
  const key = () => "sono.player@" + who;
  // this browser's own name, for the listener's other devices (playerelsewhere.js)
  const DEVICE = (() => { let d = ""; try { d = localStorage.getItem("sono.device") || ""; if (!d) localStorage.setItem("sono.device", d = name().slice(0, 16)); } catch (e) { /* private: a new one each time */ } return d || name().slice(0, 16); })();

  // ------------------------------------------------------------------------------------------ kept in this browser
  function save() {
    if (!live) return;
    S.t = Date.now();
    try { localStorage.setItem(key(), JSON.stringify(Object.assign({}, S, { past: S.past.slice(-20), ask: [] }))); } catch (e) { /* full or private: it just isn't kept */ }
  }
  function restore() {
    let d = null;
    try { d = JSON.parse(localStorage.getItem(key())); const v = JSON.parse(localStorage.getItem("sono.volume")); if (v) { vol = v.vol; muted = v.muted; } } catch (e) { /* nothing kept */ }
    S = Object.assign(empty(), d && typeof d === "object" ? d : {});
    if (!d || d.v !== 2) S.keep = true, S.v = 2;          // before 31 Dec 2026 the switch started off, so an "off" from then says nothing
    for (const l of ["next", "list", "done", "station", "past", "ask"]) if (!Array.isArray(S[l])) S[l] = [];
    S.rate = speed(S.rate);
    if (Date.now() - S.t > OLD) { S.station = []; if (!S.now) S.start = null, S.begun = 0; }    // picked for another day
    if (Date.now() - S.t > SAME_PLAY) S.play = "", S.heard = 0;
    S.state = "";
  }

  // ------------------------------------------------------------------------------------------ the server
  // a laptop that was closed can leave a question open for ever, and the reports and the station wait for one another
  const patience = () => (window.AbortSignal && AbortSignal.timeout ? AbortSignal.timeout(NO_ANSWER) : undefined);
  async function call(path, body, last_ = false) {
    const r = await fetch(U(path), { signal: patience(), method: "POST", credentials: "same-origin", keepalive: last_, headers: { "Content-Type": "application/json", "X-Sonomill": "1" }, body: JSON.stringify(body) });
    let d = {};
    try { d = await r.json(); } catch (e) { /* empty body */ }
    if (r.status === 401) signIn();
    if (!r.ok) throw Object.assign(new Error(d.error || "Something went wrong. Try again."), { status: r.status });
    return d;
  }
  function signIn() { pause(); if (window.SonoDevices && ME) window.SonoDevices.offer(ME.keep_days); show("login"); }

  // how a play is going, or how it ended. One after the other, so the station knows about an ending before it picks again
  function report(p, reason = "", closing = false) {
    if (!p.play || !p.song || !(p.heard > 0 || reason)) return sent;
    const body = { play: p.play, song: p.song.id, listened: Math.round(p.heard * 10) / 10, position: Math.round(p.at * 10) / 10, reason, source: p.from, device: DEVICE };
    const go = async () => { for (const wait of [0, 3000]) { if (wait) await new Promise((r) => setTimeout(r, wait)); try { const d = await call("/api/play/report", body, closing); moved(d.moved); return d; } catch (e) { if (e.status && e.status < 500) return; } } };
    if (closing) { go(); return sent; }
    return (sent = sent.then(go));
  }
  // another device of this listener goes on with this music
  function moved(to) { if (!to || !want) return; pause(); toast(`Your music goes on with ${to}.`, { ms: 6000 }); }
  const current = () => ({ play: S.play, song: S.now, heard: S.heard, at: S.at, from: S.from });

  // ------------------------------------------------------------------------------------------ playing
  function begin(song, from, opt = {}) {
    S.rate = speed(opt.rate || (S.now && S.now.id === song.id ? S.rate : 1));       // a speed is for one song: nobody wants the next one fast by surprise
    S.now = song; S.from = from; S.at = opt.at || 0; S.play = opt.play || name(); S.heard = opt.heard || 0;
    told = S.heard; tries = 0;
    level(); measure(); heart(); open(opt.paused);
    tellAll("song"); media(); save(); fill();
  }
  function open(paused) {
    if (!paused) awake();
    loaded = true; want = !paused; since = S.heard;
    audio.defaultPlaybackRate = S.rate;                             // a new address starts at this one
    audio.src = U("/api/play/song/" + encodeURIComponent(S.now.id)) + (tries ? "?again=" + tries : ""); audio.playbackRate = S.rate;
    last = S.at; clock = performance.now();
    if (want) start();
  }
  // a sleep timer that ran out while nothing played is over: Play in the morning isn't stopped by last night's
  function awake() { if (!want && sleep > 1 && Date.now() >= sleep) setSleep(0); }
  // ------------------------------------------------------------------------------------------ every song as loud as the next
  // Songs are measured on the server (ReplayGain, against -18 LUFS). A page can only turn a song down, never up, so the loud ones come down to
  // -14 LUFS, where Spotify and YouTube have theirs, and a quieter one stays as it is. One that wasn't measured plays like the others did
  const GAINS = new Map(), ABOVE = 4, GUESS = -9; let ramp = 0;      // song id: dB, null = not measured; -18 + 4 = -14; what most songs of today have
  function share(id) {
    if (!mine.even || !LOUD) return 1;
    let gain = GAINS.get(id);
    if (gain == null) { const l = [...GAINS.values()].filter((x) => x != null); gain = l.length ? l.reduce((a, b) => a + b) / l.length : GAINS.has(id) ? 0 : GUESS; }
    return Math.min(1, 10 ** ((gain + ABOVE) / 20));
  }
  // soft: in a quarter of a second, for a song that already sounds
  function level(soft) {
    const to = vol * (S.now ? share(S.now.id) : 1), from = audio.volume, steps = 8; clearInterval(ramp);
    if (!soft || audio.paused) { audio.volume = to; return; }
    let i = 0; ramp = setInterval(() => { audio.volume = ++i < steps ? from + (to - from) * i / steps : to; if (i >= steps) clearInterval(ramp); }, 30);
  }
  async function measure() {
    if (!mine.even || !LOUD || !live) return;
    const ids = [...new Set([S.now, ...[...S.next, ...S.list, ...S.station].slice(0, 5)].filter(Boolean).map((s) => s.id))].filter((i) => !GAINS.has(i)); if (!ids.length) return;
    let gains = {}; try { gains = (await call("/api/play/loud", { songs: ids })).gains || {}; } catch (e) { /* then they play like the others */ }
    for (const i of ids) GAINS.set(i, gains[i] ?? null);
    if (S.now && ids.includes(S.now.id)) level(true);
  }

  // whether this song has a heart. The list it came from can be old, and another app gives hearts too, so the server is asked (love.js)
  async function heart() {
    const L = window.SonoLove, s = S.now; if (!L || !s) return;
    const was = L.turn(); try { const d = await call("/api/play/loved", { song: s.id }); if (typeof d.loved === "boolean") L.heard(s.id, d.loved, was); } catch (e) { /* what the list said stays */ }
  }
  if (window.SonoLove) window.SonoLove.on((id, on) => {
    if (!live) return; let here = false;
    for (const s of [S.now, ...S.next, ...S.list, ...S.done, ...S.station, ...S.past]) if (s && s.id === id) { s.loved = on; here = true; }
    if (here) { tellAll("loved"); save(); }
  });

  function start() {
    awake(); want = true;
    if (!loaded) { S.play = S.play || name(); told = S.heard; tries = 0; open(false); return; }
    const p = audio.play();
    if (p) p.catch((e) => { if (e.name === "NotAllowedError") { want = false; tellAll("state"); } });        // the browser wants a press first
    if (channel) channel.postMessage("play");
    tellAll("state");
  }
  function pause() { want = false; waiting = false; audio.pause(); tellAll("state"); save(); }
  function toggle() { if (want) pause(); else if (S.now) start(); else playStation(); }
  function clear(reason) { if (S.now) { report(current(), reason); S.past.push(S.now); S.past = S.past.slice(-KEPT); if (S.from === "list") S.done.push(S.now); } }

  // the next song: what the listener put there first, then the list's, then the station's, then nothing
  function advance() {
    const n = S.next.shift();
    if (n) return begin(n, "next");
    if (!S.list.length && S.of && S.repeat === "list" && S.done.length) { S.list = S.done; S.done = []; order(); }      // once more from the top
    if (S.list.length) return begin(S.list.shift(), "list");
    leaveList();
    if (S.keep && S.station.length) return begin(S.station.shift(), "station");
    if (S.past[S.past.length - 1] === S.now) S.past.pop();          // it stays on the bar, so it isn't behind itself
    S.at = 0; S.play = ""; S.heard = 0; loaded = false; audio.removeAttribute("src"); audio.load();
    if (S.keep && S.state !== "empty" && !S.ask.length) { waiting = true; want = true; tellAll("song"); fill(); return; }        // the station is still thinking
    want = false; tellAll("song"); save();
    if (S.keep) tellAll("stuck");
  }
  // what stands further back in the station was picked before this skip: it is picked again
  function skip(reason = "next") { if (!S.now) return; clear(reason); if (reason === "next" && S.from === "station") S.station = S.station.slice(0, STAY); advance(); }
  function prev() {
    if (!S.now) return;
    if (S.at > 3 || !S.past.length) { seek(0); if (!want) start(); return; }
    replay(S.past.length - 1);
  }
  // a song that played before, again. The one that plays now comes after it
  function replay(at) {
    const back = S.past.splice(at, 1)[0]; if (!back) return;
    const i = S.done.findIndex((s) => s.id === back.id && s.n === back.n);        // a song of the list belongs to it again
    if (S.now) { report(current(), "chosen"); putBack(); }
    if (i >= 0) S.done.splice(i, 1);
    begin(back, i >= 0 ? "list" : "back");
  }
  // the song that has to wait after all goes in front of the list it came from
  function putBack() { (S.from === "station" ? S.station : S.from === "list" ? S.list : S.next).unshift(S.now); }
  function seek(s) { S.at = Math.max(0, s); last = S.at; if (loaded && audio.readyState) audio.currentTime = S.at; tellAll("time"); media(true); save(); }
  // some seconds on or back. The last second stays, so that a press too many doesn't end the song
  function nudge(by) { const n = length(); if (S.now) seek(Math.min(S.at + by, n > 1 ? Math.max(S.at, n - 1) : Infinity)); }
  const length = () => (loaded && isFinite(audio.duration) && audio.duration) || (S.now && S.now.duration) || 0;

  const drop = (song) => { S.station = S.station.filter((s) => s.id !== song.id); };         // not once from the listener and again from the station
  // a song pressed by itself, in Find or among all songs: songs like it come after it. With Keep playing off, nothing does
  function play(song) {
    if (S.keep) return playStation({ song: song.id, label: song.title, pressed: true }, song);
    clear("chosen"); leaveList(); fresh(); begin(song, "chosen");
  }
  // everything another device had: its song at its second, and what comes after it. What played before here stays
  function adopt(d, at) {
    clear("chosen"); const l = (x) => (Array.isArray(x) ? x : []);
    Object.assign(S, { next: l(d.next), list: l(d.list), done: l(d.done), of: d.of || null, start: d.start || null, begun: d.begun || 0, station: l(d.station), keep: d.keep !== false, shuffle: !!d.shuffle, repeat: d.repeat || "", ask: [], state: "" });
    round++; filling = null; begin(d.now, d.from || "chosen", { at, rate: d.rate });
  }
  const fresh = (from = null) => { S.start = from; S.begun = 0; S.station = []; S.ask = []; S.state = ""; round++; filling = null; };      // a station that starts again
  // a song pressed in a playlist or mix, and the ones after it. of: {id, name} of that list. i: null = the whole list. Up next stays, and goes first
  function playList(songs, i, of) {
    if (i == null) i = S.shuffle ? Math.floor(Math.random() * songs.length) : 0;
    clear("chosen"); fresh();
    const all = songs.map(({ id, title, artist, duration, cover, loved }, n) => ({ id, title, artist, duration, cover, loved, n }));
    S.list = all.slice(i + 1); S.done = all.slice(0, i); S.of = of;
    if (S.shuffle) { S.list = [...S.done, ...S.list]; S.done = []; order(); }
    begin(Object.assign({}, songs[i], { n: i }), "list");
    return round;
  }
  // n is a song's place in its list, so that shuffle can be taken back
  function order() {
    const l = S.list;
    if (!S.shuffle) return void l.sort((a, b) => a.n - b.n);
    for (let i = l.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [l[i], l[j]] = [l[j], l[i]]; }
  }
  // on: what hasn't played yet comes in any order. off: the list goes on from the song that plays
  function setShuffle(on) {
    S.shuffle = on;
    if (S.of) {
      order();
      if (!on && S.now && S.from === "list") { S.done.push(...S.list.filter((s) => s.n < S.now.n)); S.list = S.list.filter((s) => s.n > S.now.n); }
    }
    tellAll("lists"); save(); fill();
  }
  // "" = off, "list" = the list starts over, "one" = this song again and again
  function setRepeat(to) { S.repeat = to; tellAll("lists"); save(); }
  const repeats = () => (S.repeat === "list" && !S.of ? "" : S.repeat);
  // the rest of a list that was longer than what the page had. mark: what playList gave, so nothing lands behind another list
  function listMore(mark, songs) {
    if (mark !== round || !S.of) return false;
    const n = 1 + Math.max(S.now && S.now.n || 0, ...[S.list, S.done].map((l) => l.reduce((m, s) => Math.max(m, s.n || 0), 0)));
    S.list.push(...songs.map((s, i) => Object.assign({}, s, { n: n + i }))); if (S.shuffle) order(); tellAll("lists"); save(); return true;
  }
  function playNext(song) { drop(song); S.next.unshift(song); if (!S.now) advance(); else { tellAll("lists"); save(); } }
  // behind what the listener already put in Up next, before the rest of a playlist and the station
  function playLast(song) { drop(song); S.next.push(song); if (!S.now) advance(); else { tellAll("lists"); save(); } }
  // a song to another place: in its own list, or into Up next. before: the song it goes in front of, null = to the end. Songs, not their numbers:
  // while a row is dragged the next song may begin
  function move(from, song, to, before = null) {
    const i = S[from].indexOf(song); if (i < 0 || (to !== from && to !== "next")) return false;
    S[from].splice(i, 1); if (from === "list" && to !== "list") S.done.push(song);        // repeat still has the whole playlist
    const j = before ? S[to].indexOf(before) : -1; S[to].splice(j < 0 ? S[to].length : j, 0, song);
    tellAll("lists"); save(); fill(); return true;
  }
  function jump(list, i) { const s = S[list][i]; if (!s) return; clear("chosen"); const past = S[list].splice(0, i + 1); if (list === "station") leaveList(); if (list === "list") S.done.push(...past.slice(0, -1)); begin(s, list); }
  function leaveList() { S.list = []; S.done = []; S.of = null; }
  function take(list, i) { S[list].splice(i, 1); tellAll("lists"); save(); fill(); }
  function clearList() { leaveList(); tellAll("lists"); save(); fill(); }
  function clearNext() { S.next = []; tellAll("lists"); save(); }

  // ------------------------------------------------------------------------------------------ the station
  // from: null = the whole library; {song, label}, {artist, label} or {artists: [up to 4], label}. first: the song itself, when it is known, so sound starts with the press
  function playStation(from = null, first = null) {
    const same = !from && !S.start && S.station.length;
    S.keep = true; S.ask = []; leaveList();
    if (!same) fresh(from);
    if (first) { clear("chosen"); S.begun = Date.now() / 1000; begin(first, "station"); return; }
    if (same) { clear("chosen"); begin(S.station.shift(), "station"); return; }
    clear("chosen"); audio.load();                                  // touched by this press, so it may play when the songs arrive
    S.now = null; waiting = true; want = true; loaded = false; tellAll("song"); fill();
  }
  const want_ = () => (S.now ? WANT : IDLE);                        // a card on Home needs a few, a queue wants to be looked through
  // while a list plays, the station waits until it is nearly over: what it picks now would be old by then
  const short = () => (S.keep || !S.now) && S.list.length < 3 && repeats() !== "list" && S.station.length < want_() && !S.ask.length && S.state !== "empty";
  // a song the station can't start from (from someone else's collection, say) still gets songs after it: the ones for this listener
  async function ask(body) {
    try { return await call("/api/play/more", body); }
    catch (e) {
      if (e.status !== 404 || !S.start || !S.start.pressed || S.start.song !== (body.start || {}).song) throw e;
      S.start = null; S.begun = 0;
      return call("/api/play/more", Object.assign(body, { start: null, begun: 0 }));
    }
  }
  async function fill() {
    if (!live || filling || !short()) return;
    const mark = round, me = (filling = {});
    try {
      await sent;
      for (let i = 0; i < MORE_TRIES; i++) {
        const queue = [S.now, ...S.next, ...S.station, ...S.list].filter(Boolean).map((s) => s.id);
        const d = await ask({ queue, n: want_() - S.station.length, share: mine.share, start: S.start && { song: S.start.song, artist: S.start.artist, artists: S.start.artists }, begun: S.begun });
        if (mark !== round || !live) return;
        S.state = d.state; S.message = d.message || "";
        if (d.state !== "loading") {
          S.begun = S.start ? d.begun : 0; S.ask = d.ask || [];
          const have = new Set([S.now, ...S.next, ...S.list, ...S.station].filter(Boolean).map((s) => s.id));
          S.station.push(...d.songs.filter((s) => !have.has(s.id)));
          break;
        }
        tellAll("lists");
        await new Promise((r) => setTimeout(r, MORE_WAIT));
      }
    } catch (e) { if (mark === round) { S.state = "error"; S.message = e.message; } }
    finally { if (filling === me) filling = null; }
    if (mark !== round || !live) return;
    tellAll("lists"); save();
    if (!waiting) return;
    if (S.station.length) { waiting = false; const go = want; begin(S.station.shift(), "station", { paused: !go }); }
    else { waiting = false; want = false; tellAll("song"); tellAll("stuck"); }          // Play was pressed, or the queue ran out, and nothing comes
  }
  function again(keepFirst) { S.station = S.station.slice(0, keepFirst); S.state = ""; round++; filling = null; tellAll("lists"); fill(); }
  function setKeep(on) { S.keep = on; if (on && S.state !== "ready") S.state = ""; tellAll("lists"); save(); fill(); }

  function notForMe() {
    if (!S.now) return;
    const was = current(), song = S.now, rate = S.rate;
    S.past = S.past.filter((s) => s.id !== song.id); for (const l of ["next", "list", "done"]) S[l] = S[l].filter((s) => s.id !== song.id);
    advance();
    if (S.now === song) { S.now = null; tellAll("song"); save(); }  // nothing came after it
    undoable(`${song.title} won't play again.`, async () => {
      report(was, "notforme"); S.station = S.station.filter((s) => s.id !== song.id).slice(0, was.from === "station" ? STAY : WANT);
      try { await call("/api/play/mark", { song: song.id, kind: "no", on: true }, true); } catch (e) { toast(e.message); }
      fill();
    }, () => {
      if (S.now && S.now !== song) { report(current(), "chosen"); putBack(); }
      begin(song, was.from, { at: was.at, play: was.play, heard: was.heard, rate });
    });
  }
  async function moreLike() {
    const song = S.now; if (!song) return;
    song.more = !song.more; tellAll("song");
    try { await call("/api/play/mark", { song: song.id, kind: "more", on: song.more }); }
    catch (e) { song.more = !song.more; tellAll("song"); toast(e.message); return; }
    if (song.more) toast(S.keep ? `More like ${song.title} in the next songs.` : `Your station will play more like ${song.title}.`);
    if (S.keep || !S.now) again(1);
  }

  // ------------------------------------------------------------------------------------------ what the <audio> element says
  // seconds really heard between two looks: the song moved on, and not faster than the clock did
  function step(at, was, wall, fast = 1) { const d = at - was; return d > 0 && d <= wall * fast * 1.25 + .5 ? d : 0; }
  audio.addEventListener("timeupdate", () => {
    if (!loaded || !S.now || audio.seeking || !audio.readyState) return;        // a new address puts the clock at 0 and says so, before the song is there
    const t = performance.now();
    if (!audio.paused) S.heard += step(audio.currentTime, last, (t - clock) / 1000, S.rate);
    last = S.at = audio.currentTime; clock = t;
    if (S.heard - told >= EVERY) { told = S.heard; report(current()); save(); }
    if (S.heard - since > 5) failed = tries = 0;                    // it plays again: an old failure no longer counts
    if (sleep > 1 && Date.now() >= sleep) { setSleep(0); pause(); }
    tellAll("time");
  });
  audio.addEventListener("loadedmetadata", () => { if (loaded && S.at > 0) audio.currentTime = Math.min(S.at, (audio.duration || S.at + 1) - .5); });       // where it was left, or where the listener went meanwhile
  audio.addEventListener("seeking", () => { last = audio.currentTime; clock = performance.now(); });
  audio.addEventListener("playing", () => { if (S.heard === 0) { S.heard = .1; report(current()); } last = audio.currentTime; clock = performance.now(); tellAll("state"); media(true); });
  audio.addEventListener("waiting", () => tellAll("state"));
  // paused by something else: a call, a headphone pulled out, another app
  audio.addEventListener("pause", () => { if (want && loaded && audio.paused && !audio.ended && !audio.error) { want = false; tellAll("state"); save(); } });
  audio.addEventListener("ended", () => {
    const stop = sleep === 1;
    if (S.repeat === "one" && !stop) { report(current(), "finished"); return begin(S.now, S.from); }
    clear("finished"); if (stop) setSleep(0);
    S.ask = [];                                                     // something was right after all: the station picks on
    advance(); if (stop) pause();
  });
  function halt() { failed = 0; loaded = false; pause(); toast("Songs can't be played right now. Check the connection, then press Play.", { ms: 6000 }); }
  audio.addEventListener("error", async () => {
    if (!loaded || !S.now || !audio.getAttribute("src")) return;
    const song = S.now, play_ = S.play;
    let status = 0;
    try { status = (await fetch(U("/api/play/song/" + encodeURIComponent(song.id)), { headers: { Range: "bytes=0-0" }, credentials: "same-origin" })).status; } catch (e) { /* no connection */ }
    if (S.play !== play_) return;
    if (status === 401) return signIn();
    if (!want) { loaded = false; return; }                          // it was paused: Play fetches it again, at the same second
    // No answer, or a server that is busy or restarting: every song would fail, so this one waits for it. Anything else is about the song
    const away = !status || status === 503, wait = away ? AGAIN[tries] : status !== 404 && tries < 2 && tries + 1;
    if (wait) {
      tries++; tellAll("state");
      if (away && tries === 2) toast("The music server isn't answering. The song goes on as soon as it does.", { ms: 6000 });
      setTimeout(() => { if (S.play !== play_ || !loaded) return; if (want) open(false); else loaded = false; }, 1000 * wait);       // the same song at the same second
      return;
    }
    if (away) return halt();
    failed++;
    if (failed >= GIVE_UP) return halt();
    toast(status === 404 ? `${song.title} isn't in your library any more.` : `${song.title} can't be played.`);
    skip("error");
  });

  // ------------------------------------------------------------------------------------------ the phone's lock screen, headphones and media keys
  function media(only) {
    const m = navigator.mediaSession; if (!m || !S.now) return;
    if (!only && window.MediaMetadata) m.metadata = new MediaMetadata({ title: S.now.title, artist: S.now.artist, album: S.now.album || "",
      artwork: S.now.cover ? [{ src: new URL(U("/api/cover/" + encodeURIComponent(S.now.cover) + "?size=800"), location.href).href, sizes: "800x800" }] : [] });
    m.playbackState = want ? "playing" : "paused";
    const length = audio.duration || S.now.duration;
    if (m.setPositionState && isFinite(length) && length > 0) try { m.setPositionState({ duration: length, position: Math.min(S.at, length), playbackRate: S.rate }); } catch (e) { /* an odd length */ }
  }
  // no seekbackward and seekforward on purpose: with them, an iPhone's lock screen shows those in place of the previous and next song
  const KEYS = { play: () => { if (!want) toggle(); }, pause, previoustrack: prev, nexttrack: () => skip(), seekto: (d) => seek(d.seekTime), stop: pause };
  function keys(on) { if (navigator.mediaSession) for (const [k, f] of Object.entries(KEYS)) try { navigator.mediaSession.setActionHandler(k, on ? f : null); } catch (e) { /* not known here */ } }

  // one sound at a time: another tab's player, and the small players on this page (Discovery, the welcome steps)
  const channel = window.BroadcastChannel ? new BroadcastChannel("sono-player") : null;
  if (channel) channel.onmessage = () => { if (want) pause(); };
  document.addEventListener("play", (e) => { if (e.target !== audio && want) pause(); }, true);
  addEventListener("pagehide", () => { if (!live) return; if (S.now && loaded && S.heard > 0) report(current(), "closed", true); save(); });

  function volume(v, m) { vol = v == null ? vol : v; muted = m == null ? false : m; level(); audio.muted = muted; try { localStorage.setItem("sono.volume", JSON.stringify({ vol, muted })); } catch (e) { /* not kept */ } tellAll("volume"); }
  // how fast this song plays; the voice keeps its height. It is kept with the song, so a reload or another device goes on as fast
  const speed = (x) => (x >= .5 && x <= 2 ? x : 1);
  function setRate(to) { S.rate = speed(to); audio.defaultPlaybackRate = audio.playbackRate = S.rate; tellAll("state"); media(true); save(); }
  // 0 = off, 1 = at the end of this song, else minutes from now
  function setSleep(m) { sleep = m > 1 ? Date.now() + m * 60e3 : m; tellAll("state"); }

  window.SonoPlayer = {
    start(choice, name_) {
      if (live) return;
      who = name_; restore(); live = true; mine = Object.assign({}, choice); loaded = false; want = false;
      volume(vol, muted); measure(); heart(); keys(true); media();
      tellAll("start"); fill();
    },
    stop() {
      if (!live) return;
      if (S.now && loaded) report(current(), "closed");
      S.play = ""; S.heard = 0; pause(); live = false; loaded = false; audio.removeAttribute("src"); audio.load(); keys(false); setSleep(0); tellAll("stop");
    },
    choose(c) { const other = c.share !== mine.share; mine = Object.assign({}, c); if (!live) return; level(true); measure(); tellAll("choice"); if (other) again(0); },
    on(f) { listeners.push(f); if (live) f("start"); },
    get: () => ({ now: S.now, at: S.at, length: length(), next: S.next, list: S.list, of: S.of, station: S.station, keep: S.keep, start: S.start, ask: S.ask,
      state: S.state, message: S.message || "", playing: want, busy: want && (waiting || (loaded && audio.readyState < 3)), thinking: !!filling, from: S.from, past: S.past, orbit: mine.orbit, share: mine.share, shuffle: S.shuffle, repeat: repeats(), vol, muted, rate: S.rate, loud: LOUD, sleep, live }),
    device: DEVICE, moved, adopt, mine: () => ({ now: S.now, next: S.next, list: S.list, done: S.done, of: S.of, start: S.start, begun: S.begun, station: S.station, keep: S.keep, shuffle: S.shuffle, repeat: S.repeat, rate: S.rate, from: S.from }),
    clock: () => (loaded && audio.readyState && !audio.seeking ? audio.currentTime : S.at), toggle, start_: start, pause, skip, prev, seek, nudge, play, playList, setShuffle, setRepeat, listMore, playNext, playLast, move, replay, jump, take, clearNext, clearList, playStation, setKeep, notForMe, moreLike, volume, setSleep, setRate, retry: () => { S.state = ""; fill(); },
    _audio: audio, _step: step,
  };
})();
