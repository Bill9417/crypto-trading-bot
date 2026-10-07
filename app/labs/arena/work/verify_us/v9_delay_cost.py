"""Where does the +1d delay hurt — the late entry or the late exit? Break-even cost vs vtSPY."""
import numpy as np
from common import CUT, cost_mult, data, engine, load_sub

D = data.load_all()
Y26 = 1767225600000
W = load_sub().weights(D)
spy = D["us:SPY"]


def runs_of(w):
    out, i = [], 0
    while i < len(w):
        if w[i] > 0:
            j = i
            while j < len(w) and w[j] > 0:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


L = [j - i for k, w in W.items() if k != "us:SPY" for i, j in runs_of(w)]
print(f"dip trades {len(L)}, mean length {np.mean(L):.2f} bars, median {np.median(L):.0f}, share of 1-bar trades {np.mean(np.array(L) == 1):.2f}")


def variant(entry_late, exit_late):
    out = {"us:SPY": W["us:SPY"]}
    for k, w in W.items():
        if k == "us:SPY":
            continue
        nw = np.zeros(len(w))
        for i, j in runs_of(w):
            a = i + (1 if entry_late else 0)
            b = min(len(w), j + (1 if exit_late else 0))
            nw[a:b] = w[i]
        out[k] = nw
    return out


def sh(Wx, a, b):
    s = engine.stats(engine.run(Wx, D), a, b)
    return f"Sh {s['sharpe']:.2f} CAGR {s['cagr']:+5.1f}"


wins = [("DESIGN", None, CUT), ("H 24-25", CUT, Y26), ("H 2026", Y26, None), ("HOLDOUT", CUT, None)]
for lab, el, xl in (("on time (FINAL)", False, False), ("entry 1 bar late, exit on time", True, False),
                    ("entry on time, exit 1 bar late", False, True), ("both late (dips only +1d)", True, True)):
    print(f"{lab:34} " + " | ".join(f"{w} {sh(variant(el, xl), a, b)}" for w, a, b in wins))

print("\nbreak-even US cost per side vs vtSPY (Sharpe):")
rv = load_sub()._rv(spy["c"], 20)
A = {"us:SPY": np.where(np.isfinite(rv), np.minimum(1.0, 0.15 / rv), 0.0)}
for m in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0, 10.0):
    with cost_mult(m):
        rf, ra = engine.run(W, D), engine.run(A, D)
        print(f"  {0.03 * m:.3f}%/side  " + " | ".join(
            f"{w} FINAL {engine.stats(rf, a, b)['sharpe']:.2f} vt {engine.stats(ra, a, b)['sharpe']:.2f}"
            for w, a, b in (("D", None, CUT), ("H", CUT, None))))
# turnover
res = engine.run(W, D)
tw = 0.0
for k, w in W.items():
    w = np.nan_to_num(w)
    sel = D[k]["t"][1:] < CUT
    tw += np.abs(np.diff(w))[sel].sum()
yrs = (CUT - spy["t"][0]) / data.DAY / 365
print(f"design turnover {tw / yrs:.1f}x capital/yr one-way (cost at 0.03%/side = {tw / yrs * 0.03:.2f}%/yr)")
