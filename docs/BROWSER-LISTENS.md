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

Everything you need is on your listener page, the one where you see your mixes: open **You** and find **Count what you play on
YouTube**. Open it in the same browser you play YouTube in, because the address it shows is the one that works there.

1. **Install Web Scrobbler.** Open the
   [install page](https://github.com/web-scrobbler/web-scrobbler#installation), pick your browser and click **Add**.
2. **Open its settings.** Click the puzzle-piece icon next to the address bar, then Web Scrobbler, then the settings (gear)
   button. Go to **Accounts**.
3. **Choose ListenBrainz.** Find **ListenBrainz** and choose **Use local instance** (some versions say *custom URL*). You
   do *not* need a ListenBrainz account; nothing is sent to ListenBrainz.
4. **Paste your two details.** On your listener page press **Show my two details**. Paste the API URL into the URL box and the
   token into the token box, then save. The token is like a password for your plays, so keep it to yourself.
5. **Play a song.** Open YouTube or YouTube Music and play a song all the way through (Web Scrobbler counts a song once
   about half of it has played). The Web Scrobbler icon turns green or shows a tick when it sent the song.

Press **Did it arrive?** on your listener page to see the song Sonomill heard. That's it. Leave the add-on
on. Your browser plays appear in **Home** on the listener page the next morning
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
| It can't reach the server | Open your listener page in that same browser. If it opens, copy the API URL it shows there again. If it doesn't open, that browser can't reach your server from where you are: ask your admin for an address that works there. |
| Firefox refuses the address | Firefox may not accept an address made only of numbers. Use Chrome, Edge or Brave, or ask your admin for an address with a name. |
| The icon stays grey on YouTube | Refresh the YouTube tab once after installing, and check that Web Scrobbler is switched on for YouTube in its settings. |
| Plays don't show in Home | Home updates overnight. Check again the next morning. |

---

## For admins

### 1. Point the listener to their own page

Every listener finds the steps and their own two details on their listener page, under **You > Count what you play on
YouTube**. Nobody sees anyone else's. The **Browser listens** switch on their card in **Admin > Listeners > People** must be
on, which it is by default.

If you'd rather send them the steps, press **Count their YouTube plays** on their card, then **Copy setup message**. It holds
the steps with their API URL and token filled in. Send it to them privately (a direct message, not a group chat).

Their plays are saved under their own account only. **Admin > System > Health** lists each listener and says
"no browser listens" until their first one arrives, so you can see when they are set up.

### 2. Make sure their browser can reach the server

A browser that can open the listener page can also send its plays: the listener page takes them at `/listen/` below its own
address and passes them on inside your server. So there is nothing extra to open. If the listener page only opens on the
server computer so far, other computers can't send plays yet: open it to your home network, Tailscale or your own domain
first, as [EXPOSURE.md](EXPOSURE.md) shows.

| Where the listener opens their page | API URL the page gives them |
|---|---|
| On the server computer itself | `http://localhost:4541/sonomill/listen/` |
| On your home Wi-Fi or Tailscale | `http://<server's IP>:4541/sonomill/listen/` |
| At your public address | `https://<your address>/sonomill/listen/` |

Only plays are taken there, only with a listener's token, and an address that keeps sending wrong tokens is turned away for
10 minutes.

Addresses set up before this (port 8766, or `/listen/` published on its own) keep working. The two sections below are for
people who want the receiver on an address of its own.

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

  On the computer where Tailscale runs, Sonomill notices this, and **Count their YouTube plays** then gives `https://your-pc.your-tailnet.ts.net/listen/` as the API URL.

- **Your own domain** (Caddy, inside your site block from [EXPOSURE.md](EXPOSURE.md#3-your-own-domain-with-a-reverse-proxy)):

  ```caddyfile
  handle_path /listen/* {
      reverse_proxy 127.0.0.1:8766
  }
  ```

  With nginx, `location /listen/ { proxy_pass http://127.0.0.1:8766/; }`. Sonomill can't detect your own domain, so give
  the listener `https://music.example.com/listen/` yourself instead of the address on their card.

To test it from anywhere, open `https://<your address>/listen/health`: it should answer `{"status": "ok", ...}`.

### 3. Your own browser

The same steps are on your own listener page, and **Settings > Get started > Songs you play on YouTube** opens them.

### Technical notes

- The receiver is `listen_receiver.py` (port 8766, Docker service `receiver`). It speaks the small part of the
  ListenBrainz API Web Scrobbler uses and writes each listen, tagged with the listener's id, to
  `digest/youtube-listens.jsonl`. Nothing is forwarded anywhere.
- The owner's token is `listen-receiver.token` in the Sonomill home folder.
- Other listeners' tokens live in `users.secrets.json` and only work while multi-user is on and that listener's
  `receiver` feature is on. A new or changed token is picked up within a minute.
- Matching rules (same song, versions, chapters, what is dropped) are in [SONG_IDENTITY.md](SONG_IDENTITY.md) section 4;
  the code is `ytlistens.py` and `songid.py`.
- The Navidrome plugin token (`listen-receiver-plugin.token`) is a different token and only works on `/plugin`.
