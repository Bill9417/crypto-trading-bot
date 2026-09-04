"""📊 CVD — cumulative volume delta, from the aggressor side when it is known.

Companion to pine/indicators/CVD_Divergence_PRO.pine. CVD is the one input in
this project's confluence set that is NOT a function of close: RSI, MACD, KD and
Fisher all read the same number and therefore agree with each other by
construction. CVD asks whether the volume that traded was lifting the offer or
hitting the bid, which is a different question — measured Jaccard overlap of
bullish-divergence bars, 25,454 bars × 22 perps:

    KD vs FISH  0.625     ← both already in the set, largely the same signal
    KD vs RSI   0.340
    CVD vs RSI  0.171     ← the least redundant pair measured

That is a statement about INDEPENDENCE and nothing else.

TWO WAYS TO GET IT, AND THEY ARE NOT THE SAME NUMBER
----------------------------------------------------
REAL: Binance klines carry taker-buy base volume in field 9, so

        delta = takerBuy - takerSell = 2·takerBuy - volume

is measured, not inferred. This is what `series()` returns whenever field 9 is
present, and it is strictly better than what this project used before.

ESTIMATE: where the aggressor side is unknown, it can be inferred from where
the bar closed in its own range —

        delta ≈ volume · (2·(close − low)/(high − low) − 1)

which is the old strategy4.cvd_series() (deleted 2026-08-26, kept under
app/backups/). On a doji it is ~0 BY CONSTRUCTION while real delta can be large
in either direction, and a bar that drifts down all session on passive selling
scores maximally negative whether or not anyone was aggressive.

So `series()` RETURNS WHICH ONE IT USED and never silently switches. A series
that changes definition halfway along, with no mark where it changed, is worse
than one that stops — this repo has shipped the silent-fallback shape before.

WHY DETRENDED
-------------
A running sum DRIFTS, and while it drifts it prints a higher low at every pivot
for free — not because flow did anything but because the series is cumulative.
Measured in the old scanner: raw CVD was the most-firing divergence source at
231 hits and carried the gate ALONE on 18.7% of them; detrended against its own
EMA it halves, to 120. Anything measured here is measured on `detrended()`.

WHAT IS NOT CLAIMED
-------------------
CVD was tested as a directional GATE against this project's real trade book
(n=136 live closes, 2026-08-10→19) and did NOT survive:

    CVD rising at entry   −0.171R (n=62)   vs   +0.326R not-rising
    binary lift           −0.475R ± 0.233
    Spearman(slope, R)    rho −0.037, permutation p = 0.77

The lift clears two standard errors and the quintile ladder looks monotonic, so
it nearly shipped. Spearman on the same data is zero — the ladder is a few
large-R trades in one bucket, not a rank effect — and the split is CONFOUNDED:
mean meter score is 56.0 when CVD is rising versus 37.2 when it is not, so "CVD
rising" largely restates "high score", which is separately measured as negative
expectancy. The 95% MDE on that sample is 0.467R.

CVD RISING IS NOT A REASON TO BUY. This module is for seeing the flow.
"""
import os

# Mirrors the .pine input of the same name, and the old S4_FLOW_DETREND.
DETREND_LEN = int(os.getenv("CVD_DETREND_LEN", "200"))

REAL = "real"          # aggressor side measured from taker-buy volume
ESTIMATE = "estimate"  # inferred from close position in range


def bar_delta(bar) -> float:
    """Signed volume for ONE bar, from the aggressor side when it is known.

    Returns 0.0 for a bar with no range AND no taker field: a bar that did not
    move carries no information about where trade happened, so 0 is the honest
    reading rather than a fabricated one.
    """
    try:
        vol = float(bar[5])
    except (TypeError, ValueError, IndexError):
        return 0.0
    if vol <= 0:
        return 0.0
    if len(bar) > 9 and bar[9] is not None:
        try:
            buy = float(bar[9])
        except (TypeError, ValueError):
            buy = None
        if buy is not None and 0.0 <= buy <= vol * 1.0001:
            # buy - sell, where sell = vol - buy
            return 2.0 * buy - vol
    hi, lo, cl = float(bar[2]), float(bar[3]), float(bar[4])
    if hi == lo:
        return 0.0
    return vol * (2.0 * (cl - lo) / (hi - lo) - 1.0)


def source_of(bars) -> str:
    """REAL only when EVERY bar carries a usable taker field.

    All-or-nothing on purpose. A series that is real for the recent half and
    estimated for the older half is two different measurements glued together,
    and any level read across the join is meaningless.
    """
    if not bars:
        return ESTIMATE
    for b in bars:
        if len(b) <= 9 or b[9] is None:
            return ESTIMATE
        try:
            vol, buy = float(b[5]), float(b[9])
        except (TypeError, ValueError):
            return ESTIMATE
        if vol > 0 and not (0.0 <= buy <= vol * 1.0001):
            return ESTIMATE
    return REAL


def series(bars) -> tuple:
    """(cumulative CVD, source). The source is returned, never assumed."""
    src = source_of(bars)
    out, run = [], 0.0
    for b in bars or []:
        if src == ESTIMATE and len(b) > 9:
            # Force the estimate for every bar so the whole series is one
            # measurement, even where a taker field happens to exist.
            hi, lo, cl, vol = float(b[2]), float(b[3]), float(b[4]), float(b[5])
            run += 0.0 if hi == lo or vol <= 0 else \
                vol * (2.0 * (cl - lo) / (hi - lo) - 1.0)
        else:
            run += bar_delta(b)
        out.append(run)
    return out, src


def _ema(vals, n):
    if not vals or n < 1:
        return []
    k = 2.0 / (n + 1.0)
    out, prev = [], None
    for v in vals:
        prev = v if prev is None else (v - prev) * k + prev
        out.append(prev)
    return out


def detrended(cvd: list, n: int = None) -> list:
    """CVD minus its own EMA — the series anything is measured on.

    Never the raw sum: see the module docstring. 231 hits raw, 120 detrended,
    on the same bars.
    """
    n = DETREND_LEN if n is None else n
    if not cvd:
        return []
    base = _ema(cvd, n)
    return [c - b for c, b in zip(cvd, base, strict=True)]


def reading(bars, n: int = None) -> dict:
    """A displayable read. {} when there is not enough history to detrend.

    Absent rather than zero: a CVD of 0 means "flow is exactly at its own
    baseline", which is a real and specific claim, and this repo has shipped a
    missing reading as a neutral default five times.
    """
    n = DETREND_LEN if n is None else n
    if not bars or len(bars) < max(n // 4, 20):
        return {}
    cvd, src = series(bars)
    det = detrended(cvd, n)
    if not det:
        return {}
    window = det[-min(len(det), n):]
    lo, hi = min(window), max(window)
    rng = hi - lo
    return {
        "cvd": cvd[-1],
        "detrended": det[-1],
        "source": src,
        # Where the current reading sits in its OWN recent range, which is what
        # makes one number comparable between a quiet major and a violent alt.
        "pctile": None if rng <= 0 else (det[-1] - lo) / rng * 100.0,
        "rising": None if len(det) < 2 else det[-1] > det[-2],
        "bars": len(bars),
    }
