"""How much of this survives losing its luckiest pieces?"""
import os, sys, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import prep
from s2run import pick, COST
D = prep()
real = pick(D, 30, 96, "long")
net = np.array([g - COST for _d, g, _s, _i in real])
print(f"n={len(net)}   mean {net.mean():+.3f}%   median {np.median(net):+.3f}%")

print("\n── drop the best k trades")
srt = np.sort(net)[::-1]
for k in (0, 1, 3, 5, 10, 20):
    print(f"   without the top {k:>2}   {srt[k:].mean():+.3f}%")

print("\n── jackknife: drop one COIN at a time")
bysym = collections.defaultdict(list)
for _d, g, s, _i in real:
    bysym[s].append(g - COST)
means = []
for s in bysym:
    rest = [x for k, v in bysym.items() if k != s for x in v]
    means.append((np.mean(rest), s))
means.sort()
print(f"   worst case (drop {means[0][1]}): {means[0][0]:+.3f}%")
print(f"   best  case (drop {means[-1][1]}): {means[-1][0]:+.3f}%")
print(f"   {sum(1 for m,_ in means if m>0)}/{len(means)} leave-one-coin-out means are positive")

print("\n── what a STOP LOSS would do to a tail-driven edge")
for sl in (1, 2, 3, 5, 100):
    clipped = np.maximum(net, -sl)
    print(f"   floor losses at -{sl}%   {clipped.mean():+.3f}%")
