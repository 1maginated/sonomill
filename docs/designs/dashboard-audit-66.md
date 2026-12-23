# Item 66: dashboard audit (report, 20 Dec 2026)

The owner's notes on 20 Dec asked for settings that "no longer or don't make sense together", things that are hard to find
or in the wrong place, and making sure another admin can't break something. This report lists every place an admin can
change something, who can change it, and what Sonomill does about it, then gives one fix per finding. The roadmap item is
66 in [../ROADMAP.md](../ROADMAP.md), done together with 60 (layout) and 65 (onboarding,
[onboarding-review-65.md](onboarding-review-65.md)).

How it was checked: the code on `main` after PRs 301 to 303 (every panel's `act()` in `dashboard/panels/`, the page and
tab list in `dashboard/static/app/js/pages.js`, the All settings index in `pages/settings.js`, and the rules in
`dashboard/server.py`). PR 305 adds Settings > Startup; it is counted below.

## One question first: is there an owner-only level?

On 13 Dec (item 18) the owner decided that **admins are owners**: anyone who is a Navidrome admin can change everything,
and the owner hears about a change to a security setting by a phone alert (`dashboard/admin_alert.py`). Item 66's "Done
when" says "an admin who isn't the owner can't change owner-only settings", which would bring a level back. **Nothing in
this report builds one.** The findings below are split:

- **Part A** fixes gaps that hold under today's rule (admins are owners, the owner is told). These can go now.
- **Part B** lists what would become owner-only if the owner wants that level. It waits on the owner's answer.

## Who can do what today

Three kinds of visitor reach the dashboard:

| Visitor | How | Today |
| --- | --- | --- |
| The server PC itself | `127.0.0.1` | Everything, no alerts (the owner is the one sitting there) |
| The owner's own devices | Tailscale, `users.json` `owner_device_ips` | Everything; guarded changes alert |
| Another Navidrome admin | the listener page's Admin tab (proxied) | Everything except a few hard limits below; guarded changes alert |

The hard limits for a proxied admin today: the owner can't be removed (`listeners` `remove`), the owner's own listener
sources (`brain_radio`, `dashboard`) are refused, file paths on the server PC aren't shown (cookies, activity id files),
a cookies setting must be a browser name or a file inside Sonomill's folder, `require_local()` actions refuse, and Immich
is scrubbed from every answer. Every save that changes something asks first (`need_confirm`) and is logged with names,
never values.

## Everything an admin can change

"Asks" means the action asks first before it changes anything. "Owner told" means a phone alert goes to the owner when
it's done from anywhere but the server PC.

| Page, tab | What it changes | Asks | Owner told |
| --- | --- | --- | --- |
| Settings, Server config | the whole `config.json`, including paths and service addresses | yes | only for `admin_web`, blocked logins, trusted proxies, cookies |
| Settings, Server config | time zone | no | no |
| Settings, Connections | how listeners reach the server, public address, port, trusted proxies, blocked logins, who can open the Admin tab, fast song path | yes | **no** (A1) |
| Settings, Services & keys | API keys, contacts, cookies | removing asks | backup password, FreeLLMAPI key and cookies only; **not the phone alert topic or webhook** (A2) |
| Settings, Alerts | which checks reach the phone, how often | yes | no |
| Settings, Storage & backups | the storage guard levels, backups on or off, how many kept | yes | **no** (A3) |
| Settings, Schedule | when each job runs, on or off | yes | no |
| Settings, Covers | how covers are made, AI covers, approving AI previews | yes | no |
| Settings, Worker | the Worker's rules, pairing, pause | yes | no |
| Settings, Lyrics | lyrics transcription and the lyrics signal | yes | no |
| Settings, AI models | standard or light preset | yes | no |
| Settings, Updates | channel, install now, cancel | install asks | no |
| Settings, Startup (PR 305) | start Sonomill with this PC | yes | no |
| System, Machines | restart Sonomill, switch the laptop on or off | restart and laptop off ask | no |
| Library, Tagging | write tags into songs Sonomill didn't add (48c) | yes | **no** (A4) |
| Library, Tidy names | rename the owner's own songs, undo | yes | no |
| Library, File check | re-download, genre fix, keep, ignore, Find a cover | yes | no |
| Library, Recognise | write recognised tags | yes | no |
| Library, Cover review | approve, flag, undo AI covers | no (undo exists) | no |
| Library, Following | follow artists, Lidarr switch, get an album | no | no |
| Library, Activity tags | make and delete tags | delete asks | no |
| Library, Tagging, Slowed and sped-up versions (moved here 22 Dec, item 72) | tempo tags on or off, their options | tempo undo asks | no |
| Library, Playlist box, Talk | switch, plans, talk flags | no (undo exists) | no |
| Listeners, People | add, remove, passwords, reset approvals, tokens, sources, ports | yes | no |
| Listeners, Collections | shared collections and their people | yes | no |
| Listeners, Requests | approve requests, request limits | limits ask | no |

## Part A: gaps that hold under today's rule

### A1. Settings > Connections changes the same guard settings without telling the owner

The server config editor alerts the owner when `admin_web` (who may open the Admin tab), blocked logins or trusted
proxies change (`server_config.py`, `GUARD`). Settings > Connections edits the very same keys (`admin_web.access`,
`admin_web.allow_ranges`, `listener_web.blocked_logins`, `listener_web.trusted_proxies`) and sends nothing. The rule
from item 18 depends on which screen the admin used.

**Fix:** Connections calls `admin_alert.notify` for those keys, using the editor's `GUARD` list so the two can't drift.

### A2. Another admin can change or clear the phone alert topic without the owner hearing

`ntfy_url` and `alert_webhook_url` in Services & keys aren't marked as security settings, so changing or removing them
sends no alert. They are also where every other alert goes: once the topic is changed, the owner's phone hears nothing,
including about later changes. `admin_alert.notify` reads the targets after the save, so even a marked change would
reach only the new topic.

**Fix:** changing or removing an alert target from anywhere but the server PC sends one last alert to the **old**
targets first ("<admin> changed the phone alert topic from the listener page"). Test: the old topic gets it, the value
never appears in it.

### A3. Backups and the storage guard can be switched off without the owner hearing

Switching backups off or turning the storage guard off shows a warning on the dashboard, but only to whoever looks.
Both remove a safety net for the whole server.

**Fix:** from anywhere but the server PC, switching backups off, lowering what is kept, or turning the storage guard
off alerts the owner. Turning things on sends nothing.

### A4. The write-into-files switch can be turned on without the owner hearing

Library > Tagging's "Write tags into songs Sonomill didn't add" (48c) lets Sonomill change the owner's own music files.
The owner picked "default to off" on 17 Dec. It asks first, but another admin can turn it on and the owner isn't told.

**Fix:** turning it on from anywhere but the server PC alerts the owner. Tidy names already needs this switch, so it is
covered too.

### A5. Three different things are called Access

- Listeners > Access: who can sign in (the multi-user switch and devices).
- Settings > Access and devices: which device you are viewing from and the dashboard version (read only).
- Settings > Connections: who can open the Admin tab and which logins may never sign in.

**Fix:** rename Settings > Access and devices to **About this dashboard**, keeping its address so old links work, and
move "Logins that may never sign in here" to Listeners > Access, where the index already says "Who can sign in". The
setting stays the same key; only the screen it's on changes. Done with 60 (layout).

### A6. All settings misses the switches that came with December's library work

The All settings index (`SETTINGS_INDEX`) has no row for the write-into-files switch (Library > Tagging), Lidarr (Library
> Following), Shared collections (Listeners > Collections), Tidy names or File check. An admin looking for "Lidarr" in
Settings won't find it, which is the "I had to search for covers" problem from 9 Dec again.

**Fix:** add those rows under Music and library and People, and extend `tests/test_settings_index.py` so a panel with a
switch on a non-Settings page must have a row.

### A7. AI settings are split three ways

The hosted AI key and FreeLLMAPI key are in Services & keys, the model preset is in AI models, and the playlist box's
service is on Library > Playlist box. **Fix:** item 63 makes Settings > AI models the one list of AI services with their
keys and tests, and Services & keys links there. Done as part of 63, not separately.

## Part B: owner-only candidates (waits on the owner)

If the owner wants an owner-only level after all, these are the settings where another admin could lock the owner out,
hide what they did, or touch the owner's own files. Everything else would stay open to every admin.

1. Who can open the Admin tab, blocked logins and trusted proxies (Connections, Server config).
2. The phone alert topic and webhook (Services & keys).
3. Backups off, backup password, the storage guard off (Storage & backups, Services & keys).
4. Writing into songs Sonomill didn't add, and Tidy names (Library > Tagging, Tidy names).
5. The server config editor's paths and service addresses, plus reading private addresses there (the open questions
   from the 12 Dec security check, SEC-13).
6. Installing an update and switching the channel (Updates).

Under this option a proxied admin would see these as read only, with "Only the server's owner can change this", and the
owner keeps changing them from the server PC or their own devices. Part A's alerts would stay for the owner's own devices.

## Order of the fixes

1. A2, alert targets tell the old topic (the one that silences every other alert).
2. A1, Connections alerts like the editor.
3. A3, backups and storage guard off alert.
4. A4, write-into-files switch alerts.
5. A6, All settings rows.
6. A5, Access names and blocked logins move (with 60).
7. A7 with 63.
8. Part B only if the owner says yes to an owner-only level.
