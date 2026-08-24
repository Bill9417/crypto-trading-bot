"""THE test: the same rule, unchanged, on 80 coins it was never fitted on.

No parameters are re-picked here. RSI<30, above the 200 EMA, hold 24h, no
stop, taker costs — exactly what the top-40 search landed on.
"""
import os, sys, json, glob, collections, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi, boot
from s2run import COST, COST_MAKER
SP = os.environ["SP"]
random.seed(4242)
RSI_LO, HOLD = 30, 96


def prep_dir(d):
    out = {}
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        c = a[:, 4]
        out[os.path.basename(fn)[:-5]] = {
            "ts": a[:, 0], "c": c, "e200": ema(c, 200), "rsi": rsi(c)}
    return out


def pick(D):
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - HOLD - 1):
            if i - last < HOLD or c[i] <= d["e200"][i] or not d["rsi"][i] < RSI_LO:
                continue
            last = i
            out.append((int(ts[i]) // 86400000, (c[i+HOLD]-c[i])/c[i]*100, sym, i))
    return out


def randomised(D, template):
    byday = collections.defaultdict(list)
    for sym, d in D.items():
        days = (d["ts"] // 86400000).astype(np.int64)
        for i in range(300, len(d["c"]) - HOLD - 1):
            byday[(sym, int(days[i]))].append(i)
    out = []
    for day, _g, sym, _i in template:
        cand = byday.get((sym, day))
        if not cand:
            continue
        i = random.choice(cand); d = D[sym]
        out.append((day, (d["c"][i+HOLD]-d["c"][i])/d["c"][i]*100))
    return out


def rep(v, dd, label):
    lo, hi = boot(v, dd)
    w = sum(1 for x in v if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<40} n={len(v):<5} {np.mean(v):+.3f}%  wr {w/len(v)*100:3.0f}%"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")


D = prep_dir(f"{SP}/oos")
print(f"OUT-OF-SAMPLE: {len(D)} coins never used to choose this rule\n")
real = pick(D)
rep([g - COST for _d, g, _s, _i in real], [t[0] for t in real], "  RSI<30 > EMA200, hold 24h, taker")
rep([g - COST_MAKER for _d, g, _s, _i in real], [t[0] for t in real], "  same, maker entry")
rnd = randomised(D, real)
rep([g - COST for _d, g in rnd], [t[0] for t in rnd], "  NULL random entry same day/coin")

# paired difference by day
br, bn = collections.defaultdict(list), collections.defaultdict(list)
for d, g, _s, _i in real:
    br[d].append(g)
for d, g in rnd:
    bn[d].append(g)
diff = [np.mean(br[d]) - np.mean(bn[d]) for d in br if d in bn]
ms = []
for _ in range(3000):
    ms.append(np.mean([random.choice(diff) for _ in range(len(diff))]))
ms.sort()
print(f"\n  beats a random entry by {np.mean(diff):+.3f}%  "
      f"CI [{ms[75]:+.3f},{ms[2925]:+.3f}]{'   ← clear of zero' if ms[75]>0 else ''}")
bysym = collections.defaultdict(list)
for _d, g, s, _i in real:
    bysym[s].append(g - COST)
pos = sum(1 for v in bysym.values() if len(v) >= 3 and np.mean(v) > 0)
tot = sum(1 for v in bysym.values() if len(v) >= 3)
print(f"  {pos}/{tot} out-of-sample coins positive")
