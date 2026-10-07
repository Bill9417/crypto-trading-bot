"""
xsec — Funding-carry long/short on the point-in-time top-40 perps.

RULE IN PLAIN WORDS
  Every day, after the close, take the coins that are in the point-in-time
  top-40 perps by 30-day turnover (data.pit_members as of that close) AND that
  have funding prints. Rank them by their average daily funding rate over the
  last 7 days. Go LONG the cheap-funding end and SHORT the expensive-funding end
  with demeaned rank weights (every coin gets a weight, the extremes the most),
  half the capital long and half short, so the book is dollar-neutral and
  gross 1.0. The position actually held is the average of the last 7 such daily
  books (the same as running 7 weekly books, one per weekday, so no single
  rebalance day carries the result). A coin that has left the top-40 is dropped
  and the legs are rescaled back to 0.5 / 0.5.
  Why it should work: high funding means crowded leveraged longs paying to stay
  in; those coins then underperform, and the short side is also PAID the
  funding. Low or negative funding means crowded shorts. Of the design return,
  about 70% is price (the crowded side lags) and about 30% is funding received.
  The book has no BTC beta (daily correlation 0.00).

PARAMETERS (2 free, both "one week")
  funding lookback 7 days, smoothing 7 days. n=40 is the family's universe.
  The plateau, Sharpe over the full design window, plain 7-weekday tranche:
    lookback 1: 1.26, 3: 1.32, 5: 1.36, 7: 1.47, 10: 1.29, 14: 1.18, 21: 0.73, 30: 0.42
  In the final form (non-members dropped, legs rescaled): lookback 5 1.32, 7 1.44, 10 1.23.
  With lookback 7: smoothing 3: 1.58, 5: 1.44, 7: 1.44, 10: 1.34, 14: 1.26.
  Without smoothing, the rebalance weekday alone moved Sharpe between 0.94
  and 1.63. That is why the final averages over all seven weekdays.

VARIANTS EVALUATED: 165 in total. About 40 of them were robustness checks of
  this rule (leave-one-coin-out, weekday offsets, cost x2/x3). The rest were
  explored families: momentum, low-vol, low-beta, BAB, short-term reversal,
  liquidity, abnormal volume, MAX/lottery, carry x momentum blends and joint
  ranks, inverse-vol weighting, a vol-target overlay. Only carry was positive
  in both halves across its neighbourhood. Momentum helped a blend only at
  lookback 10-14 and hurt it at 7/21/28/42, so it was left out. Low-vol and
  low-beta were a pure beta bet: +2 in the 2022 bear, -1 to -2 in 2023.

DESIGN STATS (engine, to 2023-12-31; the PIT universe needs 230 bars, so
  trading starts 2022-04-21. The judge's design window starts 2021-09-01 and
  includes the idle months.)
  full design:  CAGR +23.4%  MDD -12.6%  Sharpe 1.44   (basket 0.18, S9 1.43)
  half boundary 2022-11-01 (bear | recovery):
     H1 2022-04-21 -> 2022-10-31  Sharpe 1.48  CAGR +29.0%
     H2 2022-11-01 -> 2023-12-31  Sharpe 1.84  CAGR +36.8%
  active-span midpoint 2023-02-24:  M1 Sharpe 2.27, M2 Sharpe 1.08
  active-only (2022-04-21 -> 2023-12-31): Sharpe 1.73, CAGR +34.3%. On the same
  windows S9 had Sharpe 0.81 (active), -1.29 (H1), 1.44 (H2), 0.18 (M1), 1.32 (M2).
  So S9 beat this rule only in M2, and the top-40 basket never did.
  Quarters: +17.7, +12.1, -1.6 (2022Q4, FTX), +24.0, +1.6, -0.4, +9.3 %.
  Fresh window, never used for choosing: with min_history=60 the universe
  exists from 2021-11. 2021-11-01 -> 2022-04-20 (top, then the first crash)
  gave Sharpe 1.85, +15% in 5.5 months, MDD -8%. An equal-weight long
  basket of the same coins lost 40% there.
  leave-one-coin-out (coin removed from the data, so membership refills): worst is
  dropping GALA, Sharpe 0.96 (H1 1.21, H2 1.14), then SOL 1.03. The median is 1.40.
  Every case was positive in both halves.
  costs x2 (0.21%/side): Sharpe 1.18. Costs x3: 0.91. Correlation of daily returns to BTC: 0.00.
  Price-only (funding zeroed): active Sharpe 1.31, about 70% of the return.
  JUDGE (design mode): CAGR +23.4%, MDD -12.6%, Sharpe 1.44, rotation null
  p=0.00, lookahead CLEAN on 4 cut dates. It was also CLEAN on 12 more dates I checked.

WHAT COULD MAKE IT FAIL
  - Funding prints exist only for the 40 coins that are big TODAY (2026), so the
    tradable set is 10-17 survivors in 2022-23. The holdout set will be larger
    and different. Survivorship goes both ways here: a dead high-funding coin is
    a missing short winner, and a low-funding coin that later boomed (SOL 2023)
    is a present long winner.
  - A meme mania in which the highest-funding coins keep squeezing up (crowded
    longs being RIGHT for weeks). The short leg is diversified by rank weights
    and receives the funding, but there is no stop.
  - Design data is only 1.7 years (2.2 years with the fresh window). Carry is a
    documented crypto factor, but its size here (Sharpe 1.4) is probably above
    what it will earn.
  - Execution: daily small re-weights. Here they cost 0.105%/side; real
    slippage on thin alts may be higher. At 3x costs Sharpe is 0.91.
"""
import numpy as np

from arena import data

NAME = "xsec: funding carry L/S (PIT top-40, 7d funding, 7-day staggered)"

DAY = data.DAY
LOOKBACK = 7          # days of funding averaged into the signal
SMOOTH = 7            # daily books averaged into the held position (7 weekday tranches)
MIN_PRINTS = 4        # funding days required inside the lookback
MIN_COINS = 6         # fewer eligible coins than this -> flat


def _panel(D):
    keys = sorted(k for k in D if k.startswith("perp:"))
    t0 = min(int(D[k]["t"][0]) for k in keys)
    t1 = max(int(D[k]["t"][-1]) for k in keys)
    t = np.arange(t0, t1 + DAY, DAY, dtype=np.int64)
    T, K = len(t), len(keys)
    have = np.zeros((T, K), dtype=bool)          # coin has a bar that day
    rows = {}
    for j, k in enumerate(keys):
        r = ((D[k]["t"] - t0) // DAY).astype(int)
        rows[k] = r
        have[r, j] = True
    fund = np.full((T, K), np.nan)
    fd = D.get("_funding") or {}
    for j, k in enumerate(keys):
        per = fd.get(k.split(":", 1)[1])
        if not per:
            continue
        for d, rate in per.items():
            i = (int(d) - t0) // DAY
            if 0 <= i < T:
                fund[i, j] = rate
    col = {k: j for j, k in enumerate(keys)}
    mem = np.zeros((T, K), dtype=bool)
    for i in range(T):                            # membership known at the CLOSE of day i
        for k in data.pit_members(D, int(t[i]) + DAY, n=40):
            mem[i, col[k]] = True
    return keys, rows, have, fund, mem


def _trailing_mean(x, n, minp):
    v = np.nan_to_num(x)
    m = (~np.isnan(x)).astype(float)
    z = np.zeros((1, x.shape[1]))
    cv = np.cumsum(np.vstack([z, v]), 0)
    cm = np.cumsum(np.vstack([z, m]), 0)
    out = np.full(x.shape, np.nan)
    s, c = cv[n:] - cv[:-n], cm[n:] - cm[:-n]
    with np.errstate(invalid="ignore", divide="ignore"):
        out[n - 1:] = np.where(c >= minp, s / np.maximum(c, 1), np.nan)
    return out


def _legs(w):
    pos, neg = w.clip(min=0), (-w).clip(min=0)
    if pos.sum() > 0 and neg.sum() > 0:
        return 0.5 * pos / pos.sum() - 0.5 * neg / neg.sum()
    return np.zeros_like(w)


def weights(D):
    keys, rows, have, fund, mem = _panel(D)
    T, K = fund.shape
    sig = -_trailing_mean(fund, LOOKBACK, MIN_PRINTS)       # high = cheap funding = long
    daily = np.zeros((T, K))
    for i in range(T):
        idx = np.nonzero(mem[i] & have[i] & ~np.isnan(sig[i]))[0]
        if len(idx) < MIN_COINS:
            continue
        rk = np.argsort(np.argsort(sig[i, idx], kind="stable"), kind="stable").astype(float)
        daily[i, idx] = _legs(rk - rk.mean())
    held = np.zeros((T, K))
    for i in range(T):
        w = daily[max(0, i - SMOOTH + 1):i + 1].mean(0)
        held[i] = _legs(np.where(mem[i], w, 0.0))
    W = {}
    for j, k in enumerate(keys):
        w = held[rows[k], j]
        if np.any(w != 0):
            W[k] = w
    return W
