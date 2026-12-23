// albumpicker.js - choose albums, and songs inside each, before anything is got (22 Dec 2026, roadmap 53 step 4c).
// Used by Library > Following: "Fill in a discography" (an artist's albums) and "Get it" (one release, opened at once).
//   pickAlbums({title, intro, albums: [{rg, title, date, have, got}], max, whole, verb, songs}) -> Promise
// resolves to null (closed), or {rg: null | [song ids]}: null means the whole album. `songs(rg)` answers an album's songs
// [{id, title, duration}] and is asked only when the album is opened, because each one is a MusicBrainz lookup. `whole`
// is for Lidarr, which only takes whole albums, so no songs are shown. Everything not in the library starts ticked.
import { esc } from '../util.js';
import { openModal } from './modal.js';

const CSS = `
.ap-list { display: grid; margin-top: var(--s3); max-height: min(52vh, 520px); overflow-y: auto; overscroll-behavior: contain; }
.ap-al { border-bottom: 1px solid var(--line); padding: var(--s1) 0; }
.ap-al:last-child { border-bottom: 0; }
.ap-head { display: flex; align-items: center; gap: var(--s2); }
.ap-head > label, .ap-songs label { display: flex; align-items: center; gap: var(--s2); min-height: 44px; min-width: 0; flex: 1; overflow-wrap: anywhere; color: var(--text); cursor: pointer; }
.ap-head > label > span, .ap-songs label > span { min-width: 0; }
.ap-head .btn { flex: none; }
.ap-list input { width: 18px; height: 18px; flex: none; accent-color: var(--ink); }
.ap-note { display: block; font-size: var(--fs-caption); color: var(--text-2); }
.ap-songs { padding: 0 0 var(--s2) calc(18px + var(--s2)); }
.ap-songs label { min-height: 36px; font-size: var(--fs-small); }
.ap-songs .ap-t { margin-left: auto; flex: none; color: var(--text-2); font-variant-numeric: tabular-nums; }
@media (pointer: coarse), (max-width: 767px) { .ap-songs label, .ap-head .btn { min-height: 44px; } }
`;
function styleOnce() {
  if (document.getElementById('ap-css')) return;
  const s = document.createElement('style'); s.id = 'ap-css'; s.textContent = CSS; document.head.appendChild(s);
}

const mins = s => (s ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : '');

// The choice itself, apart from the page, so it can be tested: which albums are on, and which songs are off.
export function choice(albums, max = 40) {
  let left = max;
  const st = new Map(albums.map(a => [a.rg, { on: albums.length === 1 || (!a.have && !a.got && left-- > 0), songs: null, off: new Set() }]));
  return {
    state: rg => { const s = st.get(rg); return !s.on ? 'off' : s.off.size ? 'some' : 'on'; },
    songOn: (rg, id) => st.get(rg).on && !st.get(rg).off.has(id),
    setSongs(rg, list) { st.get(rg).songs = list; },
    songs: rg => st.get(rg).songs,
    album(rg, on) { const s = st.get(rg); s.on = on; s.off.clear(); },
    song(rg, id, on) {
      const s = st.get(rg);
      if (!s.on) { s.on = true; s.off = new Set((s.songs || []).map(t => t.id)); }   // first song ticked in an album that was off
      if (on) s.off.delete(id); else s.off.add(id);
      if (s.songs && s.off.size >= s.songs.length) { s.on = false; s.off.clear(); }
    },
    count: () => [...st.values()].filter(s => s.on).length,
    result() {
      const out = {};
      for (const [rg, s] of st) if (s.on) out[rg] = s.off.size ? s.songs.filter(t => !s.off.has(t.id)).map(t => t.id) : null;
      return out;
    },
  };
}

export function pickAlbums({ title, intro = '', albums, max = 40, whole = false, verb = 'Get', songs }) {
  styleOnce();
  const one = albums.length === 1, c = choice(albums, max);
  return new Promise(resolve => {
    const note = a => [a.date ? String(a.date).slice(0, 4) : '', a.have ? 'seems to be in your library' : '', a.got ? 'requested before' : ''].filter(Boolean).join(' · ');
    const row = (a, i) => `<div class="ap-al" data-rg="${esc(a.rg)}"><div class="ap-head">
        <label><input type="checkbox" data-al> <span><b>${esc(a.title)}</b><span class="ap-note">${esc(note(a))}</span></span></label>
        ${whole ? '' : `<button type="button" class="btn sm" data-open aria-expanded="false" aria-controls="ap-s${i}" aria-label="Songs on ${esc(a.title)}">Songs</button>`}</div>
        <div class="ap-songs" id="ap-s${i}" hidden></div></div>`;
    const bar = one ? '' : '<div class="lx-btns"><button type="button" class="btn sm" data-all>Tick all</button> <button type="button" class="btn sm" data-none>Untick all</button></div>';
    let picked = null;
    const m = openModal({
      title,
      body: `${intro ? `<p>${esc(intro)}</p>` : ''}${bar}<div class="ap-list">${albums.map(row).join('')}</div><p class="ap-note" role="status" data-say></p>`,
      actions: [{ label: 'Cancel', value: false },
        { label: verb, primary: true, onClick: close => { picked = c.result(); close(true); } }],
      onClose: v => resolve(v === true ? picked : null),
    });
    const el = m.el, go = el.querySelector('.macts .btn.pri'), say = el.querySelector('[data-say]');
    const rowOf = rg => [...el.querySelectorAll('.ap-al')].find(r => r.dataset.rg === rg);

    function sync() {
      for (const a of albums) {
        const r = rowOf(a.rg), s = c.state(a.rg), box = r.querySelector('[data-al]');
        box.checked = s !== 'off'; box.indeterminate = s === 'some';
        r.querySelectorAll('[data-song]').forEach(b => { b.checked = c.songOn(a.rg, b.dataset.song); });
      }
      const n = c.count();
      go.disabled = !n || n > max;
      go.textContent = one ? verb : n ? `${verb} ${n} ${n === 1 ? 'album' : 'albums'}` : verb;
      say.textContent = n > max ? `Pick at most ${max} albums at a time.` : '';
    }

    async function open(rg, btn) {
      const box = rowOf(rg).querySelector('.ap-songs');
      const show = box.hidden;
      box.hidden = !show; btn.setAttribute('aria-expanded', String(show));
      if (!show || c.songs(rg)) return;
      box.innerHTML = '<p class="ap-note">Looking up the songs…</p>';
      btn.disabled = true;
      try {
        const list = await songs(rg);
        if (list.length) {
          c.setSongs(rg, list);
          box.innerHTML = list.map(t => `<label><input type="checkbox" data-song="${esc(t.id)}"> <span>${esc(t.title)}</span><span class="ap-t">${mins(t.duration)}</span></label>`).join('');
        } else box.innerHTML = '<p class="ap-note">MusicBrainz has no track list for this one yet.</p>';
        sync();
      } catch (e) {
        box.innerHTML = `<p class="ap-note">${esc(e.message || 'The songs could not be looked up.')} Press Songs to try again.</p>`;
        box.hidden = false; btn.setAttribute('aria-expanded', 'false');
        box.dataset.failed = '1';
      } finally { btn.disabled = false; }
    }

    el.addEventListener('change', ev => {
      const r = ev.target.closest('.ap-al'); if (!r) return;
      if (ev.target.matches('[data-al]')) c.album(r.dataset.rg, ev.target.checked);
      else if (ev.target.matches('[data-song]')) c.song(r.dataset.rg, ev.target.dataset.song, ev.target.checked);
      sync();
    });
    el.addEventListener('click', ev => {
      const b = ev.target.closest('[data-open]');
      if (b) {
        const r = b.closest('.ap-al'), box = r.querySelector('.ap-songs');
        if (box.dataset.failed) { delete box.dataset.failed; box.hidden = true; }      // a failed lookup: the press tries again
        open(r.dataset.rg, b);
      } else if (ev.target.closest('[data-all]')) { albums.forEach(a => c.album(a.rg, true)); sync(); }
      else if (ev.target.closest('[data-none]')) { albums.forEach(a => c.album(a.rg, false)); sync(); }
    });
    sync();
    if (one && !whole) open(albums[0].rg, el.querySelector('[data-open]'));
  });
}
