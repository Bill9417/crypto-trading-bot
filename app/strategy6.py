"""
🇺🇸 S6 美股回檔 — buy an oversold US name inside its own uptrend.

WHY THIS AND NOT ANOTHER CRYPTO RULE. Everything measured in this project says
the same thing: direction is nearly free and COST is what kills. A crypto perp
rule pays ~0.31% a round trip against a ~1% stop, so it must be right by more
than a third of its own risk just to break even, and nothing here ever was.

US equities change that ratio, not the edge. The same shape of rule pays
0.05-0.15% against a 1-2% move. That is the whole reason this works where the
zone detector did not.

THE RULE — Larry Connors' RSI(2), which is the most-published mean-reversion
rule in US equities:

    daily bars
    close above the 200-day SMA        the trend that persists
    RSI(2) below 10                    the extension that reverts
    enter at the NEXT day's close      no same-bar fill
    exit when close > the 5-day SMA    typically 3 days
    hard cap 10 days

MEASURED HERE, not cited — 118 liquid US names, 15 years, 11,907 trades, at a
0.05% round trip:

    +0.303% per trade · 67% win rate · 3.1 days held
    interval [+0.212, +0.390]  — clear of zero

    13 of 15 calendar years positive (2018 and 2022 the exceptions, both bears)
    2021 onward +0.286% vs +0.314% before — the published "decay after 2010"
      does NOT appear in this data
    the WEAKER half of names by 15-year return still pays +0.157%, so it is
      not only survivors
    excluding the Feb-Jun 2020 crash recovery it is +0.324% — BETTER, so the
      result is not a V-shaped-recovery artifact

ON THE 51 NAMES BYBIT ALSO LISTS AS PERPS, which is what can actually be
traded here: +0.413% [+0.294, +0.524], and +0.546% from 2021 on.

WHAT IS ASSUMED AND NOT MEASURED, which is where this could still fail:
  SLIPPAGE on Bybit's stock perps. Their books are thinner than BTC's. At
    0.15%/side with taker fills the edge is GONE (-0.067%). The rule is
    therefore a LIMIT-ORDER rule, and if it cannot be filled as maker it
    should not be traded.
  THE VENUE GAP. The signal is computed from real US daily closes (Yahoo);
    the money trades a Bybit perp that runs 24/7 and tracks it imperfectly.
    That gap is not in the backtest.
  SURVIVORSHIP. The universe is today's S&P 100 plus liquid ETFs, not a
    point-in-time index. The weaker-half split above bounds it, not removes it.
"""
import os

RSI_LEN = int(os.getenv("S6_RSI_LEN", "2"))
RSI_MAX = float(os.getenv("S6_RSI_MAX", "10"))
SMA_TREND = int(os.getenv("S6_SMA_TREND", "200"))
SMA_EXIT = int(os.getenv("S6_SMA_EXIT", "5"))
MAX_HOLD_DAYS = int(os.getenv("S6_MAX_HOLD_DAYS", "10"))
# 200-day SMA plus room for it to mean anything. Derived, not a literal: a
# warm-up raised here and left stale in the fetch is how S2 fired nothing for
# three days.
MIN_BARS = SMA_TREND + 30


def sma(vals: list, n: int):
    if len(vals) < n:
        return None
    return sum(float(v) for v in vals[-n:]) / n


def rsi(closes: list, n: int) -> float:
    """Wilder's RSI on the last bar. n=2 is the point of the rule: at that
    length it is a short-term extension meter, not a trend meter."""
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

    `daily` is [(ts, o, h, l, c, v), ...] oldest-first, COMPLETED sessions
    only — the caller drops today's bar while the US market is open. Reading a
    session in progress is how the paper tracker booked zero trades in a week.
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
            "sma200": trend, "above_pct": round((px - trend) / trend * 100, 2),
            "ts": int(daily[-1][0]), "exit_sma": SMA_EXIT,
            "max_hold_days": MAX_HOLD_DAYS}


def reading(daily: list) -> dict:
    """Where this symbol SITS relative to the rule — fired or not.

    Same seam as strategy7.reading(): the sweep already pulls the bars and
    already computes both numbers for every name it checks, so the position of
    the whole universe is free once a day. {} when the history is too short —
    an unreadable symbol has no position, and placing it at zero would put it
    on a chart as if it had been measured and found flat.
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
        "above_pct": round((px - trend) / trend * 100.0, 2),
        "rsi": round(r, 1),
        "qualifies": bool(px > trend and r < RSI_MAX),
        # A HELD name exits on the first close above SMA_EXIT, and that average
        # includes the close itself: c > (S + c) / L  ⇔  c > S / (L - 1), where
        # S is the sum of the last L-1 closes. So the next session's exit price
        # is known tonight — the 👑 card prints it beside each open position.
        "exit_above": (round(sum(closes[-(SMA_EXIT - 1):]) / (SMA_EXIT - 1), 6)
                       if len(closes) >= SMA_EXIT - 1 else None),
    }


def should_exit(daily: list, held_days: int) -> str:
    """'' to hold, else the reason. Same two exits the backtest used."""
    closes = [float(r[4]) for r in (daily or [])]
    if held_days >= MAX_HOLD_DAYS:
        return f"滿 {MAX_HOLD_DAYS} 天"
    s5 = sma(closes, SMA_EXIT)
    if s5 is not None and closes and closes[-1] > s5:
        return f"收盤站上 {SMA_EXIT} 日均"
    return ""
