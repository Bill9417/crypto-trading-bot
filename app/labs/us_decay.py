"""The two things that would make the headline number a lie.

DECAY   the literature says the edge faded after 2010 as HFT arrived. Split
        by year and look, rather than repeat it.
SURVIVORSHIP  the universe is today's S&P 100. A company that fell and never
        recovered is not in it, and that bias points exactly the way a
        buy-the-dip result does. Proxied by splitting on each name's own
        15-year return, and by excluding the 2020 crash recovery.
"""
import os, sys, collections, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from us_lab import run, DATA, rep, COST
SP = os.environ["SP"]

T = run(2, 10, "sma5")
print(f"\n{len(T)} trades · cost {COST}% round trip\n")
print("── by calendar year (the decay claim)")
byy = collections.defaultdict(list)
for ts, r, _h, _s in T:
    byy[dt.datetime.utcfromtimestamp(ts).year].append(r)
pos = 0
for y in sorted(byy):
    v = byy[y]
    if len(v) < 50:
        continue
    m = float(np.mean(v))
    pos += 1 if m > 0 else 0
    bar = "█" * max(0, int(m * 20))
    print(f"   {y}  n={len(v):<5} {m:+.3f}%  {bar}")
yrs = [y for y in byy if len(byy[y]) >= 50]
print(f"   {pos}/{len(yrs)} years positive")

print("\n── last 5 years only, the out-of-sample half of the decay question")
cut = dt.datetime(2021, 1, 1).timestamp()
rep([t for t in T if t[0] >= cut], "   2021 onwards")
rep([t for t in T if t[0] < cut], "   before 2021")

print("\n── survivorship proxy: split names by their OWN 15y return")
ret = {}
for sym, a in DATA.items():
    c = a[:, 4]
    ret[sym] = (c[-1] - c[200]) / c[200] * 100
lo = {s for s, r in ret.items() if r < np.median(list(ret.values()))}
rep([t for t in T if t[3] in lo], "   the weaker half of names")
rep([t for t in T if t[3] not in lo], "   the stronger half")

print("\n── without the 2020 crash recovery (Feb-Jun 2020)")
a, b = dt.datetime(2020, 2, 1).timestamp(), dt.datetime(2020, 7, 1).timestamp()
rep([t for t in T if not (a <= t[0] < b)], "   2020 crash excluded")
rep([t for t in T if a <= t[0] < b], "   the crash window alone")
