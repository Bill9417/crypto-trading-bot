"""A REAL stop, walked bar by bar on the path.

s5run clipped the terminal return, which is not a stop: it says "you lose at
most 1%" about a trade that went -6% and came back. A stop fires intrabar and
the recovery is not yours. This walks highs and lows, stop checked first on
the bar so a bar that touches both loses.
"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import prep
from s2run import COST, COST_MAKER
from strat import boot


def run(D, rsi_lo, hold, stop_pct, tp_pct=None, cost=COST):
    out = []
    for sym, d in D.items():
        c, h, l, ts, n = d["c"], d["h"], d["l"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - hold - 1):
            if i - last < hold or c[i] <= d["e200"][i] or not d["rsi"][i] < rsi_lo:
                continue
            last = i
            e = c[i]
            sl = e * (1 - stop_pct / 100)
            tp = e * (1 + tp_pct / 100) if tp_pct else None
            px = c[i + hold]
            for j in range(i + 1, i + 1 + hold):
                if l[j] <= sl:
                    px = sl; break
                if tp and h[j] >= tp:
                    px = tp; break
            out.append((int(ts[i]) // 86400000, (px - e) / e * 100 - cost))
    return out


def rep(tr, label):
    v = [t[1] for t in tr]
    lo, hi = boot(v, [t[0] for t in tr])
    w = sum(1 for x in v if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<38} n={len(v):<5} {np.mean(v):+.3f}%  wr {w/len(v)*100:3.0f}%"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")


D = prep()
print("── no stop (baseline)")
rep(run(D, 30, 96, 100), "  hold 24h, no stop")
print("\n── a real stop, checked on the lows")
for s in (1, 2, 3, 4, 5, 8):
    rep(run(D, 30, 96, s), f"  stop -{s}%")
print("\n── stop + target")
for s, t in ((3, 3), (3, 6), (4, 8), (5, 5), (5, 10), (2, 6)):
    rep(run(D, 30, 96, s, t), f"  stop -{s}% / target +{t}%")
print("\n── best of the above, with a MAKER entry")
rep(run(D, 30, 96, 5, 10, cost=COST_MAKER), "  stop -5% / target +10%, maker")
