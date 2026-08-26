"""持續成長 or one good year? The per-trade number cannot tell you.

+2.32% a trade at a 73% win rate is the headline. What decides whether an
account grows is different: does it hold up in every period, does it survive
the bad ones, and is it the survivors talking.
"""
import os, sys, json, glob, collections, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
from crypto_rsi2 import run, MAKER
SP = os.environ["SP"]


def rep(t, label, cost=MAKER):
    if len(t) < 25:
        print(f"  {label:<34} n={len(t)}"); return
    net = [x[1] - cost for x in t]
    lo, hi = boot(net, [x[0] for x in t])
    wr = sum(1 for x in net if x > 0) / len(net) * 100
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<34} n={len(net):<5} {np.mean(net):+.3f}%  勝率 {wr:3.0f}%"
          f"  CI [{lo:+.3f},{hi:+.3f}]{star}")


for lim in (5, 10):
    T = run(lim, 200, 5)
    print(f"\n══ RSI2<{lim} · n={len(T)}")
    print("── 每半年（持續性）")
    byh = collections.defaultdict(list)
    for d, g, _h, _s in T:
        x = dt.datetime.utcfromtimestamp(d * 86400)
        byh[f"{x.year}H{1 if x.month <= 6 else 2}"].append(g - MAKER)
    pos = 0
    for k in sorted(byh):
        v = byh[k]
        if len(v) < 10:
            continue
        m = float(np.mean(v)); pos += m > 0
        print(f"     {k}  n={len(v):<4} {m:+.3f}%  {'█' * max(0, int(m * 3))}")
    ks = [k for k in byh if len(byh[k]) >= 10]
    print(f"     {pos}/{len(ks)} 個半年為正")

    print("── 每筆都投入固定本金的話，累積報酬")
    net = np.array([g - MAKER for _d, g, _h, _s in T])
    eq = np.cumsum(net)
    peak = np.maximum.accumulate(eq)
    dd = eq - peak
    print(f"     累計 {eq[-1]:+.0f}%（{len(net)} 筆）· 最大回落 {dd.min():.1f}%")
    print(f"     中位數那筆 {np.median(net):+.3f}%  最差 {net.min():+.1f}%  最好 {net.max():+.1f}%")

    print("── 倖存者偏差：按幣自己的期間漲跌分兩半")
    ret = {}
    for fn in sorted(glob.glob(f"{SP}/cd/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) > 260:
            ret[os.path.basename(fn)[:-5]] = (a[-1, 4] - a[200, 4]) / a[200, 4]
    if ret:
        med = float(np.median(list(ret.values())))
        weak = {s for s, r in ret.items() if r < med}
        rep([t for t in T if t[3] in weak], "     弱的那一半幣")
        rep([t for t in T if t[3] not in weak], "     強的那一半幣")
