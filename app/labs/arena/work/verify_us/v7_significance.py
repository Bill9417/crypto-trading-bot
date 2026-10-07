"""Is FINAL's edge over its beta twins significant? IR of daily excess; block bootstrap of the
Sharpe gap vs SPY / vtSPY; design halves; holdout without 2026; S6's own dips on the same core."""
import numpy as np
from common import CUT, baselines, data, engine, fmt, load_sub

D = data.load_all()
spy = D["us:SPY"]
n = len(spy["t"])
H2 = 1509494400000          # 2017-11-01, the designer's half boundary
Y26 = 1767225600000         # 2026-01-01


def rv(c, nn):
    c = np.asarray(c, float)
    lr = np.full(len(c), np.nan)
    lr[1:] = np.diff(np.log(c))
    out = np.full(len(c), np.nan)
    for i in range(nn, len(c)):
        out[i] = np.std(lr[i - nn + 1:i + 1], ddof=1)
    return out * np.sqrt(252)


vt = np.where(np.isfinite(rv(spy["c"], 20)), np.minimum(1.0, 0.15 / rv(spy["c"], 20)), 0.0)
US = load_sub().weights(D)
dg = np.zeros(n)
pos = {int(t): i for i, t in enumerate(spy["t"])}
for k, w in US.items():
    if k != "us:SPY":
        for i, t in enumerate(D[k]["t"]):
            j = pos.get(int(t))
            if j is not None:
                dg[j] += w[i]
# S6's original dips + the same vol-targeted core on the free capital
S6 = baselines.s6(D)
s6g = np.zeros(n)
for k, w in S6.items():
    for i, t in enumerate(D[k]["t"]):
        j = pos.get(int(t))
        if j is not None:
            s6g[j] += abs(w[i])
S6core = dict(S6)
S6core["us:SPY"] = S6.get("us:SPY", np.zeros(n)) + np.minimum(np.maximum(0, 1 - s6g), vt)

runs = {
    "FINAL": engine.run(US, D),
    "A vtSPY": engine.run({"us:SPY": vt}, D),
    "B dips->SPY": engine.run({"us:SPY": US["us:SPY"] + dg}, D),
    "SPY held": engine.run({"us:SPY": np.ones(n)}, D),
    "S6 dips + vt core": engine.run(S6core, D),
}
wins = [("D-H1 2011-17", None, H2), ("D-H2 2017-23", H2, CUT), ("DESIGN", None, CUT),
        ("HOLD 24-25", CUT, Y26), ("HOLD 2026", Y26, None), ("HOLDOUT", CUT, None)]
for lab, a, b in wins:
    print(lab)
    for name, res in runs.items():
        print(f"   {name:18} {fmt(engine.stats(res, a, b))}")


def sl(res, a, b):
    d, r = res["days"], res["ret"]
    sel = np.ones(len(d), bool)
    if a:
        sel &= d >= a
    if b:
        sel &= d < b
    return r[sel]


rng = np.random.default_rng(11)
print("\nexcess of FINAL over each twin: IR (ann.), t, and block-bootstrap P(Sharpe FINAL > twin), 21-day blocks")
for lab, a, b in (("DESIGN", None, CUT), ("HOLDOUT", CUT, None), ("HOLD 24-25", CUT, Y26)):
    f = sl(runs["FINAL"], a, b)
    for tw in ("A vtSPY", "B dips->SPY", "SPY held"):
        g = sl(runs[tw], a, b)
        e = f - g
        ir = e.mean() / e.std(ddof=1) * np.sqrt(365)
        t = e.mean() / e.std(ddof=1) * np.sqrt(len(e))
        L = 21
        nb = len(f) // L
        wins_ = 0
        for _ in range(2000):
            idx = np.concatenate([np.arange(s, s + L) for s in rng.integers(0, len(f) - L, nb)])
            fs, gs = f[idx], g[idx]
            wins_ += (fs.mean() / fs.std()) > (gs.mean() / gs.std())
        print(f"   {lab:10} vs {tw:12} excess {e.mean() * 365 * 100:+5.2f}%/yr  IR {ir:+.2f}  t {t:+.2f}  "
              f"P(Sh_FINAL>Sh_twin) {wins_ / 2000:.2f}")

# correlation of FINAL / its dips sleeve with S6 (daily, US days)
dres = engine.run({k: w for k, w in US.items() if k != "us:SPY"}, D)
s6res = engine.run(S6, D)
for lab, a, b in (("DESIGN", None, CUT), ("HOLDOUT", CUT, None)):
    x = sl(s6res, a, b)
    print(f"daily corr with S6 ({lab}): FINAL {np.corrcoef(sl(runs['FINAL'], a, b), x)[0, 1]:+.2f}  "
          f"dips sleeve {np.corrcoef(sl(dres, a, b), x)[0, 1]:+.2f}  SPY {np.corrcoef(sl(runs['SPY held'], a, b), x)[0, 1]:+.2f}")
