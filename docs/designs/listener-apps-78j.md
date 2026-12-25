# Your music apps, on the listener page (roadmap 78j)

Read this before changing `sonoweb/appsweb.py` or `sonoweb/static/apps.js`. Written 25 Dec 2026, against the source of
Navidrome 0.65.0 and 0.66.0.

**Why.** A person should never have to open Navidrome's own website. After 78i an admin no longer does for other people, but
three things belong to the person alone, because Navidrome lets nobody else do them: a password for one app, approving a
Quick Connect code, and connecting ListenBrainz or Last.fm.

## What it shows

One card on You, in front of Password, closed until the password is typed:

| Part | What | Left out, and why |
| --- | --- | --- |
| Apps that play as you | Name, device, when last used, and a limit on sound quality to save mobile data | The sound format, real file paths and IP addresses: few people need them, and an admin has the format on the person's card |
| A password for one app | Made here, shown once, removable | Changing a key: remove it and make another |
| Sign in with a code | Quick Connect for apps made for Jellyfin, only while the server allows them. It names the app and the device before letting it in | Switching Jellyfin apps on: that's a server setting (78m) |
| Send your plays on | ListenBrainz with a token, Last.fm through its own page | Last.fm stays hidden without the server's Last.fm key, and either one while it is off in Navidrome |

Only an app with a password of its own can be removed. One that uses the person's own password would be back at its next song,
so a Remove button there would promise something it doesn't do. The card says to change the password instead.

## Navidrome's sign-in

These calls need the sign-in of Navidrome's website (a JWT), which the listener page throws away after signing in. So the card
asks for the password again. Asking at every click would trip Navidrome's own limit of about five sign-ins in 20 seconds, so the
JWT is kept for 10 minutes: in memory only, sealed with the session cookie like the Subsonic pair, never saved, logged or sent
to the browser. Wrong passwords share their limit with the Password card.

An admin's JWT can do anything in Navidrome. The page still gains no admin rights: no address or account comes from the browser,
every call is one of the fixed ones in `appsweb.py`, and an app is looked up among the signed-in person's own before it is
changed. The tests try both with an admin.

There is no switch to turn the card off. Navidrome's website offers the same to every account, so it would protect nothing.

## Last.fm

Last.fm sends the browser back to an address with its answer. Navidrome uses its own address for that, which fails where people
only reach the listener page. Here it comes back to `/api/lastfm/done` on the listener page, which passes it to Navidrome. That
address needs no sign-in, because the browser comes from another site without the cookie. What it trusts is Navidrome's own signed
link: made for the person who pressed Connect, good for five minutes, and checked by Navidrome.

## App passwords don't fit every app

Navidrome keeps only a hash of the key. It works as an API key, or in the password field of an app that sends the password as it
is. An app that sends a salted hash of the password (the usual Subsonic way) can't use it, and the card says what to look for.

## Checked on a real Navidrome

On 25 Dec 2026 with the official 0.65.0 release and made-up accounts, through the listener page's own server:

- Each person sees only their own apps, an admin too, and an admin's request for somebody else's app is refused.
- A limit of 64 kbps took a 40-second song from 1.6 MB to 0.45 MB.
- An app password works as an API key and as a plain password for its own username, and stops at once when it is removed. A
  salted hash of it is refused, as described above.
- A Quick Connect code let the waiting app in once. After a password change that app was signed out, so the card's advice holds.
- A play reached a stand-in for ListenBrainz after connecting. The Last.fm link was accepted by Navidrome.
- With Jellyfin apps off and no Last.fm key, both parts are gone from the card.

Still to try **[PC]**: Last.fm and ListenBrainz with a real account, and which music apps take an app password.
