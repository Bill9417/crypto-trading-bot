"""Is momentum a diversifier for carry? correlation, blend, joint signal; BAB."""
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
f = {lb: lib.roll_mean(P.fund, lb, lb // 2 + 1) for lb in (3, 7, 14)}
ens = np.nanmean(np.stack([lib.xrank(-f[lb], P.mem) for lb in (3, 7, 14)]), 0)
hasf = ~np.isnan(f[7])
Wc = lib.rank_weight(P, ens)
c = ev("carry ens rw", Wc)
m14 = lib.mom(P, 14)
Wm = lib.rank_weight(P, m14)
m = ev("mom14 rw all members", Wm)
Wmf = lib.rank_weight(P, m14, mask=hasf)
mf = ev("mom14 rw funding-coins only", Wmf)
act = c["res"]["gross"] > 0
print("corr carry vs mom14(all)", np.corrcoef(c["res"]["ret"][act], m["res"]["ret"][act])[0, 1])
print("corr carry vs mom14(fcoins)", np.corrcoef(c["res"]["ret"][act], mf["res"]["ret"][act])[0, 1])
ev("blend 50/50 carry + mom14(all)", 0.5 * Wc + 0.5 * Wm)
# joint signal among funding coins
jr = lib.xrank(m14, P.mem & hasf) + ens
ev("joint rank(mom14)+carry ens", lib.rank_weight(P, jr))
# does funding still predict AFTER momentum? residualize funding on mom rank
print("--- BAB: beta-neutral low-beta (long low beta levered to beta 1)")
b = lib.beta_btc(P, r, 60)
def bab(P, b, every=7):
    T, K = b.shape; Wp = np.zeros((T, K)); cur = np.zeros(K)
    for i in range(T):
        if i % every == 0:
            cur = np.zeros(K)
            ok = P.mem[i] & ~np.isnan(b[i]) & (b[i] > 0.2)
            idx = np.nonzero(ok)[0]
            if len(idx) >= 16:
                o = idx[np.argsort(b[i, idx])]
                lo, hi = o[:8], o[-8:]
                bl, bh = b[i, lo].mean(), b[i, hi].mean()
                # weights wl, wh with wl*bl = wh*bh, wl + wh = 1
                wl = bh / (bl + bh); wh = bl / (bl + bh)
                cur[lo] = wl / 8; cur[hi] = -wh / 8
        Wp[i] = cur
    return Wp
ev("BAB beta60 q8", bab(P, b))
print("variants", N)
