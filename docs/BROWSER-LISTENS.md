# Browser listens: count what you play on YouTube

Sonomill can count the songs a listener plays on YouTube or YouTube Music in a web browser, not only the songs they play in
a music app. A free browser add-on called [Web Scrobbler](https://github.com/web-scrobbler/web-scrobbler#installation)
notices each song and sends it to your Sonomill server. Those plays then show up in the listener's Home tab, shape their
Daily Mixes, and help pick new songs for them.

This page has two parts:

- [For listeners](#for-listeners): what to install and what to paste. About five minutes.
- [For admins](#for-admins): how to give a listener their details, and how their browser reaches your server.

Listening in a music app (AmpSonic, Feishin, Navidrome's own player) is counted already. You only need this for listening
in a browser.

---

## For listeners

You need a computer browser (Chrome, Edge, Firefox, Brave or Opera). Firefox for Android can also run the add-on. Safari
and the YouTube phone app can't.

Ask whoever runs your Sonomill server for two things: an **API URL** (a web address) and a **token** (a long code, like a
password). Keep the token to yourself.

1. **Install Web Scrobbler.** Open the
   [install page](https://github.com/web-scrobbler/web-scrobbler#installation), pick your browser and click **Add**.
2. **Open its settings.** Click the puzzle-piece icon next to the address bar, then Web Scrobbler, then the settings (gear)
   button. Go to **Accounts**.
3. **Choose ListenBrainz.** Find **ListenBrainz** and choose **Use local instance** (some versions say *custom URL*). You
   do *not* need a ListenBrainz account; nothing is sent to ListenBrainz.
4. **Paste your two details.** Paste the API URL into the URL box and the token into the token box. Save.
5. **Play a song.** Open YouTube or YouTube Music and play a song all the way through (Web Scrobbler counts a song once
   about half of it has played). The Web Scrobbler icon turns green or shows a tick when it sent the song.

That's it. Leave the add-on on. Your browser plays appear in **Home** on the listener page the next morning
("Plays per day ... browser plays included").

### What counts as a play

- **Counted:** a song you listen to past the halfway point. If the same song is already in your library, even as a
  different upload, the play goes to that song.
- **Mix videos with chapters:** each chapter counts as its own song.
- **Not counted:** clips under a minute, videos of 10 minutes or longer without chapters, and things that clearly aren't
  music (vlogs, episodes, game videos).
- **Songs you don't have yet:** a song you play three or more times, or on two different days, can be suggested as a new
  song for your library.

Only the song name, artist, video link and time are sent, and only to your own Sonomill server. Nobody else sees your
plays.

### If it doesn't work

| What you see | What to do |
|---|---|
| Web Scrobbler says the token is invalid | Copy the token again with no spaces before or after it. Ask your admin if it still fails. |
| It can't reach the server | The API URL only works from places your admin set up (for example your home Wi-Fi). Ask them which address to use where you are. |
| The icon stays grey on YouTube | Refresh the YouTube tab once after installing, and check that Web Scrobbler is switched on for YouTube in its settings. |
| Plays don't show in Home | Home updates overnight. Check again the next morning. |

---

## For admins

### 1. Give the listener their details

1. Open **Admin > Listeners > People** and find the listener's card. (Each listener gets their own token when you add
   them. The **Browser listens** switch on their card must be on, which it is by default.)
2. Click **Show listen token** and confirm.
3. Click **Copy setup message**. It holds the steps above with their API URL and token filled in. Send it to them
   privately (a direct message, not a group chat).

Their plays are saved under their own account only. **Admin > System > Health** lists each listener and says
"no browser listens" until their first one arrives, so you can see when they are set up.

### 2. Make sure their browser can reach the server

The token box shows the address Sonomill thinks works. Check it against where the listener actually is:

| Where the listener's browser is | API URL to give them | What you set up |
|---|---|---|
| On the server computer itself | `http://127.0.0.1:8766/` | nothing |
| On your home Wi-Fi | `http://<server's LAN IP>:8766/` | publish the receiver on your LAN ([below](#publish-the-receiver-on-your-lan-or-tailnet)) |
| Anywhere, with Tailscale on their computer | `http://<server's Tailscale IP>:8766/` | add them to your tailnet and publish the receiver on the Tailscale IP |
| Anywhere, without Tailscale (for example a parent at another house) | `https://<your public address>/listen/` | publish the receiver over HTTPS ([below](#publish-the-receiver-over-https-at-listen)) |

For someone who isn't technical and doesn't live with you, the last row is usually the easiest: they need nothing but
the add-on.

#### Publish the receiver on your LAN or tailnet

- **Docker:** set `SONO_BIND_IP` in `.env` to the server's LAN or Tailscale IP, then `docker compose up -d`.
- **pipx:** set `tailscale_ip` in `dashboard/config.json` to that IP and restart Sonomill.

Never forward port 8766 on your router. See [EXPOSURE.md](EXPOSURE.md#browser-scrobbling-from-another-device).

#### Publish the receiver over HTTPS at /listen/

The receiver accepts requests under `/listen/`, so it can share the HTTPS address you already use for the listener page.
Every request still needs the listener's token; without one it only answers a health check.

- **Tailscale Funnel** (pipx, or Docker with the receiver on `127.0.0.1`):

  ```sh
  tailscale funnel --bg --set-path /listen http://127.0.0.1:8766
  tailscale funnel status
  ```

  On the computer where Tailscale runs, Sonomill notices this, and **Show listen token** then gives `https://your-pc.your-tailnet.ts.net/listen/` as the API URL.

- **Your own domain** (Caddy, inside your site block from [EXPOSURE.md](EXPOSURE.md#3-your-own-domain-with-a-reverse-proxy)):

  ```caddyfile
  handle_path /listen/* {
      reverse_proxy 127.0.0.1:8766
  }
  ```

  With nginx, `location /listen/ { proxy_pass http://127.0.0.1:8766/; }`. Sonomill can't detect your own domain, so give
  the listener `https://music.example.com/listen/` yourself instead of the address in the token box.

To test it from anywhere, open `https://<your address>/listen/health`: it should answer `{"status": "ok", ...}`.

### 3. Your own browser

Your own token is `listen-receiver.token` in the Sonomill home folder (see [INSTALL.md](../INSTALL.md), step 5 of the
checklist). Everything else is the same.

### Technical notes

- The receiver is `listen_receiver.py` (port 8766, Docker service `receiver`). It speaks the small part of the
  ListenBrainz API Web Scrobbler uses and writes each listen, tagged with the listener's id, to
  `digest/youtube-listens.jsonl`. Nothing is forwarded anywhere.
- Other listeners' tokens live in `users.secrets.json` and only work while multi-user is on and that listener's
  `receiver` feature is on. A new or changed token is picked up within a minute.
- Matching rules (same song, versions, chapters, what is dropped) are in [SONG_IDENTITY.md](SONG_IDENTITY.md) section 4;
  the code is `ytlistens.py` and `songid.py`.
- The Navidrome plugin token (`listen-receiver-plugin.token`) is a different token and only works on `/plugin`.
