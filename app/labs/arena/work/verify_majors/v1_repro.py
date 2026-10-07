from common import *

for k in KEYS:
    t = D[k]["t"]
    gaps = np.diff(t) // DAY
    print(k, "bars", len(t), "first", t[0], "last", t[-1], "gaps>1:", int((gaps > 1).sum()), "max gap", gaps.max(),
          "dups", int((gaps == 0).sum()))
import time
print("last day", time.strftime("%Y-%m-%d", time.gmtime(D["spot:BTC"]["t"][-1] / 1000)),
      "SPY last", time.strftime("%Y-%m-%d", time.gmtime(D["us:SPY"]["t"][-1] / 1000)))
W = MF.weights(D)
S9 = baselines.s9(D)
S6 = baselines.s6(D)
crown = baselines.crown(D)
crown2 = merge(scale(W, 0.5), scale(S6, 0.5))
r = engine.run(W, D)
print("over_gross", r["over_gross"])
row("majors_final", W)
row("S9", S9)
row("S6", S6)
row("crown S9+S6", crown)
row("crown' majors+S6", crown2)
row("BTC+ETH held", baselines.hold_majors(D))
row("SPY held", baselines.hold(D, "us:SPY"))
