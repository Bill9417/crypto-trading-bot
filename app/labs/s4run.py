"""Is the effect broad, or a few coins and a few days carrying it?

An edge that lives in three symbols is a story about three symbols.
"""
import os, sys, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import prep
from s2run import pick, COST
D = prep()
real = pick(D, 30, 96, "long")
net = {s: [] for s in D}
for d, g, s, _i in real:
    net[s].append(g - COST)
rows = [(np.mean(v), len(v), s) for s, v in net.items() if len(v) >= 3]
rows.sort(reverse=True)
pos = sum(1 for m, _n, _s in rows if m > 0)
print(f"── per symbol ({len(rows)} coins with >=3 trades)")
print(f"   {pos}/{len(rows)} coins positive\n")
for m, n, s in rows[:5]:
    print(f"   best  {s:<22} {m:+.3f}%  n={n}")
for m, n, s in rows[-5:]:
    print(f"   worst {s:<22} {m:+.3f}%  n={n}")

allnet = [g - COST for _d, g, _s, _i in real]
tot = np.sum(allnet)
top = sorted(allnet, reverse=True)[:10]
print("\n── concentration")
print(f"   total {tot:+.1f}%  ·  the 10 best trades are {np.sum(top):+.1f}% of it "
      f"({np.sum(top)/tot*100:.0f}%)")
med = np.median(allnet)
print(f"   median trade {med:+.3f}%   mean {np.mean(allnet):+.3f}%")

byday = collections.defaultdict(list)
for d, g, _s, _i in real:
    byday[d].append(g - COST)
dm = [np.mean(v) for v in byday.values()]
print(f"   {sum(1 for x in dm if x>0)}/{len(dm)} days positive")
