"""Is the Sharpe gain distinguishable from noise? paired block bootstrap + information ratio; rotation null for S9 too."""
from common import *
from arena import judge

W = MF.weights(D)
S9 = baselines.s9(D)
S6 = baselines.s6(D)
C = lambda x: merge(scale(x, 0.5), scale(S6, 0.5))
pairs = {"FINAL vs S9": (W, S9), "crown' vs crown": (C(W), C(S9))}
rng = np.random.default_rng(7)


def aligned(ra, rb, a, b):
    da = dict(zip(ra["days"].tolist(), ra["ret"].tolist())); db = dict(zip(rb["days"].tolist(), rb["ret"].tolist()))
    days = [d for d in sorted(set(da) | set(db)) if (a is None or d >= a) and (b is None or d < b)]
    return np.array([da.get(d, 0.0) for d in days]), np.array([db.get(d, 0.0) for d in days])


sh = lambda r: r.mean() / r.std(ddof=1) * np.sqrt(365)
for nm, (Wa, Wb) in pairs.items():
    ra, rb = engine.run(Wa, D), engine.run(Wb, D)
    for per, (a, b) in WIN.items():
        x, y = aligned(ra, rb, a, b)
        n = len(x); L = 30
        diffs = []
        for _ in range(2000):
            st_ = rng.integers(0, n - L, n // L + 1)
            ix = np.concatenate([np.arange(s, s + L) for s in st_])[:n]
            diffs.append(sh(x[ix]) - sh(y[ix]))
        diffs = np.array(diffs)
        act = x - y
        ir = sh(act)
        print(f"{nm:16} {per:8} Sharpe {sh(x):.2f} vs {sh(y):.2f}  diff {sh(x) - sh(y):+.2f}  "
              f"boot 90% CI [{np.percentile(diffs, 5):+.2f}, {np.percentile(diffs, 95):+.2f}]  P(diff<=0)={np.mean(diffs <= 0):.2f}  "
              f"daily corr {np.corrcoef(x, y)[0, 1]:.2f}  active ret {act.mean() * 365 * 100:+.1f}%/yr IR {ir:.2f} (t={ir * np.sqrt(n / 365):.2f})")

print("\nrotation null on HOLDOUT (100 time-shifted copies, same judge function):")
for nm, WW in (("FINAL", W), ("S9", S9), ("crown", C(S9)), ("crown'", C(W))):
    s = engine.stats(engine.run(WW, D), CUT, None)
    p = judge.rotation_p(WW, D, CUT, None, s["sharpe"])
    print(f"  {nm:7} holdout Sharpe {s['sharpe']:.2f}  null p={p:.2f}")
