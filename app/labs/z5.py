"""Pooled, and where the in-sample number came from."""
import os, sys, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zonelab as Z
from z3 import limit_trades
SP = os.environ["SP"]


def fills(D, p):
    t = []
    for s, bars in D.items():
        for x in limit_trades(bars, p, rest="signal"):
            if x["filled"]:
                x["sym"] = s
                t.append(x)
    return t


IN, OUT = Z.load(f"{SP}/hist"), Z.load(f"{SP}/oos")
p = {"tp_r": 2.0}
a, b = fills(IN, p), fills(OUT, p)
allt = a + b
net = [x["r"] for x in allt]
lo, hi = Z.boot(net, [x["day"] for x in allt])
print(f"── POOLED, all {len(IN)+len(OUT)} coins")
print(f"   n={len(net)}  net {np.mean(net):+.3f}R  "
      f"gross {np.mean([x['gross'] for x in allt]):+.3f}R  "
      f"CI [{lo:+.3f},{hi:+.3f}]")

print("\n── was the in-sample number carried by a few coins?")
for name, sel in (("in-sample", a), ("out-of-sample", b)):
    bysym = collections.defaultdict(list)
    for x in sel:
        bysym[x["sym"]].append(x["r"])
    m = [(np.mean(v), len(v), s) for s, v in bysym.items() if len(v) >= 3]
    m.sort(reverse=True)
    pos = sum(1 for x, _n, _s in m if x > 0)
    tot = sum(np.mean(v) * len(v) for v in bysym.values())
    top = sorted(np.array([x["r"] for x in sel]), reverse=True)[:5]
    print(f"   {name:<14} {pos}/{len(m)} coins positive · "
          f"the best 5 trades are {np.sum(top):+.1f}R of {tot:+.1f}R total")
    if m:
        print(f"   {'':<14} best {m[0][2][:16]} {m[0][0]:+.2f}R  "
              f"worst {m[-1][2][:16]} {m[-1][0]:+.2f}R")

print("\n── the same rule, half the in-sample coins at a time")
ks = sorted(IN)
for lab, sub in (("first 20", {k: IN[k] for k in ks[:20]}),
                 ("last 20", {k: IN[k] for k in ks[20:]})):
    f = fills(sub, p)
    if len(f) > 20:
        v = [x["r"] for x in f]
        print(f"   {lab:<14} n={len(v):<4} net {np.mean(v):+.3f}R")
