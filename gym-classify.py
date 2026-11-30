"""Gym classifier trained on the YouTube Gym playlist (written 16 Oct 2026).

Positives: library songs that are in the Gym playlist.
Negatives: library songs that are not in it, except the oldest part of the Full playlist (gym-old-ids.txt),
           which is from before the Gym playlist was kept in step and so is unlabelled, not negative.
Features:  general CLAP + MERT vectors (the 50/50 blend used by similar.py).
Output:    C:\\navidrome\\gym-clf.json  {"p": {song id: probability}, ...}. Songs used for training get their
           out-of-fold probability, so a song never scores itself.
Run:       python gym-classify.py            (refits only when the playlist, library or vectors changed)
           python gym-classify.py --force --report
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, hashlib, json, os, sys, time
from pathlib import Path
import numpy as np

CLAP = str(_sp.AI / r"embed-cache\full-clap_general.npz")
MERT = str(_sp.AI / r"embed-cache\full-mert95m.npz")
LIB = str(_sp.LIB / r"FULL PLAYLIST V2")
GYM_IDS = str(_sp.MUSIC / r"gym-playlist-ids.txt")
OLD_IDS = str(_sp.NAV / r"gym-old-ids.txt")
OUT = str(_sp.NAV / r"gym-clf.json")
RESULTS = str(_sp.NAV / r"genre-results.jsonl")
REPORT = str(_sp.NAV / r"gym-clf-report.txt")
C_REG = 10.0

def read_ids(p):
    return [l.strip() for l in open(p, encoding='utf-8-sig') if l.strip()] if os.path.exists(p) else []

def load(path):
    d = np.load(path, allow_pickle=False)
    v = d['vecs'].astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
    return dict(zip([str(x) for x in d['ids']], v))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--threshold', type=float, default=0.70)
    a = ap.parse_args()
    gym = set(read_ids(GYM_IDS)); old = set(read_ids(OLD_IDS))
    if len(gym) < 50:
        print('Gym playlist ids missing or too few (%d); nothing done.' % len(gym)); return 1
    A, B = load(CLAP), load(MERT)
    files = {f[:-4] for f in os.listdir(LIB) if f.endswith('.mp3')}
    ids = sorted(set(A) & set(B) & files)
    sig = hashlib.sha1(('|'.join(sorted(gym)) + '#' + '|'.join(ids) + '#' + str(len(old))).encode()).hexdigest()
    if not a.force and os.path.exists(OUT) and json.load(open(OUT)).get('sig') == sig:
        os.utime(OUT)
        print('Gym classifier is up to date (%d songs).' % len(ids)); return 0
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold
    from sklearn.metrics import roc_auc_score
    X = np.array([np.concatenate([A[i], B[i]]) / np.sqrt(2) for i in ids])
    y = np.array([i in gym for i in ids])
    lab = y | np.array([i not in old for i in ids])
    p = np.zeros(len(ids))
    li = np.where(lab)[0]
    mk = lambda: LogisticRegression(C=C_REG, max_iter=3000, class_weight='balanced')
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=0).split(X[li], y[li]):
        p[li[te]] = mk().fit(X[li[tr]], y[li[tr]]).predict_proba(X[li[te]])[:, 1]
    full = mk().fit(X[li], y[li])
    ul = np.where(~lab)[0]
    if len(ul): p[ul] = full.predict_proba(X[ul])[:, 1]
    auc = float(roc_auc_score(y[li], p[li]))
    sys.path.insert(0, str(_sp.NAV)); import durable          # atomic: genre-tagger reads this file at any moment
    durable.atomic_write_json(OUT, {'sig': sig, 'ts': int(time.time()), 'n_pos': int(y.sum()), 'n_neg': int((~y & lab).sum()),
               'n_unlabelled': int((~lab).sum()), 'oof_auc': round(auc, 3),
               'p': {i: round(float(v), 4) for i, v in zip(ids, p)}})
    print('Gym classifier refitted: %d positives, %d negatives, %d unlabelled, out-of-fold AUC %.3f' % (y.sum(), (~y & lab).sum(), len(ul), auc))
    if a.report: report(ids, p, y, lab, gym, old, a.threshold)
    return 0

def report(ids, p, y, lab, gym, old, thr):
    cur = {}
    for line in open(RESULTS, encoding='utf-8'):
        try: r = json.loads(line)
        except Exception: continue
        if r['id'] not in cur or r.get('ts', 0) >= cur[r['id']].get('ts', 0): cur[r['id']] = r
    now = np.array([bool(cur.get(i, {}).get('gym')) for i in ids])
    inold = np.array([i in old for i in ids])
    out = ['Songs: %d | in Gym playlist: %d | currently tagged Gym: %d' % (len(ids), y.sum(), now.sum())]
    out.append('Extras = songs NOT in the Gym playlist that the classifier would also call Gym.')
    out.append('thr    extras(total)  extras(newer part)  extras(older, unlabelled part)  final Gym total   newly Gym vs now   dropped vs now')
    for t in (0.5, 0.6, 0.65, 0.7, 0.75, 0.8, 0.9):
        ex = (~y) & (p >= t); fin = y | ex
        out.append('%.2f   %5d          %5d               %5d                           %5d             %5d              %5d' %
                   (t, ex.sum(), (ex & ~inold).sum(), (ex & inold).sum(), fin.sum(), (fin & ~now).sum(), (now & ~fin).sum()))
    fin = y | ((~y) & (p >= thr))
    out.append('\nAt threshold %.2f: %d Gym (%.1f%% of library).' % (thr, fin.sum(), 100 * fin.mean()))
    out.append('Currently tagged Gym that would be dropped (not in playlist, p < thr): %d' % (now & ~fin).sum())
    open(REPORT, 'w', encoding='utf-8').write('\n'.join(out))
    print('\n'.join(out))

if __name__ == '__main__':
    sys.exit(main())
