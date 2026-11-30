"""covers_checker_score.py (31 Oct 2026): gives every cover in the review list a risk bucket, from the model fitted by covers_checker_eval.py --fit.
Only writes D:\\Music\\covers\\checker-features.json and checker-scores.json. It never changes a review decision, a music file or a tag.
Run by cover_review.py in the background when covers have no score yet; can be run by hand (python covers_checker_score.py)."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, pickle, sys, time
import numpy as np
sys.path.insert(0, str(_sp.NAV)); sys.path.insert(0, str(_sp.NAV / r"dashboard"))
import covers_checker as CK
import cover_review as CR

C = str(_sp.COVERS)
SCORES = C + r"\checker-scores.json"
LOCK = C + r"\checker-score.lock"


def main():
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 900:
        print("another scoring run is active"); return
    open(LOCK, "w").write(str(os.getpid()))
    try:
        mp = pickle.load(open(C + r"\checker-model.pkl", "rb")); model, keys, thr = mp["model"], mp["keys"], mp["thresholds"]
        feats = json.load(open(CK.FEATS, encoding="utf-8")) if os.path.exists(CK.FEATS) else {}
        scores = json.load(open(SCORES, encoding="utf-8")) if os.path.exists(SCORES) else {}
        todo = []
        for v in CR._ids():
            p = f"{CK.OUT}\\{v}.png"
            if not os.path.exists(p): continue
            st = os.path.getmtime(p)
            if v in scores and scores[v].get("mt") == st: continue
            todo.append((v, st))
        for v, st in todo:
            if v not in feats or feats[v].get("_mtime") != st:
                try: r = CK.features(v)
                except Exception: r = None
                if r is None: continue
                r["_mtime"] = st; feats[v] = r
            x = np.array([[feats[v].get(k, 0.0) for k in keys]], float)
            pr = float(model.predict_proba(x)[0, 1])
            b = "good" if pr < thr[0] else "ok" if pr < thr[1] else "mid" if pr < thr[2] else "bad"
            scores[v] = {"p": round(pr, 4), "bucket": b, "mt": st}
        for name, obj in ((CK.FEATS, feats), (SCORES, scores)):
            tmp = name + ".tmp"; json.dump(obj, open(tmp, "w", encoding="utf-8")); os.replace(tmp, name)
        print("scored %d new covers, %d in total" % (len(todo), len(scores)))
    finally:
        try: os.remove(LOCK)
        except OSError: pass


if __name__ == "__main__":
    main()
