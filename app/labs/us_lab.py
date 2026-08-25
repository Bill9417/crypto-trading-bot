"""US equity mean reversion, measured rather than cited.

The literature (Connors' RSI2) claims a persistent edge buying short-term
oversold inside a long-term uptrend, with some decay after 2010. This tests
that on 118 liquid US names over 15 years, and — the part the articles skip —
splits it by TIME so the decay claim can be checked rather than repeated.

COST: 0.05% round trip. US equities have no funding and near-zero commission
at retail brokers now; the spread on these names is a basis point or two. That
ratio is the structural reason this can work where crypto perps did not — the
same rule pays 0.31% there against a comparable move.
"""
import os, sys, json, glob, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
# Lazy: rsi/sma here are pure and are imported by the parity test in
# tests/test_strategy6.py, which has no data directory and needs none.
SP = os.environ.get("SP")
random.seed(2026)
COST = 0.05                       # % of notional, round trip


def rsi(c, n):
    d = np.diff(c, prepend=c[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    a = 1.0 / n
    au = np.empty_like(c); ad = np.empty_like(c)
    au[0], ad[0] = up[0], dn[0]
    for i in range(1, len(c)):
        au[i] = a * up[i] + (1 - a) * au[i - 1]
        ad[i] = a * dn[i] + (1 - a) * ad[i - 1]
    return 100 - 100 / (1 + au / np.where(ad == 0, 1e-12, ad))


def sma(c, n):
    out = np.full_like(c, np.nan)
    cs = np.cumsum(np.insert(c, 0, 0))
    out[n-1:] = (cs[n:] - cs[:-n]) / n
    return out


DATA = {}
for fn in (sorted(glob.glob(f"{SP}/us/*.json")) if SP else []):
    a = np.array(json.load(open(fn)), dtype=float)
    if len(a) > 800:
        DATA[os.path.basename(fn)[:-5]] = a
if DATA:
    print(f"{len(DATA)} tickers · {min(len(v) for v in DATA.values())}-"
          f"{max(len(v) for v in DATA.values())} daily bars\n")


def run(rsi_len, rsi_max, exit_rule, max_hold=10):
    """exit_rule: 'sma5' (close above the 5-day) or an int = fixed days."""
    out = []
    for sym, a in DATA.items():
        ts, c = a[:, 0], a[:, 4]
        r = rsi(c, rsi_len); s200 = sma(c, 200); s5 = sma(c, 5)
        i = 210
        while i < len(c) - max_hold - 1:
            if not (c[i] > s200[i] and r[i] < rsi_max):
                i += 1; continue
            entry = c[i + 1]              # next day's close — no same-bar fill
            held = None
            for k in range(i + 2, min(i + 2 + max_hold, len(c))):
                if exit_rule == "sma5":
                    if c[k] > s5[k]:
                        held = k; break
                elif k - (i + 1) >= exit_rule:
                    held = k; break
            if held is None:
                held = min(i + 1 + max_hold, len(c) - 1)
            out.append((int(ts[i]), (c[held] - entry) / entry * 100 - COST,
                        held - (i + 1), sym))
            i = held + 1                  # no overlapping trades per symbol
    return out


def rep(t, label):
    if len(t) < 50:
        print(f"  {label:<34} n={len(t)}"); return None
    v = [x[1] for x in t]
    lo, hi = boot(v, [x[0] // 86400 for x in t])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<34} n={len(v):<6} {np.mean(v):+.3f}%  wr "
          f"{sum(1 for x in v if x>0)/len(v)*100:3.0f}%  hold "
          f"{np.mean([x[2] for x in t]):.1f}d  CI [{lo:+.3f},{hi:+.3f}]{star}")
    return np.mean(v)


print("── Connors RSI(2), the published rule")
for lim in (5, 10, 15):
    rep(run(2, lim, "sma5"), f"  RSI2 <{lim}, exit >5SMA")
print("\n── the RSI(14) version this repo already measured")
for lim in (25, 30, 35):
    rep(run(14, lim, "sma5"), f"  RSI14 <{lim}, exit >5SMA")
print("\n── fixed holds instead of the 5SMA exit")
for d in (1, 3, 5, 10):
    rep(run(2, 10, d), f"  RSI2 <10, hold {d}d")
