r"""kept.py (2 Jan 2027, roadmap 25b, SEC-14): the sound models of Hugging Face stay the version this computer already has.

from_pretrained("m-a-p/MERT-v1-95M") asks Hugging Face for the newest version each time, and MERT runs its maker's own code
(trust_remote_code). So a change by somebody else, or by whoever got into their account, would have run here the next night without a word,
and new vectors would no longer have matched the old ones. Hugging Face's cache writes down which version it holds
(models--<maker>--<name>/refs/main): naming that one keeps it, and files that are missing come from the same version.

    python -m sonomill.audio.kept            which versions are here
To take a newer version on purpose, delete the model's folder in the cache and make all vectors again (embed_songs --force).
"""
import os
import re
import sys
from pathlib import Path

MODELS = ("laion/clap-htsat-unfused", "m-a-p/MERT-v1-95M")


def cache():
    """The folder Hugging Face's own library uses."""
    try:
        from huggingface_hub.constants import HF_HUB_CACHE
        return Path(HF_HUB_CACHE)
    except ImportError:
        home = os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface"
        return Path(os.environ.get("HF_HUB_CACHE") or Path(home) / "hub")


def version(mid, where=None):
    """The version of `mid` in the cache (its commit), or None when it was never downloaded."""
    try:
        v = ((Path(where) if where else cache()) / ("models--" + mid.replace("/", "--")) / "refs" / "main").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return None
    return v if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", v) else None


def load(kind, mid, **kw):
    """kind.from_pretrained(mid), in the version that is here. The first time there is none, and the newest is downloaded.
    Asked anew for each part of a model, so the parts that follow a first download are of that same version."""
    v = version(mid)
    return kind.from_pretrained(mid, **(dict(kw, revision=v) if v else kw))


if __name__ == "__main__":
    for m in MODELS:
        print("%-28s %s" % (m, version(m) or "not here"))
    sys.exit(0)
