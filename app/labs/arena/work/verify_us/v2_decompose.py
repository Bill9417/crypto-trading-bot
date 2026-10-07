"""Where does us_final's return come from? Sleeves, beta/alpha, dumb twins."""
import numpy as np
from common import CUT, WIN, data, engine, fmt, load_sub, st, years

D = data.load_all()
mod = load_sub()
W = mod.weights(D)
spy = D["us:SPY"]
st_ = spy["t"]
n = len(st_)
pos = {int(t): i for i, t in enumerate(st_)}

core = {"us:SPY": W["us:SPY"].copy()}
dips = {k: w for k, w in W.items() if k != "us:SPY"}
dips_g = np.zeros(n)                      # dips gross on the SPY calendar
for k, w in dips.items():
    for i, t in enumerate(D[k]["t"]):
        j = pos.get(int(t))
        if j is not None:
            dips_g[j] += w[i]


def rv(c, nn):
    c = np.asarray(c, float)
    lr = np.full(len(c), np.nan)
    lr[1:] = np.diff(np.log(c))
    out = np.full(len(c), np.nan)
    for i in range(nn, len(c)):
        out[i] = np.std(lr[i - nn + 1:i + 1], ddof=1)
    return out * np.sqrt(252)


v20 = rv(spy["c"], 20)
vt = np.where(np.isfinite(v20), np.minimum(1.0, 0.15 / v20), 0.0)

twins = {
    "FINAL": W,
    "  core sleeve only (SPY part)": core,
    "  dips sleeve only": dips,
    "A vt-SPY alone (tv.15 rv20, full capital)": {"us:SPY": vt},
    "B dips replaced by SPY (same daily exposure)": {"us:SPY": W["us:SPY"] + dips_g},
    "SPY held": {"us:SPY": np.ones(n)},
}
# C: static SPY at the final's mean gross (per window, on US days)
for win, (a, b) in WIN.items():
    sel = np.ones(n, bool)
    if a:
        sel &= st_ >= a
    if b:
        sel &= st_ < b
    gmean = float((W["us:SPY"] + dips_g)[sel].mean())
    twins[f"C static SPY @ mean gross {gmean:.2f} ({win})"] = {"us:SPY": np.full(n, gmean)}

print(f"{'':48} {'DESIGN':44} | HOLDOUT")
R = {}
for name, Wt in twins.items():
    res = engine.run(Wt, D)
    R[name] = res
    sd, sh = engine.stats(res, None, CUT), engine.stats(res, CUT, None)
    print(f"{name:48} {fmt(sd):44} | {fmt(sh)}")
    if name.startswith("FINAL") or name.startswith("A ") or name.startswith("B ") or name.startswith("SPY"):
        print(f"{'':48} years D {years(sd)} | H {years(sh)}")

# additive contribution of the sleeves (log-free simple sum of daily returns, %/yr)
print("\nadditive contribution, mean daily ret x 365 (%/yr):")
for win, (a, b) in WIN.items():
    def ann(res):
        d, r = res["days"], res["ret"]
        sel = np.ones(len(d), bool)
        if a:
            sel &= d >= a
        if b:
            sel &= d < b
        return r[sel].mean() * 365 * 100
    print(f"  {win}: total {ann(R['FINAL']):+.2f}  core {ann(R['  core sleeve only (SPY part)']):+.2f}  "
          f"dips {ann(R['  dips sleeve only']):+.2f}")

# regression on SPY (US trading days), full strategy and dips sleeve per unit exposure
spy_res = R["SPY held"]


def series(res):
    m = dict(zip(res["days"].tolist(), res["ret"].tolist()))
    return m


ms = series(spy_res)
print("\nregression on SPY daily ret (US days):  alpha %/yr (252d), beta, t(alpha), resid vol")
for name in ("FINAL", "  dips sleeve only", "  core sleeve only (SPY part)", "A vt-SPY alone (tv.15 rv20, full capital)",
             "B dips replaced by SPY (same daily exposure)"):
    mr = series(R[name])
    for win, (a, b) in WIN.items():
        ds = [d for d in ms if (a is None or d >= a) and (b is None or d < b) and ms[d] != 0.0]
        x = np.array([ms[d] for d in ds])
        y = np.array([mr.get(d, 0.0) for d in ds])
        X = np.column_stack([np.ones(len(x)), x])
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        e = y - X @ beta
        se = np.sqrt(e.var(ddof=2) * np.linalg.inv(X.T @ X)[0, 0])
        print(f"  {name:46} {win:8} alpha {beta[0] * 252 * 100:+6.2f}%  beta {beta[1]:.2f}  "
              f"t {beta[0] / se:+.2f}  resid vol {e.std() * np.sqrt(252) * 100:.1f}%")

# dips sleeve per unit of exposure vs SPY on the same days (selection alpha)
print("\ndips sleeve: return per unit of exposure vs SPY on the same exposure (sum over days, %/yr of capital):")
mb = series(R["B dips replaced by SPY (same daily exposure)"])
mc = series(R["  core sleeve only (SPY part)"])
md = series(R["  dips sleeve only"])
for win, (a, b) in WIN.items():
    ds = [d for d in ms if (a is None or d >= a) and (b is None or d < b)]
    yrs = (max(ds) - min(ds)) / data.DAY / 365
    dip_sum = sum(md.get(d, 0) for d in ds)
    spy_same = sum(mb.get(d, 0) - mc.get(d, 0) for d in ds)
    print(f"  {win}: dips {dip_sum / yrs * 100:+.2f}%/yr  SPY at the dips' exposure {spy_same / yrs * 100:+.2f}%/yr  "
          f"selection excess {(dip_sum - spy_same) / yrs * 100:+.2f}%/yr")
