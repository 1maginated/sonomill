#!/bin/sh
# Sonomill container entrypoint (30 Nov 2026, packaging).
#   scheduler   timed jobs (playlist sync, nightly digest, weekly discovery ...); the services run as their own containers
#   dashboard   the listener page on :4541 and, on 127.0.0.1 inside the container only, the dashboard (:4540) that its
#               Admin tab forwards to (so the dashboard is never reachable without a Navidrome admin login)
#   receiver    the listen receiver on :8766 (Web Scrobbler, Navidrome plugin events)
#   test        the test suite against the shipped files
#   anything else runs as a command inside the home folder (e.g. "python users.py")
set -e
HOME_DIR="${SONO_HOME:-/sonomill}"
case "$1" in
  test)
    shift
    cd /opt/sonomill
    exec python -m unittest discover -s tests "$@"
    ;;
esac

# The home volume must be writable by the user the container runs as (PUID/PGID in .env).
mkdir -p "$HOME_DIR" 2>/dev/null || true
if ! ( : > "$HOME_DIR/.write-test" ) 2>/dev/null; then
  echo "Sonomill cannot write to its home folder ($HOME_DIR) as user $(id -u):$(id -g)." >&2
  echo "Fix it on the host:  sudo chown -R $(id -u):$(id -g) <your SONO_HOME_DIR folder>" >&2
  echo "or set PUID/PGID in .env to the folder's owner." >&2
  exit 1
fi
rm -f "$HOME_DIR/.write-test"

# Install or upgrade the app files in the home volume (locked, so three containers starting together take turns).
python -m sonomill.cli setup --home "$HOME_DIR" --quiet

# YouTube breaks old yt-dlp versions: the scheduler (the only container that downloads) updates it on start unless
# SONO_YTDLP_UPDATE=0. A failed update keeps the version in the image.
if [ "$1" = "scheduler" ] && [ "${SONO_YTDLP_UPDATE:-1}" = "1" ]; then
  timeout 120 pip install -q --upgrade yt-dlp >/dev/null 2>&1 && echo "yt-dlp $(yt-dlp --version 2>/dev/null)" \
    || echo "yt-dlp update skipped (offline, or no rights to update the image as this user); using $(yt-dlp --version 2>/dev/null)"
fi

cd "$HOME_DIR"
case "$1" in
  scheduler) exec python scheduler.py run --skip-services dashboard,listen-receiver,listener-page ;;
  dashboard)
    # The listener page in the background, restarted after a crash; exit 3 = switched off (listener_web.enabled), so stop.
    (
      while true; do
        SONO_WEB_HOST="${SONO_WEB_HOST:-0.0.0.0}" python sonoweb/server.py && break
        [ $? -eq 3 ] && break
        sleep 10
      done
    ) &
    exec python dashboard/server.py ;;
  receiver)  exec python listen_receiver.py --bind 0.0.0.0 ;;
  *)         exec "$@" ;;
esac
