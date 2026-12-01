"""Sonomill listener web (30 Nov 2026): the page every listener signs in to with their Navidrome login.

v1 holds first-login onboarding (genres, artists, keep-or-skip previews, an instant Starter Mix) and song search with
requests ("On this server" first, then "Get it" from YouTube Music and SoundCloud). Design:
reports/New user onboarding and song search.md. Run it with  python -m sonoweb.server  (see sonoweb/README.md).

Modules: settings (switches and limits), ndclient (Navidrome sign-in and Subsonic calls), catalog (what the server holds),
onboarding, songsearch, reqqueue (the request queue, quotas and worker), grow (nightly "growing your library"), server.
Standard library only, except ytmusicapi (MIT, optional: search falls back to yt-dlp) and the repo's own modules.
"""
