// mixsettings.js - Settings > Mixes and Discovery (#/settings/mixes), 24 Dec 2026 (roadmap 78f). The Daily mixes, how far the picks
// follow what people play, where Discovery looks, and how plays are noticed. Settings: panels/mix_settings.py (save asks first).
// Genre tags, activity tags and the playlist box have their own screens; the menu row lists them beside this one.
import { esc } from '../util.js';
import { getJSON } from '../api.js';
import { toast } from '../ui/toast.js';
import { section, bodyOf, waiting, tickWaits, unavailable } from '../ui/sections.js';
import { ask, whyNot } from './listenershared.js';
import { fieldsHtml, readFields } from './settingfields.js';

const off = name => `${name} is off on <a href="#/settings/sources">Music sources</a>, so this does nothing now.`;
// setting: [name, help]
const TEXT = {
  'mixes.auto_genre_mixes': ['Genre mixes for each person', d => (d.fixed_list ? 'The configuration file names the genre mixes one by one, so this number is not used.' : 'One for each of their top genres. 0 to 12.')],
  'video_mixes.default': ['Long YouTube mixes', 'One video with many songs. Counts until a person picks on their own Home page.'],
  'taste.enabled': ['Learn from what people play', 'Weighs the last days against the last months, for each person.'],
  'taste.rotation_playlist': ['New in your rotation', 'A playlist the morning after somebody takes to a new sound.'],
  'taste.closeness': ['How close the picks stay', 'Counts while Sonomill learns from what people play.'],
  'sources.soundcloud_discovery': ['SoundCloud', d => (d.sources.soundcloud ? "Related songs, for the songs you have from there." : off('SoundCloud'))],
  'sources.bandcamp_discovery': ['Bandcamp', d => (d.sources.bandcamp ? "The artist's other releases, for the songs you have from there." : off('Bandcamp'))],
  'sources.discovery_youtube_mix': ['YouTube, when those two have nothing', 'Finds the same song on YouTube and looks at the Mix there.'],
  'discovery.similar_artists': ['Similar artists', 'Only when a week is still short of songs. Asks Deezer, without an account.'],
  'requests.radar_enabled': ['Release Radar', 'A playlist for each person of new songs by the artists they play, filled every night. Each person can switch theirs off.'],
  'requests.radar_songs': ['Songs in the playlist', 'Until a person picks their own number. 5 to 100.'],
  'requests.radar_weeks': ['Weeks a song stays', 'A heart, two plays or a playlist of their own keeps it. 1 to 12.'],
  'requests.radar_storage_gb': ['Space for everybody together (GB)', 'Nothing new is added above this. 1 to 100.'],
  'requests.radar_per_night': ['New songs a night for each person', '0 to 30.'],
  'requests.radar_per_release': ['Songs from one album', '1 to 30.'],
  'discovery.listening_test': ['Blind listening test', d => (d.values['discovery.listening_test'] ? '<a href="#/settings/listeningtest">Open the test</a>' : 'About 40 minutes a sitting, up to three. Switch it on and save, and a link to it shows here.')],
  'players.plugin_events': ['Listen to the Navidrome plugin', 'Every start and skip, from every app. Set the plugin up under <a href="#/settings/navidrome">Navidrome</a>.'],
  'players.nowplaying_poll': ['Ask Navidrome what is playing', 'Every few seconds. Not needed once the plugin is connected.'],
  'players.player_label': ['Name of the phone app', 'What Health calls it.'],
};
// card: [id, icon, title, sub, settings, the line under them]
const CARDS = [
  ['daily', 'shuffle', 'Daily mixes', 'playlists each person gets every day', ['mixes.auto_genre_mixes', 'video_mixes.default'], () => ''],
  ['taste', 'sparkles', 'Taste', 'how much the picks follow what somebody plays', ['taste.enabled', 'taste.rotation_playlist', 'taste.closeness'], d => esc(d.sound)],
  ['discovery', 'search', 'Where Discovery looks', 'for new songs, once a week', ['sources.soundcloud_discovery', 'sources.bandcamp_discovery', 'sources.discovery_youtube_mix', 'discovery.similar_artists'],
    () => 'For songs from YouTube it always looks at YouTube\'s own Mixes. The day is on <a href="#/settings/schedule">Schedule</a>.'],
  // 25 Dec 2026 (roadmap 82): off until the admin switches it on
  ['radar', 'disc-3', 'Release Radar', 'new songs by the artists each person plays', ['requests.radar_enabled', 'requests.radar_songs', 'requests.radar_weeks', 'requests.radar_storage_gb', 'requests.radar_per_night', 'requests.radar_per_release'],
    () => 'A song nobody kept leaves the playlist when its weeks are over. If nothing else here uses it, its file is deleted 30 days after that.'],
  // 25 Dec 2026 (roadmap 79b)
  ['test', 'scan-eye', 'Listening test', "Discovery's new songs against your own YouTube Mixes, without knowing which is which", ['discovery.listening_test'], () => ''],
  ['plays', 'headphones', 'Plays and skips', 'how Sonomill notices them', ['players.plugin_events', 'players.nowplaying_poll', 'players.player_label'], () => ''],
];

export function cardHtml(id, d) {
  const [, , , , keys, foot] = CARDS.find(c => c[0] === id), line = foot(d);
  return `${fieldsHtml(keys, d, { text: TEXT, prefix: 'mx-' })}
    <div class="lx-btns"><button type="button" class="btn pri" data-save="${id}">Save settings</button></div>${line ? `<p class="sx-foot">${line}</p>` : ''}`;
}

export function mount(root) {
  root.innerHTML = `<div class="sys-grid lx pp">${CARDS.map(([id, ic, title, sub]) => section({ id: 'mx-' + id, ic, title, sub, cls: 'full', body: waiting('Loading') })).join('')}</div>`;
  const stop = tickWaits(root), card = id => bodyOf(root, 'mx-' + id);
  let gone = false;
  getJSON('/api/panel/mix_settings?fresh=1').then(r => {
    if (gone) return;
    if (!r.data) throw new Error(r.summary || 'no data');
    CARDS.forEach(([id]) => { card(id).innerHTML = cardHtml(id, r.data); });
  }).catch(e => { if (!gone) CARDS.forEach(([id]) => { card(id).innerHTML = unavailable('these settings (' + (e.message || e) + ')'); }); });
  // only the saved card is drawn again, so a choice on another card that isn't saved yet stays
  const click = async e => {
    const b = e.target.closest('[data-save]'); if (!b || b.disabled) return;
    b.disabled = true;
    try { const r = await ask('/api/action/mix_settings/save', { changes: readFields(card(b.dataset.save)) }, 'Please confirm', 'Yes, save'); if (r) { toast(r.message); if (!gone) card(b.dataset.save).innerHTML = cardHtml(b.dataset.save, r.data); } }
    catch (err) { toast(whyNot(err)); }
    b.disabled = false;
  };
  root.addEventListener('click', click);
  return () => { gone = true; stop(); root.removeEventListener('click', click); };
}
