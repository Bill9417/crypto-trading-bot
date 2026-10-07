"""Rank-weighted carry: rebalance cadence, weekday offset, inverse-vol, lookback ensemble."""
import sys
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data

D = data.load_all()
P = panel.Panel(D)
r = lib.logret(P)
N = 0
def ev(lbl, Wp):
    global N; N += 1
    return panel.evaluate(P, Wp, label=lbl)
f = {lb: lib.roll_mean(P.fund, lb, lb // 2 + 1) for lb in (3, 5, 7, 10, 14, 21)}
print("--- lookback fill-in, weekly")
for lb in (5, 10, 21):
    ev(f"rw lb{lb}", lib.rank_weight(P, -f[lb]))
print("--- cadence lb7")
for every in (1, 3, 5, 10, 14):
    ev(f"rw lb7 every{every}", lib.rank_weight(P, -f[7], every=every))
print("--- weekday offsets lb7 weekly")
for off in range(1, 7):
    ev(f"rw lb7 off{off}", lib.rank_weight(P, -f[7], offset=off))
print("--- inverse-vol scaling")
for n in (20, 60):
    iv = 1.0 / lib.roll_std(r, n)
    for lb in (7, 14):
        ev(f"rw lb{lb} invvol{n}", lib.rank_weight(P, -f[lb], scale=iv))
print("--- lookback ensemble (mean of x-ranks)")
hasf = ~np.isnan(P.fund)
ens = np.nanmean(np.stack([lib.xrank(-f[lb], P.mem) for lb in (3, 7, 14)]), 0)
ev("rw ens(3,7,14)", lib.rank_weight(P, ens))
iv = 1.0 / lib.roll_std(r, 20)
ev("rw ens(3,7,14) invvol20", lib.rank_weight(P, ens, scale=iv))
print("variants", N)
