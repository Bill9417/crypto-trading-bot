"""Same rule in PERCENT, against the null that matters: a random entry.

Costs are a fixed 0.31% round trip, so percent is the unit that answers the
question directly. And over a 180-day sample that trended, ANY long held 24h
shows a profit — so every row is paired with the same number of random entries
on the same symbols and the same calendar days.
"""
import os, sys, collections, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import prep, boot
SP = os.environ["SP"]
random.seed(20260824)
COST = 2 * (0.00055 + 0.0010) * 100          # 0.31% taker round trip
COST_MAKER = ((0.0002 + 0.0002) + (0.00055 + 0.0010)) * 100


def pick(D, rsi_lo, hold, side="long", trend=True, cool=None):
    cool = cool or hold
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - hold - 1):
            if i - last < cool:
                continue
            if trend and ((c[i] > d["e200"][i]) != (side == "long")):
                continue
            r = d["rsi"][i]
            if side == "long" and not r < rsi_lo:
                continue
            if side == "short" and not r > 100 - rsi_lo:
                continue
            g = (c[i + hold] - c[i]) / c[i] * 100
            out.append((int(ts[i]) // 86400000, g if side == "long" else -g, sym, i))
            last = i
    return out


def randomised(D, template, hold, side="long"):
    """One random entry per real trade, SAME symbol and SAME calendar day.
    Anything the market did that day is therefore in both arms."""
    byday = collections.defaultdict(list)
    for sym, d in D.items():
        days = (d["ts"] // 86400000).astype(np.int64)
        for i in range(300, len(d["c"]) - hold - 1):
            byday[(sym, int(days[i]))].append(i)
    out = []
    for day, _g, sym, _i in template:
        cand = byday.get((sym, day))
        if not cand:
            continue
        i = random.choice(cand)
        d = D[sym]
        g = (d["c"][i + hold] - d["c"][i]) / d["c"][i] * 100
        out.append((day, g if side == "long" else -g, sym, i))
    return out


def rep(tr, label, cost=COST, quiet=False):
    if len(tr) < 20:
        if not quiet:
            print(f"  {label:<40} n={len(tr)}")
        return None
    net = [t[1] - cost for t in tr]
    lo, hi = boot(net, [t[0] for t in tr])
    w = sum(1 for x in net if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    if not quiet:
        print(f"  {label:<40} n={len(tr):<5} net {np.mean(net):+.3f}%  "
              f"gross {np.mean([t[1] for t in tr]):+.3f}%  wr {w/len(net)*100:3.0f}%"
              f"  CI [{lo:+.3f},{hi:+.3f}]{star}")
    return np.mean(net)


D = prep()
print(f"{len(D)} symbols · cost {COST:.2f}% taker, {COST_MAKER:.2f}% maker entry\n")
for hold in (48, 96, 192):
    print(f"── hold {hold//4}h")
    for lo in (30, 35, 40):
        real = pick(D, lo, hold, "long")
        rep(real, f"  long RSI<{lo} above EMA200")
        rnd = randomised(D, real, hold, "long")
        rep(rnd, "    NULL random entry, same day/symbol")
    print()
