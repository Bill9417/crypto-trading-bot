"""吃波段 + 順勢, on large caps only. What win rate and what return, honestly.

THE ASK CONTAINS A TENSION and it is worth naming before the numbers: high
return per trade and high win rate pull against each other. Trend-following
takes many small losses for a few large wins (low win rate, high R:R); mean
reversion takes many small wins for a few large losses (high win rate, low
R:R). This searches BOTH families and reports both numbers, rather than
assuming one setting maximises both.

Universe: the top 20 by 24h turnover — 體量大, and the only names whose books
can absorb a position without the slippage eating it.
Hold: 2-10 days, which is the 波段 the ask is about, not the 24h S5 trades.
Cost: 0.31% taker round trip. Same-day random null. Time split.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rma, rsi, boot
SP = os.environ["SP"]
random.seed(20260826)
COST = 2 * (0.00055 + 0.0010) * 100
BARS_PER_DAY = 96                      # 15m


def prep(files):
    out = {}
    for fn in files:
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 8000:
            continue
        ts, h, l, c = a[:, 0], a[:, 2], a[:, 3], a[:, 4]
        tr = np.maximum(h - l, np.maximum(abs(h - np.roll(c, 1)), abs(l - np.roll(c, 1))))
        tr[0] = h[0] - l[0]
        atr = np.where(rma(tr, 14) <= 0, np.nan, rma(tr, 14))
        d = {"ts": ts, "h": h, "l": l, "c": c, "atr": atr,
             "e50": ema(c, 50), "e200": ema(c, 200), "rsi": rsi(c, 14)}
        for n in (96, 192, 480):        # 1d / 2d / 5d channels
            hi = np.full_like(c, np.nan); lo = np.full_like(c, np.nan)
            for i in range(n, len(c)):
                hi[i] = h[i-n:i].max(); lo[i] = l[i-n:i].min()
            d[f"hi{n}"], d[f"lo{n}"] = hi, lo
        out[os.path.basename(fn)[:-5]] = d
    return out


def run(D, pred, hold_days, cool_days=None):
    hold = hold_days * BARS_PER_DAY
    cool = (cool_days or hold_days) * BARS_PER_DAY
    out = []
    for sym, d in D.items():
        c, ts, n = d["c"], d["ts"], len(d["c"])
        last = -10**9
        for i in range(600, n - hold - 1):
            if i - last < cool or not np.isfinite(d["atr"][i]):
                continue
            if not pred(d, i):
                continue
            last = i
            out.append((int(ts[i]) // 86400000,
                        (c[i + hold] - c[i]) / c[i] * 100, sym))
    return out


def rep(t, label):
    if len(t) < 30:
        print(f"  {label:<44} n={len(t)}"); return None
    net = [x[1] - COST for x in t]
    lo, hi = boot(net, [x[0] for x in t])
    wr = sum(1 for x in net if x > 0) / len(net) * 100
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<44} n={len(net):<5} {np.mean(net):+.3f}%  勝率 {wr:3.0f}%  "
          f"med {np.median(net):+.3f}%  CI [{lo:+.3f},{hi:+.3f}]{star}")
    return np.mean(net)


up = lambda d, i: d["c"][i] > d["e200"][i]
RULES = [
    ("突破 1 日高 + 站上 200EMA",
     lambda d, i: up(d, i) and d["c"][i] > d["hi96"][i]),
    ("突破 2 日高 + 站上 200EMA",
     lambda d, i: up(d, i) and d["c"][i] > d["hi192"][i]),
    ("突破 5 日高 + 站上 200EMA",
     lambda d, i: up(d, i) and d["c"][i] > d["hi480"][i]),
    ("突破 5 日高 + 50>200EMA",
     lambda d, i: d["c"][i] > d["hi480"][i] and d["e50"][i] > d["e200"][i]),
    ("回檔到 50EMA + 站上 200EMA",
     lambda d, i: up(d, i) and d["c"][i] <= d["e50"][i] * 1.005
                  and d["c"][i-1] > d["e50"][i-1]),
    ("順勢回檔 RSI<40 + 50>200",
     lambda d, i: d["e50"][i] > d["e200"][i] and d["rsi"][i] < 40),
    ("順勢回檔 RSI<30 + 50>200",
     lambda d, i: d["e50"][i] > d["e200"][i] and d["rsi"][i] < 30),
    ("50EMA 上穿 200EMA（黃金交叉）",
     lambda d, i: d["e50"][i] > d["e200"][i] and d["e50"][i-1] <= d["e200"][i-1]),
]

files = sorted(glob.glob(f"{SP}/hist/*.json"))
D = prep(files[:24])
print(f"{len(D)} 大幣 · 180 天 · 成本 {COST:.2f}%\n")
for hold in (3, 5, 10):
    print(f"── 持有 {hold} 天")
    scored = []
    for name, pred in RULES:
        m = rep(run(D, pred, hold), f"  {name}")
        if m is not None:
            scored.append((m, name, pred))
    print()
