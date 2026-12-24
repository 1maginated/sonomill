// sourcesettings.js - Settings > Music sources (#/settings/sources), 24 Dec 2026 (roadmap 78e). One card per place songs come from, with
// its switches and its sign-in, then what happens to a new SoundCloud or Bandcamp song. Settings: panels/music_sources.py (save and
// purchases ask first). Sign-ins: the cookie settings of panels/keys.py (list, cookie), which were on Services and keys until now.
import { esc } from '../util.js';
import { getJSON, post } from '../api.js';
import { icon } from '../ui/icon.js';
import { statusPill } from '../ui/pill.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, waiting, tickWaits, unavailable, plural } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';

// setting: [name, help]
const TEXT = {
  clean_tags: ['Tidy the artist and title', 'Takes "(Official Video)" and the like out of the names of new songs. The full title stays in the file.'],
  soundcloud: ['Use SoundCloud', 'For links you download and for Discovery. Song requests have their own switch on <a href="#/settings/people">People</a>.'],
  soundcloud_allow_streams: ['Take the stream when there is no download', 'Off: only songs whose uploader allows downloads.'],
  bandcamp: ['Use Bandcamp', 'For links you download and for Discovery.'],
  bandcamp_allow_streams: ['Take the stream when a song is not free', 'It is 128 kbps. Off: only free downloads.'],
  bandcamp_purchases: ['Albums you bought', 'On, once saved: a button here downloads them.'],
  bandcamp_format: ['Format of bought albums', ''],
  audio_format: ['Audio format', 'MP3 plays everywhere. As the site has it: nothing is converted.'],
  auto_promote: ['Add new songs to the library', 'New songs wait in a folder of their own first.'],
  auto_promote_hours: ['Hours a new song waits first', 'Counts when songs are added by themselves.'],
  youtube_fallback: ["Use YouTube when a song can't be played", 'The same song, found on YouTube.'],
  musicbrainz_match: ['Look songs up on MusicBrainz', 'Fills in the album and the artist when it is sure.'],
};
// card: [id, icon, title, sub, settings, sign-in]
const CARDS = [
  ['youtube', 'music', 'YouTube', 'playlists, Discovery and song requests', ['clean_tags'], 'ytdlp_cookies'],
  ['soundcloud', 'headphones', 'SoundCloud', 'songs by link, and ideas for Discovery', ['soundcloud', 'soundcloud_allow_streams'], 'soundcloud_cookies'],
  ['bandcamp', 'disc-3', 'Bandcamp', 'songs by link, and albums you bought', ['bandcamp', 'bandcamp_allow_streams', 'bandcamp_purchases', 'bandcamp_format'], 'bandcamp_cookies'],
  ['new', 'folder', 'New songs from SoundCloud and Bandcamp', 'their format, and how they join the library', ['youtube_fallback', 'musicbrainz_match', 'audio_format', 'auto_promote', 'auto_promote_hours'], ''],
];

function field(k, d) {
  const [name, help] = TEXT[k], v = d.values[k], env = d.locked[k], id = 'ms-' + k;
  const at = `id="${id}" data-k="${k}"${env ? ' disabled' : ''}`, note = env ? `Set by the environment variable <code>${esc(env)}</code>.` : help;
  if (typeof v === 'boolean') return `<label class="lx-feat${env ? ' lock' : ''}" for="${id}"><input ${at} type="checkbox" ${v ? 'checked' : ''}><span><b>${name}</b><small>${note}</small></span></label>`;
  const list = d.choices[k], known = list && list.some(([o]) => o === v);
  const input = list ? `<select class="inp" ${at}>${(known ? list : [[v, v], ...list]).map(([o, t]) => `<option value="${esc(o)}" ${o === v ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select>`
    : `<input class="inp plain" ${at} inputmode="numeric" autocomplete="off" value="${esc(v)}">`;
  return `<label class="lx-num" for="${id}"><span><b>${name}</b><small>${note}</small></span>${input}</label>`;
}

// what the card says under its settings
const FOOT = {
  youtube: () => 'Playlists are on each person\'s card under <a href="#/listeners">Listeners</a>.',
  soundcloud: () => '',
  bandcamp: d => {
    const miss = [!d.purchases.program && 'the bandcampsync program (<code>sources.bandcampsync</code> in the <a href="#/settings/server">configuration file</a>)', !d.purchases.sign_in && 'a Bandcamp sign-in, below'].filter(Boolean);
    if (miss.length) return `Bought albums still need ${miss.join(' and ')}.`;
    if (!d.values.bandcamp_purchases) return '';
    const b = d.purchases;
    return `<span role="status">${b.running ? 'Your albums are downloading. You can leave this page.' : b.done ? 'Done.' : b.done === false ? `The download stopped: ${esc(b.last || 'no reason given')}.` : ''}</span>
      Bought albums go to <code>${esc(b.folder)}</code>. Move the ones you want into your music folder.
      <span class="lx-btns"><button type="button" class="btn" data-buy ${b.running ? 'disabled' : ''}>${b.running ? 'Downloading' : 'Download my albums'}</button></span>`;
  },
  new: d => `${d.waiting ? `${d.waiting} ${plural(d.waiting, 'song waits', 'songs wait')}` : 'Songs wait'} in <code>${esc(d.folders.wait)}</code> and go to <code>${esc(d.folders.library)}</code>. The folders are set in the <a href="#/settings/server">configuration file</a>.`,
};

export function cardHtml(id, d) {
  const keys = CARDS.find(c => c[0] === id)[4], sw = keys.filter(k => typeof d.values[k] === 'boolean'), rest = keys.filter(k => !sw.includes(k)), foot = FOOT[id](d);
  return `<div class="lx-feats">${sw.map(k => field(k, d)).join('')}</div>${rest.length ? `<div class="lx-nums lx-gap">${rest.map(k => field(k, d)).join('')}</div>` : ''}
    <div class="lx-btns"><button type="button" class="btn pri" data-save="${id}">Save settings</button></div><div class="sx-foot" data-foot>${foot}</div>`;
}

export function signInRow(r, owner) {
  const state = r.set ? statusPill('ok', 'Set') : statusPill('idle', 'Off');
  const body = owner && r.editable
    ? `<form class="kx-cookie" data-id="${esc(r.id)}" autocomplete="off"><label class="kx-lab" for="kc-${esc(r.id)}">Browser name or cookies.txt path</label>
        <div class="kx-inrow"><input class="inp plain" id="kc-${esc(r.id)}" name="value" type="text" spellcheck="false" maxlength="400" value="${esc(r.value || '')}" placeholder="empty = no cookies">
        <button type="submit" class="btn pri sm">Save sign-in</button></div></form>`
    : `<p class="sx-foot">${r.source === 'env' ? 'Set by an environment variable.' : 'Changed from the server PC, the owner’s devices or the Admin tab.'}</p>`;
  return `<li class="kx-row"><div class="kx-info"><div class="kx-head"><b>${esc(r.label)}</b>${state}</div>
    <p class="muted kx-what">${esc(r.what)} ${r.get_url ? `<a href="${esc(r.get_url)}" target="_blank" rel="noopener noreferrer">How to export cookies ${icon('external-link')}</a>` : ''}</p></div>${body}</li>`;
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx pp">${CARDS.map(([id, ic, title, sub, , cookie]) => section({ id: 'ms-' + id, ic, title, sub, cls: 'full',
    body: `<div data-card>${waiting('Loading')}</div>${cookie ? `<div class="kx" data-sign="${cookie}"></div>` : ''}` })).join('')}</div>`;
  const stop = tickWaits(root), card = id => bodyOf(root, 'ms-' + id).querySelector('[data-card]');
  let gone = false, timer = 0;
  const watch = d => { clearTimeout(timer); if (!gone && d.purchases.running) timer = setTimeout(() => load(true), 5000); };
  const draw = (d, only) => CARDS.filter(c => !only || c[0] === only).forEach(([id]) => { card(id).innerHTML = cardHtml(id, d); });
  // feet: only the line under each card, so a choice that isn't saved yet stays
  const load = feet => getJSON('/api/panel/music_sources?fresh=1').then(r => {
    if (gone) return;
    if (!r.data) throw new Error(r.summary || 'no data');
    if (feet) CARDS.forEach(([id]) => { const p = card(id).querySelector('[data-foot]'); if (p) p.innerHTML = FOOT[id](r.data); });
    else draw(r.data);
    watch(r.data);
  }).catch(e => { if (!gone) CARDS.forEach(([id]) => { card(id).innerHTML = unavailable('these settings (' + (e.message || e) + ')'); }); });
  const signIns = () => post('/api/action/keys/list', {}).then(d => {
    if (!gone) root.querySelectorAll('[data-sign]').forEach(el => { const r = d.cookies.find(x => x.id === el.dataset.sign); el.innerHTML = r ? `<ul class="kx-list">${signInRow(r, d.owner)}</ul>` : ''; });
  }).catch(e => { if (!gone) root.querySelectorAll('[data-sign]').forEach(el => { el.innerHTML = unavailable('the sign-in (' + (e.message || e) + ')'); }); });
  const click = async e => {
    const buy = e.target.closest('[data-buy]');
    if (buy) {
      buy.disabled = true;
      try { const r = await ask('/api/action/music_sources/purchases', {}, 'Please confirm', 'Yes, download'); if (r) { toast(r.message); await load(true); } }
      catch (err) { toast(whyNot(err)); }
      buy.disabled = false;
      return;
    }
    const b = e.target.closest('[data-save]'); if (!b || b.disabled) return;
    const changes = {};
    card(b.dataset.save).querySelectorAll('[data-k]:not(:disabled)').forEach(i => { changes[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value; });
    b.disabled = true;
    try { const r = await ask('/api/action/music_sources/save', { changes }, 'Please confirm', 'Yes, save'); if (r) { toast(r.message); if (!gone) draw(r.data, b.dataset.save); } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  const submit = async e => {
    const f = e.target.closest('form.kx-cookie'); if (!f) return;
    e.preventDefault();
    const b = f.querySelector('button');
    b.disabled = true;
    try {
      const r = await post('/api/action/keys/cookie', { id: f.dataset.id, value: f.querySelector('input').value.trim() });
      toast(r.message);
      await signIns();
      if (f.dataset.id === 'bandcamp_cookies') await load(true);
    } catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  root.addEventListener('click', click);
  root.addEventListener('submit', submit);
  load(); signIns();
  return () => { gone = true; clearTimeout(timer); stop(); root.removeEventListener('click', click); root.removeEventListener('submit', submit); };
}
