"""Is crowded long positioning a contrarian signal you can trade?

Funding is what longs pay shorts to stay in. High funding = crowded longs, and
shorting a high-funding coin EARNS that carry instead of paying it. So unlike
a plain sign-flip, this one has a mechanism.

Two versions, because they are different claims:
  CROSS-SECTIONAL  short the coins whose funding is highest RIGHT NOW relative
                   to every other coin. The classic crowding trade.
  TIME-SERIES      short a coin when ITS OWN funding is high against its own
                   history. Catches a coin that is unusually crowded for itself.

Carry is credited, not ignored: a short holding through N funding stamps
RECEIVES them when funding is positive, which is most of the point.
"""
import os, sys, json, glob, collections, random
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strat import boot
SP = os.environ["SP"]
random.seed(31)
COST = 2 * (0.00055 + 0.0010) * 100      # taker round trip, % of notional


def bars_of(d):
    out = {}
    for fn in sorted(glob.glob(f"{SP}/{d}/*.json")):
        a = np.array(json.load(open(fn)), dtype=float)
        if len(a) > 5000:
            out[os.path.basename(fn)[:-5]] = a
    return out


def build(which, hold_h=24):
    """One row per funding stamp: the rate, and what price did afterwards."""
    rows = []
    for sym, a in bars_of(which).items():
        fn = f"{SP}/funding/{sym}.json"
        if not os.path.exists(fn):
            continue
        fund = json.load(open(fn))
        if len(fund) < 100:
            continue
        ts, c = a[:, 0].astype(np.int64), a[:, 4]
        idx = {int(t): i for i, t in enumerate(ts)}
        step = hold_h * 4                       # 15m bars
        rates = np.array([r[1] for r in fund])
        for k, (ft, rate) in enumerate(fund):
            # the bar that closes on or just after the funding stamp
            bar = idx.get(int(ft) - int(ft) % 900000)
            if bar is None or bar + step >= len(c) or bar < 300:
                continue
            fwd = (c[bar + step] - c[bar]) / c[bar] * 100
            # carry a SHORT collects over the hold, in % of notional
            n_stamps = max(1, hold_h // 8)
            carry = float(np.sum(rates[k:k + n_stamps])) * 100
            rows.append({"sym": sym, "ts": int(ft), "rate": rate * 100,
                         "fwd": fwd, "carry": carry,
                         # this coin's own funding percentile so far — causal,
                         # only rates at or before k
                         "own_pct": float((rates[max(0, k - 200):k + 1]
                                           <= rate).mean()) if k > 20 else None})
    return rows


def rep(sel, label, side, use_carry=True):
    """side=-1 short. Carry is added for a short when funding is positive."""
    if len(sel) < 100:
        print(f"  {label:<44} n={len(sel)}"); return
    v = [side * r["fwd"] + (-side * r["carry"] if use_carry else 0) - COST
         for r in sel]
    lo, hi = boot(v, [r["ts"] // 86400000 for r in sel])
    star = "  ←" if lo is not None and lo > 0 else ""
    print(f"  {label:<44} n={len(v):<6} {np.mean(v):+.3f}%  "
          f"wr {sum(1 for x in v if x>0)/len(v)*100:3.0f}%  CI [{lo:+.3f},{hi:+.3f}]{star}")


for name, which in (("IN-SAMPLE (top 40)", "hist"),
                    ("OUT-OF-SAMPLE (41-120)", "oos")):
    rows = build(which)
    if not rows:
        print(f"\n══ {name}: no data"); continue
    print(f"\n══ {name} · {len(rows)} funding stamps · "
          f"median rate {np.median([r['rate'] for r in rows]):+.4f}%")
    # cross-sectional: rank within each funding timestamp
    byts = collections.defaultdict(list)
    for r in rows:
        byts[r["ts"] // 3600000].append(r)
    hi_x, lo_x = [], []
    for grp in byts.values():
        if len(grp) < 10:
            continue
        grp.sort(key=lambda r: r["rate"])
        n = max(1, len(grp) // 10)
        lo_x += grp[:n]; hi_x += grp[-n:]
    print(f"   cross-sectional deciles: {len(hi_x)} highest-funding, {len(lo_x)} lowest")
    rep(hi_x, "   highest funding → SHORT it (fade the crowd)", -1)
    rep(hi_x, "   highest funding → BUY it (follow)", +1)
    rep(lo_x, "   lowest funding → BUY it (fade the crowd)", +1)
    own = [r for r in rows if r["own_pct"] is not None and r["own_pct"] >= 0.9]
    rep(own, "   own funding at a 90th pct high → SHORT", -1)
