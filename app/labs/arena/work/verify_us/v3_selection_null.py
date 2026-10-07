"""Selection null: keep the SPY core, the dates and holding lengths of every dip trade,
but swap the stock for a random one from the same (survivor) universe.
  null U200: random single name that is above its own SMA200 that close (any RSI)
  null ANY : random single name with a bar that close
If random names in the same slots do as well, the dips' excess over SPY is the
survivor universe (and equal-weighting), not the RSI(2) dip rule."""
import time

import numpy as np
from common import CUT, data, engine, load_sub
from arena import ind

D = data.load_all()
mod = load_sub()
W = mod.weights(D)
names = sorted(k for k in W if k != "us:SPY")
pos = {k: {int(t): i for i, t in enumerate(D[k]["t"])} for k in names}
s200 = {k: ind.sma(D[k]["c"], 200) for k in names}

# real dip trades: (entry day ms, length in bars)
trades = []
for k in names:
    w = W[k]
    i = 0
    while i < len(w):
        if w[i] > 0:
            j = i
            while j < len(w) and w[j] > 0:
                j += 1
            trades.append((int(D[k]["t"][i]), j - i, k))
            i = j
        else:
            i += 1
trades.sort()
print("dip trades:", len(trades), " design", sum(t < CUT for t, _, _ in trades), " holdout", sum(t >= CUT for t, _, _ in trades))


def sim(rng, mode):
    Wn = {k: np.zeros(len(D[k]["t"])) for k in names}
    busy = {k: -1 for k in names}           # last SPY-day ms occupied
    for d, L, _k in trades:
        el = []
        for k in names:
            i = pos[k].get(d)
            if i is None or i < 210 or i + L > len(D[k]["t"]):
                continue
            if busy[k] >= d:
                continue
            if mode == "U200" and not (D[k]["c"][i] > s200[k][i]):
                continue
            el.append(k)
        k = el[int(rng.integers(len(el)))]
        i = pos[k][d]
        Wn[k][i:i + L] = 0.1
        busy[k] = int(D[k]["t"][i + L - 1])
    Wn["us:SPY"] = W["us:SPY"]
    return Wn


def summ(Wx):
    res = engine.run(Wx, D)
    out = []
    for a, b in ((None, CUT), (CUT, None)):
        s = engine.stats(res, a, b)
        out += [s["sharpe"], s["cagr"]]
    return out


real = summ(W)
print("real  : design Sh %.2f CAGR %+.1f | holdout Sh %.2f CAGR %+.1f" % tuple(real))
rng = np.random.default_rng(7)
for mode in ("U200", "ANY"):
    t0 = time.time()
    arr = np.array([summ(sim(rng, mode)) for _ in range(150)])
    for j, lab in ((0, "design Sh"), (1, "design CAGR"), (2, "holdout Sh"), (3, "holdout CAGR")):
        p = float((arr[:, j] >= real[j]).mean())
        print(f"  null {mode:4} {lab:13} mean {arr[:, j].mean():+.2f}  p5 {np.percentile(arr[:, j], 5):+.2f}  "
              f"p95 {np.percentile(arr[:, j], 95):+.2f}  real {real[j]:+.2f}  p(null>=real) {p:.3f}")
    print(f"  ({time.time() - t0:.0f}s)")
