# Sonomill image (30 Nov 2026, packaging). One image for every Sonomill container: the scheduler, the dashboard and the listen
# receiver (docker-compose.yml). CPU only; the GPU work happens in the optional Ollama container (profile "gpu").
#   docker compose build        (or pull ghcr.io/1maginated/sonomill:latest, published by .github/workflows/images.yml)
# ffmpeg and ffprobe as static binaries (yt-dlp's audio extraction, cover crops). A separate program, never linked (GPL).
FROM mwader/static-ffmpeg:9.1 AS ffmpeg
# restic (BSD-2) and rclone (MIT) for backup.py, as their official static binaries. Separate programs, only called.
FROM restic/restic:0.20.0 AS restic
FROM rclone/rclone:1.76.1 AS rclone

FROM python:3.13-slim-bookworm
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
COPY --from=restic /usr/bin/restic /usr/local/bin/restic
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Dependencies first, so a code change does not reinstall them.
COPY requirements.txt /tmp/requirements.txt
# yt-dlp's YouTube scripts (default) and the program that runs them (deno), as in pyproject.toml
RUN pip install -r /tmp/requirements.txt "yt-dlp[default,deno]>=2026.8.19"

# The app as shipped (the payload). The entrypoint copies it into the home volume (/sonomill) on every start: an upgrade
# replaces the app's own files and never touches settings, data or logs (sonomill/home.py).
COPY . /opt/sonomill
# Which release or Beta this is, like 0.3.1-beta.50 (images.yml says it; the build has no .git folder to read it from).
ARG SONO_BUILD=""
# sed: a copy checked out with Windows line endings would otherwise fail to start (.gitattributes prevents it for git clones)
RUN pip install --no-deps /opt/sonomill \
 && sed -i 's/\r$//' /opt/sonomill/docker/entrypoint.sh \
 && chmod +x /opt/sonomill/docker/entrypoint.sh

ENV SONO_HOME=/sonomill \
    SONO_PAYLOAD=/opt/sonomill \
    SONO_SCHEDULER=builtin
VOLUME ["/sonomill"]
WORKDIR /sonomill
ENTRYPOINT ["/opt/sonomill/docker/entrypoint.sh"]
CMD ["scheduler"]
