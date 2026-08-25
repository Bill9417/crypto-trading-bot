"""終極反指標 — does inverting a losing rule produce a winning one?

THE ARITHMETIC FIRST, because it decides the whole question. A trade's net is

    net = gross - cost

and cost is paid whichever way you face. Inverting flips the sign of GROSS
but NOT of cost:

    net_normal  = gross - cost
    net_inverse = -gross - cost

So the inverse is profitable only where gross < -cost. A rule that loses
because it has NO edge (gross ~ 0) inverts to a rule that also loses. Only a
rule that is actively WRONG — gross meaningfully negative — can be flipped.

This searches for that: the most negative GROSS in the book, then inverts it.
"""
import os, sys, random
import numpy as np
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import zones, trade_costs as TC
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zonelab import load, boot, clear_overhead, apply
SP = os.environ["SP"]
random.seed(2026)


def trades(bars, tp_r=2.0, invert=False, only=None):
    """only: None | 'clear' | 'blocked' — which overhead bucket to keep."""
    apply({"tp_r": tp_r})
    closed = bars[:-1]
    if len(closed) < zones.MIN_CANDLES + 50:
        return []
    try:
        ev = zones.replay(closed, collect=True).get("all_events") or []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for i, evs in ev:
        if i < zones.MIN_CANDLES or i + 20 >= len(closed):
            continue
        f = evs[0]
        px = float(closed[i][4])
        pl = zones.plan(px, {"top": f["top"], "bottom": f["bottom"]}, f["side"])
        if not pl:
            continue
        if only is not None and f["side"] == "long":
            oh = zones._overhead(closed[:i + 1], {"side": "long", "price": px})
            ok = clear_overhead(px, pl["tp"], oh)
            if (only == "clear") != ok:
                continue
        elif only is not None:
            continue
        side = f["side"]
        sl, tp = pl["sl"], pl["tp"]
        if invert:
            side = "short" if side == "long" else "long"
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
        print(f"  {label:<42} n={len(t)}"); return
    gr = [x[1] for x in t]; net = [x[2] for x in t]
    lo, hi = boot(net, [x[0] for x in t])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<42} n={len(net):<5} gross {np.mean(gr):+.3f}R  "
          f"net {np.mean(net):+.3f}R  CI [{lo:+.2f},{hi:+.2f}]{star}")


D = load(f"{SP}/hist")
OUT = load(f"{SP}/oos")
print(f"cost at a 1% stop = {TC.cost_r(1.0):.3f}R — the bar gross must clear\n")
for lab, only in (("every zone signal", None),
                  ("longs, 上方無壓 (the live rule)", "clear"),
                  ("longs, 有壓 (the ones we SKIP)", "blocked")):
    for inv in (False, True):
        t = []
        for bars in D.values():
            t += trades(bars, 2.0, invert=inv, only=only)
        rep(t, f"  {lab}{' — INVERTED' if inv else ''}")
    print()
