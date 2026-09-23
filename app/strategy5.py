"""
📉📈 S5 順勢回檔 — buy a pullback inside an uptrend, hold a day, no stop.

WHY THIS SHAPE AND NOT ANOTHER. Every feature this stack already computes was
scanned against forward returns over 675,200 bar-observations (`labs/scan.py`),
and the answer was the same seven different ways: short-term EXTENSION mean-
reverts (momentum, RSI, position in the range, distance from the 20 EMA all
predict NEGATIVE forward returns) while long-term TREND persists (distance
from the 200 EMA and the 20/50 tunnel predict positive). Those two together
are this rule and nothing else was added to them.

WHAT IT IS
    long only
    close above the 200 EMA on 15m          — the trend that persists
    RSI(14) below 30                        — the extension that reverts
    hold 96 bars (24h) and exit at market
    NO STOP
    one position per coin at a time

NO STOP IS A MEASUREMENT, NOT AN OVERSIGHT. Walked bar by bar on the real
path, every stop tested made it worse, monotonically:

    no stop  +0.381%     -5%  +0.280%     -3%  +0.112%     -1%  -0.113%

The edge IS the dip that recovers. A stop sells it to whoever waits.

WHAT THE EVIDENCE ACTUALLY SAYS — 180 days, 15m, Bybit linear perps:

    in-sample   (top 40 by turnover)    n=283  +0.381% per trade, taker
    OUT-OF-SAMPLE (coins 41-120)        n=475  +0.203%    ← never fitted on
    pooled                              n=751  +0.268% taker, +0.383% maker

    beats a same-day random entry by  +0.94% in-sample, CI [+0.54,+1.34]
                                      +1.51% out-of-sample, CI [+0.59,+2.58]

The RELATIVE claim is established: this entry knows something a random entry
on the same coin and the same day does not, and it replicated on coins it was
never chosen on. The ABSOLUTE claim is not: the pooled interval is
[-0.29,+0.84] and includes zero.

AND THE THINGS THAT ARE WRONG WITH IT, which is why it is paper:

  TAIL-DRIVEN.  The best 10 of 283 trades were 137% of the profit and the
    median trade is -0.03%. Most of these do nothing. The mean is real only
    over many trades, and a small book will not see it.
  SURVIVORSHIP. The universe is today's top coins by turnover; one that
    dipped and never came back is not in it. Split by the coin's own 180-day
    return, the fallers still pay (+0.107%) but far less than the risers
    (+0.354%), so some of this is the bias and not all of it.
  ONE MARKET PERIOD. 180 days, and a single regime.
  A BTC REGIME FILTER LOOKED GREAT AND WAS A LOOKAHEAD. Splitting on BTC's
    move across the whole day gave +0.857% with the interval clear of zero;
    reading BTC only up to the signal bar reversed the sign of the split and
    no bucket separated. It is not in the rule. See labs/regime.py.

Latency-robust, which is the one thing this stack has been burned on before:
entering a full hour after the signal bar still measures +0.359%.
"""
import os

RSI_LEN = int(os.getenv("S5_RSI_LEN", "14"))
RSI_MAX = float(os.getenv("S5_RSI_MAX", "30"))
EMA_TREND = int(os.getenv("S5_EMA_TREND", "200"))
HOLD_BARS = int(os.getenv("S5_HOLD_BARS", "96"))          # 24h of 15m
TIMEFRAME = "15m"
# 200-EMA warm-up plus room for it to mean anything. Derived from EMA_TREND
# rather than written as a literal, because a threshold raised in one module
# and left as a number in another is how S2 fired nothing for three days.
MIN_CANDLES = EMA_TREND + 100


def ema(vals: list, n: int) -> list:
    a = 2.0 / (n + 1.0)
    out = [float(vals[0])]
    for v in vals[1:]:
        out.append(a * float(v) + (1 - a) * out[-1])
    return out


def rma(vals: list, n: int) -> list:
    a = 1.0 / n
    out = [float(vals[0])]
    for v in vals[1:]:
        out.append(a * float(v) + (1 - a) * out[-1])
    return out


def rsi(closes: list, n: int = RSI_LEN) -> list:
    """Wilder's RSI — the same rma the rest of this repo uses."""
    if len(closes) < 2:
        return [50.0] * len(closes)
    up, dn = [0.0], [0.0]
    for i in range(1, len(closes)):
        d = float(closes[i]) - float(closes[i - 1])
        up.append(max(d, 0.0))
        dn.append(max(-d, 0.0))
    au, ad = rma(up, n), rma(dn, n)
    return [100.0 - 100.0 / (1.0 + u / (d if d else 1e-12))
            for u, d in zip(au, ad, strict=True)]


def signal(ohlcv: list) -> dict:
    """Read the LAST CLOSED bar. → {} when it does not qualify.

    ohlcv is [ts, o, h, l, c, v] oldest-first INCLUDING the forming bar; it is
    dropped here. Reading the bar still in progress is how the paper tracker
    took zero trades in five days.
    """
    closed = (ohlcv or [])[:-1]
    if len(closed) < MIN_CANDLES:
        return {}
    closes = [float(r[4]) for r in closed]
    trend = ema(closes, EMA_TREND)
    r = rsi(closes, RSI_LEN)
    px, tr, rv = closes[-1], trend[-1], r[-1]
    if px <= tr or rv >= RSI_MAX:
        return {}
    return {
        "side": "long", "entry": px, "rsi": round(rv, 2),
        "ema": tr, "above_pct": round((px - tr) / tr * 100, 3),
        "ts": int(closed[-1][0]), "hold_bars": HOLD_BARS,
        "timeframe": TIMEFRAME,
    }


def reading(ohlcv: list) -> dict:
    """Where this coin SITS relative to the rule — fired or not.

    Same seam as strategy6.reading() / strategy7.reading(): the sweep already
    pulls the bars and already computes both numbers for every coin it checks,
    so the position of the whole universe is free on every pass. Without it
    the desk could only ever show what FIRED, and "nothing fired" and "nothing
    is anywhere near" look identical on a page whose job is to tell them apart.

    {} when the history is too short. A coin that cannot be read has no
    position, and placing it at zero would put it on the board as if it had
    been measured and found flat — the fabricated-zero shape this repo keeps
    re-learning.
    """
    closed = (ohlcv or [])[:-1]          # drop the forming bar, as signal() does
    if len(closed) < MIN_CANDLES:
        return {}
    closes = [float(r[4]) for r in closed]
    trend = ema(closes, EMA_TREND)
    r = rsi(closes, RSI_LEN)
    px, tr, rv = closes[-1], trend[-1], r[-1]
    if tr is None or rv is None:
        return {}
    return {
        "close": px,
        "ema": tr,
        "above_pct": round((px - tr) / tr * 100.0, 2),
        "rsi": round(rv, 1),
        "qualifies": bool(px > tr and rv < RSI_MAX),
    }
