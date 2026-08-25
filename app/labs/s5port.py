"""The portfolio, not the trade.

Per-trade numbers treat every position as independent. S5 fires on a PULLBACK,
so when the whole market pulls back it fires on many coins at once and they
all live or die on the same move. That is where an account dies, and it does
not appear anywhere in a per-trade average.
"""
import os, sys, json, glob, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi
SP = os.environ["SP"]
HOLD, RSI_LO, MAINT = 96, 30, 0.005
COST = 2 * (0.00055 + 0.0010) * 100
CAP = int(os.getenv("CAP", "8"))              # max concurrent

ev = []
for d in (f"{SP}/hist", f"{SP}/oos"):
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        ts, c, lo = a[:, 0], a[:, 4], a[:, 3]
        e, r = ema(c, 200), rsi(c, 14)
        last = -10**9
        for i in range(300, len(c) - HOLD - 1):
            if i - last < HOLD or c[i] <= e[i] or not r[i] < RSI_LO:
                continue
            last = i
            ev.append({"ts": int(ts[i]),
                       "out": int(ts[i]) + HOLD * 900000,
                       "mae": (lo[i+1:i+1+HOLD].min() - c[i]) / c[i] * 100,
                       "fin": (c[i+HOLD] - c[i]) / c[i] * 100})
ev.sort(key=lambda x: x["ts"])
print(f"{len(ev)} signals over 180 days\n")

# how many would be open at once, under a cap
open_until, taken, skipped = [], [], 0
for s in ev:
    open_until = [t for t in open_until if t > s["ts"]]
    if len(open_until) >= CAP:
        skipped += 1
        continue
    open_until.append(s["out"])
    taken.append(s)
conc = []
for s in taken:
    conc.append(sum(1 for t in taken if t["ts"] <= s["ts"] < t["out"]))
print(f"cap {CAP}: {len(taken)} taken, {skipped} skipped for want of a slot")
print(f"  concurrency  median {int(np.median(conc))}  max {max(conc)}\n")

print(f"{'lev':>4}  {'worst DAY on the whole book':>30}  {'worst week':>12}  {'total':>10}")
print("-" * 64)
for lev in (1, 2, 3, 5, 10):
    liq_at = -(100.0 / lev - MAINT * 100)
    byday = collections.defaultdict(float)
    tot = 0.0
    for s in taken:
        dead = s["mae"] <= liq_at
        pl = max((liq_at if dead else s["fin"] - COST) * lev, -100.0)
        # one unit of margin per position, so a day's number is in units of
        # ONE position's margin — with CAP open, divide by CAP for account %
        byday[s["ts"] // 86400000] += pl / CAP
        tot += pl / CAP
    days = sorted(byday)
    wk = min(sum(byday[d] for d in days[i:i+7]) for i in range(len(days)-7))
    print(f"{lev:>3}x  {min(byday.values()):>29.1f}%  {wk:>11.1f}%  {tot:>9.1f}%")
print("\n(a day's figure is % of the account when every slot is filled;"
      "\n -100% means the account is gone that day)")
