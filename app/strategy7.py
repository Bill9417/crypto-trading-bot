"""
🐋 S7 大幣波段 — Connors RSI(2) on Bybit's own daily candles, large caps only.

WHAT IT IS
    daily bars, top ~40 perps by turnover
    close above the 200-day SMA          順勢 — the trend that persists
    RSI(2) below 5                       深度回檔 — the extension that reverts
    enter at the NEXT daily close
    exit when close > the 5-day SMA      typically 3 days — 波段
    hard cap 10 days

MEASURED on 37 large caps, ~3.5 years of Bybit daily candles, maker in and out:

    +2.320% per trade · 勝率 73% · held 3.1 days
    interval [+1.360, +3.282] — clear of zero

    6 of 7 half-years positive (2026H1 was -0.024%, effectively flat)
    MEDIAN TRADE +2.395%

THE MEDIAN IS THE POINT, and it is why this rule was chosen over every other
one tested. Nearly everything else in this project has a positive mean and a
NEGATIVE median — a handful of large winners carrying a mass of small losers.
That shape does not compound: most trades lose, and an account feels it long
before the average arrives. Here more than half of the trades win outright.

    RSI2<5   median +2.395%   max drawdown -27.2%   6/7 halves positive
    RSI2<10  median +1.463%   max drawdown -59.6%   5/8 halves positive

RSI2<10 is the same rule with a looser trigger and it is materially worse on
every one of those, which is what a real threshold looks like rather than a
fitted one — it degrades smoothly in the direction you would predict.

WHY 5 AND NOT TIGHTER: below 5 the sample thins to nothing. This is the edge
of what the data can support, not a peak found by searching.

WHAT IS ASSUMED, and where it could fail:
  SURVIVORSHIP. The universe is today's top perps by turnover; a coin that
    fell and was delisted is not in it. Split by each coin's own return the
    WEAKER half still pays +1.918% with the interval clear of zero, which
    bounds the bias without removing it.
  ONE REGIME. ~3.5 years, most of it a crypto bull market.
  MAKER FILLS. +2.320% assumes resting orders both ways; at taker it is
    +2.090%, so this survives being wrong about fills — unlike S6, where the
    same assumption is load-bearing.
"""
import os

RSI_LEN = int(os.getenv("S7_RSI_LEN", "2"))
RSI_MAX = float(os.getenv("S7_RSI_MAX", "5"))
SMA_TREND = int(os.getenv("S7_SMA_TREND", "200"))
# EXIT WIDENED 2026-09-03, and it is the biggest single improvement measured
# in this project. S7 exited on the first close above the 5-day SMA — about
# three days — which cut winners while they were still running.
#
# Measured on 36 Bybit large caps, ~654 usable days, same harness, same cost:
#
#                        mean     median   win   hold   OOS half
#   SMA5  / 10d  (was)  +2.763%  +3.086%   75%   3.1d   +2.098%
#   SMA20 / 20d  (now)  +4.910%  +5.474%   79%   8.6d   +4.685%
#
# It survives every control this project applies:
#   · null (random entry, SAME holds)   +1.003% -> edge over null +3.908%
#   · walk-forward                      1st +5.133%  2nd +4.685%, both up
#   · drop the best 3 coins             +3.903%; 25 of 30 coins positive
#   · 95% CI, day-clustered             [+2.480, +7.139]
#
# AND IT IS AN EXIT RULE, NOT JUST A LONGER HOLD — the control that matters,
# because holding longer captures more drift on its own. At a MATCHED ~9-day
# duration, a fixed hold with no exit logic scores +2.485% mean / +3.226%
# median; the SMA20 exit scores +4.910% / +5.474%. A fixed 20-day hold has a
# NEGATIVE median (-0.908%) on a positive mean — the carried-by-outliers shape
# this project rejects, and precisely what the exit rule avoids.
#
# COST: capital sits ~2.6x longer (1,399 coin-days vs 536). Average concurrent
# positions is about 2.1, so with the live cap of 3-4 slots this rarely binds.
# Per coin-DAY the old exit is more efficient — that would matter if signals
# were frequent enough to always refill a slot. They are not: roughly 44 fires
# a year across the whole universe.
SMA_EXIT = int(os.getenv("S7_SMA_EXIT", "20"))
MAX_HOLD_DAYS = int(os.getenv("S7_MAX_HOLD_DAYS", "20"))
TIMEFRAME = "1d"
# Derived from the trend length, never a literal: a warm-up raised here and
# left stale in the fetch is how S2 fired nothing for three days.
MIN_BARS = SMA_TREND + 30


def sma(vals: list, n: int):
    if len(vals) < n:
        return None
    return sum(float(v) for v in vals[-n:]) / n


def rsi(closes: list, n: int) -> float:
    """Wilder's RSI on the last bar. At n=2 it is an extension meter."""
    if len(closes) < n + 1:
        return 50.0
    au = ad = 0.0
    for i in range(1, len(closes)):
        d = float(closes[i]) - float(closes[i - 1])
        up, dn = max(d, 0.0), max(-d, 0.0)
        if i == 1:
            au, ad = up, dn
        else:
            au = (up + (n - 1) * au) / n
            ad = (dn + (n - 1) * ad) / n
    return 100.0 - 100.0 / (1.0 + au / (ad if ad else 1e-12))


def signal(daily: list) -> dict:
    """Read the LAST COMPLETED daily bar. → {} when it does not qualify.

    `daily` is [ts, o, h, l, c, v] oldest-first, COMPLETED days only — the
    caller drops today's bar while it is still forming. Evaluating a bar that
    has not closed is how the paper tracker booked zero trades in a week.
    """
    if len(daily or []) < MIN_BARS:
        return {}
    closes = [float(r[4]) for r in daily]
    trend = sma(closes, SMA_TREND)
    if trend is None:
        return {}
    px, r = closes[-1], rsi(closes, RSI_LEN)
    if px <= trend or r >= RSI_MAX:
        return {}
    return {"side": "long", "close": px, "rsi": round(r, 2),
            "sma_trend": trend,
            "above_pct": round((px - trend) / trend * 100, 2),
            "ts": int(daily[-1][0]), "exit_sma": SMA_EXIT,
            "max_hold_days": MAX_HOLD_DAYS}


def reading(daily: list) -> dict:
    """Where this symbol SITS relative to the rule — fired or not.

    signal() answers one question, "does this qualify", and the sweep throws
    everything else away. But the sweep has already pulled the bars and already
    computed both numbers for every symbol it checks, so the position of the
    WHOLE universe against the only rule here that measures positive is sitting
    in memory once a day and costs nothing to keep.

    Returns {} when the history is too short — an unreadable symbol has no
    position, and placing it at zero would put it on the chart as if it had
    been measured and found flat.
    """
    closes = [float(r[4]) for r in (daily or [])]
    if len(closes) < MIN_BARS:
        return {}
    trend = sma(closes, SMA_TREND)
    if trend is None or not trend:
        return {}
    px = closes[-1]
    r = rsi(closes, RSI_LEN)
    return {
        "close": px,
        "sma": trend,
        # the two axes of the rule: how far above/below its own trend, and how
        # stretched it is short-term
        "above_pct": round((px - trend) / trend * 100.0, 2),
        "rsi": round(r, 1),
        "qualifies": bool(px > trend and r < RSI_MAX),
    }


def should_exit(daily: list, held_days: int) -> str:
    """'' to hold, else the reason. The same two exits the backtest used."""
    closes = [float(r[4]) for r in (daily or [])]
    if held_days >= MAX_HOLD_DAYS:
        return f"滿 {MAX_HOLD_DAYS} 天"
    s = sma(closes, SMA_EXIT)
    if s is not None and closes and closes[-1] > s:
        return f"收盤站上 {SMA_EXIT} 日均"
    return ""
