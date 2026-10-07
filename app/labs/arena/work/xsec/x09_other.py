"""Other crowding/attention proxies on ALL 40 members (tranched, rank-weighted)."""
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
def tranche(sig, every=7, mask=None):
    return np.mean([lib.rank_weight(P, sig, every=every, offset=o, mask=mask) for o in range(every)], 0)
lv = np.log(P.v)
for s, l in ((7, 60), (3, 30), (14, 90)):
    ab = lib.roll_mean(lv, s) - lib.roll_mean(lv, l)
    ev(f"abn-volume {s}/{l} (long LOW)", tranche(-ab))
for n in (14, 30):
    mx = np.full_like(r, np.nan)
    for i in range(n, P.T):
        mx[i] = np.nanmax(r[i - n + 1:i + 1], 0)
    ev(f"MAX{n} (long LOW)", tranche(-mx))
# abnormal volume restricted to the funding coins, and the non-funding coins
hasf = ~np.isnan(lib.roll_mean(P.fund, 7, 4))
ab = lib.roll_mean(lv, 7) - lib.roll_mean(lv, 60)
ev("abn-volume 7/60 non-funding coins", tranche(-ab, mask=~hasf))
print("variants", N)
