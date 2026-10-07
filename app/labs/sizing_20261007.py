"""
📏 2026-10-07 — "can it earn a lot?": what size does to the 👑 portfolio.

Owner: 「is it possible to redesign and make one of my strategy will be the best
and can be earn a lot」. Every redesign of the boards has failed its null
(target dials, filters, 共振, S9×S7 hybrids) — no edge to scale. The edges
that exist are 👑's (S9 BTC/ETH trend, S6 US dips, optionally gold). An edge
earns more in exactly two ways: more trades, or more size. This measures the
second, because that is what "a lot" costs.

Not a strategy search — there is no pass/fail and nothing here picks a rule.
Fixed in advance: leverage L in {1, 1.5, 2, 3} on the daily portfolio return,
financing 8%/yr on the borrowed (L-1) EVERY day (conservative: the book is
often in cash and would pay less), portfolios A = 👑 (S9 + S6, 1/2 each) and
B = 👑 + gold trend (1/3 each), 2018-03 → now. Then 5,000 five-year futures
built from the portfolio's own 3-month blocks: how often each size loses
30% / 50% at some point.

Usage: SP=app/research_cache/ultimate python labs/sizing_20261007.py

RESULTS (appended after the run)
  A 👑 S9+S6     CAGR    MDD    Sharpe  worst yr  P(-30%)5y  P(-50%)5y  median×5y  bad10%×5y
     1.0x       +21.1%  -22.6%   1.06     -14%       11%         0%       2.42x      1.31x
     1.5x       +26.1%  -36.1%   0.92     -24%       72%         7%       2.92x      1.15x
     2.0x       +30.0%  -48.0%   0.86     -33%       97%        34%       3.28x      0.99x
     3.0x       +34.0%  -68.3%   0.79     -48%      100%        89%       3.65x      0.65x
  B 👑+gold
     1.0x       +16.9%  -16.6%   1.16      -9%        1%         0%       2.14x      1.37x
     1.5x       +20.5%  -27.8%   0.97     -16%       23%         0%       2.47x      1.27x
     2.0x       +23.6%  -37.7%   0.88     -23%       66%         6%       2.77x      1.18x
     3.0x       +27.9%  -56.2%   0.79     -34%       99%        50%       3.20x      0.92x
  Size adds a few % a year and multiplies the crash odds; financing makes
  every step worse per unit of risk. At 2x the unlucky tenth of five-year
  paths ends at or below where it started; at 3x a -50% drop comes in 89% of
  five-year paths.
  All of it rests on a backtest that is optimistic (S9 chosen on this
  history), which leverage turns into a larger disappointment, not a smaller.
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import third_leg_20261007 as G  # noqa: E402
import ultimate_20261003 as U  # noqa: E402

FIN = 0.08 / 365
LEVELS = (1.0, 1.5, 2.0, 3.0)
RNG = np.random.default_rng(20261007)


def legs():
    us = U.load_us()
    crypto = U.s9_daily()
    stock = U.daily_book(us, U.s6_trades(us, U.spy_regime(us)), 10, lambda t: U.US_COST)
    g = G.gold()
    gold = G.sleeve(g, U.donchian_state(g["c"]))
    start = max(crypto[200][0], stock[0][0], gold[60][0])
    end = min(crypto[-1][0], stock[-1][0], gold[-1][0])
    cut = lambda s: [x for x in s if start <= x[0] <= end]   # noqa: E731
    return {"A 👑 S9+S6": U.mix([cut(crypto), cut(stock)], [.5, .5], start, end),
            "B 👑+gold": U.mix([cut(crypto), cut(stock), cut(gold)], [1 / 3] * 3, start, end)}


def lever(port, L):
    return [(d, max(-0.99, L * r - (L - 1) * FIN)) for d, r in port]


def paths(port, years=5, block_days=91, n=5000):
    r = np.array([x[1] for x in port])
    blocks = [r[i:i + block_days] for i in range(0, len(r) - block_days, 30)]
    need = int(years * 365 / block_days) + 1
    out30 = out50 = 0
    finals = []
    for _ in range(n):
        seq = np.concatenate([blocks[RNG.integers(len(blocks))] for _ in range(need)])[:years * 365]
        eq = np.cumprod(1 + seq)
        mdd = (eq / np.maximum.accumulate(eq) - 1).min()
        out30 += mdd <= -0.30
        out50 += mdd <= -0.50
        finals.append(eq[-1])
    return out30 / n * 100, out50 / n * 100, float(np.median(finals)), float(np.quantile(finals, 0.1))


def main():
    for name, port in legs().items():
        print(f"\n════ {name} · {time.strftime('%Y-%m', time.gmtime(port[0][0] / 1000))} → now ════")
        print(f"{'size':>5} {'CAGR':>8} {'worst drop':>11} {'Sharpe':>7} {'worst year':>11} "
              f"{'P(-30%) 5y':>11} {'P(-50%) 5y':>11} {'median ×5y':>11} {'bad 10% ×5y':>12}")
        for L in LEVELS:
            p = lever(port, L)
            st = U.curve(p)
            worst = min(st["years"].values())
            p30, p50, med, q10 = paths(p)
            print(f"{L:>4.1f}x {st['cagr']:+7.1f}% {st['mdd']:10.1f}% {st['sharpe']:7.2f} {worst:+10.0f}% "
                  f"{p30:10.0f}% {p50:10.0f}% {med:10.2f}x {q10:11.2f}x")


if __name__ == "__main__":
    main()
