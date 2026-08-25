"""How far does an S6 trade go against you, and what leverage survives it?

A 3-day hold on a liquid US name is a different animal from a 24h crypto
position, and the leverage should come from the measurement, not from what
the crypto engine happens to use.
"""
import os, sys, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from us_lab import DATA, rsi, sma, COST
SP = os.environ["SP"]
MAINT = 0.005

rows = []
for sym, a in DATA.items():
    ts, l, c = a[:, 0], a[:, 3], a[:, 4]
    r = rsi(c, 2); s200 = sma(c, 200); s5 = sma(c, 5)
    i = 210
    while i < len(c) - 12:
        if not (c[i] > s200[i] and r[i] < 10):
            i += 1; continue
        e = c[i + 1]
        held = None
        for k in range(i + 2, min(i + 12, len(c))):
            if c[k] > s5[k]:
                held = k; break
        if held is None:
            held = min(i + 11, len(c) - 1)
        mae = (l[i+1:held+1].min() - e) / e * 100
        rows.append({"ts": int(ts[i]), "mae": mae,
                     "fin": (c[held] - e) / e * 100, "sym": sym})
        i = held + 1
mae = np.array([x["mae"] for x in rows]); fin = np.array([x["fin"] for x in rows])
print(f"{len(rows)} trades\n")
print("── worst point reached during the hold (% of notional)")
for q in (50, 75, 90, 95, 99):
    print(f"   {q}th pct  {np.percentile(mae, 100-q):+.2f}%")
print(f"   absolute worst {mae.min():+.2f}%")
print("\n── how often it goes past a level at any point")
for lv in (-3, -5, -8, -12, -20):
    print(f"   past {lv:>3}%   {(mae <= lv).mean()*100:5.2f}%")

print("\n── net on MARGIN at each leverage, liquidation included")
print(f"{'lev':>4}{'liq at':>9}{'liquidated':>12}{'per trade':>12}{'worst day':>11}{'15y':>10}")
print("-" * 60)
CAP = 5
for lev in (1, 2, 3, 4, 5):
    liq = -(100.0 / lev - MAINT * 100)
    dead = mae <= liq
    pn = np.where(dead, liq, fin - COST)
    on_m = np.maximum(pn * lev, -100.0)
    byday = collections.defaultdict(float)
    for x, v in zip(rows, on_m, strict=True):
        byday[x["ts"] // 86400] += v / CAP
    print(f"{lev:>3}x{liq:>8.1f}%{dead.mean()*100:>11.2f}%{np.mean(on_m):>+11.2f}%"
          f"{min(byday.values()):>+10.1f}%{sum(byday.values()):>+9.0f}%")
