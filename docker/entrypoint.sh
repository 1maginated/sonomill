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
    # without this container's settings: with them the tests take the folder for somebody's server and stop (tests/_own_copy.py)
    for v in $(env | sed -n 's/^\(SONO_[A-Z_]*\)=.*/\1/p'); do unset "$v"; done
    cd /opt/sonomill
    exec python -m unittest discover -s tests "$@"
    ;;
esac

# The home volume must be writable by the user the container runs as (PUID/PGID in .env).
mkdir -p "$HOME_DIR" 2>/dev/null || true
if ! ( : > "$HOME_DIR/.write-test" ) 2>/dev/null; then
  owner="$(stat -c %u:%g "$HOME_DIR" 2>/dev/null || echo unknown)"
  echo "Sonomill cannot write to its home folder ($HOME_DIR) as user $(id -u):$(id -g); the folder belongs to $owner." >&2
  if [ "${owner%%:*}" = "0" ] && [ -z "$(find "$HOME_DIR" -type f 2>/dev/null | head -n 1)" ]; then
    # 9 Dec 2026 (G3a): an empty root-owned home is a folder Docker created; init-folders normally hands it over first.
    echo "Docker created this folder as root. Start everything with 'docker compose up -d' (its init-folders step fixes" >&2
    echo "this), or once:  sudo chown -R $(id -u):$(id -g) <SONO_HOME_DIR> <SONO_MUSIC_DIR> <SONO_BACKUP_DIR>" >&2
  elif [ "${owner%%:*}" = "0" ]; then
    # BUG-04 (7 Dec 2026): installs made before 4 Dec 2026 ran as root, so their folders belong to root.
    echo "This install was made by an older Sonomill that ran as root. Either give the folders to the new user once:" >&2
    echo "  sudo chown -R $(id -u):$(id -g) <SONO_HOME_DIR> <SONO_MUSIC_DIR> <SONO_BACKUP_DIR>" >&2
    echo "or keep running as root: set PUID=0 and PGID=0 in .env." >&2
  else
    echo "Fix it on the host:  sudo chown -R $(id -u):$(id -g) <your SONO_HOME_DIR folder>" >&2
    echo "or set PUID/PGID in .env to the folder's owner ($owner)." >&2
  fi
  exit 1
fi
rm -f "$HOME_DIR/.write-test"
# The scheduler also writes music and backups: warn early instead of failing on the first download at night.
if [ "$1" = "scheduler" ]; then
  for d in "${SONO_MUSIC:-/music}" "${SONO_BACKUP_DIR:-/backups}"; do
    if [ -d "$d" ] && ! ( : > "$d/.write-test" ) 2>/dev/null; then
      echo "WARNING: $d is not writable as user $(id -u):$(id -g) (owner $(stat -c %u:%g "$d" 2>/dev/null)); see PUID/PGID in .env." >&2
    else
      rm -f "$d/.write-test" 2>/dev/null
    fi
  done
fi

# Install or upgrade the app files in the home volume (locked, so three containers starting together take turns).
python -m sonomill.cli setup --home "$HOME_DIR" --quiet

# BUG-05 (7 Dec 2026): YouTube breaks old yt-dlp versions, and a rebuilt image reuses its cached pip layer. The scheduler
# (the only container that downloads) keeps a current yt-dlp in the home volume, which the non-root user can write, and
# puts it first on PATH, with the YouTube scripts of the same day and deno, which runs them. --no-deps: this folder goes ahead of
# the image's packages, so nothing else may be in it. SONO_YTDLP_UPDATE=0 keeps the image's version. Offline or failed: the image's version is used.
TOOLS="$HOME_DIR/.tools/yt-dlp"
if [ "$1" = "scheduler" ] && [ "${SONO_YTDLP_UPDATE:-1}" = "1" ]; then
  if timeout 180 python -m pip install -q --disable-pip-version-check --no-warn-script-location --upgrade \
       --no-deps --target "$TOOLS.new" yt-dlp yt-dlp-ejs deno >/dev/null 2>&1 && PYTHONPATH="$TOOLS.new" python -m yt_dlp --version >/dev/null 2>&1; then
    rm -rf "$TOOLS.old"; [ -d "$TOOLS" ] && mv "$TOOLS" "$TOOLS.old"; mv "$TOOLS.new" "$TOOLS"; rm -rf "$TOOLS.old"
  else
    rm -rf "$TOOLS.new"
    echo "yt-dlp update skipped (offline?); using the last good copy or the image's version"
  fi
fi
if [ -x "$TOOLS/bin/yt-dlp" ]; then
  export PATH="$TOOLS/bin:$PATH" PYTHONPATH="$TOOLS${PYTHONPATH:+:$PYTHONPATH}"
fi
echo "yt-dlp $(yt-dlp --version 2>/dev/null || echo missing)"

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
