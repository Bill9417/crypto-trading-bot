"""Exact-final checks: halves, S9 on matched windows, LOO, costs, price/funding split, beta, extra lookahead dates."""
import sys, copy
sys.path.insert(0, ".")
import numpy as np
import panel
from arena import data, engine, baselines, judge
sys.path.insert(0, "/Users/wolfman/wolfscanner/app/labs/arena/submissions")
import xsec_final as F

D = data.load_all()
W = F.weights(D)
res = engine.run(W, D)
print("over_gross", res["over_gross"], "max gross", res["gross"].max())
A, H, M, C = panel.ACTIVE, panel.HALF, panel.MID, data.CUT
r9 = engine.run(baselines.s9(D), D)
rb = engine.run(baselines.crypto_basket(D), D)
for lbl, a, b in (("design(all)", None, C), ("active", A, C), ("H1", A, H), ("H2", H, C), ("M1", A, M), ("M2", M, C)):
    s = engine.stats(res, a, b); s9 = engine.stats(r9, a, b); sb = engine.stats(rb, a, b)
    print(f"{lbl:12} final sh {s['sharpe']:5.2f} cagr {s['cagr']:+6.1f} mdd {s['mdd']:6.1f} | S9 sh {s9['sharpe']:5.2f} cagr {s9['cagr']:+6.1f} | basket sh {sb['sharpe']:5.2f} cagr {sb['cagr']:+6.1f}")
# price-only
D0 = dict(D); D0["_funding"] = {k: {d: 0.0 for d in v} for k, v in D["_funding"].items()}
s0 = engine.stats(engine.run(W, D0), A, C); s1 = engine.stats(res, A, C)
print(f"price-only active cagr {s0['cagr']:+.1f} sh {s0['sharpe']:.2f} vs with funding {s1['cagr']:+.1f} sh {s1['sharpe']:.2f}")
# costs
old = dict(engine.COST)
for m in (2, 3):
    engine.COST["perp"] = old["perp"] * m
    s = engine.stats(engine.run(W, D), None, C); print(f"cost x{m}: sharpe {s['sharpe']:.2f} cagr {s['cagr']:+.1f}")
engine.COST.update(old)
# beta to BTC
b = D["perp:BTC"]; bo = {int(t): b["o"][i + 1] / b["o"][i] - 1 for i, t in enumerate(b["t"][:-1])}
act = res["gross"] > 0
x = res["ret"][act]; y = np.array([bo.get(int(d), np.nan) for d in res["days"][act]])
ok = ~np.isnan(y); print("corr to BTC", np.corrcoef(x[ok], y[ok])[0, 1])
# LOO: drop coin from D entirely
rows = []
for k in sorted(W):
    D2 = {kk: v for kk, v in D.items() if kk != k}
    r2 = engine.run(F.weights(D2), D2)
    rows.append((engine.stats(r2, None, C)["sharpe"], k, engine.stats(r2, A, H)["sharpe"], engine.stats(r2, H, C)["sharpe"]))
rows.sort()
for s in rows[:5]:
    print(f"  LOO drop {s[1]:14} sharpe {s[0]:.2f} H1 {s[2]:.2f} H2 {s[3]:.2f}")
print("  LOO min/median/max", rows[0][0], np.median([r[0] for r in rows]), rows[-1][0], "n", len(rows))
# extra lookahead dates
days = res["days"]; span = days[(days > days[0] + 240 * data.DAY)]
dates = [int(span[int(q * (len(span) - 1))]) for q in np.linspace(0.02, 0.99, 12)]
bad = judge.lookahead(F.weights, D, W, dates)
print("extra lookahead on 12 dates:", "CLEAN" if not bad else bad[:3])
# quarters
for q0 in ["2022-04-21", "2022-07-01", "2022-10-01", "2023-01-01", "2023-04-01", "2023-07-01", "2023-10-01"]:
    a = panel.ms(q0); s = engine.stats(res, a, min(a + 92 * panel.DAY, C))
    print(f"  {q0} ret {(s['x']-1)*100:+6.1f}% sharpe {s['sharpe']:5.2f} mdd {s['mdd']:6.1f}")
