"""Each leverage WITH a stop that actually works at that leverage.

A stop only protects if it sits inside liquidation. At 10x liquidation is
about -10% of notional, so a -20% stop is decoration — the position is gone
before it fires. The real question is what a stop that DOES fire costs, given
that every stop in the -1%..-8% band was measured to make this rule worse.

Stop placed at 70% of the liquidation distance, which is the usual margin of
safety for a gap.
"""
import os, sys, json, glob, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi
SP = os.environ["SP"]
HOLD, RSI_LO, MAINT, CAP = 96, 30, 0.005, 4
COST = 2 * (0.00055 + 0.0010) * 100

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
open_until, taken = [], []
for s in ev:
    open_until = [t for t in open_until if t > s["ts"]]
    if len(open_until) >= CAP:
        continue
    open_until.append(s["out"])
    taken.append(s)
mae = np.array([s["mae"] for s in taken]); fin = np.array([s["fin"] for s in taken])
print(f"{len(taken)} trades taken under a {CAP}-slot book\n")
print(f"{'lev':>4} {'liq':>7} {'stop':>7} {'stopped':>8} {'per trade':>10} "
      f"{'worst day':>10} {'worst week':>11} {'180d':>8}")
print("-" * 72)
for lev in (1, 2, 3, 5, 10):
    liq = -(100.0 / lev - MAINT * 100)
    stop = liq * 0.70                       # 30% of the way back from liq
    hit = mae <= stop
    pnl_not = np.where(hit, stop - COST, fin - COST)
    on_margin = np.maximum(pnl_not * lev, -100.0)
    byday = collections.defaultdict(float)
    for s, v in zip(taken, on_margin, strict=True):
        byday[s["ts"] // 86400000] += v / CAP
    days = sorted(byday)
    wk = min(sum(byday[d] for d in days[i:i+7]) for i in range(len(days) - 7))
    print(f"{lev:>3}x {liq:>6.1f}% {stop:>6.1f}% {hit.mean()*100:>7.1f}% "
          f"{np.mean(on_margin):>9.2f}% {min(byday.values()):>9.1f}% "
          f"{wk:>10.1f}% {sum(byday.values()):>7.1f}%")
print("\n── and how bad the worst single trade is, in USDT on a 127 USDT account")
for lev in (3, 5, 10):
    liq = -(100.0 / lev - MAINT * 100); stop = liq * 0.70
    marg = 60.0 / lev * CAP                  # if all four slots were filled
    print(f"   {lev:>2}x  margin at full stretch {marg:>5.1f} USDT · "
          f"one stopped trade -{abs(stop)*lev/100*60/lev:.1f} USDT")
