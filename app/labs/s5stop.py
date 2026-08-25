"""A catastrophe stop is an OPERATIONAL requirement, not a strategy choice.

S5 has no stop because stops were measured to make it worse — but every stop
tested was in the -1% to -8% range, where the dip-and-recover it lives on
happens. A stop far outside that range exists for a different reason: if this
process dies, an unstopped leveraged position sits there forever.

So: what does a stop cost at distances that are about survival rather than
about the trade?
"""
import os, sys, json, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi
SP = os.environ["SP"]
HOLD, RSI_LO = 96, 30
COST = 2 * (0.00055 + 0.0010) * 100

mae, fin = [], []
for d in (f"{SP}/hist", f"{SP}/oos"):
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        c, lo = a[:, 4], a[:, 3]
        e, r = ema(c, 200), rsi(c, 14)
        last = -10**9
        for i in range(300, len(c) - HOLD - 1):
            if i - last < HOLD or c[i] <= e[i] or not r[i] < RSI_LO:
                continue
            last = i
            mae.append((lo[i+1:i+1+HOLD].min() - c[i]) / c[i] * 100)
            fin.append((c[i+HOLD] - c[i]) / c[i] * 100)
mae, fin = np.array(mae), np.array(fin)
base = np.mean(fin - COST)
print(f"{len(mae)} trades · no stop = {base:+.3f}% of notional per trade\n")
print(f"{'stop':>6} {'triggered':>10} {'per trade':>11} {'vs no stop':>12}")
print("-" * 42)
for s in (-8, -10, -15, -20, -25, -30, -40):
    hit = mae <= s
    v = np.where(hit, s - COST, fin - COST)
    print(f"{s:>5}% {hit.mean()*100:>9.1f}% {np.mean(v):>10.3f}% "
          f"{np.mean(v)-base:>11.3f}%")
print("\n(the loss is what the stop costs the EDGE; the gain is that a dead"
      "\n process cannot leave a position open forever)")
