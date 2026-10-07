from common import *
from arena import judge, final
m = load()
d = D()
W = m.weights(d)
# 1. lookahead on 12 cut dates spanning design+holdout, plus "future poisoning"
days = run(W)["days"]
dates = [int(days[int(q * (len(days) - 1))]) for q in np.linspace(0.15, 0.995, 12)]
bad = judge.lookahead(m.weights, d, W, dates)
print("lookahead on 12 cut dates:", "CLEAN" if not bad else bad[:3])
# poisoning: replace everything after T by garbage and check weights <= T unchanged
T = CUT + 200 * DAY
P = {}
rng = np.random.default_rng(1)
for k, x in d.items():
    if k == "_funding": P[k] = x; continue
    y = {f: a.copy() for f, a in x.items()}
    late = x["t"] > T
    for f in ("o", "h", "l", "c"):
        y[f][late] = y[f][late] * np.exp(rng.normal(0, 0.3, late.sum()))
    P[k] = y
Wp = m.weights(P)
diff = max(float(np.max(np.abs(np.nan_to_num(W[k][d[k]["t"] <= T]) - np.nan_to_num(Wp[k][d[k]["t"] <= T])))) for k in W)
print("future-poisoning max |dw| on bars <= T:", diff)
# 2. drift: engine re-sets weights daily for free; estimate the extra turnover a real book pays to keep targets
def drift_cost(Wx, a, b):
    cal = {}
    for k, w in Wx.items():
        x = d[k]; t, o = x["t"], x["o"]; w = np.nan_to_num(np.asarray(w, float))
        r = np.zeros(len(t)); r[:-2] = o[2:] / o[1:-1] - 1      # return earned by w[i]
        mk = k.split(":")[0]
        for i in range(len(t) - 2):
            if w[i] == 0: continue
            day = int(t[i + 1])
            cal.setdefault(day, []).append((w[i], r[i], engine.COST[mk]))
    tot = 0.0; n = 0
    for day, lst in cal.items():
        if (a and day < a) or (b and day >= b): continue
        rp = sum(w * r for w, r, _ in lst)
        tot += sum(abs(w * (r - rp) / (1 + rp)) * c for w, r, c in lst)
    yrs = ((b or int(d["us:SPY"]["t"][-1])) - (a or int(d["us:SPY"]["t"][0]))) / DAY / 365
    return tot / yrs * 100
for name, Wx in (("multi", W), ("crown", baselines.crown(d))):
    print(f"{name}: extra drift-rebalance cost if re-set daily (upper bound): design {drift_cost(Wx, None, CUT):.2f}%/yr  holdout {drift_cost(Wx, CUT, None):.2f}%/yr")
# 3. 50/50 blend with crown, holdout and design
cr = run(baselines.crown(d)); mu = run(W)
bl = final.blend(cr, mu)
print("50/50 multi+crown:", "design", {k: round(v, 2) for k, v in st(bl, None, CUT).items() if k in ("cagr", "mdd", "sharpe")},
      "holdout", {k: round(v, 2) for k, v in st(bl, CUT, None).items() if k in ("cagr", "mdd", "sharpe")})
# 4. holdout sub-periods
H2 = 1735689600000  # 2025-01-01
for lab, a, b in (("2024", CUT, H2), ("2025-01..now", H2, None)):
    for name, r in (("multi", mu), ("crown", cr)):
        s = st(r, a, b); print(f"  {lab:14} {name:6} CAGR {s['cagr']:+6.1f}% MDD {s['mdd']:6.1f}% Sharpe {s['sharpe']:.2f}")
# 5. halves of design for QQQ question
HALF = 1514764800000
def build_eq(eq):
    Wx = {k: v for k, v in W.items() if not k.startswith("us:SPY") and not k.startswith("us:QQQ")}
    for k in eq:
        Wx[k] = 0.45 / len(eq) * m._vol_scale(d[k]["c"], 0.15, 252)
    return Wx
for lab, eq in (("SPY+QQQ", ("us:SPY", "us:QQQ")), ("SPY", ("us:SPY",)), ("QQQ", ("us:QQQ",)), ("SPY+DIA+IWM", ("us:SPY", "us:DIA", "us:IWM"))):
    r = run(build_eq(eq))
    print(f"  equity={lab:12} H1 S{st(r, None, HALF)['sharpe']:.2f}  H2 S{st(r, HALF, CUT)['sharpe']:.2f}  HOLDOUT S{st(r, CUT, None)['sharpe']:.2f} CAGR {st(r, CUT, None)['cagr']:+.1f}%")
# 6. rotation null on crypto sleeve only, holdout; and S9 vs BTC/ETH held holdout
Wc = sub(W, m.CRYPTO); rc = run(Wc); s = st(rc, CUT, None)
print("crypto sleeve holdout Sharpe", round(s["sharpe"], 2), "rotation p", judge.rotation_p(Wc, d, CUT, None, s["sharpe"]))
