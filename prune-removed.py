r"""prune-removed.py - take songs out of the library that were removed from the YouTube playlist.

Default is a DRY RUN: it only writes D:\Music\prune-plan.tsv and prints what it would do.
  python D:\Music\prune-removed.py            dry run
  python D:\Music\prune-removed.py --apply    move the songs (nothing is deleted)

What counts as "still wanted": every id in the main playlist (including [Private video] and
[Deleted video] placeholders, because those were NOT removed by you) plus every id in the Gym playlist.
Anything else in D:\Music\library\FULL PLAYLIST V2 is a removal candidate.

What --apply does, per song:
  1. moves <id>.mp3 and every sidecar <id>.* (lyrics etc.) to D:\Music\removed\<run>\  (restorable)
  2. removes the id from archive.txt so re-adding the song later downloads it again
  3. appends a line to D:\Music\removed\removed.jsonl
After the run it rebuilds FULL PLAYLIST V2.m3u8 (playlist.ps1). Navidrome drops the songs on its next
2-minute scan. Genre / embedding / artist caches keep a harmless orphan row for each song.

Safety stops (nothing moves, exit code 2): playlist read under 50 ids, main read under 95% of the last
accepted read, or more candidates than --max (default: the larger of 10 and 2% of the library).

Multi-user slice 5 (21 Nov 2026, docs/MULTI_USER_PLAN.md 5.3 in the C: project): a file is a candidate only when NO
user still references it. Keep = the owner's two live reads above + every other user's accepted source membership +
every user's Discovery songs that are planned, on trial or kept (sources.py refs, in the C: project). Judged keeps live
in FULL PLAYLIST V2 without being in a playlist, so before this they would have been listed. Extra stops: another user's source has no
accepted read in the last 24 h, or the reference data cannot be loaded (fail closed).
"""
import os as _os, sys as _sys
def _sono_home():
    """release prep 30 Nov 2026: the project folder is SONO_NAV, else this folder when sonopaths.py is here (the published
    layout), else the path in sonomill-home.txt next to this script (the original server keeps these in its music folder)."""
    here = _os.path.dirname(_os.path.abspath(__file__))
    h = _os.environ.get("SONO_NAV")
    if not h and _os.path.exists(_os.path.join(here, "sonopaths.py")):
        h = here
    if not h:
        try:
            with open(_os.path.join(here, "sonomill-home.txt"), encoding="utf-8") as f:
                h = f.readline().strip()
        except OSError:
            pass
    return h or here
if _sono_home() not in _sys.path:
    _sys.path.append(_sono_home())
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, datetime, json, os, shutil, subprocess, sys

MUSIC = str(_sp.MUSIC)
NAV = str(_sp.NAV)      # sources.py and users.py live here (multi-user slice 5)
LIB = str(_sp.MAIN_DIR)
STORE = os.path.join(MUSIC, 'library', '_store')     # songs only other listeners hold (multi-user)
ARCHIVE = os.path.join(MUSIC, 'archive.txt')
SNAP = os.path.join(MUSIC, 'playlist-ids.txt')       # last accepted main-playlist read
PLAN = os.path.join(MUSIC, 'prune-plan.tsv')
REMOVED = os.path.join(MUSIC, 'removed')
MAIN = 'https://www.youtube.com/playlist?list=PLAYLIST_ID'
GYM = 'https://www.youtube.com/playlist?list=PLAYLIST_ID'


def read_playlist(url):
    r = subprocess.run(['yt-dlp', *_sp.ytdlp_cookie_args(), '--flat-playlist',
                        '--print', '%(id)s|%(title)s', url],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    ids = []
    for line in r.stdout.splitlines():
        i = line.split('|', 1)[0].strip()
        if len(i) == 11:
            ids.append(i)
    return ids


def tag_title(path):
    try:
        from mutagen.easyid3 import EasyID3
        t = EasyID3(path)
        return ((t.get('artist') or [''])[0] + ' - ' + (t.get('title') or t.get('album') or [''])[0]).strip(' -')
    except Exception:
        return ''


def by_role():
    """False where every playlist of the owner's goes by its accepted reads (sources.py by_role, 22 Dec 2026, roadmap 73): then
    nothing is read live here, and the stale check below stops the run unless each playlist was read in the last day."""
    try:
        if NAV not in sys.path:
            sys.path.insert(0, NAV)
        import sources
        return bool(sources.by_role())
    except Exception:
        return True


def owner_roles():
    """Which of main and Gym are still listed for the owner (sources.py owner_sync_roles); both when it cannot be read."""
    try:
        if NAV not in sys.path:
            sys.path.insert(0, NAV)
        import sources
        return list(sources.owner_sync_roles())
    except Exception as e:
        print(f'note: could not read the owner playlists from users.json ({type(e).__name__}); reading main and Gym as before.')
        return ['main', 'gym']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--max', type=int, default=0)
    a = ap.parse_args()

    # 30 Nov 2026: a main or Gym playlist removed in Sonomill (sources.py owner-roles) is not read and protects nothing, so the
    # songs only it held become candidates here. Nothing moves without --apply, and the cap below still stops a big run.
    roles = owner_roles()
    for r in ('main', 'gym') if by_role() else ():
        if r not in roles:
            print(f'note: the {r} playlist was removed in Sonomill; it is not read and keeps no songs.')
    main_ids = read_playlist(MAIN) if 'main' in roles else []
    gym_ids = read_playlist(GYM) if 'gym' in roles else []
    if 'main' in roles and len(main_ids) < 50:
        print(f'STOP: main playlist read gave {len(main_ids)} ids (network or Firefox cookies?). Nothing done.')
        return 2
    old = 0
    if os.path.exists(SNAP):
        old = len([l for l in open(SNAP, encoding='ascii') if l.strip()])
    if 'main' in roles and old and len(main_ids) < int(0.95 * old):
        print(f'STOP: main read {len(main_ids)} is under 95% of the last accepted read ({old}). Nothing done.')
        return 2
    if 'gym' in roles and len(gym_ids) < 50:
        print(f'STOP: Gym playlist read gave {len(gym_ids)} ids; it protects Gym-only songs, so I will not guess. Nothing done.')
        return 2

    keep = set(main_ids) | set(gym_ids)
    try:   # every other user's references and all Discovery holds (multi-user slice 5)
        if NAV not in sys.path:
            sys.path.insert(0, NAV)
        import sources
        stale = sources.stale_sources()
        others = sources.refs(include_owner_sources=False)
        # 22 Dec 2026 (roadmap 73): with no read of any playlist of the owner's, every song would look removed
        unread = not sources.by_role() and not any(sources.membership('u1', s['id']) for s in sources.own_sources('u1'))
    except Exception as e:
        print(f'STOP: could not load the other references ({type(e).__name__}: {e}). Nothing done.')
        return 2
    if unread:
        print('STOP: none of your playlists has been read yet, so every song would look removed. Nothing done.')
        return 2
    if stale:
        print('STOP: no recent accepted read for ' + ', '.join(f'{u}/{s}' for u, s, _a in stale) + '; their songs could look removed. Nothing done.')
        return 2
    # The owner's references: both live reads plus the owner's Discovery holds. Everyone else's: their memberships and holds.
    owner_keep = keep | {v for v, h in others.items() if any(u == 'u1' for u, _r in h)}
    other_keep = {v for v, h in others.items() if any(u != 'u1' for u, _r in h)}
    extra = (owner_keep | other_keep) - keep
    keep = owner_keep | other_keep

    def listing(folder):
        out = {}
        if os.path.isdir(folder):
            for n in os.listdir(folder):
                stem = n.split('.', 1)[0]
                if len(stem) == 11:
                    out.setdefault(stem, []).append(n)
        return out
    files = listing(LIB)
    store_files = listing(STORE)          # library\_store: songs only other listeners hold (absent until then)
    lib_ids = {i for i, ns in files.items() if f'{i}.mp3' in ns}
    store_ids = {i for i, ns in store_files.items() if f'{i}.mp3' in ns}
    cand = sorted(lib_ids - keep)                         # nobody holds it: to removed\ (as before multi-user)
    handover = sorted((lib_ids - owner_keep) & other_keep)   # the owner let it go, someone else holds it: to _store
    store_cand = sorted(store_ids - keep)                 # in _store and nobody holds it any more: to removed\
    moves = len(cand) + len(handover) + len(store_cand)
    cap = a.max or max(10, int(0.02 * (len(lib_ids) + len(store_ids))))
    print(f'playlist {len(main_ids)}, gym {len(gym_ids)}, other references {len(extra)}, library {len(lib_ids)}, candidates {len(cand)} (cap {cap})'
          + (f'; handovers to _store {len(handover)}; _store {len(store_ids)}, _store candidates {len(store_cand)}' if (handover or store_ids) else ''))

    rows = []
    for i in cand:
        rows.append((i, tag_title(os.path.join(LIB, i + '.mp3')), ' '.join(sorted(files[i])), 'remove'))
    for i in handover:
        rows.append((i, tag_title(os.path.join(LIB, i + '.mp3')), ' '.join(sorted(files[i])), 'handover'))
    for i in store_cand:
        rows.append((i, tag_title(os.path.join(STORE, i + '.mp3')), ' '.join(sorted(store_files[i])), 'remove-store'))
    with open(PLAN, 'w', encoding='utf-8') as f:
        f.write('id\ttitle\tfiles\taction\n')
        for r in rows:
            f.write('\t'.join(r) + '\n')
    for r in rows:
        print(f'  {r[0]}  {r[1]}' + ('' if r[3] == 'remove' else f'  [{r[3]}]'))
    print(f'plan written to {PLAN}')

    if moves > cap:
        print(f'STOP: {moves} candidates is over the cap of {cap}. Look at the plan, then rerun with --max {moves} if it is right.')
        return 2
    if not a.apply:
        print('dry run only; add --apply to move them.')
        return 0
    if not moves:
        if 'main' in roles:
            open(SNAP, 'w', encoding='ascii').write('\n'.join(main_ids) + '\n')
        return 0

    run = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = os.path.join(REMOVED, run)
    os.makedirs(dest, exist_ok=True)
    shutil.copy2(ARCHIVE, ARCHIVE + '.bak-prune-' + run)
    gone = set(cand) | set(store_cand)
    for i in cand:
        for n in files[i]:
            shutil.move(os.path.join(LIB, n), os.path.join(dest, n))
    for i in store_cand:
        for n in store_files[i]:
            shutil.move(os.path.join(STORE, n), os.path.join(dest, n))
    if handover:                                   # still wanted by someone: moved, never removed (Navidrome keeps the ids)
        os.makedirs(STORE, exist_ok=True)
        os.makedirs(os.path.join(MUSIC, 'sources'), exist_ok=True)
        with open(os.path.join(MUSIC, 'sources', 'handover.jsonl'), 'a', encoding='utf-8') as f:
            for i in handover:
                if os.path.exists(os.path.join(STORE, i + '.mp3')):     # never overwrite: one file per video id
                    print(f'  skipped handover of {i}: _store already has it (left in place; check by hand)')
                    continue
                for n in files[i]:
                    shutil.move(os.path.join(LIB, n), os.path.join(STORE, n))
                f.write(json.dumps({'run': run, 'id': i, 'files': files[i]}) + '\n')
    rows = [r for r in rows if r[3] != 'handover']
    lines = open(ARCHIVE, encoding='utf-8').read().splitlines()
    kept = [l for l in lines if not (len(l.split(' ')) >= 2 and l.split(' ')[1] in gone)]
    tmp = ARCHIVE + '.tmp'
    open(tmp, 'w', encoding='utf-8', newline='\n').write('\n'.join(kept) + '\n')
    os.replace(tmp, ARCHIVE)
    with open(os.path.join(REMOVED, 'removed.jsonl'), 'a', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps({'run': run, 'id': r[0], 'title': r[1], 'files': r[2].split(' ')}) + '\n')
    if 'main' in roles:
        open(SNAP, 'w', encoding='ascii').write('\n'.join(main_ids) + '\n')
    pl = os.path.join(MUSIC, 'playlist.ps1')
    if os.path.exists(pl):
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', pl],
                       capture_output=True)
    print(f'moved {len(gone)} song(s) to {dest}; removed from archive.txt (backup archive.txt.bak-prune-{run})'
          + (f'; {len(handover)} handed over to {STORE}' if handover else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
