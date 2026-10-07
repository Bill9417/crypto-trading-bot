"""Complement or replacement? Portfolios built at the WEIGHT level (engine costs, no leverage):
  👑 = .5 S9 + .5 S6  vs  .5 S9 + .5 US  vs  .5 S9 + .5 vtSPY  vs  .5 S9 + .5 SPY
  and three-leg blends. Also monthly corr with 👑 and with S9."""
import time

import numpy as np
from common import CUT, baselines, cost_mult, data, delay, engine, fmt, load_sub, merge, scale, years

D = data.load_all()
n = len(D["us:SPY"]["t"])


def rv(c, nn):
    c = np.asarray(c, float)
    lr = np.full(len(c), np.nan)
    lr[1:] = np.diff(np.log(c))
    out = np.full(len(c), np.nan)
    for i in range(nn, len(c)):
        out[i] = np.std(lr[i - nn + 1:i + 1], ddof=1)
    return out * np.sqrt(252)


v20 = rv(D["us:SPY"]["c"], 20)
A = {"us:SPY": np.where(np.isfinite(v20), np.minimum(1.0, 0.15 / v20), 0.0)}
SPY = {"us:SPY": np.ones(n)}
S9 = baselines.s9(D)
S6 = baselines.s6(D)
US = load_sub().weights(D)

P = {
    "👑 .5 S9 + .5 S6": merge(scale(S9, .5), scale(S6, .5)),
    ".5 S9 + .5 US_final": merge(scale(S9, .5), scale(US, .5)),
    ".5 S9 + .5 vtSPY (dumb twin)": merge(scale(S9, .5), scale(A, .5)),
    ".5 S9 + .5 SPY held": merge(scale(S9, .5), scale(SPY, .5)),
    "1/3 S9 + 1/3 S6 + 1/3 US": merge(scale(S9, 1 / 3), scale(S6, 1 / 3), scale(US, 1 / 3)),
    "1/3 S9 + 1/3 S6 + 1/3 vtSPY": merge(scale(S9, 1 / 3), scale(S6, 1 / 3), scale(A, 1 / 3)),
    ".5 👑 + .5 US (=.25S9+.25S6+.5US)": merge(scale(S9, .25), scale(S6, .25), scale(US, .5)),
    ".5 👑 + .5 vtSPY": merge(scale(S9, .25), scale(S6, .25), scale(A, .5)),
}
R = {}
print(f"{'':36} {'DESIGN':44} | HOLDOUT")
for name, Wx in P.items():
    res = engine.run(Wx, D)
    R[name] = res
    sd, sh = engine.stats(res, None, CUT), engine.stats(res, CUT, None)
    print(f"{name:36} {fmt(sd):44} | {fmt(sh)}   og={res['over_gross']}")
    print(f"{'':36} H years {years(sh)}")

print("\nstress on the replacement (.5 S9 + .5 US) vs 👑 and vs .5 S9 + .5 vtSPY:")
for lab, f in (("+1d delay", lambda W: delay(W, 1)),):
    for name in ("👑 .5 S9 + .5 S6", ".5 S9 + .5 US_final", ".5 S9 + .5 vtSPY (dumb twin)"):
        res = engine.run(f(P[name]), D)
        print(f"  {lab:10} {name:32} D {fmt(engine.stats(res, None, CUT)):42} | H {fmt(engine.stats(res, CUT, None))}")
with cost_mult(2.0):
    for name in ("👑 .5 S9 + .5 S6", ".5 S9 + .5 US_final", ".5 S9 + .5 vtSPY (dumb twin)"):
        res = engine.run(P[name], D)
        print(f"  {'costs x2':10} {name:32} D {fmt(engine.stats(res, None, CUT)):42} | H {fmt(engine.stats(res, CUT, None))}")


def monthly(res, a, b):
    out = {}
    for x, y in zip(res["days"], res["ret"]):
        if (a and x < a) or (b and x >= b):
            continue
        k = time.strftime("%Y-%m", time.gmtime(x / 1000))
        out[k] = out.get(k, 1.0) * (1 + y)
    return {k: v - 1 for k, v in out.items()}


crown = engine.run(P["👑 .5 S9 + .5 S6"], D)
s9 = engine.run(S9, D)
legs = {"US_final": engine.run(US, D), "vtSPY": engine.run(A, D), "SPY": engine.run(SPY, D), "S6": engine.run(S6, D)}
print("\nmonthly correlation:")
for win, (a, b) in (("DESIGN", (None, CUT)), ("HOLDOUT", (CUT, None))):
    mc, m9 = monthly(crown, a, b), monthly(s9, a, b)
    for lab, res in legs.items():
        ml = monthly(res, a, b)
        ks = sorted(set(mc) & set(ml) & set(m9))
        c1 = np.corrcoef([mc[k] for k in ks], [ml[k] for k in ks])[0, 1]
        c2 = np.corrcoef([m9[k] for k in ks], [ml[k] for k in ks])[0, 1]
        print(f"  {win:8} {lab:9} corr with 👑 {c1:+.2f}  with S9 {c2:+.2f}")
