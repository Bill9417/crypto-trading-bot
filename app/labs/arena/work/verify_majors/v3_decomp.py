"""Where does the return come from? sleeves, beta, ablations, dumb twins — DESIGN and HOLDOUT."""
from common import *
from build import *

W = MF.weights(D)
assert all(np.allclose(W[k], majors()[k]) for k in KEYS)
S9 = baselines.s9(D)
mkt = engine.run(baselines.hold_majors(D), D)
t = D["spot:BTC"]["t"]


def sel(res, a, b):
    d = res["days"]
    m = np.ones(len(d), bool)
    if a: m &= d >= a
    if b: m &= d < b
    return m


def beta_alpha(res, a, b):
    m1, m2 = sel(res, a, b), sel(mkt, a, b)
    dm = dict(zip(mkt["days"][m2].tolist(), mkt["ret"][m2].tolist()))
    x = np.array([dm[d] for d in res["days"][m1]]); y = res["ret"][m1]
    bt = np.cov(x, y)[0, 1] / np.var(x, ddof=1)
    al = (y.mean() - bt * x.mean()) * 365 * 100
    resid = y - bt * x
    return bt, al, resid.mean() / resid.std(ddof=1) * np.sqrt(365)


print("== 1. sleeves: sum of daily simple returns per coin (approx additive contribution, %/yr) ==")
for nm, (a, b) in WIN.items():
    for lab, WW in (("final", W), ("S9", S9)):
        parts = []
        for k in KEYS:
            r = engine.run({k: WW[k]}, D)
            m = sel(r, a, b)
            parts.append(f"{k[5:]} {r['ret'][m].mean() * 365 * 100:+5.1f}%/yr (Sh {engine.stats(r, a, b)['sharpe']:.2f})")
        print(f"  {nm:8} {lab:6} " + "  ".join(parts))

print("\n== 2. beta to BTC+ETH 50/50 held (daily), alpha %/yr, residual Sharpe ==")
for nm, (a, b) in WIN.items():
    for lab, WW in (("final", W), ("S9", S9)):
        r = engine.run(WW, D)
        bt, al, rs = beta_alpha(r, a, b)
        s = engine.stats(r, a, b)
        print(f"  {nm:8} {lab:6} beta {bt:.2f}  alpha {al:+6.1f}%/yr  resid-Sharpe {rs:.2f}  mean-gross {s['exposure']:.0f}%")

print("\n== 3. ablations (what each ingredient adds) ==")
abl = {
    "S9 55/20 half-each": S9,
    "S9 55/20 x voltarget40 (no ensemble)": majors(sig=s9sig()),
    "ensemble x fixed 0.5 (no vol target)": majors(size="fixed"),
    "FINAL ensemble x voltarget40": W,
    "ensemble x fixed BTC.6/ETH.4": majors(size="fixed", split=(0.6, 0.4)),
    "S9 x fixed BTC.6/ETH.4": majors(sig=s9sig(), size="fixed", split=(0.6, 0.4)),
    "voltarget40 buy&hold (no timing)": majors(sig=lambda c: np.ones(len(c))),
    "BTC+ETH held 50/50": baselines.hold_majors(D),
}
R = {}
for k, WW in abl.items():
    R[k] = row(k, WW)

print("\n== 4. DUMB TWINS at the final's own average exposure (per period) ==")
fin = engine.run(W, D)
for nm, (a, b) in WIN.items():
    m = sel(fin, a, b)
    s = engine.stats(fin, a, b)
    wb = W["spot:BTC"][(t >= (a or 0)) & (t < (b or 1e20))].mean()
    we = W["spot:ETH"][(t >= (a or 0)) & (t < (b or 1e20))].mean()
    static = {"spot:BTC": np.full(len(t), wb), "spot:ETH": np.full(len(t), we)}
    sf = engine.stats(engine.run(static, D), a, b)
    # vol-matched S9: scale S9 so its daily vol equals the final's in that period
    r9 = engine.run(S9, D)
    f = fin["ret"][m].std() / r9["ret"][sel(r9, a, b)].std()
    s9m = engine.stats(engine.run(scale(S9, min(f, 1.0)), D), a, b)
    # SPY at the final's vol
    sp = engine.run(baselines.hold(D, "us:SPY"), D)
    fs = fin["ret"][m].std() / sp["ret"][sel(sp, a, b)].std()
    sps = engine.stats(engine.run(scale(baselines.hold(D, "us:SPY"), min(fs, 1.0)), D), a, b)
    print(f"  {nm}: FINAL                C{s['cagr']:+6.1f} M{s['mdd']:6.1f} S{s['sharpe']:5.2f}  (avg BTC {wb:.2f} ETH {we:.2f})")
    print(f"  {nm}: static hold same avg  C{sf['cagr']:+6.1f} M{sf['mdd']:6.1f} S{sf['sharpe']:5.2f}")
    print(f"  {nm}: S9 scaled to same vol C{s9m['cagr']:+6.1f} M{s9m['mdd']:6.1f} S{s9m['sharpe']:5.2f}  (x{f:.2f})")
    print(f"  {nm}: SPY at same vol      C{sps['cagr']:+6.1f} M{sps['mdd']:6.1f} S{sps['sharpe']:5.2f}  (x{fs:.2f}, capped 1)")
