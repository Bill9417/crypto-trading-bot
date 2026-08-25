"""The last lever: a winner leaves on a RESTING take-profit, so it pays maker
on the way out too. Only the stop is a market order.

    winner   maker in + maker out   = 0.08% of price
    loser    maker in + taker out   = 0.195%

This is the most favourable HONEST cost this trade can carry. If it is not
positive here, no fee assumption makes it positive.
"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zonelab as Z
from z3 import limit_trades
SP = os.environ["SP"]
MAKER, LSLIP, TAKER, SLIP = 0.0002, 0.0002, 0.00055, 0.0010


def recost(x):
    """Re-price one trade under maker-out-on-a-win."""
    stop_frac = max(x["stop_pct"], 0.1) / 100.0
    if x["gross"] > 0:
        c = ((MAKER + LSLIP) + (MAKER + LSLIP)) / stop_frac
    else:
        c = ((MAKER + LSLIP) + (TAKER + SLIP)) / stop_frac
    return x["gross"] - c, c


IN, OUT = Z.load(f"{SP}/hist"), Z.load(f"{SP}/oos")
for r in (2.0, 3.0):
    p = {"tp_r": r}
    rows = []
    for D in (IN, OUT):
        for bars in D.values():
            rows += [x for x in limit_trades(bars, p, rest="signal") if x["filled"]]
    net, costs = [], []
    for x in rows:
        n, c = recost(x)
        net.append(n); costs.append(c)
    lo, hi = Z.boot(net, [x["day"] for x in rows])
    w = sum(1 for x in net if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  target {r}R · maker in, maker out on wins   n={len(net):<4} "
          f"net {np.mean(net):+.3f}R  gross {np.mean([x['gross'] for x in rows]):+.3f}R"
          f"  cost {np.mean(costs):.3f}R  wr {w/len(net)*100:3.0f}%"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")
