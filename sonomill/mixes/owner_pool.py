r"""owner_pool.py (21 Nov 2026, multi-user slice 7, docs/MULTI_USER_PLAN.md 5.4): keep other listeners' songs out of the
owner's HAND-MADE smart playlists (Never Played, New Arrivals, Recently Loved, ...). They share one audio store, so without
this an owner list such as "Never Played" would fill with another user's songs.

    python -m sonomill.mixes.owner_pool            dry run: shows each change (nothing is written)
    python -m sonomill.mixes.owner_pool --apply    writes them, each with a FILE.bak-mu-<date> backup first
    python -m sonomill.mixes.owner_pool --undo     dry run of removing the pool clause again (add --apply to write)

The change wraps each list's rules: {"all": [<pool>, {<the list's own all/any>}]}, where <pool> = the file lives under
FULL PLAYLIST V2/, Discovery Trial/ or Sources/ (users.OWNER_FOLDERS; nested rules verified on a throwaway Navidrome 0.64.2). It needs
users.json "owner_pool_rule": true (the same switch daily-mixes.py uses for its generated [auto:daily-mixes] lists, which
this tool leaves alone). Only the owner's .nsp files in the library root are touched; never a music file.
"""
import argparse, json, sys, time
from pathlib import Path

import sonomill.mixes   # first: puts the app folder on the import path
import sonopaths
from sonomill.core import users
from sonomill.core.durable import replace_retry

AUTO_MARK = "[auto:daily-mixes]"


def is_pool(clause, pool):
    return isinstance(clause, dict) and json.dumps(clause, sort_keys=True) == json.dumps(pool, sort_keys=True)


def pool_like(clause):
    """True for a pool clause this tool wrote earlier, maybe for fewer folders: {"any": [{"startsWith": {"filepath": ...}}, ...]}
    (30 Nov 2026: OWNER_FOLDERS gained "Sources/", so an older two-folder pool is replaced, never wrapped a second time)."""
    if not (isinstance(clause, dict) and set(clause) == {"any"} and isinstance(clause["any"], list) and clause["any"]):
        return False
    return all(isinstance(c, dict) and set(c) == {"startsWith"} and isinstance(c["startsWith"], dict)
               and set(c["startsWith"]) == {"filepath"} for c in clause["any"])


def wrapped(obj, pool):
    """(new obj, changed). Idempotent: a list whose first 'all' clause is already the pool is left as it is; an older pool
    clause in that place is replaced by the current one."""
    if isinstance(obj.get("all"), list) and obj["all"] and is_pool(obj["all"][0], pool):
        return obj, False
    if isinstance(obj.get("all"), list) and obj["all"] and pool_like(obj["all"][0]):
        new = dict(obj)
        new["all"] = [pool] + list(obj["all"][1:])
        return new, True
    inner = {k: obj[k] for k in ("all", "any") if k in obj}
    new = {k: v for k, v in obj.items() if k not in ("all", "any")}
    new["all"] = [pool, inner] if inner else [pool]
    return new, True


def unwrapped(obj, pool):
    a = obj.get("all")
    if not (isinstance(a, list) and a and (is_pool(a[0], pool) or pool_like(a[0]))):
        return obj, False
    new = {k: v for k, v in obj.items() if k != "all"}
    if len(a) == 2 and isinstance(a[1], dict) and set(a[1]) <= {"all", "any"}:
        new.update(a[1])
    elif len(a) > 1:
        new["all"] = a[1:]
    return new, True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--undo", action="store_true")
    a = ap.parse_args(argv)
    pool = users.owner_pool_rule()
    if pool is None:
        # show what WOULD happen, so the owner can review it before turning the switch on
        pool = {"any": [{"startsWith": {"filepath": f}} for f in users.OWNER_FOLDERS]}
        if a.apply:
            print("STOP: users.json has no \"owner_pool_rule\": true; dry run only"); a.apply = False
    tag = time.strftime("mu-%Y%m%d")
    changed = 0
    for p in sorted(sonopaths.LIB.glob("*.nsp")):
        text = p.read_text(encoding="utf-8-sig")
        if AUTO_MARK in text:
            continue                                   # daily-mixes.py owns these and adds the pool itself
        try:
            obj = json.loads(text)
        except ValueError:
            print("  skip (not JSON): %s" % p.name); continue
        new, ch = (unwrapped if a.undo else wrapped)(obj, pool)
        if not ch:
            continue
        changed += 1
        print("  %s %s\n      before: %s\n      after:  %s" % ("WRITE" if a.apply else "would change", p.name,
              json.dumps({k: obj[k] for k in ("all", "any") if k in obj}), json.dumps({k: new[k] for k in ("all", "any") if k in new})))
        if a.apply:
            b = p.with_name(p.name + ".bak-" + tag)
            if not b.exists():
                b.write_text(text, encoding="utf-8")
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            replace_retry(tmp, p)
    print("%d hand-made smart list(s) %s" % (changed, "changed" if a.apply else "would change (dry run)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
