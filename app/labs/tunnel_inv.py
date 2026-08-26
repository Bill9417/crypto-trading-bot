"""只做多＋站上隧道, and its inverse, over 180 days instead of one afternoon.

On the live book this rule is -0.713R with a 15% win rate over 327 trades —
and 327 trades in 24.2 HOURS is one market moment counted 327 times. It also
clears the inversion bar for once: net -0.713R against a -0.625R threshold, so
flipping it computes to +0.088R ON THAT DAY.

The question is whether "longs above the tunnel lost while the market fell"
says anything about tomorrow. 180 days answers it; one afternoon cannot.
"""
import os, sys, glob, json, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import zones, trade_costs as TC
from zonelab import boot, apply
SP = os.environ["SP"]
random.seed(99)


def ema_np(x, n):
    a = 2 / (n + 1); o = np.empty_like(x); o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def trades(bars, invert=False):
    """Zone longs whose entry sits ABOVE the EMA144/169 tunnel."""
    apply({"tp_r": 2.0})
    closed = bars[:-1]
    if len(closed) < zones.MIN_CANDLES + 50:
        return []
    c = np.array([float(r[4]) for r in closed])
    e144, e169 = ema_np(c, 144), ema_np(c, 169)
    top = np.maximum(e144, e169)
    try:
        ev = zones.replay(closed, collect=True).get("all_events") or []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for i, evs in ev:
        if i < zones.MIN_CANDLES or i + 20 >= len(closed):
            continue
        f = evs[0]
        if f["side"] != "long":
            continue
        px = float(closed[i][4])
        if px <= top[i]:                 # must be ABOVE the tunnel
            continue
        pl = zones.plan(px, {"top": f["top"], "bottom": f["bottom"]}, "long")
        if not pl:
            continue
        side, sl, tp = "long", pl["sl"], pl["tp"]
        if invert:
            side = "short"
            sl, tp = px + (px - sl), px + (px - tp)
        risk = abs(px - sl)
        ex = None
        for j in range(i + 1, min(i + 1 + 384, len(closed))):
            hi, lo = float(closed[j][2]), float(closed[j][3])
            if (lo <= sl) if side == "long" else (hi >= sl):
                ex = sl; break
            if (hi >= tp) if side == "long" else (lo <= tp):
                ex = tp; break
        if ex is None:
            continue
        g = ((ex - px) if side == "long" else (px - ex)) / risk
        out.append((int(closed[i][0]) // 86400000, g,
                    g - TC.cost_r(pl["stop_pct"])))
    return out


def rep(t, label):
    if len(t) < 30:
        print(f"  {label:<40} n={len(t)}"); return
    net = [x[2] for x in t]; gr = [x[1] for x in t]
    lo, hi = boot(net, [x[0] for x in t])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<40} n={len(net):<5} net {np.mean(net):+.3f}R  "
          f"gross {np.mean(gr):+.3f}R  wr "
          f"{sum(1 for x in net if x>0)/len(net)*100:3.0f}%  CI [{lo:+.2f},{hi:+.2f}]{star}")


for name, d in (("in-sample (top 40)", "hist"), ("OUT-OF-SAMPLE (41-120)", "oos")):
    norm, inv = [], []
    # one file at a time: holding 120 symbols x 17,280 bars at once was killed
    for fn in sorted(glob.glob(f"{SP}/{d}/*.json")):
        bars = json.load(open(fn))
        if len(bars) < 5000:
            continue
        norm += trades(bars, False)
        inv += trades(bars, True)
        del bars
    print(f"\n══ {name}")
    rep(norm, "  只做多＋站上隧道 (as the card shows)")
    rep(inv,  "  the SAME signals, inverted")
