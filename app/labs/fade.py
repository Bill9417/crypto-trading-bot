"""反指標: fade the bullish-looking coin.

幣種分析 counts eight factors. Three are reconstructible from candles alone —
momentum 1H, momentum 24H, and relative strength vs BTC — and the feature scan
already measured all three as CONTRARIAN: the higher they read, the LOWER the
forward return. So a composite of them is a proxy for "幣種分析 says long", and
shorting it is the owner's rule in the part that can be backtested.

Scored both ways on the same bars, because "fade it" is only interesting if it
beats "follow it" AND beats a coin.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
SP = os.environ["SP"]
random.seed(11)
HOLD = 96                       # 24h, the horizon the scan found strongest
COST = 2 * (0.00055 + 0.0010) * 100


def load(d):
    out = {}
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) > 5000:
            out[os.path.basename(fn)[:-5]] = a
    return out


def build(data, btc=None):
    # BTC ranks in the top 40, so the out-of-sample directory has no copy of
    # it. RS-vs-BTC still needs it: the benchmark is not part of the sample.
    btc = btc if btc is not None else next(
        v for k, v in data.items() if k.startswith("BTC"))
    bmap = dict(zip(btc[:, 0].astype(np.int64), btc[:, 4], strict=True))
    rows = []
    for sym, a in data.items():
        ts, c = a[:, 0], a[:, 4]
        b = np.array([bmap.get(int(t), np.nan) for t in ts])
        m1 = (c - np.roll(c, 4)) / np.roll(c, 4) * 100          # 1h momentum
        m24 = (c - np.roll(c, 96)) / np.roll(c, 96) * 100       # 24h momentum
        brs = (b - np.roll(b, 96)) / np.roll(b, 96) * 100
        rs = m24 - brs                                           # vs BTC
        for i in range(300, len(c) - HOLD - 1):
            if not np.isfinite(m1[i]) or not np.isfinite(rs[i]):
                continue
            rows.append({"sym": sym, "ts": int(ts[i]),
                         "m1": m1[i], "m24": m24[i], "rs": rs[i],
                         "fwd": (c[i + HOLD] - c[i]) / c[i] * 100})
    return rows


def score(rows):
    """+3 = every factor reads bullish, -3 = every one bearish. The same
    counting 幣種分析 does, on the three factors that can be reconstructed."""
    for k in ("m1", "m24", "rs"):
        v = np.array([r[k] for r in rows])
        hi, lo = np.quantile(v, .75), np.quantile(v, .25)
        for r in rows:
            r[f"v_{k}"] = 1 if r[k] >= hi else (-1 if r[k] <= lo else 0)
    for r in rows:
        r["vote"] = r["v_m1"] + r["v_m24"] + r["v_rs"]
    return rows


def rep(sel, label, side):
    """side=+1 follow the vote, -1 fade it."""
    if len(sel) < 100:
        print(f"  {label:<40} n={len(sel)}"); return
    v = [side * r["fwd"] - COST for r in sel]
    lo, hi = boot(v, [r["ts"] // 86400000 for r in sel])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<40} n={len(v):<6} {np.mean(v):+.3f}%  "
          f"wr {sum(1 for x in v if x>0)/len(v)*100:3.0f}%  CI [{lo:+.3f},{hi:+.3f}]{star}")


BTC = next(v for k, v in load(f"{SP}/hist").items() if k.startswith("BTC"))
for name, d in (("IN-SAMPLE (top 40)", f"{SP}/hist"),
                ("OUT-OF-SAMPLE (41-120)", f"{SP}/oos")):
    rows = score(build(load(d), btc=BTC))
    # one entry per coin per day, so a trending afternoon is not counted 96x
    seen, thin = set(), []
    for r in sorted(rows, key=lambda r: r["ts"]):
        k = (r["sym"], r["ts"] // 86400000)
        if k in seen:
            continue
        seen.add(k); thin.append(r)
    print(f"\n══ {name} · {len(thin)} coin-days")
    bull = [r for r in thin if r["vote"] >= 2]
    bear = [r for r in thin if r["vote"] <= -2]
    print(f"   looks BULLISH (vote>=+2): {len(bull)}   looks BEARISH: {len(bear)}")
    rep(bull, "   bullish → FOLLOW (buy it)", +1)
    rep(bull, "   bullish → FADE (short it)", -1)
    rep(bear, "   bearish → FOLLOW (short it)", -1)
    rep(bear, "   bearish → FADE (buy it)", +1)
