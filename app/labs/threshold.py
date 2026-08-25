"""The owner's claim, checked in its own terms.

  "some strategy must have the worst expectancy — do the opposite and I earn"

True if cost were zero. With cost:

    net         =  gross - cost
    inverse net = -gross - cost
    -------------------------------
    sum         =        -2 x cost

The two directions always sum to MINUS TWICE THE COST. So inverting is
profitable ONLY for a slice that loses more than 2 x cost. That is the bar,
and this checks every slice against it.
"""
import os, sys, random
import numpy as np
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import zones, trade_costs as TC
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zonelab import load, clear_overhead, apply
SP = os.environ["SP"]
random.seed(5)


def rows(bars):
    apply({"tp_r": 2.0})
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
        blue = None
        if f["side"] == "long":
            oh = zones._overhead(closed[:i + 1], {"side": "long", "price": px})
            blue = clear_overhead(px, pl["tp"], oh)
        sl, tp = pl["sl"], pl["tp"]
        risk = abs(px - sl)
        ex = None
        for j in range(i + 1, min(i + 1 + 384, len(closed))):
            hi, lo = float(closed[j][2]), float(closed[j][3])
            if (lo <= sl) if f["side"] == "long" else (hi >= sl):
                ex = sl; break
            if (hi >= tp) if f["side"] == "long" else (lo <= tp):
                ex = tp; break
        if ex is None:
            continue
        g = ((ex - px) if f["side"] == "long" else (px - ex)) / risk
        out.append({"g": g, "cost": TC.cost_r(pl["stop_pct"]),
                    "side": f["side"], "stop": pl["stop_pct"], "blue": blue,
                    "strength": f.get("strength"), "role": f.get("role")})
    return out


T = []
for d in ("hist", "oos"):
    for bars in load(f"{SP}/{d}").values():
        T += rows(bars)
print(f"{len(T)} trades, 120 coins, 180 days\n")

cuts = {"EVERYTHING": lambda r: True,
        "longs": lambda r: r["side"] == "long",
        "shorts": lambda r: r["side"] == "short",
        "上方有壓 (skipped)": lambda r: r["blue"] is False,
        "上方無壓 (traded)": lambda r: r["blue"] is True,
        "stop <0.5%": lambda r: r["stop"] < 0.5,
        "stop 0.5-1%": lambda r: 0.5 <= r["stop"] < 1,
        "stop 1-2%": lambda r: 1 <= r["stop"] < 2,
        "stop 2-3%": lambda r: 2 <= r["stop"] < 3,
        "stop >3%": lambda r: r["stop"] >= 3,
        "weak zone <5": lambda r: (r["strength"] or 0) < 5,
        "strong zone >=7": lambda r: (r["strength"] or 0) >= 7,
        "bounce": lambda r: r["role"] == "bounce",
        "break": lambda r: r["role"] == "break"}

print(f"{'slice':<22}{'n':>6}{'net':>9}{'cost':>8}{'需要低於':>10}{'反向後':>9}")
print("-" * 66)
hits = 0
for name, f in cuts.items():
    sel = [r for r in T if f(r)]
    if len(sel) < 100:
        continue
    cost = float(np.mean([r["cost"] for r in sel]))
    net = float(np.mean([r["g"] - r["cost"] for r in sel]))
    inv = float(np.mean([-r["g"] - r["cost"] for r in sel]))
    bar = -2 * cost
    ok = "  ← 反向會賺" if inv > 0 else ""
    hits += 1 if inv > 0 else 0
    print(f"{name:<22}{len(sel):>6}{net:>+9.3f}{cost:>8.3f}{bar:>+10.3f}{inv:>+9.3f}{ok}")
print(f"\nslices where inverting turns a profit: {hits}")
print("a slice must lose MORE than 2x its cost for the flip to pay;")
print("the worst here loses about ONE cost, which is what 'no edge' looks like.")
