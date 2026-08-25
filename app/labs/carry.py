"""How big is the carry you would be collecting, against what it costs to
collect it?"""
import os, sys, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from funding_fade import build
SP = os.environ["SP"]
COST = 2 * (0.00055 + 0.0010) * 100

for name, which in (("top 40", "hist"), ("41-120", "oos")):
    rows = build(which)
    rates = np.array([r["rate"] for r in rows])
    byts = collections.defaultdict(list)
    for r in rows:
        byts[r["ts"] // 3600000].append(r)
    hi = []
    for grp in byts.values():
        if len(grp) >= 10:
            grp.sort(key=lambda r: r["rate"])
            hi += grp[-max(1, len(grp)//10):]
    hc = np.array([r["carry"] for r in hi])
    print(f"── {name}")
    print(f"   funding per stamp: median {np.median(rates):+.4f}%  "
          f"p90 {np.percentile(rates,90):+.4f}%  p99 {np.percentile(rates,99):+.4f}%")
    print(f"   TOP-DECILE carry over a 24h short: mean {hc.mean():+.4f}%  "
          f"p90 {np.percentile(hc,90):+.4f}%")
    print(f"   round-trip trading cost:           {COST:.4f}%")
    print(f"   → you pay {COST/max(hc.mean(),1e-9):.0f}x the carry to collect it\n")
