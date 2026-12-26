- Settings > Schedule: "Next run" is in the server's time, like the rest of the page. It was moved into your browser's time zone, so a
  job set for 03:30 could say 11:30 PM.
- Docker and Linux: System > Machines no longer asks for a Windows PowerShell command, and an install without Tailscale says so in
  words instead of "could not read tailscale funnel status (FileNotFoundError)".
- A new Docker install no longer says "the Sonomill scheduler has no status file (not running?)" in red for its first five minutes, and
  System > Jobs counts jobs that haven't run yet apart from failed ones.
