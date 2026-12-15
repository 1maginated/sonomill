r"""sonomill/lyrics/similarity.py, was lyrics_signal.py - lyrics as one more similarity signal next to the CLAP+MERT sound vectors (roadmap 16, 9 Dec 2026).

recommend.py (and through it brain.py and the Daily mixes) blends a song's "sounds like what you played" affinity with a
"its words are about what you played" affinity:  (1 - w) * sound + w * lyrics, only for songs that have lyrics vectors AND
when at least one recent seed has them. Songs without lyrics (instrumentals) keep their sound affinity unchanged, so they are
never penalised for having no words. w is Settings > Lyrics "weight" (0 until measured, see lyrics-eval.py) and only counts
while the "lyrics_similarity" switch is on.
"""
from pathlib import Path

import numpy as np

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)


def cache_path():
    import sonopaths
    return Path(sonopaths.AI) / "embed-cache" / "full-lyrics.npz"


def load(path=None):
    """-> ({song id: row}, centred unit-length matrix) from lyrics-embed.py's cache; ({}, empty) when there is none."""
    try:
        with np.load(path or cache_path(), allow_pickle=False) as z:     # closed at once: lyrics-embed replaces it
            ids, X = z["ids"].tolist(), np.asarray(z["vecs"], dtype=np.float32)
    except (OSError, ValueError, KeyError):
        return {}, np.zeros((0, 0), dtype=np.float32)
    if not ids or X.ndim != 2:
        return {}, np.zeros((0, 0), dtype=np.float32)
    X = X - X.mean(0)
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
    return {sid: k for k, sid in enumerate(ids)}, X


def affinity(seeds, index, matrix):
    """{song id: 0..1} lyric closeness to the weighted seeds [(song id, strength)]; {} when no seed has lyrics."""
    have = [(index[sid], float(w)) for sid, w in seeds if sid in index and w > 0]
    if not have:
        return {}
    rows = np.array([k for k, _w in have])
    w = np.array([w for _k, w in have], dtype=np.float32)
    w /= w.sum()
    scores = matrix @ (matrix[rows].T @ w)
    return {sid: float(min(1.0, max(0.0, (scores[k] + 1.0) / 2.0))) for sid, k in index.items()}


def blend(sound, lyric, weight):
    """Sound affinity blended with lyric affinity where a song has one; other songs are returned unchanged."""
    weight = float(weight or 0.0)
    if weight <= 0 or not lyric:
        return dict(sound)
    return {sid: (1.0 - weight) * a + weight * lyric[sid] if sid in lyric else a for sid, a in sound.items()}


def weight_in_force():
    """Settings > Lyrics weight while the lyrics similarity switch is on, else 0."""
    try:
        from sonomill.lyrics import settings as lyrics_settings
        s = lyrics_settings.load()
        return float(s["weight"]) if s["similarity_on"] else 0.0
    except Exception:
        return 0.0


def apply(sound_affinity, seeds):
    """recommend.py's hook: the blended affinity (exactly the sound affinity when the weight is 0 or there are no vectors)."""
    w = weight_in_force()
    if w <= 0:
        return sound_affinity, {"used": False, "weight": 0.0}
    index, matrix = load()
    lyric = affinity(seeds, index, matrix)
    return blend(sound_affinity, lyric, w), {"used": bool(lyric), "weight": w, "songs": len(index)}
