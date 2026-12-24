"""Is there sound data of this library's songs? (23 Dec 2026)

The sound vectors (sonomill/audio/embed_songs.py, CLAP and MERT) are what "songs that sound alike" needs: the Radio mix, the
brain's lists, Sonomill's picks in Instant Mix, and activity tags that find more songs. Since 24 Dec 2026 every install can make them
(sonomill/audio/sound_data.py, roadmap 85), once it is switched on; until they are there the pages say so here instead of
promising something that never comes. Standard library only: the dashboard reads this on every page load.
"""
from pathlib import Path

FILES = ("full-clap_general.npz", "full-mert95m.npz")
WHY = "Needs sound data of your songs. Switch it on in Settings > AI and Worker."      # the one sentence every page adds
SOON = "Needs sound data of your songs. It is switched on, and Sonomill is making it."


def have() -> bool:
    """True when at least one file of vectors is there (and when that can't be read, so nothing working is called missing)."""
    try:
        import sonopaths
        cache = Path(sonopaths.AI) / "embed-cache"
        return any((cache / f).is_file() for f in FILES)
    except Exception:
        return True


def why() -> str:
    """The sentence to show next to a feature that needs sound data, or "" when there is some."""
    if have():
        return ""
    try:
        from sonomill.ops import scheduler
        return SOON if scheduler.extra_on("sound_data") else WHY
    except Exception:
        return WHY
