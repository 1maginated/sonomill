"""Artist name matching for artist-tagger.py: are two spellings the same artist?

fold() lowercases, strips accents and punctuation, so "Fousheé" and "foushee" compare equal. same() also accepts one
name inside the other ("Daft Punk" in "Daft Punk & Pharrell") and the aliases listed in artist-aliases.tsv in the
Sonomill folder (rows: alias <TAB> name <TAB> other name), for spellings that folding cannot join (Катя Лель = Katya Lel).
"""
import re
import sys
import unicodedata
from pathlib import Path

import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths

ALIASES_TSV = Path(sonopaths.NAV) / "artist-aliases.tsv"


def fold(s):
    s = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", s)


def load_aliases(path=ALIASES_TSV):
    """folded name -> set of folded names it is the same artist as."""
    al = {}
    path = Path(path)
    if path.is_file():
        for ln in path.read_text(encoding="utf-8-sig").splitlines()[1:]:
            c = ln.split("\t")
            if len(c) >= 3 and c[0] == "alias":
                for a, b in ((c[1], c[2]), (c[2], c[1])):
                    al.setdefault(fold(a), set()).add(fold(b))
    return al


ALIASES = load_aliases()


def names_of(name):
    return {fold(name)} | ALIASES.get(fold(name), set())


def same(a, b):
    fa, fb = fold(a), fold(b)
    return bool(fa and fb) and (fa == fb or fa in fb or fb in fa or bool(names_of(a) & names_of(b)))
