"""S5 exits at market. What would a RESTING exit be worth, honestly?

The saving is real: a taker exit costs 0.155% of notional (fee + slippage), a
maker one about 0.04%. On a +0.269% edge that is a fifth of the whole thing.

The catch is adverse selection, and it runs the WRONG way on an exit. A limit
sell at the current price fills when price ticks UP into it, and does not fill
when price falls away — so the times you miss are exactly the times you wanted
out. This measures that instead of assuming it away: if it does not fill
within the wait, the position is closed at market later, at whatever price is
there then.
"""
import os, sys, json, glob
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import ema, rsi, boot
SP = os.environ["SP"]
HOLD, RSI_LO = 96, 30
TAKER, SLIP, MAKER, LSLIP = 0.00055, 0.0010, 0.0002, 0.0002


def run(wait_bars):
    """wait_bars=0 is the shipped behaviour (market exit at 24h)."""
    out = []
    for d in (f"{SP}/hist", f"{SP}/oos"):
        for fn in sorted(glob.glob(f"{d}/*.json")):
            a = np.array(json.load(open(fn)), dtype=float)
            if len(a) < 5000:
                continue
            ts, h, c = a[:, 0], a[:, 2], a[:, 4]
            e, r = ema(c, 200), rsi(c, 14)
            last = -10**9
            for i in range(300, len(c) - HOLD - wait_bars - 2):
                if i - last < HOLD or c[i] <= e[i] or not r[i] < RSI_LO:
                    continue
                last = i
                entry = c[i]
                due = i + HOLD
                cost_in = (TAKER + SLIP) * 100
                if wait_bars == 0:
                    exit_px, cost_out = c[due], (TAKER + SLIP) * 100
                else:
                    ask = c[due]                       # rest the offer here
                    filled = None
                    for j in range(due + 1, due + 1 + wait_bars):
                        if h[j] >= ask:                # price came up to us
                            filled = ask
                            break
                    if filled is not None:
                        exit_px, cost_out = filled, (MAKER + LSLIP) * 100
                    else:
                        # never filled: out at market at the end of the wait,
                        # which is where price went while we waited
                        exit_px = c[due + wait_bars]
                        cost_out = (TAKER + SLIP) * 100
                g = (exit_px - entry) / entry * 100
                out.append((int(ts[i]) // 86400000, g - cost_in - cost_out,
                            1 if wait_bars and filled is not None else 0))
    return out


print("S5 exit: market now, vs resting the offer and waiting\n")
base = None
for w in (0, 2, 4, 8, 16):
    t = run(w)
    v = [x[1] for x in t]
    lo, hi = boot(v, [x[0] for x in t])
    fill = sum(x[2] for x in t) / len(t) * 100 if w else 100.0
    m = np.mean(v)
    if base is None:
        base = m
    print(f"  wait {w*15:>3} min   n={len(v):<5} {m:+.3f}%  "
          f"fill {fill:3.0f}%  vs market {m-base:+.3f}%  CI [{lo:+.3f},{hi:+.3f}]")
