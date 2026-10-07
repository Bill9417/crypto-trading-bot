"""Reproduce the judge's numbers; stronger lookahead (whole prefix, many cut dates); weight sanity."""
import time

import numpy as np
from common import CUT, baselines, data, engine, fmt, judge, load_sub, st, years

D = data.load_all()
assert data.judging()
mod = load_sub()
W = mod.weights(D)
res = engine.run(W, D)
print("over_gross days:", res["over_gross"])
for win in ("DESIGN", "HOLDOUT"):
    s = st(W, D, win)
    print(f"{win:8} {fmt(s)}  n={s['n']}  years {years(s)}")
for name in ("👑 S9 + S6", "SPY held", "S6 (US dips, 10 slots)"):
    Wb = baselines.ALL[name](D)
    for win in ("DESIGN", "HOLDOUT"):
        print(f"  {name:24} {win:8} {fmt(st(Wb, D, win))}")

# --- stronger lookahead: every prefix weight must match, 25 cut dates incl. the holdout
spy_t = D["us:SPY"]["t"]
rng = np.random.default_rng(1)
cuts = sorted(set(int(x) for x in rng.choice(spy_t[300:], 22, replace=False)) |
              {CUT - data.DAY, CUT, CUT + 30 * data.DAY})
nbad = 0
for T in cuts:
    Wt = mod.weights(judge.truncate(D, T))
    for k, wt in Wt.items():
        full = W[k][:len(wt)]
        d = np.abs(np.nan_to_num(wt) - np.nan_to_num(full))
        if d.max() > 1e-12:
            nbad += 1
            j = int(np.argmax(d))
            print("  PREFIX MISMATCH", k, time.strftime('%Y-%m-%d', time.gmtime(D[k]["t"][j] / 1000)), wt[j], full[j])
print(f"prefix lookahead on {len(cuts)} cut dates: {'CLEAN' if nbad == 0 else nbad}")

# --- weight sanity
g = np.zeros(len(spy_t))
pos = {int(t): i for i, t in enumerate(spy_t)}
ndips = np.zeros(len(spy_t))
for k, w in W.items():
    for i, t in enumerate(D[k]["t"]):
        j = pos.get(int(t))
        if j is None:
            if w[i] != 0:
                print("weight on a non-SPY day", k, t)
            continue
        g[j] += abs(w[i])
        if k != "us:SPY" and w[i] > 0:
            ndips[j] += 1
print(f"max daily gross {g.max():.4f}; mean gross design {g[spy_t < CUT].mean():.3f} holdout {g[spy_t >= CUT].mean():.3f}")
print(f"mean dip slots used: design {ndips[spy_t < CUT].mean():.2f} holdout {ndips[spy_t >= CUT].mean():.2f}; "
      f"days with >=1 dip: design {(ndips[spy_t < CUT] > 0).mean():.2f} holdout {(ndips[spy_t >= CUT] > 0).mean():.2f}")
ws = W["us:SPY"]
print(f"mean SPY core weight: design {ws[spy_t < CUT].mean():.3f} holdout {ws[spy_t >= CUT].mean():.3f}")
print(f"mean dips weight: design {(g - ws)[spy_t < CUT].mean():.3f} holdout {(g - ws)[spy_t >= CUT].mean():.3f}")
