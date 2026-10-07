"""Carry decomposition: price vs funding; beta to BTC; rank-weighted variant."""
import sys, copy
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data, engine

D = data.load_all()
P = panel.Panel(D)
D0 = dict(D); D0["_funding"] = {k: {d: 0.0 for d in v} for k, v in D["_funding"].items()}
P0 = copy.copy(P); P0.D = D0
btc = P.keys.index("perp:BTC")
bret = np.full(P.T, np.nan); bret[:-2] = P.o[2:, btc] / P.o[1:-1, btc] - 1   # held over bar i+1 → engine day t[i+1]
N = 0
def ev(lbl, Wp):
    global N; N += 1
    a = panel.evaluate(P, Wp, label=lbl)
    b = panel.evaluate(P0, Wp, label="   price only", show=True)
    res = a["res"]
    # beta: engine day d = holding over day d; BTC open-open over day d
    dd = ((res["days"] - P.t[0]) // panel.DAY).astype(int)
    bo = np.full(len(dd), np.nan)
    ok = (dd >= 0) & (dd + 1 < P.T)
    bo[ok] = P.o[dd[ok] + 1, btc] / P.o[dd[ok], btc] - 1
    act = (res["gross"] > 0) & ~np.isnan(bo)
    cb = np.corrcoef(res["ret"][act], bo[act])[0, 1]
    beta = np.cov(res["ret"][act], bo[act])[0, 1] / np.var(bo[act])
    print(f"   corr to BTC {cb:+.2f} beta {beta:+.2f}")
    return a

for lb in (7, 14):
    f = lib.roll_mean(P.fund, lb, lb // 2 + 1)
    ev(f"carry lb{lb} q3", lib.rank_ls(P, -f, q=3))

def rank_weight(P, sig, every=7, mask=None):
    T, K = sig.shape
    Wp = np.zeros((T, K)); cur = np.zeros(K)
    for i in range(T):
        if i % every == 0:
            cur = np.zeros(K)
            ok = P.mem[i] & ~np.isnan(sig[i]) & ~np.isnan(P.c[i])
            if mask is not None: ok &= mask[i]
            idx = np.nonzero(ok)[0]
            if len(idx) >= 6:
                rk = np.argsort(np.argsort(sig[i, idx], kind="stable"), kind="stable").astype(float)
                z = rk - rk.mean()
                cur[idx] = z / np.abs(z).sum()
        Wp[i] = cur
    return Wp
for lb in (3, 7, 14, 30):
    f = lib.roll_mean(P.fund, lb, lb // 2 + 1)
    ev(f"carry rankwt lb{lb}", rank_weight(P, -f))
print("variants", N)
