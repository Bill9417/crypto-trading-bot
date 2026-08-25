"""Where is the detector most WRONG? That is the only place inversion can pay.

Gross must be worse than -cost (0.31R at a 1% stop) for the flipped version to
clear zero. This slices the book every way it can be sliced and reports the
most negative gross found anywhere.
"""
import os, sys, random
import numpy as np
sys.path.insert(0, "/Users/wolfman/wolfscanner/app")
os.chdir("/Users/wolfman/wolfscanner/app")
import zones, trade_costs as TC
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zonelab import load, clear_overhead, apply
SP = os.environ["SP"]
random.seed(7)


def rows(bars, tp_r=2.0):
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
        out.append({"day": int(closed[i][0]) // 86400000, "g": g,
                    "side": f["side"], "stop": pl["stop_pct"], "blue": blue,
                    "strength": f.get("strength"), "role": f.get("role"),
                    "hour": (int(closed[i][0]) // 3600000) % 24})
    return out


T = []
for bars in load(f"{SP}/hist").values():
    T += rows(bars)
for bars in load(f"{SP}/oos").values():
    T += rows(bars)
print(f"{len(T)} trades · cost at 1% stop = {TC.cost_r(1.0):.3f}R\n")

cuts = {"side long": lambda r: r["side"] == "long",
        "side short": lambda r: r["side"] == "short",
        "上方有壓": lambda r: r["blue"] is False,
        "上方無壓": lambda r: r["blue"] is True,
        "stop <0.5%": lambda r: r["stop"] < 0.5,
        "stop 0.5-1%": lambda r: 0.5 <= r["stop"] < 1,
        "stop 1-2%": lambda r: 1 <= r["stop"] < 2,
        "stop >2%": lambda r: r["stop"] >= 2,
        "bounce": lambda r: r["role"] == "bounce",
        "break": lambda r: r["role"] == "break",
        "weak zone (<5)": lambda r: (r["strength"] or 0) < 5,
        "strong zone (>=7)": lambda r: (r["strength"] or 0) >= 7,
        "asia hours": lambda r: 0 <= r["hour"] < 8,
        "europe hours": lambda r: 8 <= r["hour"] < 16,
        "us hours": lambda r: 16 <= r["hour"] < 24}
res = []
for name, f in cuts.items():
    sel = [r for r in T if f(r)]
    if len(sel) < 100:
        continue
    g = np.mean([r["g"] for r in sel])
    res.append((g, name, len(sel)))
res.sort()
print("most WRONG first — inversion needs gross < -0.310R\n")
for g, name, n in res:
    inv_net = -g - 0.310
    flag = "  ← invertible" if inv_net > 0 else ""
    print(f"  {name:<20} n={n:<6} gross {g:+.3f}R   inverted net {inv_net:+.3f}R{flag}")
print(f"\nmost negative gross found anywhere: {res[0][0]:+.3f}R ({res[0][1]})")
print(f"best possible inverted net:          {-res[0][0] - 0.310:+.3f}R")
