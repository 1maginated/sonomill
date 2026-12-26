# Reaching Sonomill from your phone

Out of the box everything listens on `127.0.0.1`, so only the computer it runs on can open it. Pick **one** of the three
setups below to reach it from other devices. Each one keeps the same rule: the admin dashboard is never published. Navidrome
admins open it from the listener page's **Admin** tab (`/sonomill/admin`), behind their Navidrome login.

| Setup | Who can reach it | HTTPS | Router changes | Good for |
|---|---|---|---|---|
| [LAN only](#1-lan-only) | devices on your home network | no | none | trying it out, a household |
| [Tailscale](#2-tailscale) | your own devices (Serve), or anyone with the link (Funnel) | yes, automatic | none | most people; works behind CGNAT |
| [Your own domain](#3-your-own-domain-with-a-reverse-proxy) | anyone with the link | yes (Caddy or certbot) | forward 80 and 443 | a public address you control |

What there is to reach:

| | Port | Who needs it |
|---|---|---|
| Navidrome | 4533 | every listener (their music app and the web player) |
| Listener page | 4541, path `/sonomill/` | every listener (sign-in, onboarding, requests, Home tab); admins (Admin tab) |
| Listen receiver | 8766 | only browsers running Web Scrobbler on other computers; it needs its token on every request |
| Dashboard | 4540 | nobody from outside: it has no login of its own. Never publish or forward it |

## Change it in the Admin dashboard

**Admin > Settings > Connections** edits every option on this page without touching a file:

- **How people reach this server**: pick this computer, home network, Tailscale, Tailscale Funnel or your own domain. The
  page shows that route's steps and can fill in the settings it needs (you still press Save).
- **Check my connection** tells you this server's internet address and whether you are behind CGNAT. **Test public
  address** opens your public address from the server and says whether the listener page answers.
- **Addresses** (public address, path, listen address, port), **Admin tab** (who can open it, always-allowed addresses),
  **Sign-in safety** (trusted proxies, blocked logins, how long sign-ins last, wrong-password limit) and the **Fast song path**.

A value set by an environment variable (Docker: `.env`) shows as locked with the variable's name; change it there. The listen
address and port apply after Sonomill restarts; everything else within a minute. On Docker the listen address and ports
are `.env` settings (`SONO_BIND_IP`, `SONO_PAGE_PORT`, `SONO_ND_PORT`), so the page leaves them out.

**Settings > Navidrome** has links into Navidrome. Sonomill works out the address they need from the ones above, or from the
computer the page is open on. If a link doesn't open, type the address that does under **Wrong address?** (in
`config.json`: `navidrome_address`).

## The settings

| Docker (`.env`) | pipx (`dashboard/config.json` in the home folder) | Default | What it does |
|---|---|---|---|
| `SONO_BIND_IP` | `listener_web.host`; receiver: `tailscale_ip` or env `SONO_LISTEN_BIND` | `127.0.0.1` | the address the ports listen on |
| `SONO_ND_PORT`, `SONO_PAGE_PORT`, `SONO_RECEIVER_PORT` | `listener_web.port`; env `SONO_RECEIVER_PORT` | 4533, 4541, 8766 | the ports on this computer |
| `SONO_BASE_PATH` | `listener_web.base_path` | `/sonomill` | the path the listener page is published under; `/` when it has its own host name |
| `SONO_PUBLIC_URL` | `listener_web.public_url` | empty | the address listeners are told in welcome texts |
| `SONO_TRUSTED_PROXIES` | `listener_web.trusted_proxies` | Docker `local`, pipx `["loopback"]` | the proxies whose `X-Forwarded-For` is believed (see below) |
| `SONO_ND_BASEURL` | Navidrome's own `ND_BASEURL` (and `navidrome_url` in config.json) | empty | Navidrome under a path, e.g. `/navidrome` |

Docker reads `.env` when the containers start: run `docker compose up -d` after a change. With pipx, restart
`sonomill run` (or the logon task).

**Trusted proxies.** Failed sign-ins are limited per client address. Behind a reverse proxy every request comes from the
proxy, so Sonomill takes the real address from `X-Forwarded-For`, but only when the request comes from an address in
`trusted_proxies`; from anyone else the header is ignored. The words `loopback` (127.0.0.0/8, ::1), `local` (loopback plus
the networks the machine is directly on; inside the container that is Docker's own network, which is what the host's ports
and a proxy container connect from) and `private` (loopback plus 10/8, 172.16/12, 192.168/16 and fc00::/7) are allowed next
to plain addresses and ranges. If your proxy runs on another machine, add its address. Set your proxy to **replace**
`X-Forwarded-For` rather than add to it (Caddy and Tailscale do; for nginx see below), so a client cannot slip in a made-up
address. `X-Forwarded-Proto: https` from a
trusted proxy marks the session cookie Secure, and `X-Forwarded-Prefix` tells Sonomill the path when a proxy strips it.

## Browser scrobbling from another device

Songs played on YouTube in a browser are counted through the listener page: each listener's own page, under **You > Count what
you play on YouTube**, shows the address and token to paste into Web Scrobbler. A browser that opens the page can also send
its plays, so nothing more has to be published. See [BROWSER-LISTENS.md](BROWSER-LISTENS.md).

The receiver behind it can also be reached directly, for setups made before that. On the server itself its address is
`http://127.0.0.1:8766/`. A browser on another computer needs an address it can reach on port 8766:

- **Docker:** set `SONO_BIND_IP` in `.env` to the server's LAN or Tailscale IP, then run `docker compose up -d`. Docker
  publishes Navidrome, the listener page, and the receiver on that interface.
- **pipx:** set `tailscale_ip` in `dashboard/config.json` to the server's LAN or Tailscale IP. The receiver uses that address
  when it starts. `SONO_LISTEN_BIND` can override it for a one-off run.

In Web Scrobbler, choose **ListenBrainz > Use local instance**, set API URL to `http://<server-IP>:8766/`, and use the
listener's own token. Keep port 8766 on your private LAN or tailnet: do not forward it from your router to the public internet. For a
listener outside your LAN and tailnet, publish the receiver over HTTPS at `/listen/` instead: see
[BROWSER-LISTENS.md](BROWSER-LISTENS.md#publish-the-receiver-over-https-at-listen).

---

## 1. LAN only

Plain HTTP on your home network. Passwords cross the network unencrypted, so use it at home only, and **do not forward
these ports on your router**.

**Docker.** In `.env`:

```sh
SONO_BIND_IP=0.0.0.0          # or this computer's LAN address, e.g. 192.168.1.20, to skip other networks (VPNs, Docker)
SONO_PUBLIC_URL=http://192.168.1.20:4541/sonomill/
```

With no proxy in front you can also add `SONO_TRUSTED_PROXIES=none`: Docker Desktop (Windows, macOS) hands every LAN
connection to the container from its own network, so a device could otherwise claim another address and step around the
failed-sign-in limit. Then `docker compose up -d`. On phones: Navidrome is `http://192.168.1.20:4533` and the listener page is
`http://192.168.1.20:4541/sonomill/`. Give the computer a fixed address in your router (a DHCP reservation) so the links
keep working.

**pipx.** In `<home>/dashboard/config.json` set `"listener_web": {"host": "0.0.0.0", ...}`. Navidrome is installed on its
own: set `Address = "0.0.0.0"` in its `navidrome.toml` (or `ND_ADDRESS=0.0.0.0`). The firewall asks the first time on
Windows; allow **Private networks** only. On Linux with ufw: `sudo ufw allow from 192.168.0.0/16 to any port 4533,4541 proto tcp`.

## 2. Tailscale

Tailscale gives every device on your tailnet an HTTPS name such as `https://your-pc.your-tailnet.ts.net`, with no router
changes and no open ports. It also works when your internet provider uses CGNAT, where port forwarding cannot work.
**Serve** shares it with your own devices (and people you invite to the tailnet); **Funnel** puts it on the public
internet.

Keep the default `SONO_BIND_IP=127.0.0.1` (Docker) or `listener_web.host: 127.0.0.1` (pipx): Tailscale connects from the
computer itself. Install Tailscale on the computer and on each phone, sign in, then on the computer:

```sh
tailscale serve --bg 4533                                    # Navidrome at https://your-pc.your-tailnet.ts.net/
tailscale serve --bg --set-path /sonomill 4541               # the listener page at https://your-pc.your-tailnet.ts.net/sonomill/
tailscale serve status                                       # check
```

For **Funnel** use the same two commands with `tailscale funnel` instead of `tailscale serve`. Funnel must be allowed for the
computer in the tailnet policy (the command prints a link the first time) and only serves ports 443, 8443 and 10000.

Then set `SONO_PUBLIC_URL=https://your-pc.your-tailnet.ts.net/sonomill/` (pipx: `listener_web.public_url`). In each phone's
music app, the server is `https://your-pc.your-tailnet.ts.net`.

Tailscale passes requests on without the `/sonomill` part of the path; Sonomill notices `*.ts.net` names and still writes
its links with `/sonomill`, so nothing else is needed. With Docker, Tailscale's requests arrive through Docker's network,
which the default `SONO_TRUSTED_PROXIES=local` covers.

## 3. Your own domain with a reverse proxy

For `https://music.example.com`. You need a domain name pointing at your home's public address (a dynamic-DNS name works),
a reverse proxy on the computer, and two router rules.

1. **Check that you are not behind CGNAT.** If your router's WAN address differs from what
   [ifconfig.me](https://ifconfig.me) shows, or starts with `100.64` to `100.127`, port forwarding cannot reach you: use
   Tailscale Funnel instead.
2. **DNS.** An `A` record (and `AAAA` for IPv6) for `music.example.com` to your public address.
3. **Router.** Forward TCP **443** and **80** to this computer (80 is only for getting certificates and redirecting to
   HTTPS). Forward nothing else: never 4533, 4541, 8766 or 4540.
4. **Sonomill** keeps `SONO_BIND_IP=127.0.0.1`: only the proxy talks to it.
5. **The proxy**, one of these on the same computer.

### Caddy (gets and renews the certificate itself)

```caddyfile
music.example.com {
    @sonomill path /sonomill /sonomill/*
    handle @sonomill {
        reverse_proxy 127.0.0.1:4541
    }
    handle {
        reverse_proxy 127.0.0.1:4533        # Navidrome
    }
}
```

`handle` (not `handle_path`) keeps `/sonomill` in the path, which is what Sonomill expects. Caddy sends `X-Forwarded-For`
and `X-Forwarded-Proto` by itself.

### nginx (with certbot for the certificate)

```nginx
server {
    listen 80;
    server_name music.example.com;
    return 301 https://$host$request_uri;
}
server {
    listen 443 ssl;
    http2 on;
    server_name music.example.com;
    ssl_certificate     /etc/letsencrypt/live/music.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/music.example.com/privkey.pem;
    client_max_body_size 10m;

    proxy_set_header Host              $host;
    proxy_set_header X-Forwarded-For   $remote_addr;   # replace, don't append: a client can't slip in an address of its own
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;                       # audio streams start at once

    location = /sonomill { proxy_pass http://127.0.0.1:4541; }  # Sonomill adds the slash itself
    location /sonomill/  { proxy_pass http://127.0.0.1:4541; }  # no path after the port: /sonomill stays in the request
    location /           { proxy_pass http://127.0.0.1:4533; }  # Navidrome
}
```

Get the certificate with `sudo certbot --nginx -d music.example.com`.

### Variations

- **Sonomill on its own host name** (`https://sonomill.example.com/`): set `SONO_BASE_PATH=/` and proxy the whole host
  to `127.0.0.1:4541` (Caddy: `sonomill.example.com { reverse_proxy 127.0.0.1:4541 }`).
- **Navidrome under a path** (`https://music.example.com/navidrome`): set `SONO_ND_BASEURL=/navidrome` and proxy
  `/navidrome/*` to `127.0.0.1:4533` without stripping it. Sonomill's own calls to Navidrome follow the setting.
- **A proxy that strips the path** (Traefik `StripPrefix`, nginx `proxy_pass http://127.0.0.1:4541/;`): send
  `X-Forwarded-Prefix: /sonomill` so the Admin tab's links still work.
- **The proxy in Docker**: put it on Sonomill's network (`sonomill_default`) and point it at `dashboard:4541` and
  `navidrome:4533`; `local` already trusts it. **On another machine**: add its address to `SONO_TRUSTED_PROXIES` and set
  `SONO_BIND_IP` to the address it connects to.

Then set `SONO_PUBLIC_URL=https://music.example.com/sonomill/`. Phones use `https://music.example.com` as the server.

---

## Checking it

- `https://<your address>/sonomill/` shows the sign-in page, and signing in with a Navidrome login works.
- After a sign-in, `sonomill-home/digest/sonoweb.log` (pipx: `<home>/digest/sonoweb.log`) says `sign-in <name> from <address>`.
  Behind a proxy that address should be your phone's, not the proxy's; if it is the proxy's, add the proxy to
  `SONO_TRUSTED_PROXIES`.
- The Admin tab opens for a Navidrome admin and says "Only admins can open the admin dashboard" for everyone else.
- From outside your network, `http://<your public address>:4540` and `:4541` do **not** answer.

## Not behind CGNAT?

Most home connections still have their own public address. To check, press **Check my connection** (Settings >
Connections) or compare your router's WAN address with [ifconfig.me](https://ifconfig.me): when they match, and the address
is not between `100.64.x.x` and `100.127.x.x`, port forwarding works and you can use
[your own domain](#3-your-own-domain-with-a-reverse-proxy). No domain? A free dynamic DNS name (DuckDNS, No-IP, deSEC)
pointing at your address works the same way. Every song then goes straight to your server, so the fast song path below is
not needed. Tailscale and Funnel keep working too if you prefer no open ports.

## Fast song path (optional, Windows)

Tailscale Funnel carries everything through Tailscale's relays, which can be slow for audio. If this computer can also be
reached on a port from the internet (a normal public address with a forwarded port, or a carrier that maps a port through
CGNAT with PCP), the fast song path keeps the Funnel link for listeners but sends songs, downloads and covers to that port.
When the direct way fails a check, songs fall back to Funnel by themselves within a minute.

It needs Windows, the Caddy service in front of Navidrome, a host name pointing at your address, and a scheduled task
running `python publicpath.py --sync-flag` every minute. Settings > Connections > Fast song path has:

| Setting | config.json `fast_path` | Default | |
|---|---|---|---|
| On/off | `enabled` | on | off removes the song redirect within a minute; listeners change nothing |
| Public host name | `host` | empty = `duckdns.domain` in the Caddy folder | any dynamic DNS name, without `https://` or a port |
| Caddy folder | `caddy_dir` | `C:\caddy` | where the Caddyfile, certificates and flag files live |
| Caddy's port on this computer | `local_port` | 8443 | the internal port the router forwards to |

The outside port (which the carrier may change) and the live checks are in **Settings > Connections > Fast song path**.
Environment variables `SONO_FAST_ENABLED`, `SONO_FAST_HOST`, `SONO_FAST_CADDY_DIR` and `SONO_FAST_LOCAL_PORT` win over the file.

## Who can open the Admin tab

The Admin tab follows `admin_web.access` in `dashboard/config.json` (7 Dec 2026), also in Settings > Sign-in and security:

| Value | Admin tab opens from |
|---|---|
| `any` (default) | wherever the listener page is reachable: your own domain, LAN, Tailscale or Funnel |
| `tailnet` | Tailscale only: Tailscale Serve for your (untagged) tailnet devices, or a direct 100.x address. Public Funnel visitors get 403 even with the right password |
| `local` | this computer only |

`allow_ranges` adds addresses or ranges that may always open it, for example `["192.168.1.0/24"]` for a LAN, or a tagged
Tailscale device (tagged devices carry no Tailscale identity headers). If the page is public (Funnel or
your own domain), `tailnet` or `local` keeps the admin dashboard off the open internet. To keep the Admin tab reachable
there, ask admins for two-step sign-in: Settings > Sign-in and security > **Require it for admins** (`admin_web.require_two_step`) opens
it only for admins who have it on. Two-step sign-in asks for a code only when both the browser and the network are new for the account; set
"Remember where a two-step code worked for (days)" to 0 there for a code at every sign-in. Behind a reverse proxy, list it in
`listener_web.trusted_proxies`: without that every visitor has the proxy's address, so networks are never remembered, only browsers. The listener
page also never lets the scripts' service account sign in, and says so once its password is right (`listener_web.blocked_logins`, in Settings > Sign-in and security, adds more names).

