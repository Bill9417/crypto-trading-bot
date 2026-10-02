"""
🐋 Crowd radar — when the market piles massively into one side of a symbol.

whale_tracker follows a handful of curated Hyperliquid addresses; liq_alerts
reports positions that have already been destroyed. Neither answers the
question in between: is the CROWD, right now, building an unusually large
long or short in something?

Open interest answers it. OI counts contracts that exist, so a rise means
positions were OPENED and a fall means they were CLOSED — that part is
measured, not inferred. Pair it with price over the same window and you get
the four standard reads (see `oi_read`).

WHAT "MASSIVE" MEANS HERE
Each symbol is judged against ITS OWN recent behaviour, not a number picked by
hand. One call to Binance's public openInterestHist returns 1000 × 15m bars —
10.4 days — and the current OI change is ranked against every change of the
same duration in that window. Top 2% of its own history = massive. BTC's OI
moving 6% and a mid-cap's moving 6% are not the same event, and a fixed
threshold cannot tell them apart; a percentile can.

FOUR DURATIONS, NOT ONE. 2h, 6h, 12h and 24h, each ranked against its own
history, and the narrowest one that clears wins. A build that arrives over a
day is invisible to a two-hour window at any size — see the SPAN_LADDER note,
which is a bug report with a measurement attached.

A RANK IS NOT A P-VALUE
The windows overlap (2h changes sampled every 15m), so the ~490 samples behind
each percentile are heavily autocorrelated and the effective sample size is far
smaller. That makes "bigger than 98% of recent 2h moves" an honest DESCRIPTION
of the last five days and NOT a claim that this had a 2% probability of
happening. It is a rank. This module never converts it into a probability, and
MIN_OI_PCT exists because on a symbol whose OI barely moves, the 98th
percentile of nothing is still nothing.

WHAT THIS IS NOT
It is not an entry signal, and nothing here has been measured against forward
returns on this system. "Crowded longs get squeezed" is a widely repeated
belief; this repo has measured 48 high-win-rate setups and found 46 of them
losing money, so a belief that sounds right is exactly the kind this project
does not act on. The alert reports POSITIONING and says so. If it ever earns
the right to be a signal, that will be because signal_outcomes scored it, not
because the story is good.

The long/short account ratio is a second, independent view of the same
question — OI says how much was opened, the ratio says who is holding — and it
is only fetched for symbols that already passed the OI gate, so the extra call
is never spent on a symbol that was never going to alert.

Data: Binance public futures-data endpoints. No API key, no account.
"""
import paths
import atomic_io
import json
import os
import time

import requests

import crowd_outcomes
import tg_format as F
import telegram_utils

_DIR = os.path.dirname(__file__)
STATE_FILE = paths.data("crowd_radar_state.json")

BASE = "https://fapi.binance.com"
PERIOD = "15m"
# 500 bars = 5.2 days at 15m. NOT the endpoint's limit — that claim was wrong
# and it mattered. Measured 2026-08-15: limit=1000 is served (1500 returns
# empty), and a startTime/endTime window reaches ~30 days back (45 returns
# empty). So OI history CAN be replayed for about a month, and the belief that
# it could not is why no OI signal here has ever been backtested. Left at 500
# because widening the percentile window changes live alerting and there is
# still no measured outcome to justify a direction — see the
# rank-is-not-a-p-value note above. Raise it deliberately, with a measurement,
# not as a side effect.
# Raised 500 -> 1000 on 2026-09-07, when the span ladder below was added: a
# 24h window over 5.2 days of history has ~5 independent samples behind its
# percentile, which is not a distribution. 1000 bars is 10.4 days.
#
# The cost is BYTES, not requests: same one call per symbol, same weight, but
# 166KB instead of 83KB — measured, about 51MB a sweep across the universe and
# roughly 18GB a day at this cadence. Paid deliberately. Requests and sweep
# latency are the scarce resources this module is tuned around (see the live-OI
# note below), and the alternative that saves bytes — a second call at
# period=1h for the wide windows — spends both of them instead, adding ~47s to
# a sweep that already runs last on a 240s clock.
#
# Dropping to period=1h as the ONLY fetch would be cheaper still and is the
# wrong trade: the 2h window is what catches fast spikes, and at hourly
# resolution its far end is up to an hour stale, which is exactly the lag the
# live-OI call exists to remove.
HIST = 1000

# THE SPAN LADDER, and why one window was not enough.
#
# Reported by the owner 2026-09-07: "my OI is supposed to also catch some big
# short, like APRUSDT". APRUSDT fell 21% in 24 hours while its open interest
# rose 9.4% — a textbook short build — and the board never showed it.
#
# It was not a detection failure in the usual sense. The radar DID fire on it
# once, at 09-06 10:43, on the first 12% leg (+5.0% OI over 2h). Then the price
# fell another 10% and the OI kept climbing, and nothing more was said, because
# no TWO-HOUR slice of that build ever reached 5% again. The build was real and
# it was spread over a day; a 2h window cannot see a day.
#
# MEASURED 2026-09-07 — replayed over 310 swept perps, 1000 x 15m bars each
# (10.4 days), same p98 gate and same 5% floor, one episode per coin per 6h:
#
#     2h only (what shipped)   279 episodes   45/day   short builds  24
#     + 6h                     376            63/day                 33
#     + 12h                    437            76/day                 48
#     + 24h  (this ladder)     536           102/day                 58
#
# and the long-build : short-build ratio falls from 8.6x to 5.4x. It does not
# reach parity and it should not — a dump liquidates longs at the same moment
# it opens shorts, so the NET contract count moves less on the way down than on
# the way up, and a symmetric |OI| gate therefore fires less often on the short
# side no matter how it is windowed. That is the market, not the code. What the
# ladder fixes is the half of it that WAS the code: a build too slow for a 2h
# window was invisible at any size.
#
# Labelled by the NARROWEST window that fired, because a 2h spike also shows up
# in the 24h reading that contains it — taking the widest would report every
# spike as a day-long build. The narrowest that clears its own gate is the
# tightest true statement: this much open interest arrived in this little time.
SPAN_BARS = int(os.getenv("CROWD_SPAN_BARS", "8"))        # 8 × 15m = 2h
SPAN_LADDER = tuple(int(x) for x in os.getenv(
    "CROWD_SPAN_LADDER", "8,24,48,96").split(",") if x.strip())   # 2h 6h 12h 24h


def _span_label(bars: int) -> str:
    m = bars * 15
    return f"{m}m" if m < 60 else f"{m // 60}h"


SPAN_LABELS = tuple((_span_label(n), n) for n in sorted(SPAN_LADDER))

# Top 2% of this symbol's own 2h OI moves. Deliberately not "tuned": there is
# no measured outcome to tune against, so it is set where "unusual" is normally
# drawn and left alone. See the rank-is-not-a-p-value note above.
PCTILE_GATE = float(os.getenv("CROWD_PCTILE", "98"))

# The floor that stops a percentile from firing on noise. On a symbol whose OI
# is flat, the 98th percentile of its 2h changes can be +0.4%, and ranking that
# as "massive" would be true and useless. A guard, not an edge parameter.
MIN_OI_PCT = float(os.getenv("CROWD_MIN_OI_PCT", "5"))

# SMALL CAPS ARE THE POINT (2026-08-12, user request). The first version swept
# 45 majors at a $50M floor, which is where OI anomalies are least interesting:
# a 6% build on BTC is a rounding error on a $10B book. $2M covers 301 of
# Binance's 527 crypto perps and reaches down to the JASMY/MOODENG/LAYER tier.
#
# The floor is not zero, and the reason is structural rather than fussy: on a
# genuinely dead book a single position IS the open interest, so "the crowd is
# piling in" would be describing one trader with a spreadsheet. Below roughly
# $2M/24h that stops being a crowding read and becomes a whale read — which is
# what whale_tracker is for. Every hit carries its OI notional and a size tier
# so a thin-book reading is visible AS one instead of being silently excluded.
MIN_TURNOVER = float(os.getenv("CROWD_MIN_TURNOVER", "2000000"))     # 24h USDT
TOP_N = int(os.getenv("CROWD_TOP_N", "320"))

# Size tiers, by 24h turnover. Purely descriptive — they change nothing about
# detection, they just let a reader tell a $400M book from a $3M one at a
# glance, because the same +20% means very different things on each.
TIERS = ((500e6, "大型"), (50e6, "中型"), (0, "小型"))


def tier_of(turnover: float) -> str:
    for floor, name in TIERS:
        if (turnover or 0) >= floor:
            return name
    return "小型"


# Widening to 301 symbols breaks the alert budget by construction: a 98th
# percentile gate over 301 symbols is ~6 hits EVERY sweep, which at one sweep
# per five minutes is ~72 Telegram messages an hour. The dashboard wants all of
# them (it is a glance, and volume costs nothing there); Telegram wants only the
# ones worth an interruption. So the gates are split — PCTILE_GATE decides what
# is shown, ALERT_PCTILE and MAX_ALERTS_PER_SWEEP decide what is sent.
#
# 99.0 = top 1% of a symbol's own history, and the percentile resolution is
# ~1/300 so anything finer is quantisation noise dressed as precision. Note
# what a percentile gate does across a wide universe: it fires on ~1% of
# symbols per sweep BY CONSTRUCTION, whether or not anything is happening. The
# thing that actually makes quiet markets quiet is MIN_OI_PCT — on a calm day
# most symbols' top-1% moves do not reach 5% and nothing alerts; on a violent
# one many do. Volume scaling with market activity is the intended behaviour,
# and the cap plus the cooldown are what bound it.
ALERT_PCTILE = float(os.getenv("CROWD_ALERT_PCTILE", "99"))
MAX_ALERTS_PER_SWEEP = int(os.getenv("CROWD_MAX_ALERTS", "3"))

# The live-OI call is a second request per symbol, and at 301 symbols that is
# 602 requests a sweep. It is only spent where it could change the answer: a
# symbol whose CLOSED bars already put it near the gate. A build invisible in
# every closed bar and decisive in the live reading would have to go from
# nothing to the full threshold inside one bar; the cost of that rare miss is
# one sweep of latency, against halving the request budget every sweep.
LIVE_NEAR_GATE = float(os.getenv("CROWD_LIVE_NEAR", "0.5"))   # × MIN_OI_PCT
COOLDOWN_SEC = float(os.getenv("CROWD_COOLDOWN_SEC", "7200"))
ESCALATE_MULT = 1.5              # inside cooldown, only a 1.5× bigger move re-alerts
# Every S2 sweep. The sweep is ~5 min, the live-OI call removes the bin lag,
# and Binance publishes no OI WebSocket — so one sweep IS the fastest this can
# be without inventing a stream that does not exist. Set above the sweep
# interval this would silently throttle itself back to a bin's worth of lag.
RUN_EVERY_SEC = float(os.getenv("CROWD_RUN_EVERY_SEC", "240"))
PACE_SEC = float(os.getenv("CROWD_PACE_SEC", "0.15"))
# Raised 60 -> 200 with the span ladder. The board is a FIFO, the ladder more
# than doubles what reaches it, and at 60 rows the APRUSDT short from 23 hours
# earlier had already been pushed off by long builds before it could be read.
KEEP_RECENT = 200
TIMEOUT = 15

# Binance lists ~118 stock/ETF perps alongside the crypto ones, and on the
# first live sweep FIVE of six hits were TSLA, GOOGL, SNDK, SKHY and AAOI.
# They are excluded for a reason specific to this module, on top of the one
# behind config.EXCLUDE_TRADFI_PERPS: a stock perp only trades during market
# hours, so its open interest steps at the open and flatlines all weekend.
# Those steps are calendar mechanics, not a crowd piling in — and because the
# percentile is calibrated on five days that include two dead ones, the
# weekend flatline drags the reference distribution down and makes the Monday
# open rank as extreme every single week.
#
# The test for "is this a stock" lives in market_data and is reused rather than
# re-derived: the raw exchangeInfo rows here ARE the `info` payload that
# is_tradfi_market reads, so the two can never drift apart. The first version
# of this guessed from the ticker string and silently matched nothing.
_tradfi_cache: dict = {"ts": 0.0, "symbols": frozenset()}
_TRADFI_TTL = 6 * 3600


def tradfi_symbols(now: float = None) -> frozenset:
    """Raw Binance symbols that are stock/ETF perps, cached for six hours."""
    from market_data import is_tradfi_market
    now = now if now is not None else time.time()
    if now - _tradfi_cache["ts"] < _TRADFI_TTL and _tradfi_cache["symbols"]:
        return _tradfi_cache["symbols"]
    info = _get("/fapi/v1/exchangeInfo", {})
    syms = frozenset(s["symbol"] for s in (info.get("symbols") or [])
                     if is_tradfi_market({"info": s}))
    _tradfi_cache.update({"ts": now, "symbols": syms})
    return syms


# ── the four reads ───────────────────────────────────────────────────────────
# Same semantics as strategy4's OI_* constants, restated rather than imported:
# strategy4 is a heavy module and this needs four strings.
LONGS_OPENING = "longs_opening"
SHORTS_OPENING = "shorts_opening"
SHORTS_CLOSING = "shorts_closing"
LONGS_CLOSING = "longs_closing"

BUILDING = (LONGS_OPENING, SHORTS_OPENING)

READ_ZH = {
    LONGS_OPENING: "新多單進場",
    SHORTS_OPENING: "新空單進場",
    SHORTS_CLOSING: "空單回補",
    LONGS_CLOSING: "多單平倉",
}
HEAD_ZH = {
    LONGS_OPENING: "🐋 大量做多堆積",
    SHORTS_OPENING: "🐻 大量做空堆積",
    SHORTS_CLOSING: "🔥 空單大量回補",
    LONGS_CLOSING: "🩸 多單大量平倉",
}


def oi_read(oi_pct: float, px_pct: float) -> str:
    """Which of the four things happened.

    OI direction is measured: contracts either came into existence or left it.
    WHICH SIDE opened them is an inference — the convention is that price rising
    while OI rises means buyers were the aggressors — and open interest cannot
    actually name the aggressor, because every contract has a long and a short.
    It is the standard read and it is reported as a read, never as a fact.
    """
    if oi_pct >= 0:
        return LONGS_OPENING if px_pct >= 0 else SHORTS_OPENING
    return SHORTS_CLOSING if px_pct >= 0 else LONGS_CLOSING


# ── pure maths ───────────────────────────────────────────────────────────────
def pct_changes(values: list, span: int) -> list:
    """Every `span`-bar percentage change in the series.

    Overlapping on purpose: stepping by `span` instead would leave 61 samples
    from 5 days and make the top 2% a single observation. The cost is
    autocorrelation, which is why the result is only ever used as a rank.
    """
    out = []
    for i in range(span, len(values)):
        prev = values[i - span]
        if prev:
            out.append((values[i] - prev) / abs(prev) * 100.0)
    return out


def percentile_of(dist: list, value: float) -> float:
    """Where `value` ranks in `dist`, 0-100.

    Ranks by MAGNITUDE, not by signed value. A −20% OI collapse and a +20%
    build are both extreme events for this symbol; ranking signed would put
    every unwind at the bottom of the distribution and the radar would only
    ever see one half of what it exists to catch.
    """
    if not dist:
        return 0.0
    mag = abs(value)
    below = sum(1 for d in dist if abs(d) < mag)
    return below / len(dist) * 100.0


def assess(oi_series: list, px_series: list, span: int = SPAN_BARS,
           pctile_gate: float = PCTILE_GATE,
           min_oi_pct: float = MIN_OI_PCT) -> dict:
    """Rank this symbol's latest `span`-bar OI move against its own history."""
    if len(oi_series) < span + 2 or len(px_series) < span + 2:
        return {"massive": False, "reason": "not enough history"}
    oi_now, oi_then = oi_series[-1], oi_series[-1 - span]
    px_now, px_then = px_series[-1], px_series[-1 - span]
    if not oi_then or not px_then:
        return {"massive": False, "reason": "empty baseline"}

    oi_pct = (oi_now - oi_then) / abs(oi_then) * 100.0
    px_pct = (px_now - px_then) / abs(px_then) * 100.0
    # The current move is excluded from its own reference distribution — left
    # in, an extreme reading partly defines the bar it has to clear.
    dist = pct_changes(oi_series[:-1], span)
    pctile = percentile_of(dist, oi_pct)
    state = oi_read(oi_pct, px_pct)

    # `px` is the price AT DETECTION. Without it the board can say a coin
    # piled on open interest and cannot say how much of the move had already
    # happened by the time you read it — which is the complaint this radar
    # generates most: "OI fires and the price has already flown". A percent
    # change over the window (px_pct) cannot answer that; it needs an absolute
    # anchor to compare a live price against.
    # EVERY LADDER WINDOW, from the series already in hand. The single number
    # above says a pile-up happened; it cannot say whether it is still building
    # or already unwinding, and those are opposite trades. Four windows off the
    # same arrays cost nothing — oi_history() already returns the full series
    # for ONE request, so this is arithmetic, not bandwidth.
    #
    # A window longer than the data is omitted, not zero-filled: a fresh
    # listing genuinely has no 2h read and printing 0.0% would assert its open
    # interest had not moved.
    spans = {}
    for label, n in SPAN_LABELS:
        if len(oi_series) <= n or len(px_series) <= n:
            continue
        o0, p0 = oi_series[-1 - n], px_series[-1 - n]
        if not o0 or not p0:
            continue
        spans[label] = {"oi": round((oi_now - o0) / abs(o0) * 100.0, 2),
                        "px": round((px_now - p0) / abs(p0) * 100.0, 2)}

    out = {"oi_pct": round(oi_pct, 2), "px_pct": round(px_pct, 2),
           "px": px_now, "spans": spans,
           "pctile": round(pctile, 1), "state": state,
           "samples": len(dist), "massive": False, "reason": None}
    if abs(oi_pct) < min_oi_pct:
        out["reason"] = f"below the {min_oi_pct:g}% floor"
    elif pctile < pctile_gate:
        out["reason"] = f"only p{pctile:.0f} of its own history"
    else:
        out["massive"] = True
    return out


def assess_multi(oi_series: list, px_series: list, ladder: tuple = None,
                 pctile_gate: float = PCTILE_GATE,
                 min_oi_pct: float = MIN_OI_PCT) -> dict:
    """The narrowest ladder window that calls this massive — or the 2h read.

    See the SPAN_LADDER note. Every window is judged against ITS OWN history,
    so a 5% move over two hours and a 5% move over a day are each ranked
    against moves of the same duration on the same coin; they are never
    compared to each other.

    When nothing fires, the 2h reading is returned unchanged, so a caller that
    only wants "what is this coin doing right now" gets exactly what it got
    before the ladder existed.
    """
    ladder = SPAN_LADDER if ladder is None else ladder
    base = None
    for span in sorted(ladder):
        a = assess(oi_series, px_series, span=span, pctile_gate=pctile_gate,
                   min_oi_pct=min_oi_pct)
        if base is None:
            base = a
        if a.get("massive"):
            a["span_bars"] = span
            a["span_h"] = span * 15 / 60
            # Which OTHER windows also cleared, so the alert can say whether
            # this is one spike or a build visible at every duration. Cheap:
            # the readings are already in `spans`.
            return a
    base = base if base is not None else assess(oi_series, px_series)
    base["span_bars"] = min(ladder) if ladder else SPAN_BARS
    base["span_h"] = base["span_bars"] * 15 / 60
    return base




# The horizons the card's mini table shows beside the alert span. 2h is what
# fires; the rest say whether the build is a two-hour spike or the tail of a
# day-long climb — the same +7% reads very differently in those two cases.
SPANS_H = (2, 6, 12, 24)


def span_table(oi_series: list, px_series: list, spans_h: tuple = SPANS_H,
               min_oi_pct: float = MIN_OI_PCT) -> list:
    """OI and price change over each horizon, each ranked against the symbol's
    own history of that horizon — [{h, oi, px, pctile, massive}], shortest
    first. A horizon the series cannot cover is left out rather than zeroed."""
    out = []
    for h in spans_h:
        a = assess(oi_series, px_series, span=int(h * 60 / 15), min_oi_pct=min_oi_pct)
        if "oi_pct" not in a:
            continue
        out.append({"h": h, "oi": a["oi_pct"], "px": a["px_pct"],
                    "pctile": a["pctile"], "massive": bool(a["massive"])})
    return out


def _span_fields(row: dict) -> dict:
    """Both span shapes on every row, whichever branch wrote it.

    Two branches built the multi-horizon read independently and both stored
    it as `spans`: a label-keyed map {"2h": {oi, px}} here, a list
    [{h, oi, px, pctile, massive}] there. A stored row of the other shape
    must neither crash a reader nor draw as empty, so each field is filled
    from the other when it is missing. A derived list carries no per-horizon
    rank (`pctile` None) — the map never had one — and says so by omission
    rather than by a zero."""
    sp = row.get("spans")
    if isinstance(sp, list):                                   # the other shape
        row.setdefault("span_rows", sp)
        row["spans"] = {f"{r['h']:g}h": {"oi": r.get("oi"), "px": r.get("px")}
                        for r in sp if r.get("h") is not None}
    elif isinstance(sp, dict) and not row.get("span_rows"):
        rows = []
        for lbl, v in sp.items():
            if lbl.endswith("h"):
                try:
                    rows.append({"h": float(lbl[:-1]), "oi": v.get("oi"),
                                 "px": v.get("px"), "pctile": None, "massive": None})
                except ValueError:
                    continue
        row["span_rows"] = sorted(rows, key=lambda r: r["h"])
    return row


def hottest_span(spans: list):
    """The horizon where this symbol's move is rarest by its own standard —
    the column the card highlights. None when nothing was computed."""
    if not spans:
        return None
    return max(spans, key=lambda r: (r.get("pctile") or 0, abs(r.get("oi") or 0)))["h"]


def ratio_extreme(ratios: list) -> dict:
    """Where the current long/short account ratio sits in its own 5-day range.

    A second, independent view: OI says how much was opened, this says who is
    holding it. They can disagree — OI can build while the ratio stays flat if
    both sides added — and when they do, that is information, not an error.
    """
    if len(ratios) < 20:
        return {}
    cur = ratios[-1]
    hist = ratios[:-1]
    below = sum(1 for r in hist if r < cur)
    return {"ratio": round(cur, 3),
            "ratio_pctile": round(below / len(hist) * 100.0, 1),
            "ratio_n": len(hist)}


# ── network ──────────────────────────────────────────────────────────────────
def _get(path: str, params: dict) -> list:
    r = requests.get(f"{BASE}{path}", params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def universe(top_n: int = TOP_N, min_turnover: float = MIN_TURNOVER) -> list:
    """The most liquid USDT perps, in one call.

    Liquidity is a hard requirement rather than a preference: on a thin book a
    single position IS the open interest, so "the crowd is piling in" would be
    describing one trader.
    """
    rows = _get("/fapi/v1/ticker/24hr", {})
    try:
        skip = tradfi_symbols()
    except Exception as exc:  # noqa: BLE001
        # Fail CLOSED on the crypto side rather than silently sweeping stocks:
        # an unfiltered sweep is the failure this guard exists to prevent.
        raise RuntimeError(f"cannot identify TradFi perps: {exc}") from exc
    out = []
    for r in rows:
        sym = r.get("symbol", "")
        if not sym.endswith("USDT") or sym in skip:
            continue
        try:
            turnover = float(r.get("quoteVolume") or 0)
        except (TypeError, ValueError):
            continue
        if turnover >= min_turnover:
            out.append({"symbol": sym, "turnover": turnover})
    out.sort(key=lambda x: -x["turnover"])
    return out[:top_n]


def oi_history(symbol: str, period: str = PERIOD, limit: int = HIST) -> tuple:
    """(oi_series, implied_price_series).

    sumOpenInterestValue / sumOpenInterest is the notional divided by the coin
    count, which is a price — so ONE call carries both series this needs. The
    implied price tracks the mark closely but is not exactly the close, which
    is fine for a direction over 2h and is only ever used for that.
    """
    rows = _get("/futures/data/openInterestHist",
                {"symbol": symbol, "period": period, "limit": limit})
    oi, px = [], []
    for r in rows:
        try:
            amount = float(r["sumOpenInterest"])
            value = float(r["sumOpenInterestValue"])
        except (KeyError, TypeError, ValueError):
            continue
        if amount > 0:
            oi.append(amount)
            px.append(value / amount)
    return oi, px


def live_oi(symbol: str) -> float:
    """Open interest RIGHT NOW, not at the last 15m bin.

    openInterestHist is binned and can be up to a full period stale, so a build
    that starts at :01 is invisible until :15. This endpoint is the same
    quantity (base-coin open interest) sampled at this instant, which is what
    makes the radar report a pile-up while it is happening instead of after.
    """
    row = _get("/fapi/v1/openInterest", {"symbol": symbol})
    return float(row["openInterest"])


def _worth_a_live_call(bar_read: dict) -> bool:
    """Is this symbol close enough to the gate that a live reading could move
    it across? At 301 symbols the live call is half the request budget, and on
    a symbol whose closed bars sit at +0.4% it cannot change any answer.

    Judged on the LARGEST reading in the ladder, not on the 2h leg alone. A coin
    whose day-long build sits at +4.9% is one bar from firing and its two-hour
    slice is flat — reading only the 2h number would deny the live call to
    exactly the slow builds the ladder was added to catch.
    """
    if bar_read.get("massive"):
        return True          # already over — refresh it so the number is current
    spans = bar_read.get("spans") or {}
    oi_pct = max([abs(bar_read.get("oi_pct") or 0)]
                 + [abs(v.get("oi") or 0) for v in spans.values()])
    return (oi_pct >= MIN_OI_PCT * LIVE_NEAR_GATE
            or (bar_read.get("pctile") or 0) >= PCTILE_GATE - 5)


def with_live(oi_series: list, px_series: list, oi_now: float) -> tuple:
    """Splice the live reading onto the closed bars.

    OI gets the live value. PRICE DELIBERATELY DOES NOT: the price in this
    module is implied from the OI notional, and mixing an implied price with a
    live last-traded price puts a ~0.3% basis error into a comparison whose
    only job is to decide a sign. A 2h price move that reads +0.1% one way and
    −0.2% the other would flip the long/short read on rounding. The bar price
    is at most one period stale, which cannot matter to a direction over two
    hours, so both ends stay on the same basis.

    The window this creates is (span−1) bars plus the age of the last bar —
    105 to 120 minutes for span 8, not exactly 120. That imprecision is worth
    the 15 minutes of latency it removes.
    """
    if not oi_series or not px_series:
        return oi_series, px_series
    return oi_series + [float(oi_now)], px_series + [px_series[-1]]


def klines_after(symbol: str, ts: float, limit: int = 100) -> list:
    """15m candles from the alert onward — 100 bars covers the 24h horizon
    with room for the closing bar. Raw Binance rows, scored by
    crowd_outcomes.score()."""
    return _get("/fapi/v1/klines", {"symbol": symbol, "interval": PERIOD,
                                    "startTime": int(ts * 1000), "limit": limit})


def ls_ratio(symbol: str, period: str = PERIOD, limit: int = HIST) -> list:
    rows = _get("/futures/data/topLongShortPositionRatio",
                {"symbol": symbol, "period": period, "limit": limit})
    out = []
    for r in rows:
        try:
            out.append(float(r["longShortRatio"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


# ── state ────────────────────────────────────────────────────────────────────
def _blank() -> dict:
    return {"last": {}, "recent": [], "ran_ts": 0}


def load(path: str = None) -> dict:
    try:
        with open(path or STATE_FILE, encoding="utf-8") as f:
            d = json.load(f) or {}
    except (OSError, ValueError):
        return _blank()
    for k, v in _blank().items():
        d.setdefault(k, v)
    return d


def save(store: dict, path: str = None) -> None:
    p = path or STATE_FILE
    tmp = atomic_io.tmp_path(p)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f)
    os.replace(tmp, p)


def cool_key(symbol: str, state: str, span_bars: int = None) -> str:
    """The cooldown identity: symbol, direction, and WINDOW.

    The window is part of it because the ladder made the windows different
    questions. A 24h build's +10% and a 2h spike's +6% are not the same
    quantity, so sharing one cooldown would let the wider window's larger
    number suppress a genuine fresh spike as "not 1.5x worse" — and let a
    spike's number silently raise the bar the day-long build has to clear.

    Rows written before the ladder have no span; they keep the old two-part key
    so their cooldowns are still honoured instead of all re-firing at once.
    """
    return (f"{symbol}:{state}" if not span_bars
            else f"{symbol}:{state}:{span_bars}")


def _cooldown_row(store: dict, symbol: str, state: str, span_bars: int) -> dict:
    """The cooldown record, falling back to the pre-ladder two-part key.

    Without the fallback, the sweep that first runs the ladder finds no key it
    recognises for ANY symbol and treats every live cooldown as expired — a
    burst of re-alerts for pile-ups already reported. The old entries age out
    on their own once each symbol has alerted under its new key.
    """
    last = store.get("last") or {}
    return (last.get(cool_key(symbol, state, span_bars))
            or last.get(cool_key(symbol, state)) or {})


def should_alert(store: dict, symbol: str, state: str, oi_pct: float,
                 now: float, cooldown: float = COOLDOWN_SEC,
                 span_bars: int = None) -> bool:
    """Once per symbol+direction+window per cooldown, unless it gets
    materially worse.

    Keyed on the direction too, so a build that flips to an unwind is a new
    event rather than being swallowed by the build's cooldown — the flip is
    usually the more interesting half.
    """
    prev = _cooldown_row(store, symbol, state, span_bars)
    if not prev:
        return True
    if now - (prev.get("ts") or 0) >= cooldown:
        return True
    return abs(oi_pct) >= abs(prev.get("oi_pct") or 0) * ESCALATE_MULT


# ── the alert ────────────────────────────────────────────────────────────────
def _usd(v: float) -> str:
    v = float(v or 0)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(v) >= div:
            return f"${v / div:.1f}{unit}"
    return f"${v:.0f}"


def build_alert(row: dict, record: str = "") -> str:
    row = _span_fields(dict(row))       # either branch's span shape reads the same
    base = row["symbol"][:-4]
    head = HEAD_ZH.get(row["state"], "🐋 未平倉異動")
    rows = [("未平倉", f"{F.pct(row['oi_pct'])}  ({row['span_h']:g}h)"),
            ("價格", F.pct(row["px_pct"])),
            ("判讀", READ_ZH.get(row["state"], "—"))]
    # The rank is the whole basis for the word "massive", so it is shown with
    # the sample it was drawn from rather than asserted as a bare superlative.
    # Kept short: this cell is the widest in the table and every other row is
    # padded to match it.
    rows.append(("罕見度", f"前 {max(0.1, 100 - row['pctile']):.1f}%"
                           f" · n={row['samples']}"))
    # IS IT STILL ARRIVING? Only the windows SHORTER than the one that fired
    # can answer that. Listing the longer ones would be arithmetic dressed as
    # confirmation: a 24h reading contains the 2h spike inside it, so it clears
    # whenever the spike does and says nothing extra.
    #
    # The other way round is real information. A day-long build whose last two
    # hours also clear the floor is still being added to right now; one whose
    # short windows are quiet crept in and has stopped.
    fired = row.get("span_bars") or SPAN_BARS
    faster = [lbl for lbl, n in SPAN_LABELS if n < fired
              and abs((row.get("spans") or {}).get(lbl, {}).get("oi") or 0)
              >= MIN_OI_PCT]
    if fired > min(SPAN_LADDER):
        rows.append(("進行中", "／".join(faster) + " 仍在加速" if faster
                     else "短線已停，是慢慢堆的"))
    # The longer horizons, so the reader can tell a spike from the tail of a
    # day-long climb without opening the chart.
    longer = [r for r in (row.get("span_rows") or []) if r.get("h") != row.get("span_h")]
    if longer:
        rows.append(("OI " + "/".join(f"{r['h']:g}h" for r in longer),
                     " / ".join(F.pct(r["oi"]) for r in longer)))
        rows.append(("價 " + "/".join(f"{r['h']:g}h" for r in longer),
                     " / ".join(F.pct(r["px"]) for r in longer)))
    if row.get("ratio") is not None:
        rows.append(("多空比", f"{row['ratio']:.2f}"
                               f" · 前 {max(0.1, 100 - row['ratio_pctile']):.0f}%"))
    # Size is shown, never used to exclude. On a small book the same +20% can
    # be one trader rather than a crowd, and the honest way to handle that is
    # to put the money on screen and let it be judged — not to drop the symbol
    # and pretend nothing happened there.
    if row.get("notional"):
        rows.append(("未平倉額", f"{_usd(row['notional'])}"
                                 f"{'  · ' + row['tier'] if row.get('tier') else ''}"))
    rows.append(("成交額", f"{_usd(row['turnover'])} / 24h"))

    tail = ("擁擠的多單是反向插針的燃料。" if row["state"] == LONGS_OPENING else
            "擁擠的空單是軋空的燃料。" if row["state"] == SHORTS_OPENING else
            "部位正在被清掉，不是新資金進場。")
    return "\n".join([
        F.headline(head, base),
        F.pre_table(rows),
        # Not boilerplate. Positioning data reads like a trade idea, and this
        # one has never been scored against forward returns here. The second
        # line says what the rank IS, because "前 0.1%" invites being read as a
        # likelihood and it is a ranking against this symbol's own five days.
        f"\n{tail}\n⚠️ 這是「持倉位置」，不是進場訊號 —— "
        f"本系統從未驗證過它能預測方向。\n"
        f"罕見度 = 跟自己過去 10 天的每 {row.get('span_h', 2):g} 小時變化比的排名。"
        # The forward book's own count for this read, once it can carry one.
        # A past-tense tally of what followed, never the odds for this alert.
        + (f"\n{record}" if record else ""),
        F.bybit_line(base),
    ])


# Which reads mean the DOWNSIDE is being built or flushed. Not the inverse of
# BUILDING: shorts piling in and longs being carried out are both bearish, and
# they arrive as opposite signs of OI.
BEARISH = (SHORTS_OPENING, LONGS_CLOSING)


def _pick_alerts(loud: list, cap: int = None) -> list:
    """Which of the qualifying hits actually get sent, cap and all.

    Rank order is by how far past its own history each one is — that part is
    unchanged. What is added is ONE HELD SLOT for the bearish side.

    Measured 2026-09-07: long builds outnumber short builds 5.4 to 1 even with
    the span ladder, because a dump liquidates longs while it opens shorts and
    the net contract count moves less on the way down. Rank alone is a fair
    lottery, and a fair lottery on a 5-to-1 population sends mostly one side —
    which is exactly the report that started this ("my OI is supposed to also
    catch some big short"). So if the top of the list is all bullish and a
    bearish read cleared the SAME p99 bar on the same sweep, it takes the last
    slot instead of the third bullish one.

    Nothing is promoted that did not qualify on its own. An empty short side
    stays empty — the slot is held, never filled with something weaker.
    """
    cap = MAX_ALERTS_PER_SWEEP if cap is None else cap
    top = loud[:cap]
    if cap < 2 or any(r.get("state") in BEARISH for r in top):
        return top
    bear = next((r for r in loud[cap:] if r.get("state") in BEARISH), None)
    return top if bear is None else top[:cap - 1] + [bear]


# ── the scan ─────────────────────────────────────────────────────────────────
def scan(symbols: list = None, now: float = None, store: dict = None,
         send=None) -> dict:
    """One sweep. Returns what it found; sends nothing if `send` is None."""
    now = now if now is not None else time.time()
    store = load() if store is None else store
    try:
        pool = symbols if symbols is not None else universe()
    except Exception as exc:  # noqa: BLE001 — a dead endpoint must not kill the scanner
        return {"error": f"universe: {exc}", "checked": 0, "hits": []}

    hits, checked, errors, live = [], 0, 0, 0
    for item in pool:
        sym = item["symbol"] if isinstance(item, dict) else item
        turnover = item.get("turnover", 0) if isinstance(item, dict) else 0
        try:
            oi, px = oi_history(sym)
        except Exception:  # noqa: BLE001 — one symbol must not stop the sweep
            errors += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        # The live reading is what makes this instant, but it is an extra call
        # that is allowed to fail: falling back to the last closed bar costs
        # freshness, never correctness. Spent only where it could change the
        # answer — see LIVE_NEAR_GATE.
        bar_read = assess_multi(oi, px)
        if _worth_a_live_call(bar_read):
            try:
                oi, px = with_live(oi, px, live_oi(sym))
                live += 1
                time.sleep(PACE_SEC)
            except Exception:  # noqa: BLE001
                pass
        checked += 1
        a = assess_multi(oi, px)
        if not a.get("massive"):
            continue

        # span_h rides along from assess_multi — it is the window that FIRED,
        # not a module constant. Hard-coding it here is what made every alert
        # say "(2h)" regardless of which window had actually cleared.
        # TWO shapes, TWO names. `spans` (from assess_multi) is the label-keyed
        # map the ladder, the alert and the coin page read; `span_rows` is the
        # per-horizon table the /market columns and the OI card's grid read,
        # each horizon ranked against its own history (`pctile`). Both were
        # called `spans` on two branches — see _span_fields().
        span_rows = span_table(oi, px)
        row = {**a, "symbol": sym, "turnover": turnover,
               "tier": tier_of(turnover), "notional": round(oi[-1] * px[-1]),
               "ts": now,
               "span_rows": span_rows, "hot_h": hottest_span(span_rows)}
        # Only now is the second call worth spending.
        try:
            row.update(ratio_extreme(ls_ratio(sym)))
            time.sleep(PACE_SEC)
        except Exception:  # noqa: BLE001 — the ratio is a bonus, not a gate
            pass

        if not should_alert(store, sym, a["state"], a["oi_pct"], now,
                            span_bars=a.get("span_bars")):
            row["suppressed"] = "cooldown"
        hits.append(row)

    # Everything found goes on the board; only the loudest few go to Telegram.
    # Ranked by how far past its own history each one is, then by size, so a
    # major and a micro-cap at the same rank are separated by which has more
    # money behind it rather than by which was scanned first.
    for row in sorted(hits, key=lambda h: (-(h.get("pctile") or 0),
                                           -(h.get("notional") or 0))):
        if row.get("suppressed"):
            continue
        store.setdefault("recent", []).insert(0, row)
        store.setdefault("last", {})[cool_key(
            row["symbol"], row["state"], row.get("span_bars"))] = {
            "ts": now, "oi_pct": row["oi_pct"]}
        # WHAT HAPPENED AFTER WE SAID IT. This module's own docstring says it
        # has never been scored against forward returns; the price and the
        # timestamp were already being stored and simply never read back.
        # Recorded for every row that reaches the BOARD, not only the three
        # that reach Telegram — a card on the dashboard is a claim too, and
        # scoring only the loudest three would grade a different, smaller
        # detector than the one people actually look at.
        try:
            import followthrough
            followthrough.note(
                "oi_radar", row["symbol"], row.get("px"),
                -1 if row.get("state") in BEARISH else 1, ts=now,
                meta={"state": row.get("state"), "oi_pct": row.get("oi_pct"),
                      "pctile": row.get("pctile"), "span_h": row.get("span_h"),
                      "tier": row.get("tier")})
        except Exception as exc:  # noqa: BLE001 — bookkeeping never blocks an alert
            print(f"[crowd] followthrough note failed: {exc}")
        # The tier AS IT WAS when the alert fired — the run so far, the
        # size and rank at that moment — so the book can score ⭐/✦ apart
        # from the rest without re-grading history with hindsight.
        row["quality"] = quality(row, hits=run_length(store["recent"], row["symbol"]), now=now)
        # 📲 a dashboard ⭐ to the phones that want this board (star_push —
        # the same rule the ⭐ row applies, sent with that cut's real record).
        try:
            import star_push
            star_push.offer("oi", row)
        except Exception as exc:  # noqa: BLE001 — a push never costs a signal
            print(f"[star-push] oi: {exc}")
        # Everything the board shows is scored later, so the record is over
        # the same events the reader saw — not a cleaner subset.
        crowd_outcomes.note(store, row)

    sendable = [h for h in hits if not h.get("suppressed")]
    sendable.sort(key=lambda h: (-(h.get("pctile") or 0), -(h.get("notional") or 0)))
    loud = [h for h in sendable if (h.get("pctile") or 0) >= ALERT_PCTILE]
    picked = _pick_alerts(loud)
    for row in loud:
        if row not in picked:
            row["quiet"] = "over the per-sweep alert cap"
    for row in sendable:
        if row not in picked:
            row.setdefault("quiet", f"below p{ALERT_PCTILE:g} alert bar")
    for row in picked:
        if send:
            try:
                send(build_alert(row, crowd_outcomes.record_line(store, row["state"])))
            except Exception as exc:  # noqa: BLE001
                print(f"[crowd] alert failed {row['symbol']}: {exc}")

    store["recent"] = (store.get("recent") or [])[:KEEP_RECENT]
    store["ran_ts"] = now
    # What the sweep covered, kept so the card can say "320 checked" instead
    # of leaving an empty strip to mean either "quiet" or "never ran".
    store["last_scan"] = {"ts": now, "checked": checked, "errors": errors,
                          "live": live, "shown": len(sendable),
                          "alerted": min(len(loud), MAX_ALERTS_PER_SWEEP)}
    # `shown` vs `alerted` are deliberately both reported: a cap that silently
    # dropped findings would read as "nothing else was happening".
    return {"checked": checked, "errors": errors, "hits": hits, "live": live,
            "shown": len(sendable), "alerted": min(len(loud), MAX_ALERTS_PER_SWEEP),
            "held_back": max(0, len(loud) - MAX_ALERTS_PER_SWEEP)}


# 訊號 — the topic the S2 scanner posts its own alerts to, which is where the
# owner actually reads scanner output. It went to 💥 清算 first, on the reasoning
# that positioning belongs next to liquidations; that grouping is tidy and
# wrong, because a feed nobody opens is a feed that does not exist.
#
# Safe in a joinable topic for the same reason liq_alerts is: this message
# carries public market data and no balance, size, leverage or margin. There is
# a test asserting exactly that — see telegram_utils' note on channel defaults,
# which is the mistake this repo has already made once.
# Its own topic since 2026-09-04. It shared 訊號 with S2 signals, flips and
# movers, where an OI build read as one more signal among many — and it is not
# a signal, it is a position change. Falls back to signals if the topic id is
# ever missing, so a bad config loses the topic rather than the alert.
ALERT_CHANNEL = os.getenv("CROWD_CHANNEL", "oi")


def _send(msg: str) -> None:
    telegram_utils.send_message(msg, parse_mode="HTML", channel=ALERT_CHANNEL, kind="crowd")


def tick(now: float = None, force: bool = False) -> dict:
    """Called from the S2 sweep. Self-paces to RUN_EVERY_SEC."""
    now = now if now is not None else time.time()
    store = load()
    if not force and now - (store.get("ran_ts") or 0) < RUN_EVERY_SEC:
        return {"skipped": "not due"}
    result = scan(now=now, store=store, send=_send)
    # Score the pile-ups whose horizons have printed. Its own try: a dead
    # klines endpoint must not cost the sweep that just ran.
    try:
        result["book"] = crowd_outcomes.settle(store, klines_after, now, pace=PACE_SEC)
    except Exception as exc:  # noqa: BLE001
        result["book"] = {"error": str(exc)}
    save(store)
    return result


# ── the read ─────────────────────────────────────────────────────────────────
def dedupe_recent(rows: list) -> list:
    """One row per symbol, newest kept.

    The store appends on every fresh alert, so a coin that keeps building is in
    there many times — live it was AKE×5, EDEN×3, AVNT×3. Rendered raw, the
    dashboard strip becomes one coin repeated with everything else pushed off
    the end, which is exactly what it did.

    Deduped in web_view rather than in the store: the full history is what
    `tally` and any later analysis need, and it is only the DISPLAY that wants
    one row per symbol.
    """
    seen, out = set(), []
    for r in sorted(rows or [], key=lambda x: -(x.get("ts") or 0)):
        sym = r.get("symbol")
        if sym and sym not in seen:
            seen.add(sym)
            out.append(r)
    return out


# How long a symbol must stay quiet before its next alert counts as a NEW
# episode rather than a continuation. The cooldown between alerts is 2h, so a
# coin that keeps building re-fires every couple of hours; without a break
# rule "first alert" would drift back to the first time the coin ever appeared
# and the age on the card would grow into days, which is worse than useless —
# it would say "6 hours ago" about a move that started twenty minutes ago.
EPISODE_GAP_SEC = float(os.getenv("CROWD_EPISODE_GAP_SEC", str(6 * 3600)))


def episodes(rows: list, gap: float = EPISODE_GAP_SEC) -> list:
    """One row per symbol — the NEWEST, carrying its episode's history.

    dedupe_recent() answers "what is the latest read on this coin" and throws
    the rest away. The rest is the part that says whether you are early: when
    the run STARTED, what it cost then, and how many times it has re-fired
    since. Same one-row-per-symbol output, with three fields added:

        first_ts / first_px   the start of this run of alerts
        hits                  how many alerts in it

    Rows without a `px` (written before detection prices were recorded) simply
    carry first_px=None — a missing reading stays missing rather than being
    back-filled with the current price, which would silently claim the move
    started at whatever it costs now and print +0.00% on every old card.
    """
    by_sym: dict = {}
    for r in sorted(rows or [], key=lambda x: -(x.get("ts") or 0)):
        sym = r.get("symbol")
        if not sym:
            continue
        by_sym.setdefault(sym, []).append(r)

    out = []
    for sym, rs in by_sym.items():
        newest = rs[0]
        run = [newest]
        for prev in rs[1:]:
            # rs is newest-first, so a gap between consecutive alerts ends the
            # run — everything older belongs to a previous episode.
            if (run[-1].get("ts") or 0) - (prev.get("ts") or 0) > gap:
                break
            run.append(prev)
        first = run[-1]
        row = dict(newest)
        row["hits"] = len(run)
        row["first_ts"] = first.get("ts")
        # THE ANCHOR IS THE EARLIEST RECORDED PRICE IN THE RUN, not necessarily
        # the price of the earliest alert. Detection prices only started being
        # written on 2026-09-02, so a coin that has been building since before
        # that has alerts with no `px` at the old end of its run — and reading
        # first_px off run[-1] returned None for the whole episode even though a
        # perfectly good anchor sat one row newer. Live, that blanked 警報後 on
        # most of the board while the data to fill it was already there.
        #
        # first_px_ts travels WITH it. An anchor price and the time it was taken
        # describe one moment and must not be reported as two: without this the
        # card would measure "警報後" from a price captured hours after the
        # timestamp printed beside it.
        px_row = next((r for r in reversed(run) if r.get("px") is not None), None)
        row["first_px"] = px_row.get("px") if px_row else None
        row["first_px_ts"] = px_row.get("ts") if px_row else None
        out.append(_span_fields(row))
    return sorted(out, key=lambda r: -(r.get("ts") or 0))


def balanced(rows: list, limit: int, bear_share: float = 1 / 3) -> list:
    """The newest `limit` rows, with slots held for the bearish side.

    A plain newest-first cut is what hid the thing this was reported for. The
    board is a FIFO; long builds outnumber short ones 5.4 to 1; so a short
    build is pushed off the visible end by long builds within hours, and the
    reader concludes the radar does not see shorts. It saw them — they scrolled
    away.

    Holding a THIRD of the slots is a display decision and it is deliberately
    not a claim about the market: the true counts travel beside it in the view
    (`bull_n` / `bear_n`) so the panel can say what the real split is instead
    of letting a balanced-looking strip imply parity. Held, not filled — when
    fewer bearish rows exist than the reservation, the rest go back to the
    bullish side rather than leaving the board short.

    Recency order is restored at the end, so the strip still reads newest-first.
    """
    rows = rows or []
    bear = [r for r in rows if r.get("state") in BEARISH]
    bull = [r for r in rows if r.get("state") not in BEARISH]
    n_bear = min(len(bear), max(1, int(limit * bear_share)))
    keep = bear[:n_bear] + bull[:limit - n_bear]
    if len(keep) < limit:                    # one side ran out — refill the gap
        # Identity, not equality. Two rows for the same coin at the same rank
        # compare equal as dicts, and `not in` would silently drop the second.
        taken = {id(r) for r in keep}
        keep += [r for r in rows if id(r) not in taken][:limit - len(keep)]
    order = {id(r): i for i, r in enumerate(rows)}
    return sorted(keep, key=lambda r: order.get(id(r), 1e9))


# A pile-up from three days ago is history, not a reading. The store keeps
# it (the book scores it), the strip stops showing it.
SHOW_MAX_AGE_H = float(os.getenv("CROWD_SHOW_MAX_AGE_H", "48"))

# ── 🏅 QUALITY — which pile-ups to read first ────────────────────────────
# Owner, 2026-09-28: 「there are so many coin but i wanna if it is a high
# quality one then it should be special … like high confidence」. A 98th-
# percentile gate over ~320 symbols fires on ~1% of them every sweep BY
# CONSTRUCTION, so an ordinary day puts ~50 coins on the board. The tier is
# three facts a reader can check on the tile:
#
#   rare        top 0.5% of the coin's OWN history (the board's gate is 2%)
#   big         ≥ $10M of open interest — below it one account can BE the crowd
#   persistent  the radar fired on it again in a later sweep. Independent in
#               TIME, which counting horizons is not: a 24h window contains the
#               2h spike, so "four windows agree" is one event seen four times.
#
# ⭐ top = all three, ✦ good = two, and both need the latest alert inside
# QUALITY_FRESH_H. None of the three was chosen because it predicts price —
# nothing on this board has been shown to. So the tier is stamped on the row
# AT ALERT TIME and carried into crowd_outcomes, which scores each tier on its
# own: the tile says 高品質 (the facts) and never 高信心 (a claim) until that
# record exists. Measured on the live board 2026-09-28: 2 top, 12 good, 46
# neither, out of 60.
QUALITY_RARE_PCTILE = float(os.getenv("CROWD_Q_RARE", "99.5"))
QUALITY_MIN_NOTIONAL = float(os.getenv("CROWD_Q_NOTIONAL", "10000000"))
QUALITY_MIN_HITS = int(os.getenv("CROWD_Q_HITS", "2"))
QUALITY_FRESH_H = float(os.getenv("CROWD_Q_FRESH_H", "6"))


def quality(row: dict, hits: int = None, now: float = None) -> dict:
    """{"tier": "top" | "good" | None, "rare", "big", "persistent", "fresh"}.

    Each flag is a fact about the row, and None when the reading behind it is
    missing — a coin whose notional was never recorded is unmeasured, not
    small, and must not be graded as if it were."""
    pct, notional = row.get("pctile"), row.get("notional")
    hits = row.get("hits") if hits is None else hits
    ts = row.get("ts")
    flags = {
        "rare": None if pct is None else pct >= QUALITY_RARE_PCTILE,
        "big": None if notional is None else notional >= QUALITY_MIN_NOTIONAL,
        "persistent": None if hits is None else hits >= QUALITY_MIN_HITS,
        "fresh": None if not ts or now is None else (now - ts) <= QUALITY_FRESH_H * 3600,
    }
    met = sum(1 for k in ("rare", "big", "persistent") if flags[k])
    tier = None
    if flags["fresh"]:
        tier = "top" if met == 3 else ("good" if met == 2 else None)
    return {"tier": tier, **flags}


def run_length(rows: list, symbol: str, gap: float = None) -> int:
    """How many alerts are in `symbol`'s current run — the chaining
    episodes() uses, for one symbol, at alert time."""
    gap = EPISODE_GAP_SEC if gap is None else gap
    ts = sorted((r.get("ts") or 0 for r in rows or [] if r.get("symbol") == symbol),
                reverse=True)
    if not ts:
        return 0
    n = 1
    for newer, older in zip(ts, ts[1:], strict=False):   # pairs, one shorter by design
        if newer - older > gap:
            break
        n += 1
    return n


def web_view(store: dict = None, limit: int = None, now: float = None) -> dict:
    """Every episode by default, newest first.

    ⚠️ `limit` used to default to 20 and the board showed 14 of 34 builds on
    one side and 6 of 26 on the other — the rest were not hidden, they were
    never sent, so "show all" had nothing to show and the /market table was
    a third of the data with no way to reach the rest. Owner: 「in the OI i
    wanna have a whole complete data if it possible」.

    The cap it replaced existed for a display problem — a single FIFO strip
    where long builds crowd out short ones — and that problem is now solved by
    splitting the board by side and capping what is VISIBLE in the browser,
    where the hidden rows are still in the DOM for the "show all" tile.
    `balanced()` stays for any caller that still passes a limit, because it is
    the right answer to that question when a limit is genuinely needed.

    Cost measured before changing it: 12.1 KB for 20 rows, 26.3 KB for all 44,
    on a board that polls every 180 s and is served gzipped.
    """
    store = load() if store is None else store
    now = time.time() if now is None else now
    # The age limit applies to each coin's LATEST alert, after the episodes
    # are built — filtering first would cut an ongoing build's history and
    # move its "first alert" to whatever survived the cut.
    eps = [r for r in episodes(store.get("recent"))
           if now - (r.get("ts") or 0) <= SHOW_MAX_AGE_H * 3600]
    for r in eps:
        # As it stands NOW (the run so far, the latest alert's age) — the
        # stamp inside the row is the at-alert tier the book scores.
        r["quality"] = quality(r, now=now)
    bear_n = sum(1 for r in eps if r.get("state") in BEARISH)
    return {
        "recent": eps if limit is None else balanced(eps, limit),
        "total_n": len(eps),
        "bear_n": bear_n,
        "bull_n": len(eps) - bear_n,
        "ran_ts": store.get("ran_ts") or 0,
        "last_scan": store.get("last_scan") or {},
        "book": crowd_outcomes.summary(store),
        "show_max_age_h": SHOW_MAX_AGE_H,
        "span_h": SPAN_BARS * 15 / 60,
        "span_label": "/".join(lbl for lbl, _ in SPAN_LABELS),
        "pctile_gate": PCTILE_GATE,
        "min_oi_pct": MIN_OI_PCT,
        "read_zh": READ_ZH,
        "head_zh": HEAD_ZH,
        "spans_h": list(SPANS_H),
        # The rule, from here and nowhere else: the tile prints these numbers
        # rather than carrying its own copy of the thresholds.
        "quality_rule": {"rare_pctile": QUALITY_RARE_PCTILE,
                         "min_notional": QUALITY_MIN_NOTIONAL,
                         "min_hits": QUALITY_MIN_HITS,
                         "fresh_h": QUALITY_FRESH_H},
    }


if __name__ == "__main__":
    import sys
    out = tick(force="--force" in sys.argv)
    print(json.dumps({k: v for k, v in out.items() if k != "hits"}, indent=1))
    for h in out.get("hits", []):
        print(f"  {h['symbol']:14s} OI {h['oi_pct']:+7.2f}%  px {h['px_pct']:+6.2f}%  "
              f"p{h['pctile']:.0f}  {h['state']}"
              f"{'  [' + h['suppressed'] + ']' if h.get('suppressed') else ''}")
