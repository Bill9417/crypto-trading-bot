"""
🥇 2026-10-07 — a third leg for 👑: does GOLD make the portfolio better?

Owner: 「check everything is great … I mainly care about the strategy. I wanna
be more good on strategy」. 👑 (S9 BTC/ETH trend + S6 US dips) improved on S9
because its two legs lose at different times (monthly correlation +0.08). The
next gain of that kind is a third leg that loses at yet another time. Gold is
a different asset from both, and it is tradeable where the owner trades
(Bybit XAUT, 1 token = 1 oz; S3 already trades it). The BTC 15m Trend-Flip
was passed over: its Python backtest was never committed, two of its
parameters are narrow sweet spots picked from 125+ configs, and it is BTC
trend again — the leg 👑 already has.

PRE-REGISTERED — written before the run; results appended under RESULTS:

  G1  gold TREND sleeve: GLD daily, S9's own rule UNCHANGED — in on a close
      above the prior 55-day high, out on a close below the prior 20-day low,
      act at the next open, 0.10% a side. No new parameter is introduced.
  G2  gold HELD (the reference a rule has to beat): GLD buy and hold.
  For each: the portfolio S9 + S6(H2) + gold, 1/3 each, rebalanced monthly,
  2018-03 → now — the same window, legs and code as ultimate_20261003 H3.
  PASS: Sharpe above 👑's (1.07), max drawdown no worse than 👑's (-22.5%),
  >= 7 of 9 calendar years positive, both halves positive.

Usage: SP=app/research_cache/ultimate python labs/third_leg_20261007.py

RESULTS (appended after the run; the hypotheses above were not edited)
  2018-03 → 2026-10                      CAGR    MDD    Sharpe  years up
    👑 now: S9 + S6 (1/2 each)          +21.3%  -22.5%   1.07    7/9
    👑 + G1 gold trend (1/3 each)       +17.1%  -16.6%   1.17    7/9   PASSES
    👑 + G2 gold held  (1/3 each)       +19.5%  -18.8%   1.27    7/9   PASSES
  monthly correlation: gold trend vs crypto +0.00, vs US dips +0.11;
  gold held vs crypto +0.05, vs US dips +0.17.
  OUTSIDE the window (checked after, NOT used to choose), gold alone:
    2011-2018 (the 2013-15 gold bear)  trend -4.8%/yr MDD -28.8% · held -4.1%/yr MDD -42.1%
    2018-2026                          trend +7.0%/yr MDD -20.0% · held +13.6%/yr MDD -28.5%
  Gold carries no edge of its own — it LOST for seven years before this
  window. What it adds is a third leg that loses at another time, so the
  drawdown falls (-22.5% → -16.6%); its return is the gold regime's. The trend
  version had the smaller drawdown in BOTH periods; G2's higher Sharpe here is
  mostly gold's 2024-25 run (+28%, +64%).
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ultimate_20261003 as U  # noqa: E402  (reads $SP; the 👑 legs, unchanged)

SP = os.environ["SP"]
DAY = 86400000
GOLD_SIDE = 0.0010


def gold():
    fn = os.path.join(SP, "us", "GLD.json")
    if not os.path.exists(fn):
        sys.path.insert(0, os.path.dirname(HERE))
        import us_stocks
        json.dump(us_stocks._yahoo_daily("GLD", rng="15y"), open(fn, "w"))
    a = np.array(json.load(open(fn)), dtype=float)
    return {"t": (a[:, 0].astype(np.int64) * 1000) // DAY * DAY, "o": a[:, 1], "c": a[:, 4]}


def sleeve(x, state):
    """Calendar-day returns of a long-only sleeve: position decided at the
    close of day i, held from the open of day i+1 (the S9 convention)."""
    o, t = x["o"], x["t"]
    out = []
    for i in range(1, len(o) - 1):
        pos = state[i - 1]
        prev = state[i - 2] if i >= 2 else 0.0
        out.append((int(t[i]), pos * (o[i + 1] / o[i] - 1) - abs(pos - prev) * GOLD_SIDE))
    return out


def main():
    us = U.load_us()
    gated = U.s6_trades(us, U.spy_regime(us))
    crypto = U.s9_daily()
    stock = U.daily_book(us, gated, 10, lambda t: U.US_COST)
    g = gold()
    g1 = sleeve(g, U.donchian_state(g["c"]))
    g2 = sleeve(g, np.ones(len(g["c"])))
    start = max(crypto[200][0], stock[0][0], g1[60][0])
    end = min(crypto[-1][0], stock[-1][0], g1[-1][0])
    cut = lambda s: [x for x in s if start <= x[0] <= end]   # noqa: E731
    mid = start + (end - start) // 2

    def show(name, port):
        st = U.curve(port)
        a = U.curve([x for x in port if x[0] < mid])
        b = U.curve([x for x in port if x[0] >= mid])
        up = sum(v > 0 for v in st["years"].values())
        print(U.fmt_curve(name, st))
        print(f"{'':26} halves {a['cagr']:+.1f}% / {b['cagr']:+.1f}% · years up {up}/{len(st['years'])}")
        return st, a, b, up

    print("════ legs alone, same window ════")
    for nm, s in (("S9 crypto trend", crypto), ("S6 US dips (H2)", stock), ("G1 gold trend", g1), ("G2 gold held", g2)):
        show(nm, U.mix([cut(s)], [1.0], start, end))

    def monthly(s):
        m = {}
        for d, r in s:
            k = U.time.strftime("%Y-%m", U.time.gmtime(d / 1000))
            m[k] = m.get(k, 1.0) * (1 + r)
        return {k: v - 1 for k, v in m.items()}
    mc, ms, m1, m2 = (monthly(U.mix([cut(s)], [1.0], start, end)) for s in (crypto, stock, g1, g2))
    ks = sorted(set(mc) & set(ms) & set(m1))
    corr = lambda a, b: np.corrcoef([a[k] for k in ks], [b[k] for k in ks])[0, 1]   # noqa: E731
    print(f"\nmonthly correlation: gold-trend vs crypto {corr(m1, mc):+.2f}, vs US dips {corr(m1, ms):+.2f} · "
          f"gold-held vs crypto {corr(m2, mc):+.2f}, vs US dips {corr(m2, ms):+.2f}")

    print("\n════ portfolios ════")
    base = show("👑 now: S9 + S6 (1/2 each)", U.mix([cut(crypto), cut(stock)], [.5, .5], start, end))[0]
    for nm, leg in (("G1", g1), ("G2", g2)):
        st, a, b, up = show(f"👑 + {nm} (1/3 each)", U.mix([cut(crypto), cut(stock), cut(leg)], [1 / 3] * 3, start, end))
        ok = (st["sharpe"] > base["sharpe"] and st["mdd"] >= base["mdd"] and up >= 7
              and a["cagr"] > 0 and b["cagr"] > 0)
        print(f"  {nm} {'PASSES' if ok else 'FAILS'} — Sharpe {st['sharpe']:.2f} vs {base['sharpe']:.2f}, "
              f"MDD {st['mdd']:.1f}% vs {base['mdd']:.1f}%, CAGR {st['cagr']:+.1f}% vs {base['cagr']:+.1f}%")


if __name__ == "__main__":
    main()
