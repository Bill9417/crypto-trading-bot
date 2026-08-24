"""The BTC filter, computed CAUSALLY.

pooled.py split on BTC's move across the whole calendar day, which includes
bars after the entry — a lookahead, and it flattered the result. Here BTC's
state is read from the bar BEFORE entry only: its trailing return and whether
it is above its own 200 EMA at that moment.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi, boot
from s2run import COST, COST_MAKER
SP = os.environ["SP"]
random.seed(5150)
RSI_LO, HOLD = 30, 96


def load(*dirs):
    out = {}
    for d in dirs:
        for fn in sorted(glob.glob(f"{d}/*.json")):
            a = np.array(json.load(open(fn)), dtype=float)
            if len(a) < 5000:
                continue
            c = a[:, 4]
            out[os.path.basename(fn)[:-5]] = {
                "ts": a[:, 0], "c": c, "e200": ema(c, 200), "rsi": rsi(c)}
    return out


D = load(f"{SP}/hist", f"{SP}/oos")
btc = next(d for s, d in D.items() if s.startswith("BTC"))
# BTC state at each timestamp, using ONLY bars at or before it
btc_ret24 = (btc["c"] - np.roll(btc["c"], 96)) / np.roll(btc["c"], 96) * 100
btc_up200 = btc["c"] > btc["e200"]
Bret = {int(t): float(r) for t, r in zip(btc["ts"], btc_ret24, strict=True)}
Bup = {int(t): bool(u) for t, u in zip(btc["ts"], btc_up200, strict=True)}

real = []
for sym, d in D.items():
    c, ts, n = d["c"], d["ts"], len(d["c"])
    last = -10**9
    for i in range(300, n - HOLD - 1):
        if i - last < HOLD or c[i] <= d["e200"][i] or not d["rsi"][i] < RSI_LO:
            continue
        last = i
        t = int(ts[i])
        real.append({"day": t // 86400000, "sym": sym,
                     "g": (c[i+HOLD]-c[i])/c[i]*100,
                     # read from the SAME bar the signal fired on, no later
                     "btc24": Bret.get(t), "btc200": Bup.get(t)})


def rep(sel, label, cost=COST):
    if len(sel) < 20:
        print(f"  {label:<44} n={len(sel)}"); return
    v = [r["g"] - cost for r in sel]
    lo, hi = boot(v, [r["day"] for r in sel])
    w = sum(1 for x in v if x > 0)
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<44} n={len(v):<5} {np.mean(v):+.3f}%  wr {w/len(v)*100:3.0f}%"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")


print(f"POOLED {len(D)} coins · BTC state read at the signal bar, not after\n")
rep(real, "  every signal")
have = [r for r in real if r["btc24"] is not None]
print(f"\n── BTC's TRAILING 24h at the moment of entry ({len(have)} matched)")
for lo_, hi_, lab in ((-99, -3, "BTC -24h < -3%"), (-3, -1, "BTC -3..-1%"),
                      (-1, 1, "BTC -1..+1%"), (1, 3, "BTC +1..+3%"),
                      (3, 99, "BTC +24h > +3%")):
    rep([r for r in have if lo_ <= r["btc24"] < hi_], f"   {lab}")
print("\n── simple causal gates")
rep([r for r in have if r["btc24"] > 0], "   BTC's last 24h is positive")
rep([r for r in have if r["btc24"] <= 0], "   BTC's last 24h is negative")
b2 = [r for r in real if r["btc200"] is not None]
rep([r for r in b2 if r["btc200"]], "   BTC above its own 200 EMA")
rep([r for r in b2 if not r["btc200"]], "   BTC below its own 200 EMA")
print("\n── the gate that survives, with a maker entry")
rep([r for r in have if r["btc24"] > 0], "   BTC 24h positive + maker", COST_MAKER)
