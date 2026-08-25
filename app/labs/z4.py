"""The two tests that decide it.

NULL — same bars, same zones, same stop distance, direction chosen by a coin.
  If the coin scores the same, the detector's DIRECTION is worthless and the
  positive number is the bracket's shape, not a read on the market.

OUT OF SAMPLE — coins 41-120, never in the room while any of this was chosen.
  About thirty settings were looked at to get here, so the in-sample number is
  the best of thirty and cannot be taken at face value.
"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zonelab as Z
from z3 import limit_trades
SP = os.environ["SP"]


def score(D, p, flip=False):
    t = []
    for bars in D.values():
        t += limit_trades(bars, p, rest="signal", flip=flip)
    return [x for x in t if x["filled"]], t


def rep(fills, all_t, label):
    if len(fills) < 20:
        print(f"  {label:<40} n={len(fills)}")
        return None
    net = [x["r"] for x in fills]
    lo, hi = Z.boot(net, [x["day"] for x in fills])
    w = sum(1 for x in net if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<40} n={len(net):<4} net {np.mean(net):+.3f}R  "
          f"gross {np.mean([x['gross'] for x in fills]):+.3f}R  wr {w/len(net)*100:3.0f}%"
          f"  fill {len(fills)/len(all_t)*100:3.0f}%  CI [{lo:+.2f},{hi:+.2f}]{star}")
    return np.mean(net)


IN = Z.load(f"{SP}/hist")
OUT = Z.load(f"{SP}/oos")
print(f"in-sample {len(IN)} coins · out-of-sample {len(OUT)} coins\n")
for r in (2.0, 3.0):
    p = {"tp_r": r}
    print(f"── target {r}R")
    f, a = score(IN, p);            rep(f, a, "   in-sample")
    f, a = score(IN, p, flip=True); rep(f, a, "   NULL: same bars, coin-flip side")
    f, a = score(OUT, p);           rep(f, a, "   OUT-OF-SAMPLE (coins 41-120)")
    print()
