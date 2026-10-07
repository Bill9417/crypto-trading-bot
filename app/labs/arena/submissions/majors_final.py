"""
majors_final — BTC/ETH spot: a 7-lookback Donchian ENSEMBLE, vol-targeted within 1x.

RULE IN PLAIN WORDS
    For each coin (Binance spot BTC and ETH), at every daily close:
    1. Trend score = the share of 7 Donchian breakout systems that are "long".
       System n (n = 20, 28, 40, 56, 80, 113, 160 days, sqrt(2) spacing) goes
       long on a close above the highest close of the prior n days and goes
       flat on a close below the lowest close of the prior round(0.4·n) days
       (exits 8, 11, 16, 22, 32, 45, 64 days). Score = 0, 1/7, …, 1.
       (A system with too little history yet simply does not vote.)
    2. Size = score × min(1, 40% / the coin's annualised volatility), where
       volatility = EWMA of squared daily log returns, half-life 20 days.
       So a coin is never above 1x on its own, and a calm coin gets more.
    3. If BTC + ETH together ask for more than 1.0 of capital, both are
       scaled down pro rata to exactly 1.0 (no leverage, ever). The rest is cash.
    Decided at the close, held from the next open (engine contract). Spot only:
    no funding, 0.15% per side on every weight change.

WHY THIS SHAPE (and not S9's single 55/20 cell)
    S9's 55/20 was chosen on this history. Averaging seven lookbacks removes
    the "which cell" bet: a single Donchian cell's design Sharpe ranges
    0.76–1.43 across 20..120 / 10..40, while every vol-targeted Donchian
    ensemble tried sat in 1.43–1.57 (fixed half-each sizing: 1.40–1.43).
    Vol targeting cuts size in crashes/blow-offs and concentrates in whichever
    coin is calm and trending; at 30–50% targets it added ~+0.1 Sharpe to both
    the single 55/20 cell (1.43 → 1.55–1.57) and the ensembles (1.43 → 1.51–1.55).

PARAMETERS — 4, each chosen from the CENTRE of a flat plateau
    lookback set 20..160 (neighbours 10..113, 28..226: Sharpe 1.50, 1.51)
    exit ratio 0.4    (0.3 / 0.5: 1.57 / 1.50; ensembling over ratios: 1.55)
    vol target 40%    (30% / 50%: 1.55 / 1.52; tv only trades CAGR for MDD)
    EWMA half-life 20 (10 / 40: 1.54 / 1.53)

VARIANT COUNT: 115 configurations evaluated on design data (single-cell
    Donchian grid, Donchian/TSMOM/SMA-above ensembles, mixes and products,
    vol-target levels, half-lives, rebalance bands, per-asset caps, SMA100/200
    and BTC-gate regime filters, chandelier ATR exits, vol-normalised
    momentum, ETH/BTC relative tilt, downside-vol targeting). Scratch work and
    the full log: arena/work/majors/ (variants.log).

DESIGN RESULTS (2017-08-17 → 2023-12-31; halves split at 2020-10-24, the midpoint)
                    CAGR     MDD    Sharpe
    full          +66.5%  -37.0%    1.55     (S9: +66.3% / -43.9% / 1.43; held 0.88)
    half 1        +69.1%  -31.7%    1.63     (S9 half 1 Sharpe 1.43)
    half 2        +63.9%  -37.0%    1.48     (S9 half 2 Sharpe 1.43)
    post-warmup half 1 (2018-03-01 → 2020-10-24): Sharpe 1.18 vs S9 0.86
    years: 17 +95%, 18 -1%, 19 +80%, 20 +214%, 21 +96%, 22 -24%, 23 +58%
    judge (design mode): rotation-null p = 0.00 (0 of 100 time-shifted copies
    reached Sharpe 1.55); lookahead test on 4 cut dates CLEAN.
    stress: +1 extra day of delay → Sharpe 1.48 (S9 delayed: 1.50 — S9's cell
    is timing-noisy); 2x spot cost (0.30%/side) → 1.52 (S9: 1.41).
    trade runs: win 34%, median -4.6% — many small failed entries paid for by
    a few long trends (the trend-following shape; it needs the big runs).

WHAT COULD MAKE IT FAIL
    * It is still ONE bet — long BTC/ETH trend. BTC-ETH correlation ~0.8, so
      the two legs diversify little. A long sideways, whipsawing market (many
      failed breakouts) bleeds 0.15%/side plus false entries; the design data
      had only two bears (2018, 2022) and both were lost money years.
    * Its edge over S9 is modest (+0.05 to +0.2 Sharpe per half) and mostly
      comes from vol targeting; a regime where volatility does NOT predict
      risk (e.g. a low-vol grind down) would erase it.
    * Sharpe's standard error over ~6 design years is ~0.4: every number
      above is compatible with a smaller true edge. Treat the holdout as the
      test, not these figures.
    * Bigger CAGR is not on offer within 1x: in-market ~38% of days.
    * With only an extra day of delay its lead over S9 vanishes (1.48 vs
      1.50): the robust gain is the lower drawdown (-37% vs -44%) and not
      depending on one lookback cell, not a big Sharpe jump.
"""
import numpy as np

from arena import ind

NAME = "majors: Donchian ensemble 20-160 + vol target 40%"

KEYS = ("spot:BTC", "spot:ETH")
LOOKBACKS = (20, 28, 40, 56, 80, 113, 160)
EXIT_RATIO = 0.4
TARGET_VOL = 0.40
VOL_HALFLIFE = 20
VOL_MIN_OBS = 20


def _donchian_vote(c, n_in, n_out):
    """1/0 state of one breakout system; NaN until it has enough history."""
    hi = ind.rolling_max(c, n_in)          # max of the PRIOR n_in closes
    lo = ind.rolling_min(c, n_out)
    s = np.full(len(c), np.nan)
    on = False
    for i in range(max(n_in, n_out), len(c)):
        if not on and c[i] > hi[i]:
            on = True
        elif on and c[i] < lo[i]:
            on = False
        s[i] = 1.0 if on else 0.0
    return s


def trend_score(c):
    votes = np.vstack([_donchian_vote(c, n, max(5, int(round(n * EXIT_RATIO)))) for n in LOOKBACKS])
    cnt = np.sum(~np.isnan(votes), axis=0)
    score = np.nansum(votes, axis=0) / np.maximum(cnt, 1)
    score[cnt == 0] = 0.0
    return score


def ewma_vol(c, halflife=VOL_HALFLIFE, min_obs=VOL_MIN_OBS):
    """Annualised EWMA vol of daily log returns (pandas ewm(adjust=True) on r^2)."""
    c = np.asarray(c, dtype=float)
    a = 1.0 - np.exp(np.log(0.5) / halflife)
    out = np.full(len(c), np.nan)
    num = den = 0.0
    for i in range(1, len(c)):
        r = np.log(c[i] / c[i - 1])
        num = r * r + (1 - a) * num
        den = 1.0 + (1 - a) * den
        if i >= min_obs:                    # i returns seen so far
            out[i] = np.sqrt(num / den * 365.0)
    return out


def weights(D):
    W = {}
    for k in KEYS:
        if k not in D:
            continue
        c = np.asarray(D[k]["c"], dtype=float)
        v = ewma_vol(c)
        size = np.where(np.isnan(v) | (v <= 0), 0.0, np.minimum(1.0, TARGET_VOL / np.where(v > 0, v, 1.0)))
        W[k] = trend_score(c) * size
    if len(W) == 2:                         # gross cap 1.0, matched by day
        tb, te = D[KEYS[0]]["t"], D[KEYS[1]]["t"]
        common, ib, ie = np.intersect1d(tb, te, return_indices=True)
        tot = np.abs(W[KEYS[0]][ib]) + np.abs(W[KEYS[1]][ie])
        sc = np.where(tot > 1.0, 1.0 / np.maximum(tot, 1e-12), 1.0)
        W[KEYS[0]][ib] *= sc
        W[KEYS[1]][ie] *= sc
    return W
