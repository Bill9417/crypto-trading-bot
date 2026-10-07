"""
us_final — "Vol-targeted SPY core + oversold large-cap dips" (US family, KEY=us)

THE RULE, IN PLAIN WORDS
  Every US close:
  1. Dips book (up to 10 slots, 10% of capital each). Only while SPY closes above
     its 200-day average, a STOCK (the single names, not the ETFs) qualifies when
     it closes above its own 200-day average and its RSI(2) is below 5. New
     entries are taken most-oversold first (lowest RSI(2), ties by name) until
     the 10 slots are full. A position is closed at the first close above the
     previous day's high, or after 10 sessions, whichever comes first.
  2. Core. The capital the dips book does not use goes into SPY, sized by a
     volatility target: SPY weight = min(free capital, 0.15 / SPY's 20-day
     realised volatility, annualised). In calm markets that is 100% SPY; when
     volatility rises the core shrinks and the rest sits in cash.
  Gross exposure never exceeds 1.0 (dips <= 1.0, core <= 1 - dips). No leverage,
  no shorts. Every input at bar i uses bars <= i only.

PARAMETERS AND HOW THEY WERE CHOSEN
  - SMA200 trend (stock) + SMA200 regime (SPY), max hold 10, 10 slots: the S6
    defaults, kept (slot count 5-15 was a flat plateau).
  - RSI(2) < 5 (S6 uses 10): with the prior-high exit, thresholds 3/5/7/10 all
    gave design Sharpe 1.05-1.08; 5 is the middle of that plateau and was the
    better side on the survivor-trimmed check (below).
  - Exit at close > prior high (parameter-free Connors exit) instead of close >
    SMA5: higher design Sharpe in 11 of 12 grid cells (RSI 5/10/15 x slots
    5/8/10/15), and a smaller rotation-null p (0.00 vs 0.03 at RSI<10).
  - Rank lowest RSI(2) first: the natural "most oversold" order. Ranking by
    volatility scored higher but leans on survivor winners (TSLA/NVDA/AMD), so
    it was rejected.
  - Vol target 0.15 on 20-day realised vol: middle of a flat plateau
    (tv 0.12-0.20 x window 10-20 within +-0.04 Sharpe; 40-day windows a
    little worse).

VARIANTS EVALUATED: 189 logged portfolio backtests on the design data
(arena/work/us/variants.log; includes 34 survivor-trim and 18 block-Sharpe
re-runs), plus ~70 signal-level edge rows, 5 rotation-null runs and 2
cost-sensitivity runs. Families tried: SPY trend filters (SMA100-250, abs
momentum) - all worse than SPY here; SPY vol targeting; sector-ETF momentum;
EW sectors; multi-asset time-series momentum (negative on price-only bonds);
S6 variants (rank, depth, slots, exits, regime, universes); dips-in-ETFs
(no edge vs SPY on next-open fills); vol/regime guards (no gain).

DESIGN RESULTS (judge, sealed data, costs 0.03%/side). Half boundary 2017-11-01.
  full design 2011-10-03 -> 2023-12-31: CAGR +15.0%  MDD -17.2%  Sharpe 1.07
  H1 2011-10-03 -> 2017-10-31:          CAGR +17.3%  MDD -11.6%  Sharpe 1.36
  H2 2017-11-01 -> 2023-12-31:          CAGR +12.7%  MDD -17.2%  Sharpe 0.85
  baselines, same halves (Sharpe):  SPY held 1.19 / 0.62 (MDD -32.4%)
                                    S6       1.27 / 0.29 (MDD -31.7%)
  Sharpe in four ~3-year blocks: 1.68 / 1.03 / 0.63 / 1.06
                       SPY held: 1.64 / 0.71 / 0.51 / 0.75
  Years: 11:+3 12:+13 13:+39 14:+17 15:+3 16:+12 17:+28 18:-7 19:+26 20:+19
         21:+34 22:-12 23:+23 (%)
  rotation null p = 0.00 (judge); lookahead CLEAN on 4 cut dates (judge).
  Neighbours (exit prior-high, tv .15): RSI<3 1.08, <5 1.07, <7 1.06, <10
  1.05 (K=10); slots 5/8/15 at RSI<5: 1.08/1.02/1.04; vol window 10: 1.08.

WHAT COULD MAKE IT FAIL
  - Survivor bias: the stock list is today's large caps. With the 15 best and
    15 worst design-period performers removed (a diagnostic only), Sharpe
    falls 1.07 -> 0.95 (H1 1.33, H2 0.66; vt-SPY alone: 0.85), and 47% of the
    dips book's excess over SPY came from the 15 biggest winners (TSLA, NVDA,
    MU...). Expect a smaller edge on a point-in-time list. The excess was
    positive in 11 of 12 full years, so it is not one lucky year.
  - It is long equities ~90% of the time: a bear market that starts with SPY
    above its 200-day (Feb 2020, 2018 Q4) hits the dips book at full size; the
    vol target only shrinks the SPY core.
  - Fills are next-open; a regime where overnight gaps absorb the whole bounce
    removes the dips edge (index-ETF dips already show none on open-to-open).
  - Costs: ~210 dips a year, turnover ~66x capital/yr (~2%/yr of cost at
    0.03%/side). At 0.06%/side the design Sharpe is 0.92, at 0.10%/side 0.73
    (below SPY). Slippage above ~0.06%/side erases the advantage.
"""
import numpy as np

from arena import ind

NAME = "us: vol-targeted SPY + oversold large-cap dips"

ETFS = {"SPY", "QQQ", "IWM", "DIA", "XLF", "XLE", "XLK", "XLV", "XLI", "XLP", "XLU", "XLY", "XLB",
        "XLRE", "SMH", "SOXX", "ARKK", "EFA", "EEM", "VNQ", "GLD", "TLT", "IEF", "SHY", "DBC", "SLV", "UUP"}
SLOTS = 10
RSI_MAX = 5.0
MAX_HOLD = 10
TREND = 200
VOL_N = 20
VOL_TARGET = 0.15


def _sma(c, n):
    return ind.sma(c, n)


def _rv(c, n):
    """annualised realised vol of daily log returns over the last n bars (incl. i)."""
    c = np.asarray(c, dtype=float)
    lr = np.full(len(c), np.nan)
    lr[1:] = np.diff(np.log(c))
    out = np.full(len(c), np.nan)
    for i in range(n, len(c)):
        out[i] = np.std(lr[i - n + 1:i + 1], ddof=1)
    return out * np.sqrt(252)


def weights(D):
    if "us:SPY" not in D:
        return {}
    names = sorted(k for k in D if k.startswith("us:") and k[3:] not in ETFS)
    spy = D["us:SPY"]
    days = sorted({int(t) for k in names + ["us:SPY"] for t in D[k]["t"]})
    W = {k: np.zeros(len(D[k]["t"])) for k in names + ["us:SPY"]}

    pre = {}
    for k in names:
        x = D[k]
        c = np.asarray(x["c"], dtype=float)
        h = np.asarray(x["h"], dtype=float)
        ph = np.full(len(c), np.nan)
        ph[1:] = h[:-1]
        pre[k] = {"c": c, "ph": ph, "s200": _sma(c, TREND), "r": ind.rsi(c, 2),
                  "pos": {int(t): i for i, t in enumerate(x["t"])}}
    sc = np.asarray(spy["c"], dtype=float)
    s_s200 = _sma(sc, TREND)
    s_rv = _rv(sc, VOL_N)
    s_pos = {int(t): i for i, t in enumerate(spy["t"])}

    held = {}                                   # key -> [bars held, weight]
    for d in days:
        # exits at this close
        for k in list(held):
            i = pre[k]["pos"].get(d)
            if i is None:
                continue
            held[k][0] += 1
            p = pre[k]
            if p["c"][i] > p["ph"][i] or held[k][0] >= MAX_HOLD:
                del held[k]
            else:
                W[k][i] = held[k][1]
        # entries at this close (only in the SPY regime)
        si = s_pos.get(d)
        regime = si is not None and si >= TREND - 1 and sc[si] > s_s200[si]
        if regime and len(held) < SLOTS:
            cand = []
            for k in names:
                if k in held:
                    continue
                i = pre[k]["pos"].get(d)
                if i is None or i < TREND + 10:
                    continue
                p = pre[k]
                if p["c"][i] > p["s200"][i] and p["r"][i] < RSI_MAX:
                    cand.append((p["r"][i], k, i))
            cand.sort()
            for _r, k, i in cand:
                if len(held) >= SLOTS:
                    break
                held[k] = [0, 1.0 / SLOTS]
                W[k][i] = 1.0 / SLOTS
        # core: free capital into SPY, vol-targeted
        if si is not None:
            free = max(0.0, 1.0 - sum(v[1] for v in held.values()))
            v = s_rv[si]
            tgt = 0.0 if not np.isfinite(v) else (1.0 if v <= 0 else min(1.0, VOL_TARGET / v))
            W["us:SPY"][si] = min(free, tgt)
    return W
