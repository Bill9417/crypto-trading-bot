"""How far does an S5 trade go against you before the 24h is up?

The backtest measured a percent of NOTIONAL. Leverage does not appear in it —
and it changes the strategy, because a liquidation is a stop, and stops were
measured to make this rule worse. So the question is what leverage keeps the
liquidation out of the range this trade actually travels.
"""
import os, sys, json, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi
SP = os.environ["SP"]
HOLD, RSI_LO = 96, 30

worst, final = [], []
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
            mae = (lo[i + 1:i + 1 + HOLD].min() - c[i]) / c[i] * 100
            worst.append(mae)
            final.append((c[i + HOLD] - c[i]) / c[i] * 100)

w = np.array(worst); f = np.array(final)
print(f"{len(w)} trades\n")
print("── WORST point reached during the 24h hold (MAE, % of notional)")
for q in (50, 75, 90, 95, 99):
    print(f"   {q}th percentile   {np.percentile(w, 100 - q):+.2f}%")
print(f"   absolute worst    {w.min():+.2f}%")
print("\n── how often the trade goes past a given loss at ANY point")
for lvl in (-5, -8, -10, -15, -20, -30, -50):
    print(f"   past {lvl:>3}%   {(w <= lvl).mean() * 100:5.1f}% of trades")
print("\n── final result at 24h")
print(f"   worst close {f.min():+.2f}%   median {np.median(f):+.2f}%   best {f.max():+.2f}%")
print("\n── leverage that would have been LIQUIDATED (approx: 100%/lev drawdown)")
for lev in (1, 2, 3, 5, 10):
    hit = (w <= -100.0 / lev).mean() * 100
    print(f"   {lev:>2}x  liquidates at {-100.0/lev:>6.1f}%  →  {hit:5.1f}% of trades")
