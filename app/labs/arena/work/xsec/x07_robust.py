"""Carry ens robustness: vol overlay, turnover/cost x2, leave-one-coin-out, offsets, by quarter."""
import sys, copy, time
sys.path.insert(0, ".")
import numpy as np
import panel, lib
from arena import data, engine

D = data.load_all()
P = panel.Panel(D)
r = lib.logret(P)
N = 0
def ev(lbl, Wp, PP=None, show=True):
    global N; N += 1
    return panel.evaluate(PP or P, Wp, label=lbl, show=show)
f = {lb: lib.roll_mean(P.fund, lb, lb // 2 + 1) for lb in (3, 7, 14)}
ens = np.nanmean(np.stack([lib.xrank(-f[lb], P.mem) for lb in (3, 7, 14)]), 0)
Wc = lib.rank_weight(P, ens)
base = ev("carry ens rw (base)", Wc)
# turnover
dw = np.abs(np.diff(np.nan_to_num(Wc), axis=0)).sum(1)
act = np.abs(Wc).sum(1) > 0
print(f"turnover: {dw[act[1:]].sum() / (act.sum() / 365):.1f}x capital per year -> cost {dw[act[1:]].sum() / (act.sum() / 365) * 0.105:.1f}%/yr")
# cost x2
old = dict(engine.COST); engine.COST["perp"] = 0.0021
ev("  cost x2 (0.21%/side)", Wc)
engine.COST["perp"] = 0.00315
ev("  cost x3 (0.315%/side)", Wc)
engine.COST.update(old)
print("--- vol overlay: scale book to target ex-ante vol (30d), cap 1")
def overlay(Wp, tgt, n=30):
    R = np.nan_to_num(np.exp(r) - 1)
    out = Wp.copy()
    for i in range(n, P.T):
        w = Wp[i]
        if not np.any(w):
            continue
        pr = R[i - n + 1:i + 1] @ w          # paper returns of TODAY's book over the last n days
        v = pr.std() * np.sqrt(365)
        out[i] = w * min(1.0, tgt / v) if v > 0 else w
    return out
for tgt in (0.10, 0.15, 0.20):
    ev(f"  overlay tgt{int(tgt*100)}%", overlay(Wc, tgt))
print("--- leave one coin out (coins ever traded)")
traded = [j for j in range(P.K) if np.any(Wc[:, j] != 0)]
rows = []
for j in traded:
    m = np.ones(P.K, bool); m[j] = False
    W2 = lib.rank_weight(P, ens, mask=np.repeat(m[None], P.T, 0))
    o = ev(P.keys[j], W2, show=False)
    rows.append((o["all"]["sharpe"], P.keys[j], o["h1"]["sharpe"], o["h2"]["sharpe"]))
rows.sort()
for s in rows:
    print(f"  drop {s[1]:14} sharpe {s[0]:.2f}  H1 {s[2]:.2f} H2 {s[3]:.2f}")
print("--- weekday offsets")
for off in range(7):
    ev(f"  offset {off}", lib.rank_weight(P, ens, offset=off))
print("--- by quarter (base)")
res = base["res"]
for q0 in ["2022-04-21", "2022-07-01", "2022-10-01", "2023-01-01", "2023-04-01", "2023-07-01", "2023-10-01"]:
    a = panel.ms(q0); b = a + 92 * panel.DAY
    s = engine.stats(res, a, min(b, data.CUT))
    print(f"  {q0}  ret {(s['x']-1)*100:+6.1f}%  sharpe {s['sharpe']:5.2f}  mdd {s['mdd']:6.1f}")
print("variants", N)
