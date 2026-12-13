# Security policy

Sonomill runs on your own computer and holds logins for Navidrome and the services you connect, so security reports
matter.

## Reporting a problem

Please don't open a public issue for a security problem. Use GitHub's private reporting instead: the repository's
**Security** tab, then **Report a vulnerability**. Include what an attacker could do, how to reproduce it, and the
Sonomill version or commit.

You'll get an answer as soon as the author can; this is a spare-time project, so allow a few days. Fixes land on `main`
and are noted in the release notes.

## Supported versions

Only the latest commit on `main` gets security fixes.

## What is in scope

- The dashboard (:4540), the listener page (:4541) and the listen receiver (:8766)
- How Sonomill stores logins, tokens and cookies
- Anything that could let one listener see or change another listener's music, plays or requests
- Anything that writes outside Sonomill's own folders

Out of scope: problems in Navidrome, yt-dlp, AudioMuse-AI or other tools Sonomill runs (report those to their projects),
and setups that expose the ports to the internet without HTTPS or a private network such as Tailscale.

## By design

- **Every admin is an owner.** A Navidrome admin who signs in to the Admin tab can change every Sonomill setting,
  including who may sign in and the yt-dlp cookies, the same as the owner on the server PC. There are no permission
  tiers. Changes to those guard settings from anywhere but the server PC send the owner an alert (ntfy or webhook), and
  every configuration save is logged with the names of the keys that changed. Keep the admin list short and give admins
  strong passwords. Reports that an admin can change a setting are not vulnerabilities; reports that someone who is not
  an admin can are.
