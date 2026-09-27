"""
📈 S9 趨勢突破 — BTC & ETH perpetuals, long only, 55/20-day breakout. PAPER.

THE RULE
    daily closes, BTC and ETH only
    enter   the close is above the highest close of the prior 55 days
    exit    the close is below the lowest close of the prior 20 days
    size    notional = VOL_TARGET / realised 20-day volatility, clipped to
            [0.25x, 3x] — ~1.5x on average at the 75% target

WHY THESE TWO COINS AND NO OTHERS (2026-09-27, labs/search_20260927_*.py).
Every long rule this project had measured on "the top 40 large caps" was
measured on TODAY's top 40 — a list of coins that rose, which is how they got
on it. Re-measured point-in-time (each day's own top 40 by turnover, which is
what a live sweep actually trades) every one of them collapsed, S7 included:
the same 55/20 breakout went from +8.7% a trade to +1.2% and from +47%/yr to
−15%/yr as a 5-slot book. BTC and ETH were #1 and #2 for the whole sample, so
there is no list to be biased by.

MEASURED — Binance spot since 2017 (the long history) and Binance USDT-M perps
with every real 8h funding print since listing (the traded instrument):

    spot 2018-03 → 2026-09, 50/50, unlevered
        CAGR +36.3%  max drawdown −37.4%  Sharpe 1.05
        buy & hold  +23.5%  −81.9%  0.66
        timing vs a rotation null: p = 0.019 (BTC 0.034, ETH 0.021)
        every in/out setting 20-100 / 10-50 days on the same plateau
    perps 2020-01 → 2026-09, 50/50, real funding, liquidation from wicks
        1x fixed          +31.4%  −39.6%
        vol target 50%    +36.0%  −37.9%   (avg 1.04x)
        vol target 75%    +48.6%  −53.3%   (avg 1.52x)   ← the default here
        vol target 100%   +58.7%  −63.3%   (avg 1.95x)
        2x fixed          +51.4%  −67.7%;  3x fixed +51.8% −86.2%
    none of these was liquidated on the real daily wicks.

WHAT WAS TRIED AND IS NOT HERE
    · SHORTING the breakdown (short < 55-day low, cover > 20-day high): short
      side alone −9.1%/yr; long+short 1x +19.7% vs long-only +31.4%. Crypto's
      bear-market rallies squeeze shorts harder than the funding they collect.
    · Leverage past ~2x: 3x earns what 2x earns with −86% drawdowns.
    · S7's rule on these two coins: flat (+4.3%/yr, p = 0.27-0.51).

WHAT TO EXPECT — read this before following it
    · It wins by AVOIDING crypto's crashes (2018 −20% vs −76% held; 2022 −23%
      vs −66%), not by beating bull runs: it trails buy & hold in every bull
      year.
    · 60-67% of the gross gains came from the best 3 trades. Most trades are
      small; a few trends pay for everything. Win rate ~55-58%, median trade
      +2.6% / +3.7%, worst −16% / −18% unlevered.
    · It can be flat for long stretches: 2025 +3.6%, 2026 −2.1% (to Sep).
    · Past results over two cycles. The p-values say the timing is unlikely to
      be luck; they cannot say the next cycle will trend.

PAPER ONLY, STRUCTURALLY — like S8, there is no strategy9_exec. The sweep's
callback sends a Telegram message and nothing else.
"""
import math
import os

TIMEFRAME = "1d"
N_IN = int(os.getenv("S9_N_IN", "55"))
N_OUT = int(os.getenv("S9_N_OUT", "20"))
VOL_DAYS = 20
VOL_TARGET = float(os.getenv("S9_VOL_TARGET", "0.75"))
MIN_LEV = 0.25
MAX_LEV = float(os.getenv("S9_MAX_LEV", "3"))
# Derived, never a literal: a warm-up raised here and left stale in the fetch
# is how S2 fired nothing for three days.
MIN_BARS = max(N_IN, N_OUT, VOL_DAYS) + 2

# The universe IS the rule. Two coins that were #1 and #2 for the whole sample
# — see the module docstring for why a turnover list is not used.
SYMBOLS = ("BTC/USDT:USDT", "ETH/USDT:USDT")


def _closes(daily) -> list:
    return [float(r[4]) for r in (daily or [])]


def realised_vol(closes: list, days: int = VOL_DAYS):
    """Annualised stdev of daily log returns over `days`; None if too short."""
    cl = closes[-(days + 1):]
    if len(cl) < days + 1 or min(cl) <= 0:
        return None
    lr = [math.log(cl[i] / cl[i - 1]) for i in range(1, len(cl))]
    m = sum(lr) / len(lr)
    var = sum((x - m) ** 2 for x in lr) / (len(lr) - 1)
    return math.sqrt(var) * math.sqrt(365)


def size_for(closes: list, target: float = None):
    """Notional as a multiple of the sleeve's equity. 1.0 when vol is unknown —
    a stated fallback, never a leverage decision made on no data."""
    target = VOL_TARGET if target is None else target
    v = realised_vol(closes)
    if not v:
        return 1.0
    return round(min(MAX_LEV, max(MIN_LEV, target / v)), 2)


def channel(closes: list) -> dict:
    """The two levels the rule reads, from the bars BEFORE the last one."""
    if len(closes) < MIN_BARS:
        return {}
    return {"high_in": max(closes[-N_IN - 1:-1]), "low_out": min(closes[-N_OUT - 1:-1])}


def signal(daily: list) -> dict:
    """The LAST COMPLETED daily bar broke out → the row to record, else {}.

    `daily` is [ts, o, h, l, c, v] oldest-first, completed days only (the
    sweep drops today's forming bar)."""
    cl = _closes(daily)
    ch = channel(cl)
    if not ch or cl[-1] <= ch["high_in"]:
        return {}
    # A TRANSITION, not a level. While the rule already holds (it broke out
    # earlier and has not hit its 20-day-low exit), a fresh high is not a new
    # trade in the backtest — and a book that recorded one would be checking
    # a different rule. The sweep fetches enough history for this replay to
    # see the whole trend (S9_CANDLES).
    if replay(daily[:-1])["long"]:
        return {}
    v = realised_vol(cl)
    return {"side": "long", "close": cl[-1], "ts": int(daily[-1][0]),
            "high_in": round(ch["high_in"], 8), "low_out": round(ch["low_out"], 8),
            "vol": round(v, 4) if v else None, "size": size_for(cl),
            "above_pct": round((cl[-1] / ch["high_in"] - 1) * 100, 2)}


def replay(daily: list) -> dict:
    """The rule's CURRENT state, walked bar by bar over the history given:
    {"long": bool, "since_ts", "signal_close"} — the same state machine the
    backtest ran. The paper book only records breakouts from the day it
    started; this answers "what does the rule hold right now" for someone
    following it by hand, and says since when."""
    cl = _closes(daily)
    on, since, sc = False, None, None
    for i in range(N_IN, len(cl)):
        if on and cl[i] < min(cl[i - N_OUT:i]):
            on = False
        elif not on and cl[i] > max(cl[i - N_IN:i]):
            on, since, sc = True, int(daily[i][0]), cl[i]
    return {"long": on, "since_ts": since if on else None,
            "signal_close": sc if on else None}


def reading(daily: list) -> dict:
    """Where the coin sits against both levels, fired or not."""
    cl = _closes(daily)
    ch = channel(cl)
    if not ch:
        return {}
    px = cl[-1]
    v = realised_vol(cl)
    return {"close": px, "high_in": ch["high_in"], "low_out": ch["low_out"],
            "breakout": px > ch["high_in"],
            "to_entry_pct": round((ch["high_in"] / px - 1) * 100, 2),
            "to_exit_pct": round((ch["low_out"] / px - 1) * 100, 2),
            "vol": round(v, 4) if v else None, "size": size_for(cl),
            "state": replay(daily)}


def should_exit(daily: list, held_days: int) -> str:
    """'' to hold, else the reason. No time cap: a trend is held while it lasts."""
    cl = _closes(daily)
    if len(cl) < N_OUT + 1:
        return ""
    if cl[-1] < min(cl[-N_OUT - 1:-1]):
        return f"收盤跌破 {N_OUT} 日低點"
    return ""
