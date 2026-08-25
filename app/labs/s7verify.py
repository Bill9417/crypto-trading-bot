"""Finish Grok's search: retest its survivor on 3x the data it was found on.

s7search.py swept 20 rules over ~64 days of 15m bars and time-split the best
eight. Nearly all of them were first-half only — +5.0% then -0.8%, +4.7% then
-1.3% — which is what a short window plus twenty tries produces.

ONE held across the split: "a sharp 4h dump inside an uptrend", +0.759% then
+0.684% on n=1467. That is the one worth spending real data on, and there is
real data here: 180 days across 120 coins, and 80 of those coins were never
in Grok's cache at all.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rma, rsi, boot
SP = os.environ["SP"]
random.seed(20260826)
COST = 2 * (0.00055 + 0.0010) * 100
HOLD = 96


def prep(d):
    out = {}
    for fn in sorted(glob.glob(f"{SP}/{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        ts, h, l, c = a[:, 0], a[:, 2], a[:, 3], a[:, 4]
        tr = np.maximum(h - l, np.maximum(abs(h - np.roll(c, 1)), abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        atr = np.where(rma(tr, 14) <= 0, np.nan, rma(tr, 14))
        out[os.path.basename(fn)[:-5]] = {
            "ts": ts, "c": c, "atr": atr, "e200": ema(c, 200),
            "rsi": rsi(c, 14), "mom4h": (c - np.roll(c, 16)) / atr}
    return out


def pick(D, thr, hold=HOLD):
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(300, n - hold - 1):
            if i - last < hold or not np.isfinite(d["atr"][i]):
                continue
            if c[i] <= d["e200"][i] or not d["mom4h"][i] < thr:
                continue
            last = i
            out.append((int(ts[i]) // 86400000,
                        (c[i + hold] - c[i]) / c[i] * 100, sym))
    return out


def line(tr, label):
    if len(tr) < 30:
        print(f"  {label:<42} n={len(tr)}"); return
    net = [t[1] - COST for t in tr]
    lo, hi = boot(net, [t[0] for t in tr])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<42} n={len(net):<5} {np.mean(net):+.3f}%  "
          f"med {np.median(net):+.3f}%  wr "
          f"{sum(1 for x in net if x>0)/len(net)*100:3.0f}%  "
          f"CI [{lo:+.3f},{hi:+.3f}]{star}")


IN, OUT = prep("hist"), prep("oos")
print(f"in-sample {len(IN)} coins · out-of-sample {len(OUT)} coins "
      f"(never in Grok's cache) · 180 days\n")
print("── the survivor: 4h momentum dump inside an uptrend")
for thr in (-1.0, -1.5, -2.0):
    a, b = pick(IN, thr), pick(OUT, thr)
    print(f"  threshold {thr} ATR")
    line(a, "    top-40 coins")
    line(b, "    coins 41-120 (OOS)")
    line(a + b, "    pooled")
    print()
print("── and the ones that only worked in Grok's first half, for contrast")
for thr in (-1.5,):
    tr = pick(IN, thr) + pick(OUT, thr)
    days = sorted({t[0] for t in tr})
    q = len(days) // 4
    for k, lab in ((0, "first quarter"), (1, "second"), (2, "third"), (3, "fourth")):
        lo_, hi_ = days[k * q], days[min((k + 1) * q, len(days) - 1)]
        line([t for t in tr if lo_ <= t[0] < hi_], f"    {lab}")
