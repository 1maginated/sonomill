# Keys, contacts and logins

Sonomill talks to a few outside services. Every install brings its own keys and contact: nothing is preset, and nothing
falls back to the project author's accounts. A feature whose key is missing says so in its log and skips that step.

## Where to put them

**The easy way:** open the listener page, sign in as a Navidrome admin, then **Admin > Settings > Services and keys**. Paste a
key and press Save. A saved key is never shown again in full (you see "Saved" and its last 4 characters), and it is stored
only on your server in `dashboard/keys.secrets.json` inside the Sonomill home folder (git-ignored, left out of Docker
images and upgrades, readable only by its owner on Linux and macOS).

**Or with environment variables** (Docker: in `.env`, see `.env.example`). An environment variable wins over a key saved in
the dashboard, and the dashboard then shows "Set by an environment variable".

Installs from before December 2026 keep working: an older key file next to Sonomill (`lastfm.key`, `freellm.key`) is still read, and Settings shows it as "From an older key file".

## Services

| Service | What you need | Free? | Where it goes | Without it |
|---|---|---|---|---|
| MusicBrainz, Cover Art Archive, LRCLIB, Wikipedia | Your e-mail or web address (no account). These services ask every app to put a contact in its User-Agent so they can reach you instead of blocking it. | yes | Settings > Services and keys, or `SONO_MUSICBRAINZ_CONTACT` | Requests carry the project page as contact. It works, but if anyone misuses it, every install could be blocked together. |
| Last.fm (optional) | API key whose owner has **Last.fm Pro**: since 1 December 2026 Last.fm answers no other key ([create one](https://www.last.fm/api/account/create); paste the API key, not the shared secret). Sending plays to Last.fm from Navidrome stays free | yes | Settings, or `SONO_LASTFM_API_KEY` | Listeners can't connect Last.fm as a taste source (ListenBrainz is free and works the same way). Similar artists come from Deezer either way. |
| AcoustID | Application API key ([register an application](https://acoustid.org/new-application)), plus `fpcalc` from Chromaprint on the server (Library > Recognise > **Get it** fetches it) | yes | Settings, or `SONO_ACOUSTID_KEY` | Songs with missing tags aren't recognised by their sound (`sonomill/tags/soundid.py`). |
| Hosted AI (any OpenAI-style service: OpenRouter, Google AI Studio's OpenAI endpoint, OpenAI ...) | API key, plus the service's address in Settings > AI and Worker (or `SONO_AI_BACKEND=openai` and `SONO_AI_URL`) | depends | Settings, or `SONO_AI_API_KEY` | Only needed for a hosted service. LM Studio and Ollama on your own machines need no key. The key is sent only to the hosted service's address in Settings > AI and Worker, which also sets which jobs try it first and how many calls a day it may get. |
| YouTube | Usually nothing. Cookies for private playlists and age-restricted videos, and when YouTube asks to "confirm you're not a bot". A cookie is a full login to that account, and YouTube may restrict an account used for downloading, so don't use your main one. | yes | `SONO_YTDLP_COOKIES` / config `ytdlp_cookies` (a browser name or a cookies.txt path); or Settings > Music sources | Public playlists usually work. YouTube sometimes asks a whole internet connection to sign in; new songs then wait, Sonomill tries again after 30 minutes and then less often, and Get started and Health say so. |
| SoundCloud | Nothing. Optional cookies.txt. | yes | config `sources.soundcloud_cookies`, or Settings > Music sources | Public tracks work. |
| Bandcamp purchases | bandcampsync and its cookies.txt | yes | config `sources.bandcampsync`; its cookies in `sources.bandcamp_cookies` or Settings > Music sources | Bought-album downloads stay off. Public Bandcamp tracks still work. |
| Navidrome | A Navidrome login for the scripts | yes | `sonomill script set-nd-login.py` (INSTALL.md) | Required. |
| Backup location | A restic repository: a folder, `rclone:<remote>:<folder>` after `rclone config`, `sftp:`, `s3:`, `b2:` ([docs/BACKUPS.md](BACKUPS.md)) | yes (your own storage) | Settings, or `SONO_BACKUP_REPOSITORY` | Backups go to a folder on the same computer (`SONO_BACKUP_DIR`). |
| Backup password | Nothing: made on the first backup. Print it with `sonomill script backup.py password` and keep it off the machine. | yes | Settings (owner only) or `SONO_BACKUP_PASSWORD` | Made automatically. Without a copy of it, a backup cannot be read on another machine. |
| Cover AI in the cloud (only on a PC with no graphics card) | A Cloudflare account ID and a Workers AI API token ([REST API setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)) | free daily allowance, about 70 covers | Settings, or `SONO_CLOUDFLARE_ACCOUNT_ID` and `SONO_CLOUDFLARE_AI_TOKEN`, then Settings > Covers > Where it runs > Cloud service | Cover AI needs ComfyUI on this PC or the Worker, or stays off. The free allowance can change without notice. |
| Phone alerts (ntfy) | An ntfy topic address (no account) and the free ntfy app ([docs/HEALTH.md](HEALTH.md)) | yes | Settings, or `SONO_NTFY_URL` | Problems show only on the dashboard. |
| Alert webhook | A Discord or Slack incoming webhook, or any address that takes JSON | yes | Settings, or `SONO_ALERT_WEBHOOK_URL` | Same as above. |
| Check-in address | A healthchecks.io ping URL or an Uptime Kuma push monitor | yes | Settings, or `SONO_HEARTBEAT_URL` | Nobody notices when the whole machine is down. |
| Lidarr (only if you already run it) | Its address and its API key (Lidarr > Settings > General > Security) | yes | Settings, or `SONO_LIDARR_URL` and `SONO_LIDARR_API_KEY` | Sonomill downloads requested albums itself, as now. The key is sent only to the Lidarr address. |
| Spotify playlists (through a copy on YouTube Music) | Nothing in Sonomill. The listener makes an account at a transfer service such as [Soundiiz](https://soundiiz.com/pricing) and signs in to Spotify and YouTube Music there; Sonomill never sees those logins | one playlist of up to 200 songs; more is paid | You > Your source playlists > Spotify shows the steps | Spotify playlists don't come in. |

Made for you, per install (nothing to enter): the listen-receiver tokens for Web Scrobbler and the Navidrome plugin, the
admin proxy token, and AudioMuse-AI's passwords (`audiomuse_setup.py`).

Owner-only rows (shown and changed only from the server PC or its tailnet, never by admins through the listener page):
FreeLLMAPI key (a local cloud-model gateway), Tavily key (one experiment script), and the cookie
files above, because cookies are full logins to your accounts.

## Keeping them safe

- Never commit `keys.secrets.json`, `users.secrets.json`, `.env`, cookies or `*.key` files. `.gitignore` and `.dockerignore`
  already leave them out.
- To rotate a key, paste the new one over the old (Save), then revoke the old one at the service.
- Remove clears only the key saved in the dashboard. An environment variable or an older key file still applies; the page says so.
