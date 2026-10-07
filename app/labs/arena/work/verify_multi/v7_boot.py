from common import *
m = load()
d = D()
W = m.weights(d)
def const(key, x):
    return {key: np.full(len(d[key]["t"]), x)}
s9 = baselines.s9(d)
R = {"multi": run(W), "crown": run(baselines.crown(d)),
     "B2 S9 40%+SPY/QQQ 45% held": run(merge(scale(s9, .4), const("us:SPY", .225), const("us:QQQ", .225))),
     "no vol caps (S9 40+SPYQQQ 45+div 15)": None,
     "A static avg weights": None}
avgD = {a: (mean_w(W, a, 1501545600000, CUT) if a.startswith("spot") else mean_w(W, a, None, CUT)) for a in W}
R["A static avg weights"] = run(merge(*[const(a, x) for a, x in avgD.items()]))
# no vol caps: rebuild
Wn = {k: .2 * ind.donchian_state(d[k]["c"]) for k in m.CRYPTO}
Wn.update(const("us:SPY", .225)); Wn.update(const("us:QQQ", .225)); Wn.update(sub(W, m.DIVERS))
R["no vol caps (S9 40+SPYQQQ 45+div 15)"] = run(Wn)
cal = R["multi"]["days"]
def on(res):
    mp = dict(zip(res["days"].tolist(), res["ret"].tolist()))
    return np.array([mp.get(x, 0.0) for x in cal])
X = {n: on(r) for n, r in R.items()}
rng = np.random.default_rng(7)
def sharpe(r):
    s = r.std(ddof=1); return r.mean() / s * np.sqrt(365) if s > 0 else 0
def boot(a, b, sel, n=4000, blk=20):
    a, b = a[sel], b[sel]; L = len(a); out = np.empty(n)
    nb = L // blk + 1
    for i in range(n):
        st_ = rng.integers(0, L - blk, nb)
        idx = (st_[:, None] + np.arange(blk)[None, :]).ravel()[:L]
        out[i] = sharpe(a[idx]) - sharpe(b[idx])
    return sharpe(a) - sharpe(b), np.percentile(out, [2.5, 97.5]), (out <= 0).mean()
for lab, sel in (("DESIGN 2017-08..2023", (cal >= 1501545600000) & (cal < CUT)), ("DESIGN 2011-2023", cal < CUT), ("HOLDOUT", cal >= CUT)):
    print(lab)
    for n in X:
        if n == "multi": continue
        dlt, ci, p = boot(X["multi"], X[n], sel)
        print(f"   Sharpe(multi) - Sharpe({n:38}) = {dlt:+.2f}  95% CI [{ci[0]:+.2f}, {ci[1]:+.2f}]  P(diff<=0)={p:.2f}")
# regression of multi on replicating factors
def ols(y, Xs, names, sel):
    A = np.column_stack([np.ones(sel.sum())] + [x[sel] for x in Xs])
    b, *_ = np.linalg.lstsq(A, y[sel], rcond=None)
    res = y[sel] - A @ b
    r2 = 1 - res.var() / y[sel].var()
    return f"alpha {b[0]*365*100:+.1f}%/yr  " + "  ".join(f"{nm} {v:.2f}" for nm, v in zip(names, b[1:])) + f"  R2 {r2:.2f}"
F = {"S9": on(run(s9)), "SPYQQQ": on(run(merge(const("us:SPY", .5), const("us:QQQ", .5)))),
     "BTCETH": on(run(baselines.hold_majors(d))),
     "DIV": on(run(merge(*[const(a, .2) for a in m.DIVERS])))}
for lab, sel in (("DESIGN 2017-08..2023", (cal >= 1501545600000) & (cal < CUT)), ("HOLDOUT", cal >= CUT)):
    print(lab)
    print("   multi on [S9, SPYQQQ held, DIV held]:     ", ols(X["multi"], [F["S9"], F["SPYQQQ"], F["DIV"]], ["S9", "SPYQQQ", "DIV"], sel))
    print("   multi on [BTCETH held, SPYQQQ held, DIV]: ", ols(X["multi"], [F["BTCETH"], F["SPYQQQ"], F["DIV"]], ["BTCETH", "SPYQQQ", "DIV"], sel))
    print("   crown on [S9, SPYQQQ held]:               ", ols(X["crown"], [F["S9"], F["SPYQQQ"]], ["S9", "SPYQQQ"], sel))
