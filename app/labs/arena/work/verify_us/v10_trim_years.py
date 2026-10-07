"""Survivor trim on the holdout (drop each period's 15 best + 15 worst single names); per-year
for the S6-replacement portfolio; holdout daily corr with S6."""
import numpy as np
from common import CUT, baselines, data, engine, fmt, load_sub, merge, scale

D = data.load_all()
usf = load_sub()
names = [k for k in D if k.startswith("us:") and k[3:] not in usf.ETFS]


def period_ret(k, a, b):
    t, c = D[k]["t"], D[k]["c"]
    sel = (t >= (a or 0)) & (t < (b or 1 << 62))
    cc = c[sel]
    return cc[-1] / cc[0] - 1 if len(cc) > 10 else np.nan


rv = usf._rv(D["us:SPY"]["c"], 20)
A = {"us:SPY": np.where(np.isfinite(rv), np.minimum(1.0, 0.15 / rv), 0.0)}
for lab, a, b in (("DESIGN", None, CUT), ("HOLDOUT", CUT, None)):
    pr = sorted((period_ret(k, a, b), k) for k in names if np.isfinite(period_ret(k, a, b)))
    drop = {k for _, k in pr[:15]} | {k for _, k in pr[-15:]}
    Dt = {k: v for k, v in D.items() if k not in drop}
    s = engine.stats(engine.run(usf.weights(Dt), Dt), a, b)
    print(f"{lab} trimmed (best15: {' '.join(k[3:] for _, k in pr[-15:][::-1][:8])}…)  FINAL {fmt(s)}  "
          f"| untrimmed {fmt(engine.stats(engine.run(usf.weights(D), D), a, b))} | vtSPY {fmt(engine.stats(engine.run(A, D), a, b))}")

S9, S6, US = baselines.s9(D), baselines.s6(D), usf.weights(D)
SPY = {"us:SPY": np.ones(len(D["us:SPY"]["t"]))}
P = {"👑 S9+S6": merge(scale(S9, .5), scale(S6, .5)), "S9+US": merge(scale(S9, .5), scale(US, .5)),
     "S9+SPY": merge(scale(S9, .5), scale(SPY, .5)), "S9+vtSPY": merge(scale(S9, .5), scale(A, .5))}
Y = {n: engine.stats(engine.run(W, D))["years"] for n, W in P.items()}
print("\nper year, %:      " + "  ".join(f"{n:>9}" for n in P) + "   US-SPY swap")
cnt = {"crown": 0, "spy": 0, "vt": 0}
for y in Y["S9+US"]:
    v = [Y[n][y] for n in P]
    print(f"  {y}            " + "  ".join(f"{x:+9.1f}" for x in v) + f"   {v[1] - v[2]:+6.1f}")
    cnt["crown"] += v[1] > v[0]
    cnt["spy"] += v[1] > v[2]
    cnt["vt"] += v[1] > v[3]
print(f"  S9+US beat 👑 in {cnt['crown']}/{len(Y['S9+US'])} years, S9+SPY in {cnt['spy']}, S9+vtSPY in {cnt['vt']}")


def dd(res):
    return dict(zip(res["days"].tolist(), res["ret"].tolist()))


ru, r6, rs = dd(engine.run(US, D)), dd(engine.run(S6, D)), dd(engine.run(SPY, D))
for lab, a, b in (("DESIGN", 0, CUT), ("HOLDOUT", CUT, 1 << 62)):
    ks = [k for k in rs if a <= k < b and rs[k] != 0]
    x = [r6.get(k, 0) for k in ks]
    print(f"daily corr with S6 {lab}: US_final {np.corrcoef([ru.get(k, 0) for k in ks], x)[0, 1]:+.2f}  "
          f"SPY {np.corrcoef([rs[k] for k in ks], x)[0, 1]:+.2f}")
