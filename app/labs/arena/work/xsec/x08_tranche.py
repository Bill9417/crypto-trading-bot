"""Tranched (7 weekday sub-books) carry: removes rebalance-day luck. Plateau over lookbacks."""
import sys
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data

D = data.load_all()
P = panel.Panel(D)
N = 0
def ev(lbl, Wp):
    global N; N += 1
    return panel.evaluate(P, Wp, label=lbl)
def tranche(sig, every=7):
    return np.mean([lib.rank_weight(P, sig, every=every, offset=o) for o in range(every)], 0)
f = {lb: lib.roll_mean(P.fund, lb, lb // 2 + 1) for lb in (1, 3, 5, 7, 10, 14, 21, 30)}
for lb in (1, 3, 5, 7, 10, 14, 21, 30):
    ev(f"tranche7 lb{lb}", tranche(-f[lb]))
for lbs in ((3, 7, 14), (5, 10, 20), (2, 7, 21)):
    ff = {lb: f.get(lb) if lb in f else lib.roll_mean(P.fund, lb, lb // 2 + 1) for lb in lbs}
    ens = np.nanmean(np.stack([lib.xrank(-ff[lb], P.mem) for lb in lbs]), 0)
    ev(f"tranche7 ens{lbs}", tranche(ens))
ens = np.nanmean(np.stack([lib.xrank(-f[lb], P.mem) for lb in (3, 7, 14)]), 0)
ev("tranche3 (every3) ens(3,7,14)", tranche(ens, every=3))
ev("daily rebalance ens(3,7,14)", lib.rank_weight(P, ens, every=1))
print("variants", N)
