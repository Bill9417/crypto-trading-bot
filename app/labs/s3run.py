"""The decisive tests: paired difference vs the null, entry LATENCY, and
walk-forward on halves the rule was not chosen on.

Latency matters more than it looks. The live scanner records a median 222s
after a bar closes, so a rule that only works when filled at the signal bar's
closing tick is not a rule this stack can trade.
"""
import os, sys, collections, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import prep
from s2run import pick, randomised, COST, COST_MAKER
random.seed(31337)


def diff_test(D, real, hold, draws=200):
    """Real minus null, resampling the null `draws` times. The reported
    interval is over DAYS, so one violent afternoon counts once."""
    byday_real = collections.defaultdict(list)
    for d, g, _s, _i in real:
        byday_real[d].append(g)
    diffs = []
    for _ in range(draws):
        rnd = randomised(D, real, hold, "long")
        byday_null = collections.defaultdict(list)
        for d, g, _s, _i in rnd:
            byday_null[d].append(g)
        for d in byday_real:
            if d in byday_null:
                diffs.append((d, np.mean(byday_real[d]) - np.mean(byday_null[d])))
    by = collections.defaultdict(list)
    for d, v in diffs:
        by[d].append(v)
    per_day = [np.mean(v) for v in by.values()]
    ms = []
    for _ in range(3000):
        s = [random.choice(per_day) for _ in range(len(per_day))]
        ms.append(np.mean(s))
    ms.sort()
    return np.mean(per_day), ms[75], ms[2925], len(per_day)


def lag(D, rsi_lo, hold, bars):
    """Same signal, entry `bars` later — what latency costs."""
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - hold - bars - 1):
            if i - last < hold:
                continue
            if c[i] <= d["e200"][i] or not d["rsi"][i] < rsi_lo:
                continue
            e = c[i + bars]
            out.append((int(ts[i]) // 86400000, (c[i + bars + hold] - e) / e * 100, sym, i))
            last = i
    return out


D = prep()
HOLD, LO = 96, 30
real = pick(D, LO, HOLD, "long")
m, lo, hi, nd = diff_test(D, real, HOLD)
print(f"── RSI<{LO} above EMA200, hold {HOLD//4}h, n={len(real)} over {nd} days")
print(f"   beats a same-day random entry by {m:+.3f}%  CI [{lo:+.3f},{hi:+.3f}]"
      f"{'   ← clear of zero' if lo > 0 else ''}\n")

print("── entry latency: the scanner records ~222s after the close")
for b in (0, 1, 2, 4):
    tr = lag(D, LO, HOLD, b)
    net = [t[1] - COST for t in tr]
    print(f"   entry {b*15:>2} min late   n={len(tr):<5} net {np.mean(net):+.3f}%"
          f"   gross {np.mean([t[1] for t in tr]):+.3f}%")

print("\n── walk-forward: the rule was picked on the whole sample, so split it")
ts_all = sorted(t[0] for t in real)
mid = ts_all[len(ts_all)//2]
for name, sel in (("first half", [t for t in real if t[0] < mid]),
                  ("second half", [t for t in real if t[0] >= mid])):
    net = [t[1] - COST for t in sel]
    nm = [t[1] - COST_MAKER for t in sel]
    w = sum(1 for x in net if x > 0)
    print(f"   {name:<12} n={len(sel):<5} net {np.mean(net):+.3f}%  "
          f"(maker entry {np.mean(nm):+.3f}%)  wr {w/len(net)*100:3.0f}%")
