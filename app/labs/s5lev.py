"""What each leverage actually earns, once liquidation is included.

Leverage is not a multiplier on this strategy's result. A liquidation is a
forced stop, and stops were measured to make this rule WORSE — so past some
point more leverage buys a bigger loss, not a bigger gain.
"""
import os, sys, json, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi
SP = os.environ["SP"]
HOLD, RSI_LO = 96, 30
COST = 2 * (0.00055 + 0.0010) * 100          # taker round trip, % of notional
MAINT = 0.005                                 # Bybit maintenance margin ~0.5%

rows = []
for d in (f"{SP}/hist", f"{SP}/oos"):
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        c, lo = a[:, 4], a[:, 3]
        e, r = ema(c, 200), rsi(c, 14)
        last = -10**9
        for i in range(300, len(c) - HOLD - 1):
            if i - last < HOLD or c[i] <= e[i] or not r[i] < RSI_LO:
                continue
            last = i
            rows.append(((lo[i + 1:i + 1 + HOLD].min() - c[i]) / c[i] * 100,
                         (c[i + HOLD] - c[i]) / c[i] * 100))
mae = np.array([x[0] for x in rows]); fin = np.array([x[1] for x in rows])
print(f"{len(rows)} trades · cost {COST:.2f}% of notional per round trip\n")
print(f"{'lev':>4} {'liq at':>8} {'liquidated':>11} {'per trade':>11} "
      f"{'on 100 USDT margin':>20}")
print("-" * 62)
for lev in (1, 2, 3, 4, 5, 10):
    liq_at = -(100.0 / lev - MAINT * 100)      # margin gone, minus maintenance
    dead = mae <= liq_at
    # liquidated trades lose the whole margin; the rest keep their close
    pnl_notional = np.where(dead, liq_at, fin - COST)
    on_margin = pnl_notional * lev             # % of margin
    on_margin = np.maximum(on_margin, -100.0)  # cannot lose more than margin
    print(f"{lev:>3}x {liq_at:>7.1f}% {dead.mean()*100:>10.1f}% "
          f"{np.mean(on_margin):>10.2f}% {np.mean(on_margin):>19.2f} USDT")
print("\n── and the tail you would actually live through, at each leverage")
for lev in (1, 2, 3, 5, 10):
    liq_at = -(100.0 / lev - MAINT * 100)
    dead = mae <= liq_at
    v = np.maximum(np.where(dead, liq_at, fin - COST) * lev, -100.0)
    print(f"   {lev:>2}x  worst trade {v.min():>7.1f}% of margin · "
          f"5th pct {np.percentile(v,5):>6.1f}% · win rate {(v>0).mean()*100:.0f}%")
