"""
🐋 S7 大幣波段 — Connors RSI(2) on Bybit's own daily candles, large caps only.

WHAT IT IS
    daily bars, top ~40 perps by turnover
    close above the 200-day SMA          順勢 — the trend that persists
    RSI(2) below 5                       深度回檔 — the extension that reverts
    enter at the NEXT daily close
    exit when close > the 20-day SMA     ~10 days — 波段
    hard cap 20 days

MEASURED 2026-09-06 on 38 large caps, every daily bar Bybit has (up to 1,460
per coin), 282 trades, maker in and out AND real funding charged:

    +3.097% per trade · 勝率 75% · held 9.8 days
    MEDIAN TRADE +4.769%
    interval [+0.800, +5.038] — clear of zero

⚠️ AND THEY ARE MEASURED ON A SURVIVOR LIST (found 2026-09-27). The 38 coins
are TODAY's large caps — coins that are big now because they went up. The
live sweep does not trade that list: it trades whatever the top 40 by
turnover is on the day it runs. Re-measured that way, point-in-time over all
listed perps (labs/search_20260927_pit.py, taker costs + real funding):

    today's top 40      +3.87% · median +5.31% · win 75% · CI [+1.85, +5.89]
    each day's top 40   +1.27% · median +4.33% · win 65% · CI [-0.58, +3.12]
    5-slot book, PIT    CAGR -17%, max drawdown -66%

The positive median survives; the mean's interval now contains zero, and the
losses that sink it are real crashes in whatever was hot that day (PIPPIN
-77%, KAITO -54%). Delisted coins are still missing, so even that is
optimistic. This is a paper engine and stays one.

THESE NUMBERS REPLACE A HEADLINE OF +4.910%, and the correction is the useful
part of this docstring. That figure, and every control that was quoted beside
it, came from a ~654-usable-day window — roughly the most recent 1.8 years.
Re-run on the full history the same rule pays +3.097%. The harness is not in
doubt: the PREVIOUS configuration (exit SMA5 / cap 10) reproduces to within a
tenth of a point on the full span (+2.416% here against +2.320% published), so
it is the window that differed, not the code.

The walk-forward that was cited as validation — "1st +5.133%, 2nd +4.685%,
both up" — was a split of that same short window, so it compared two halves of
one regime and could not have failed. Split on the full span it reads:

    前半 n=132  +1.007%   CI [-2.135, +3.730]   ← straddles zero
    後半 n=150  +4.936%   CI [+2.131, +7.563]

That is the honest shape: the rule is carried by the more recent half. It is
still the best-evidenced rule in this project, and it is no longer claimed to
be a rule that passed a walk-forward.

THE MEDIAN IS THE POINT, and it is why this rule was chosen over every other
one tested. Nearly everything else here has a positive mean and a NEGATIVE
median — a handful of large winners carrying a mass of small losers. That
shape does not compound: most trades lose, and an account feels it long before
the average arrives. Here more than half of the trades win outright.

THE EXIT IS DOING THE WORK, which is the control that matters most, because
holding longer collects more drift on its own. Same entries, no exit rule, a
fixed hold of the rule's own average length:

                                    mean      median    win
    fixed 10-day hold, no exit    +2.415%   +0.595%    52%
    exit on close > SMA20         +3.097%   +4.769%    75%

A fixed hold has the carried-by-outliers shape this project rejects. The exit
rule is what turns it into a positive median.

CONTROLS, all re-run on the full span:
    random entry, same coin, same hold      +0.858%  → edge +2.239%
    drop the best 3 coins                   +2.749%, still clear of zero
    23 of 34 coins positive
    2023 +1.475% · 2024 +2.452% · 2025 +4.280% · 2026 +3.003%
      — every year positive; only 2025 is individually clear of zero

FUNDING IS NOW IN THE COST MODEL, and it was not before. S7 is a long-only
PERP rule: it pays funding every 8 hours for as long as it holds, and the
2026-09-03 exit widening took the average hold from 3.1 days to 9.8, which
multiplied that cost ~3x while nobody re-measured it. Charged from real Bybit
prints rather than an assumed 0.01%/8h:

    +0.153% per trade (median +0.120%, p90 +0.516%) — about +0.0156% a day

So it is real, it is now charged, and it does not threaten the rule: 4.6% of
the gross. Worth knowing rather than worth worrying about — but it had to be
measured to say so, and an assumed rate would have been the same fabricated
neutral default this project has shipped before.

WHY 5 AND NOT TIGHTER: below 5 the sample thins to nothing. This is the edge
of what the data can support, not a peak found by searching. RSI2<10 is the
same rule with a looser trigger and it is materially worse on every measure,
which is what a real threshold looks like rather than a fitted one.

WHAT IS ASSUMED, and where it could fail:
  ONE REGIME. Four years, most of it a crypto bull market, and the first half
    of that span does not carry the rule on its own.
  SURVIVORSHIP. The universe is today's top perps by turnover; a coin that
    fell and was delisted is not in it. Dropping the best three coins bounds
    it, and 23 of 34 coins are positive, but it is not removed.
  MAKER FILLS. Resting orders both ways. At taker the round trip is 0.31%
    instead of 0.08%, which takes ~0.23% off — survivable here, unlike S6
    where the same assumption is load-bearing.

The measurement lives in labs/s7_full.py and can be re-run against the cached
daily bars and funding prints.
"""
import math
import os

RSI_LEN = int(os.getenv("S7_RSI_LEN", "2"))
RSI_MAX = float(os.getenv("S7_RSI_MAX", "5"))
SMA_TREND = int(os.getenv("S7_SMA_TREND", "200"))
# EXIT WIDENED 2026-09-03, and it is still the single biggest improvement
# measured here — but the size of it was overstated and is corrected below.
# S7 exited on the first close above the 5-day SMA, about three days, which
# cut winners while they were still running.
#
# The 2026-09-03 A/B ran on ~654 usable days. RE-RUN 2026-09-06 on every daily
# bar available (38 coins, up to 1,460 each), same harness, same cost, plus
# real funding:
#
#                        mean     median   win   hold
#   SMA5  / 10d  (was)  +2.416%  +2.377%   74%   3.1d
#   SMA20 / 20d  (now)  +3.097%  +4.769%   75%   9.8d
#
# The improvement is real and holds up; the +2.763% -> +4.910% shown before
# was that short window, not the full history.
#
# Controls, all on the full span:
#   · null (random entry, SAME coin, SAME holds)  +0.858% -> edge +2.239%
#   · split by signal date       前半 +1.007% (CI straddles zero), 後半 +4.936%
#   · drop the best 3 coins      +2.749%, still clear of zero; 23 of 34 positive
#   · 95% CI, day-clustered      [+0.800, +5.038]
#
# AND IT IS AN EXIT RULE, NOT JUST A LONGER HOLD — the control that matters,
# because holding longer captures more drift on its own. Same entries with no
# exit logic at a MATCHED 10-day duration score +2.415% mean but a +0.595%
# MEDIAN at a 52% win rate; the SMA20 exit scores +3.097% / +4.769% / 75%.
# The fixed hold has the carried-by-outliers shape this project rejects, and
# avoiding it is precisely what the exit rule buys.
#
# COST: capital sits ~3x longer. Average concurrent positions is about 2.1, so
# with the live cap of 3-4 slots this rarely binds. Per coin-DAY the old exit
# is more efficient — that would matter if signals were frequent enough to
# always refill a slot. They are not: roughly 44 fires a year across the whole
# universe. The longer hold also triples the funding paid, which is now in the
# cost model above rather than missing from it.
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


def _wilder(closes: list, n: int):
    """(avg_up, avg_down) after the last bar — the state RSI is read from."""
    au = ad = 0.0
    for i in range(1, len(closes)):
        d = float(closes[i]) - float(closes[i - 1])
        up, dn = max(d, 0.0), max(-d, 0.0)
        if i == 1:
            au, ad = up, dn
        else:
            au = (up + (n - 1) * au) / n
            ad = (dn + (n - 1) * ad) / n
    return au, ad


def rsi(closes: list, n: int) -> float:
    """Wilder's RSI on the last bar. At n=2 it is an extension meter."""
    if len(closes) < n + 1:
        return 50.0
    au, ad = _wilder(closes, n)
    return 100.0 - 100.0 / (1.0 + au / (ad if ad else 1e-12))


def trigger(closes: list, n: int = None, rsi_max: float = None,
            trend_len: int = None) -> dict:
    """The band the NEXT daily close must land in for signal() to fire.

    Solved, not searched. Wilder's averages after one more close c are
    linear in c, so "RSI(n) < rsi_max" is one inequality on c, and "close
    above the SMA that now INCLUDES c" is another:

        fire  ⇔  floor < c < fire_below

    `fire_below` — RSI crosses under rsi_max. With k = rsi_max/(100-rsi_max),
        a down close (c < prev):  c < prev - (n-1)(au/k - ad)
        an up close  (c > prev):  c < prev + (n-1)(k·ad - au)
      exactly one of the two applies, by the sign of au/k - ad.
    `floor` — c > (S + c)/L  ⇔  c > S/(L-1), S the last L-1 closes.

    When fire_below <= floor the drop that would trip the RSI also breaks the
    trend, so the coin CANNOT fire on the next close — stated as `reachable`
    rather than shown as a distance nobody can cover.
    """
    n = n or RSI_LEN
    rsi_max = RSI_MAX if rsi_max is None else rsi_max
    trend_len = trend_len or SMA_TREND
    cl = [float(c) for c in closes or []]
    if len(cl) < max(trend_len, n + 1):
        return {}
    prev = cl[-1]
    au, ad = _wilder(cl, n)
    k = rsi_max / (100.0 - rsi_max)
    gap = au / k - ad
    fire_below = prev - (n - 1) * gap if gap > 0 else prev + (n - 1) * (k * ad - au)
    floor = sum(cl[-(trend_len - 1):]) / (trend_len - 1)
    return {"fire_below": fire_below, "floor": floor,
            "reachable": fire_below > floor,
            # the state itself, so a caller holding a LIVE price can read the
            # provisional RSI without re-fetching the bars (live_rsi below)
            "au": au, "ad": ad}


def path(closes: list, max_days: int = 4, max_daily_pct: float = 30.0) -> list:
    """For k = 1..max_days: the smallest EVEN daily drop that fires on day k.

    trigger() answers for the next close only. RSI(2) is path-dependent, so
    two or three ordinary red days can fire a coin that no single day can
    without breaking its trend. Each entry is a SCENARIO — "k closes in a row
    of −x% each" — and is labelled as one on the page; prices do not fall
    evenly. RSI falls monotonically as x grows, so x is found by bisection;
    the trend check is then applied at that x, and a k whose slide breaks the
    200-day average is left out rather than shown as a distance.
    """
    cl = [float(c) for c in closes or []]
    if len(cl) < SMA_TREND + 1:
        return []

    def slide(k, x):
        sim = list(cl)
        for _ in range(k):
            sim.append(sim[-1] * (1 - x / 100.0))
        return sim

    out = []
    for k in range(1, max_days + 1):
        if rsi(slide(k, max_daily_pct), RSI_LEN) >= RSI_MAX:
            continue
        lo, hi = 0.0, max_daily_pct
        if rsi(slide(k, lo), RSI_LEN) < RSI_MAX:
            hi = 0.0
        for _ in range(40):
            if hi - lo < 1e-4:
                break
            mid = (lo + hi) / 2
            if rsi(slide(k, mid), RSI_LEN) < RSI_MAX:
                hi = mid
            else:
                lo = mid
        sim = slide(k, hi)
        if sim[-1] <= sma(sim, SMA_TREND):
            continue
        # Rounded UP: the printed drop must itself fire. round() could print
        # −3.11% for a slide that needs −3.1134%, and that slide does not fire.
        out.append({"days": k, "daily_pct": -math.ceil(hi * 100 - 1e-9) / 100,
                    "total_pct": round((sim[-1] / cl[-1] - 1) * 100.0, 2)})
    return out


def live_rsi(prev: float, au: float, ad: float, px: float, n: int = None) -> float:
    """RSI(n) if the day closed at `px` right now — one more Wilder step."""
    n = n or RSI_LEN
    d = float(px) - float(prev)
    au2 = (max(d, 0.0) + (n - 1) * au) / n
    ad2 = (max(-d, 0.0) + (n - 1) * ad) / n
    return 100.0 - 100.0 / (1.0 + au2 / (ad2 if ad2 else 1e-12))


def vol(closes: list, days: int = 20):
    """Standard deviation of daily % returns over `days` — the coin's OWN
    yardstick, so "needs −4%" on BTC and on a meme coin read differently."""
    cl = [float(c) for c in closes or []][-(days + 1):]
    if len(cl) < days + 1:
        return None
    rets = [(cl[i] / cl[i - 1] - 1) * 100.0 for i in range(1, len(cl))]
    m = sum(rets) / len(rets)
    return (sum((x - m) ** 2 for x in rets) / (len(rets) - 1)) ** 0.5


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
        # A HELD coin exits on the first close above SMA_EXIT — and that SMA
        # includes the close, so the level is S/(L-1), same algebra as floor.
        "exit_above": (round(sum(closes[-(SMA_EXIT - 1):]) / (SMA_EXIT - 1), 8)
                       if len(closes) >= SMA_EXIT else None),
        "path": path(closes),
        "vol20": (round(vol(closes), 3) if vol(closes) is not None else None),
        # where the NEXT close must land to fire — see trigger()
        **{k: (round(v, 8) if isinstance(v, float) else v)
           for k, v in trigger(closes).items()},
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
