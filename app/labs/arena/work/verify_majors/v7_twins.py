"""Dumber trend twins + beta attribution of the holdout active return + sub-period split."""
from common import *
from build import *

W = MF.weights(D)
S9 = baselines.s9(D)
S6 = baselines.s6(D)
C = lambda x: merge(scale(x, 0.5), scale(S6, 0.5))


def s9_fullbudget():
    s = {k: ind.donchian_state(D[k]["c"]) for k in KEYS}
    n = s["spot:BTC"] + s["spot:ETH"]
    return {k: np.where(n > 0, s[k] / np.maximum(n, 1), 0.0) for k in KEYS}


def above_sma(L):
    return majors(sig=lambda c: np.nan_to_num((c > ind.sma(c, L)).astype(float) * ~np.isnan(ind.sma(c, L))), size="fixed")


twins = {
    "FINAL": W,
    "S9": S9,
    "S9 full budget (1.0 to a lone long)": s9_fullbudget(),
    "close > SMA200, half each": above_sma(200),
    "close > SMA100, half each": above_sma(100),
    "close > SMA50, half each": above_sma(50),
    "ensemble x fixed 0.5 (no vol tgt)": majors(size="fixed"),
}
for k, WW in twins.items():
    row(k, WW)
print("\ncrown with each twin in place of S9:")
for k, WW in twins.items():
    row("crown[" + k[:30] + "]", C(WW))

print("\nholdout active return FINAL - S9, attribution:")
mkt = engine.run(baselines.hold_majors(D), D)
for per, (a, b) in WIN.items():
    out = []
    for WW in (W, S9):
        r = engine.run(WW, D)
        m = (r["days"] >= (a or 0)) & (r["days"] < (b or 1e20))
        mm = (mkt["days"] >= (a or 0)) & (mkt["days"] < (b or 1e20))
        x, y = mkt["ret"][mm], r["ret"][m]
        bt = np.cov(x, y)[0, 1] / np.var(x, ddof=1)
        out.append((bt, y.mean() * 365, x.mean() * 365))
    (bf, mf_, mk), (b9, m9, _) = out
    print(f"  {per}: active {(mf_ - m9) * 100:+.1f}%/yr = beta part {(bf - b9) * mk * 100:+.1f}% (dbeta {bf - b9:+.2f} x mkt {mk * 100:.0f}%/yr) + alpha part {((mf_ - m9) - (bf - b9) * mk) * 100:+.1f}%")

print("\nholdout sub-periods:")
for (p, q) in (((2024, 1, 1), (2025, 1, 1)), ((2025, 1, 1), (2026, 1, 1)), ((2026, 1, 1), (2026, 12, 31))):
    a, b = ms(*p), ms(*q)
    line = f"  {p[0]}: "
    for k, WW in (("FINAL", W), ("S9", S9), ("crown", C(S9)), ("crown'", C(W))):
        s = engine.stats(engine.run(WW, D), a, b)
        line += f"{k} S{s['sharpe']:5.2f} M{s['mdd']:6.1f}  "
    print(line)
