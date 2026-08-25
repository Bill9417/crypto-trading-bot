"""Same total margin, split how many ways?

S5 fires on pullbacks, so it fires on many coins at once when the market
pulls back. Concentration is therefore the thing that decides the drawdown,
and it is invisible in a per-trade average.

Total committed margin is held at 100 USDT throughout; only the number of
slots changes. 3x, -20% catastrophe stop, 24h hold.
"""
import os, sys, json, glob, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi
SP = os.environ["SP"]
HOLD, RSI_LO, LEV, STOP = 96, 30, 3, 0.20
COST = 2 * (0.00055 + 0.0010) * 100
TOTAL_MARGIN = 100.0

ev = []
for d in (f"{SP}/hist", f"{SP}/oos"):
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        ts, c, lo = a[:, 0], a[:, 4], a[:, 3]
        e, r = ema(c, 200), rsi(c, 14)
        last = -10**9
        for i in range(300, len(c) - HOLD - 1):
            if i - last < HOLD or c[i] <= e[i] or not r[i] < RSI_LO:
                continue
            last = i
            ev.append({"ts": int(ts[i]), "out": int(ts[i]) + HOLD * 900000,
                       "mae": (lo[i+1:i+1+HOLD].min() - c[i]) / c[i] * 100,
                       "fin": (c[i+HOLD] - c[i]) / c[i] * 100})
ev.sort(key=lambda x: x["ts"])
print(f"{len(ev)} signals · total margin held at {TOTAL_MARGIN:g} USDT\n")
print(f"{'slots':>6}{'notional ea':>13}{'taken':>8}{'missed':>8}"
      f"{'180d':>9}{'worst day':>11}{'worst wk':>10}")
print("-" * 66)
for cap in (2, 3, 4, 6, 8, 10):
    marg = TOTAL_MARGIN / cap
    notional = marg * LEV
    open_until, taken, missed = [], [], 0
    for s in ev:
        open_until = [t for t in open_until if t > s["ts"]]
        if len(open_until) >= cap:
            missed += 1
            continue
        open_until.append(s["out"])
        taken.append(s)
    byday = collections.defaultdict(float)
    for s in taken:
        dead = s["mae"] <= -STOP * 100
        pl = max((-STOP * 100 if dead else s["fin"] - COST) * LEV, -100.0)
        # % of the ACCOUNT: one slot is 1/cap of the committed book
        byday[s["ts"] // 86400000] += pl / cap
    days = sorted(byday)
    wk = min(sum(byday[d] for d in days[i:i+7]) for i in range(len(days)-7))
    print(f"{cap:>6}{notional:>12.0f}U{len(taken):>8}{missed:>8}"
          f"{sum(byday.values()):>+9.1f}%{min(byday.values()):>+11.1f}%{wk:>+10.1f}%")
print("\n(all rows commit the same money; only the split changes)")
