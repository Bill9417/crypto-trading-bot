"""Can S5 wear a real TP and SL and still earn?

Its measured edge comes from NOT having a tight stop — the dip that recovers
is the trade. But "no TP, far SL" leaves a position that looks unmanaged on
the exchange, and the owner wants both legs resting there.

So: grid TP x SL, walked bar by bar on the real path, stop checked first on
the bar so a bar touching both is a loss. 24h cap either way. The question is
which brackets keep the edge, not whether a bracket is free.
"""
import os, sys, json, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi, boot
SP = os.environ["SP"]
HOLD, RSI_LO = 96, 30
COST = 2 * (0.00055 + 0.0010) * 100

SIG = []
for d in (f"{SP}/hist", f"{SP}/oos"):
    for fn in sorted(glob.glob(f"{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) < 5000:
            continue
        ts, h, l, c = a[:, 0], a[:, 2], a[:, 3], a[:, 4]
        e, r = ema(c, 200), rsi(c, 14)
        last = -10**9
        for i in range(300, len(c) - HOLD - 1):
            if i - last < HOLD or c[i] <= e[i] or not r[i] < RSI_LO:
                continue
            last = i
            SIG.append({"ts": int(ts[i]), "e": c[i],
                        "h": h[i+1:i+1+HOLD].copy(), "l": l[i+1:i+1+HOLD].copy(),
                        "c": c[i+1:i+1+HOLD].copy(),
                        "oos": d.endswith("oos")})
print(f"{len(SIG)} signals\n")


def score(tp_pct, sl_pct, sel):
    out = []
    for s in sel:
        e = s["e"]
        tp = e * (1 + tp_pct / 100) if tp_pct else None
        sl = e * (1 - sl_pct / 100) if sl_pct else None
        px = s["c"][-1]
        for k in range(len(s["h"])):
            if sl and s["l"][k] <= sl:
                px = sl; break
            if tp and s["h"][k] >= tp:
                px = tp; break
        out.append((s["ts"] // 86400000, (px - e) / e * 100 - COST))
    return out


def line(label, tp, sl):
    a = score(tp, sl, SIG)
    o = score(tp, sl, [s for s in SIG if s["oos"]])
    v = [x[1] for x in a]
    lo, hi = boot(v, [x[0] for x in a])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<22} {np.mean(v):+.3f}%  wr {sum(1 for x in v if x>0)/len(v)*100:3.0f}%"
          f"   OOS {np.mean([x[1] for x in o]):+.3f}%   CI [{lo:+.3f},{hi:+.3f}]{star}")


print("── the shipped version, for reference")
line("no TP, -20% SL", None, 20)
line("no TP, no SL", None, None)
print("\n── with BOTH legs resting on the exchange")
for sl in (5, 8, 10, 15):
    for tp in (3, 5, 8, 12):
        line(f"TP +{tp}% / SL -{sl}%", tp, sl)
    print()
