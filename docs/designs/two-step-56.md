# Two-step sign-in (roadmap 56)

21 Dec 2026. Roadmap 56: "an optional second step at sign-in for admin and listener accounts. Done when an admin can turn
it on for their own account."

## What others do

- **Jellyfin** has no second step of its own (a plugin adds TOTP); **Plex** offers an authenticator app code with
  recovery codes; **Nextcloud**, **Gitea** and **Home Assistant** all use TOTP from an authenticator app, with one-time
  recovery codes, and turn it on only after a code from the app is typed back.
- **Navidrome** has none, and Subsonic apps sign in with the password (or a token made from it), so a second step can't
  cover the music apps. Sonomill's own page is what it can protect, and that page holds the Admin tab.

So: TOTP (RFC 6238: SHA-1, 6 digits, 30 seconds, one step either side), the standard every authenticator app reads, plus
ten one-time recovery codes. Passkeys (WebAuthn) were left for later: they need HTTPS on a fixed host name, and many
owners reach the page by a Tailscale address or plain HTTP on their own network.

## How it works

- You page > Two-step sign-in > Turn on: the server makes a key, the page draws its QR code in the browser (qrcode.js,
  MIT, vendored unmodified) and shows the key as text and as an otpauth link for a phone. Typing a code from the app
  turns it on and shows the recovery codes once.
- Sign-in: a right password for such an account answers with a ticket, not a cookie. The page asks for the code; a
  ticket works once, from the address that got it, for five minutes and five codes, and wrong codes also count on the
  address's sign-in limit. A code is never accepted twice. A recovery code works once.
- Turning it off, or new recovery codes, need a current code or a recovery code, so a session left open on a shared
  computer can't remove the second step.
- Lost phone and lost codes: the admin runs `python -m sonoweb.twostep off USERNAME` on the server.
- Storage: `two-step.secrets.json` in Sonomill's home folder (not the digest folder, which some owners sync elsewhere),
  mode 0600, each key sealed with `two-step.key`; recovery codes kept only as salted hashes. Both files are gitignored and
  in the encrypted backup.

## When its files can't be read (31 Dec 2026)

- No `two-step.secrets.json` means nobody has turned it on. A file that is there and is damaged or refused by the system never
  means "off": signing in on the listener page stops for everybody, because nobody can tell who needs a code, and
  nothing is written over the file. Whoever is signed in stays signed in. Before, the password alone signed in.
- `two-step.key` is only made while nobody has two-step sign-in on. When it is missing, too short or refused, app codes stop
  working and recovery codes still do.
- The dashboard's own address on the server needs no sign-in, so Settings > Sign-in and security says there which file it is
  and what to do: both files back from the same backup, or, without one, `python -m sonoweb.twostep reset` on the server. That
  turns two-step sign-in off for everybody, asks first (`--yes` does it), keeps the damaged files under another name, and refuses
  when the files are fine or only locked.

## For the server (22 Dec 2026)

- Listeners > Access > Two-step sign-in (`dashboard/panels/two_step.py`): every account with whether it has two-step on,
  since when and how many recovery codes are left. **Lost phone** turns it off for one account, after asking; an admin
  on the listener page can't do that for their own account, where it needs a code. The owner gets an alert.
- **Require it for admins** (`admin_web.require_two_step`, off by default): the Admin tab, and everything on the listener
  page that needs an admin, opens only for admins who have it on. Nobody is locked out: they still sign in with their
  password, the Admin tab sends them to the card under You that turns it on, and then it opens. The dashboard's own
  address on the server (port 4540) isn't behind that sign-in, so the switch can always be turned off there.

## A code only somewhere new (26 Dec 2026)

The owner: "The requirement for ur 2nd factor google auth code shouldnt be there all the time, its annoying, it should be if
you try and log in from a strange ip address", and, asked whether to go by address alone, "IP address and browser".
Before, every sign-in of an account with two-step on needed a code. `sonoweb/places.py`:

- **No code** when the network or the browser is familiar for that account. A strange browser on a strange network is always
  asked. An address alone would ask at every sign-in on mobile data, where it keeps changing.
- **How a place becomes familiar**: the right password, then a code from the app, with "Don't ask for a code here next time"
  ticked (it is by default; the page says to untick it on a shared computer or public Wi-Fi). Both the network and
  the browser are remembered. A sign-in that a familiar browser let through doesn't vouch for the network it came from, or the
  other way round. A recovery code signs in once and remembers nothing.
- **For how long**: until nobody signed in from it for `listener_web.two_step_days` days (30; 0 to 365). 0 asks at every
  sign-in, as before, and forgets every place.
- **The network** is the public address (IPv6 by its /64) or a Tailscale device's own address, read the way the sign-in limit
  reads it. An address that may belong to more than one visitor never counts: the proxy itself, a proxy missing from
  `trusted_proxies`, two proxies in a row (Cloudflare before nginx), a published container port, a home network address (a
  router can put its own there). Then only the browser is remembered.
- **The browser** holds a random secret in an HttpOnly, SameSite=Strict cookie, one per account, new at every code, so a
  cookie planted beforehand is worth nothing.
- **What makes every place strange again**: a new password, set anywhere (the hashes are made with the password, through
  PBKDF2, so this needs no message from Navidrome or the dashboard), a password reset, turning two-step off or on again, Lost phone, and
  **Ask everywhere again** under You, which needs no code.
- **Still always a code**: turning two-step off and making new recovery codes.
- **A wrong password** gets the same answer everywhere; places are looked up only after the right one. A store that can't be
  read means a code.
- **Storage**: `two-step-places.secrets.json` in Sonomill's home folder, keyed hashes and dates only, mode 0600, not in the backup,
  at most 20 places per account.

What it gives up: somebody with the password and on the same network as a remembered sign-in (the same home, or a campus or
office behind one address) isn't asked for a code. That is the trade the owner asked for; the tick box, the button and the 0 setting
are there for anyone who wants less of it.

## Later

- Passkeys once the page has a fixed HTTPS name (the Funnel setup).
