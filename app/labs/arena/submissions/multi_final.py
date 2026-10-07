"""
multi_final — "Three sleeves": crypto trend + vol-capped US equity + trend diversifiers.

THE RULE IN PLAIN WORDS
  Capital is split into three FIXED sleeves; a sleeve's unused budget is cash.
  1. Crypto trend, 40% (BTC 20% + ETH 20%, Binance spot).
     Each coin is held while S9's Donchian state is on (close above the prior
     55-day high -> in, close below the prior 20-day low -> out). While in,
     its 20% slot is scaled by min(1, 60% / its 20-day realised vol, annualised
     with sqrt(365)) — full size in normal crypto volatility, cut in a storm.
  2. US large-cap equity, 45% (SPY 22.5% + QQQ 22.5%), ALWAYS long, each slot
     scaled by min(1, 15% / its 20-day realised vol, annualised with sqrt(252)).
  3. Diversifiers, 15% (GLD TLT IEF DBC UUP, 3% each), each slot times its
     trend score = the share of {63,126,189,252}-session returns that are > 0
     (0, 1/4, ... 1).
  Every weight is decided at a bar's close from that asset's own bars <= i;
  no sleeve reads another market, so the cross-market timing rule never
  applies. Gross <= 0.40 + 0.45 + 0.15 = 1.0 on every calendar day by
  construction (each sleeve's sum is capped by its fixed budget).

PARAMETERS AND HOW THEY WERE CHOSEN (design data only, to 2023-12-31)
  budgets 40/45/15, vol targets 60% (crypto) / 15% (equity), vol window 20,
  Donchian 55/20 inherited unchanged from S9, trend score = canonical
  3-to-12-month multi-horizon time-series momentum.
  Chosen as the CENTRE of an 81-cell grid (crypto 30/40/50% x diversifier
  0/15/30% x crypto vol target 45/60/80% x equity vol target 12/15/20%) in
  which EVERY cell had a full-period Sharpe of 1.23-1.43 (above the crown's
  1.21) and H2 Sharpe 1.31-1.54. Neighbours: Donchian 40/15..100/30 and
  30/10 -> Sharpe 1.25-1.40; vol window 10..60 -> 1.37-1.40; diversifier
  signal (sma200 / mom252 / blend) and its vol target -> no change (1.40).
  The equity sleeve is SPY+QQQ: SPY alone 1.34, SPY QQQ IWM DIA 1.30, nine
  sector ETFs 1.28 (crypto 40% in each case).

VARIANTS EVALUATED: 346 (logged in arena/work/multi/variants.log; ~10 are
  re-runs/checks of the final), including
  cross-asset trend on 6-13 ETFs with inverse-vol sizing (Sharpe 0.05-0.65),
  dual/relative momentum (GEM, asset-class and sector rotation: 0.08-0.64),
  single-asset trend filters on SPY/QQQ/IWM/DIA/XLK/SMH/GLD/TLT/EFA (all
  BELOW buy-and-hold in this era), dynamic budget sharing between sleeves
  (lower Sharpe, deeper MDD), relative-vol scaling, equity trend overlays.

DESIGN STATS (python -m arena.judge, to 2023-12-31; half boundary 2018-01-01)
  FULL  2011-10 -> 2023-12  CAGR +16.3%  MDD -23.3%  Sharpe 1.41
  H1    2011-10 -> 2017-12  CAGR +10.2%  MDD  -6.6%  Sharpe 1.51
        (crypto only exists from 2017-08; 2011-10 -> 2017-07 alone,
         equities + diversifiers with the crypto 40% in cash:
         CAGR +5.8%, Sharpe 1.06)
  H2    2018-01 -> 2023-12  CAGR +22.9%  MDD -23.3%  Sharpe 1.50
  years 12:+6% 13:+11% 14:+6% 15:-0% 16:+4% 17:+40% 18:-5% 19:+38%
        20:+68% 21:+39% 22:-16% 23:+35%
  Crown (S9+S6) same windows: FULL +20.4% / -31.2% / 1.21,
  H1 +14.5% / -13.1% / 1.44, H2 +26.9% / -31.2% / 1.22. SPY held: 0.83 /
  1.22 / 0.60. Higher Sharpe than both in the full period and in each half,
  shallower MDD; LOWER CAGR than the crown (16.3% vs 20.4%).
  Rotation null p = 0.00 (judge, 100 shifts). Lookahead: CLEAN (judge's 4
  cut dates, and 14 more cut dates checked in work/multi).

WHY IT SHOULD GENERALISE
  Nothing here is tuned to a cell: the Sharpe surface is flat over every
  parameter tried. The edge comes from three well-documented effects, not
  from a pattern found in this sample: (1) time-series trend in BTC/ETH
  (S9's own rule, unchanged); (2) volatility scaling, which in the
  literature (Moreira-Muir 2017; Harvey et al. 2018) raises the Sharpe of
  risk assets, and here raised S9's from 1.42 to ~1.55 and SPY+QQQ's from
  0.87 to ~0.95; (3) diversification — the daily return correlation of the
  crypto and equity sleeves was 0.08, the diversifier vs equity -0.16.

WHAT COULD MAKE IT FAIL
  - Crypto trend fails (choppy, range-bound years): the crypto sleeve bleeds
    through whipsaws, as Donchian did in parts of 2019 and 2023.
  - A long equity bear: the equity sleeve is ALWAYS long; vol scaling only
    trims it. 2022 cost the portfolio -23%.
  - QQQ is a hindsight-flavoured pick (tech led 2011-2023); SPY alone was
    1.34 vs 1.40.
  - Prices are not dividend-adjusted, so bonds/gold/dollar carry nothing:
    the diversifier sleeve behaved like cash in design (alone: Sharpe 0.24,
    H1 -0.25, H2 0.64). It is kept for crisis behaviour, not design return.
  - Before 2017-08 the 40% crypto budget sat in cash, so design CAGR
    understates and H1 Sharpe leans on Aug-Dec 2017.
"""
import numpy as np

from arena import ind

NAME = "multi: crypto trend + vol-capped US equity + trend diversifiers"

CRYPTO = ("spot:BTC", "spot:ETH")
EQUITY = ("us:SPY", "us:QQQ")
DIVERS = ("us:GLD", "us:TLT", "us:IEF", "us:DBC", "us:UUP")
BUDGET = {"crypto": 0.40, "equity": 0.45, "divers": 0.15}
TV_CRYPTO, TV_EQUITY = 0.60, 0.15          # annualised vol at which a slot is full size
VOL_N = 20                                  # realised-vol window (returns)
DON_IN, DON_OUT = 55, 20                    # S9's Donchian, unchanged
HORIZONS = (63, 126, 189, 252)              # diversifier trend score


def _vol(c, n=VOL_N):
    """std (ddof=1) of the last n close-to-close returns ending at bar i; nan before."""
    c = np.asarray(c, dtype=float)
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    r = c[1:] / c[:-1] - 1.0
    from numpy.lib.stride_tricks import sliding_window_view
    out[n:] = sliding_window_view(r, n).std(axis=1, ddof=1)
    return out


def _vol_scale(c, target, ann):
    v = _vol(c) * np.sqrt(ann)
    s = np.zeros(len(c))
    ok = np.isfinite(v) & (v > 0)
    s[ok] = np.minimum(1.0, target / v[ok])
    return s


def _trend_score(c):
    c = np.asarray(c, dtype=float)
    s = np.zeros(len(c))
    for m in HORIZONS:
        if len(c) > m:
            s[m:] += (c[m:] > c[:-m]) / len(HORIZONS)
    return s


def weights(D):
    W = {}
    slot = BUDGET["crypto"] / len(CRYPTO)
    for k in CRYPTO:
        if k in D:
            c = D[k]["c"]
            W[k] = slot * ind.donchian_state(c, DON_IN, DON_OUT) * _vol_scale(c, TV_CRYPTO, 365)
    slot = BUDGET["equity"] / len(EQUITY)
    for k in EQUITY:
        if k in D:
            W[k] = slot * _vol_scale(D[k]["c"], TV_EQUITY, 252)
    slot = BUDGET["divers"] / len(DIVERS)
    for k in DIVERS:
        if k in D:
            W[k] = slot * _trend_score(D[k]["c"])
    return W
