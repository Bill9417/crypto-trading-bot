"""Per-name contribution of the dips sleeve, per period / per year; and how much of each
dip trade's return is the first session (next open -> following open)."""
import collections
import time

import numpy as np
from common import CUT, data, engine, load_sub

D = data.load_all()
W = load_sub().weights(D)
yr = lambda t: time.gmtime(t / 1000).tm_year  # noqa: E731

contrib = collections.defaultdict(float)     # (period, name) -> sum of daily ret contributions
first = collections.defaultdict(float)
rest = collections.defaultdict(float)
ntr = collections.defaultdict(int)
for k, w in W.items():
    if k == "us:SPY":
        continue
    res = engine.run({k: w}, D)
    for d, r in zip(res["days"], res["ret"]):
        if r != 0:
            per = "H" if d >= CUT else "D"
            contrib[(per, k)] += r
            contrib[(str(yr(d)), k)] += r
    # first-session vs rest per trade (weight 0.1 units)
    o = D[k]["o"]
    i = 0
    while i < len(w) - 2:
        if w[i] > 0 and (i == 0 or w[i - 1] == 0):
            j = i
            while j < len(w) and w[j] > 0:
                j += 1
            per = "H" if D[k]["t"][i] >= CUT else "D"
            if j + 1 < len(o):
                r1 = o[i + 2] / o[i + 1] - 1
                rall = o[j + 1] / o[i + 1] - 1
                first[per] += r1
                rest[per] += (1 + rall) / (1 + r1) - 1
                ntr[per] += 1
            i = j
        else:
            i += 1

for per in ("D", "H"):
    print(f"{per}: trades {ntr[per]}  mean first-session ret {first[per] / ntr[per] * 100:+.3f}%  "
          f"mean rest-of-trade ret {rest[per] / ntr[per] * 100:+.3f}%  (gross, before 0.06% round trip)")

for per in ("D", "H", "2024", "2025", "2026"):
    items = sorted(((v, k) for (p, k), v in contrib.items() if p == per), reverse=True)
    tot = sum(v for v, _ in items)
    print(f"\n{per}: dips sleeve sum of daily contributions {tot * 100:+.1f}% of capital")
    print("  top 8:   " + "  ".join(f"{k[3:]} {v * 100:+.1f}" for v, k in items[:8]))
    print("  worst 5: " + "  ".join(f"{k[3:]} {v * 100:+.1f}" for v, k in items[-5:]))
    top5 = sum(v for v, _ in items[:5])
    print(f"  top-5 names = {top5 / tot * 100:.0f}% of the sleeve's total" if tot else "")

# SPY over the same years, for scale
spy = engine.run({"us:SPY": np.ones(len(D["us:SPY"]["t"]))}, D)
for y in ("2024", "2025", "2026"):
    sel = np.array([str(yr(d)) == y for d in spy["days"]])
    print(f"SPY {y}: sum daily ret {spy['ret'][sel].sum() * 100:+.1f}%")
