"""
📦 Supply / demand zones + 多空訊號 — a mirror of the owner's TradingView
indicator, `pine/indicators/反應式支撐壓力區_多空訊號.pine`.

MIRROR, not an interpretation. The first version of this file said so itself:
"THE RULES HERE WERE READ OFF A PICTURE, not from a specification." Reading a
picture produced a detector that shared the indicator's name and almost none
of its rules — 15-bar pivots became 3-bar, ATR-sized boxes became percentage
ones, the volume-weighted anchor was a plain mean, zones never flipped role,
strength was never scored, and the bounce fired on a close INSIDE the zone
where the indicator fires on a close back OUTSIDE it. Same word on the card,
different machine underneath. That is the drift strategy2_meter was caught in
too, and the cure is the same: the .pine is the specification, and a parity
test reads it directly so the two cannot separate again.

  ZONE      born at a confirmed swing point (15 bars each side), sized by
            0.50 × ATR50 at BIRTH. A later swing within 1.00 × ATR50 MERGES
            into it and re-anchors the zone to the volume-weighted average of
            its swings, so the level settles where trade actually happened.
  ROLE      flips with price: support while price is above the anchor,
            resistance while below. A level is not a supply zone forever
            because it started as a high.
  STRENGTH  2 per merged swing + 1 per test held. Only zones at or above
            `SIG_MIN_STR` may signal, so a brand-new level (strength 2) has to
            earn its way in.
  RETIRE    2 clean breaks (spent) or 600 bars untouched (stale); only the
            strongest 6 survive.
  BOUNCE    the bar pierces a strong zone and closes back on the side it came
            from — the level HELD.
  BREAK     the close crosses the anchor and clears the far edge entirely.
  FILTERS   EMA200 direction (bounces only), candle direction, volume (off by
            default) and a 10-bar cooldown, matching the indicator's defaults.

WHAT THIS FILE ADDS, and the indicator does not have: the 5m confirmation, the
stop/target plan, and the trend-slope context. Those are the trading layer.
The zone engine above them is the indicator.

WHAT IT CANNOT MATCH: a chart has years of history and a sweep fetches a fixed
window, so a zone born before the window does not exist here. With the current
750-bar fetch that is ~7.8 days on 15m — longer than the 600-bar decay, so
staleness behaves, but a very old level visible on the chart will be missing.

Anti-lookahead is unchanged: a pivot at bar i is invisible until i+SR_LEN, and
every read takes `at` so a replay cannot see bars that had not printed.
"""
import os

import breakout_flip as B

# ── the indicator's own settings ─────────────────────────────────────────────
# EVERY default below is the .pine's input default, and tests/test_zones.py
# parses the .pine and asserts they still match. strategy2_meter drifted from
# its .pine by hand-carrying weights; nothing is hand-carried here.
PINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "pine", "indicators", "反應式支撐壓力區_多空訊號.pine")

SR_LEN = int(os.getenv("ZONE_SR_LEN", "15"))                # 擺動點確認長度
SR_HEIGHT_MULT = float(os.getenv("ZONE_SR_HEIGHT_MULT", "0.5"))    # × ATR50
SR_MERGE_MULT = float(os.getenv("ZONE_SR_MERGE_MULT", "1.0"))      # × ATR50
SR_MAX_ZONES = int(os.getenv("ZONE_SR_MAX_ZONES", "6"))
SR_DECAY_BARS = int(os.getenv("ZONE_SR_DECAY_BARS", "600"))
SR_MAX_BREAKS = int(os.getenv("ZONE_SR_MAX_BREAKS", "2"))
SIG_MIN_STR = int(os.getenv("ZONE_SIG_MIN_STR", "4"))       # 最低區域強度
SIG_COOLDOWN = int(os.getenv("ZONE_SIG_COOLDOWN", "10"))    # bars, not seconds


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# The indicator ships these ON. The old file left trend agreement OFF and
# recorded it instead, on the grounds that gating before the book had anything
# in it would leave nothing to compare — a good argument about an unmirrored
# detector, and not the question any more. Parity is the requirement, and the
# with-trend half was the better one anyway (+0.175R vs -0.032R over 3,653
# replayed entries), so the gate moves the same way the measurement pointed.
USE_TREND = _flag("ZONE_USE_TREND", True)      # EMA200, bounces only
USE_CANDLE = _flag("ZONE_USE_CANDLE", True)    # 多 needs a green bar
USE_VOLUME = _flag("ZONE_USE_VOLUME", False)   # off in the indicator too

# Series lengths. Not inputs in the .pine — hardcoded there, hardcoded here.
ATR_LEN = 50
EMA_TREND = 200
VOL_SMA_LEN = 20

# Enough bars for EMA200 to exist plus a pivot window either side of it. Below
# this the trend filter has no value and every signal would be declined for a
# reason that is about warm-up rather than about the market — the shape that
# once cost three days of silent zero signals.
MIN_CANDLES = EMA_TREND + SR_LEN * 2 + 30

# Pivot settings for the TREND SLOPE only (context on the card, not the zone
# engine). The zone engine uses SR_LEN, which is the indicator's.
PIVOT_LEFT = int(os.getenv("ZONE_PIVOT_LEFT", str(B.PIVOT_LEFT)))
PIVOT_RIGHT = int(os.getenv("ZONE_PIVOT_RIGHT", str(B.PIVOT_RIGHT)))
# Bars back the trend line is fitted over.
TREND_BARS = int(os.getenv("ZONE_TREND_BARS", "120"))


def _pivot_lows(lows: list, known_by=None) -> list:
    """Swing lows via the SAME comparison as swing_highs, on negated lows.
    The sign comes back before anything divides by a price."""
    return [(i, -v) for i, v in
            B.swing_highs([-x for x in lows], PIVOT_LEFT, PIVOT_RIGHT, known_by=known_by)]


# ── Pine series primitives ───────────────────────────────────────────────────
# Written to match TradingView's, not the textbook. ta.rma and ta.ema both SEED
# with an SMA of the first `length` values; seeding with the first value
# instead shifts every level a little, forever — small enough to look like
# rounding and large enough to move a zone edge.
def _sma(vals: list, n: int) -> list:
    """None until there are n values, then the rolling mean. Index i is bar i."""
    out, run = [None] * len(vals), 0.0
    for i, v in enumerate(vals):
        run += v
        if i >= n:
            run -= vals[i - n]
        if i >= n - 1:
            out[i] = run / n
    return out


def _rma(vals: list, n: int) -> list:
    """ta.rma — Wilder's smoothing, seeded with the SMA of the first n."""
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    out[n - 1] = sum(vals[:n]) / n
    for i in range(n, len(vals)):
        out[i] = (out[i - 1] * (n - 1) + vals[i]) / n
    return out


def _ema(vals: list, n: int) -> list:
    """ta.ema — seeded with the SMA of the first n, alpha = 2/(n+1)."""
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    out[n - 1] = sum(vals[:n]) / n
    a = 2.0 / (n + 1)
    for i in range(n, len(vals)):
        out[i] = a * vals[i] + (1 - a) * out[i - 1]
    return out


def _atr(ohlcv: list, n: int = ATR_LEN) -> list:
    """ta.atr(n) = rma(ta.tr, n). The first bar's true range is high-low —
    there is no previous close to gap from."""
    tr = []
    for i, c in enumerate(ohlcv):
        hi, lo = float(c[2]), float(c[3])
        if i == 0:
            tr.append(hi - lo)
        else:
            pc = float(ohlcv[i - 1][4])
            tr.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
    return _rma(tr, n)


def _pivots(vals: list, length: int, want_high: bool) -> dict:
    """{confirming_bar: pivot_index} for ta.pivothigh/pivotlow(length, length).

    Keyed on the CONFIRMING bar, because that is the bar the indicator acts on:
    a pivot at p is not knowable until p+length.

    Ties break the way breakout_flip.swing_highs breaks them — >= to the left,
    > to the right — so the two detectors in this repo cannot disagree about
    what a swing point is. It is the one place an exact tie could read
    differently from TradingView, and on real prices a 15-bar window ties
    essentially never.
    """
    out, n = {}, len(vals)
    for p in range(length, n - length):
        v = vals[p]
        if want_high:
            ok = (all(v >= vals[j] for j in range(p - length, p))
                  and all(v > vals[j] for j in range(p + 1, p + length + 1)))
        else:
            ok = (all(v <= vals[j] for j in range(p - length, p))
                  and all(v < vals[j] for j in range(p + 1, p + length + 1)))
        if ok:
            out[p + length] = p
    return out


# ── the zone engine ──────────────────────────────────────────────────────────
def strength(z: dict) -> int:
    """f_srStrength — a merged swing is worth 2, a test the zone held is worth
    1. A newborn zone is 2, so the default gate of 4 means "verified once"."""
    return z["pivots"] * 2 + z["touches"]


def _retire_weakest(zs: list) -> None:
    """f_srRetireWeakest. Called BEFORE the push, so the list tops out AT
    SR_MAX_ZONES rather than one above it."""
    if len(zs) >= SR_MAX_ZONES:
        zs.pop(min(range(len(zs)), key=lambda i: strength(zs[i])))


def _absorb(zs: list, price: float, vol: float, atr: float, bar: int) -> bool:
    """f_srAbsorb. The anchor re-weights by VOLUME, so the level settles where
    trade actually happened rather than at the midpoint of its swings."""
    for z in zs:
        if abs(price - z["anchor"]) <= SR_MERGE_MULT * atr:
            z["anchor"] = ((z["anchor"] * z["vol_sum"] + price * vol)
                           / (z["vol_sum"] + vol))
            z["vol_sum"] += vol
            z["pivots"] += 1
            z["last_active"] = bar
            return True
    return False


def _spawn(zs: list, price: float, vol: float, atr: float, bar: int) -> None:
    """f_srSpawn. half_h is fixed at BIRTH: the box keeps the thickness of the
    volatility it was born in even as its anchor drifts, which is what the
    indicator draws."""
    _retire_weakest(zs)
    zs.append({"anchor": price, "half_h": SR_HEIGHT_MULT * atr / 2.0,
               "vol_sum": vol, "pivots": 1, "touches": 0, "breaks": 0,
               "last_active": bar, "born": bar})


def _passes(f: dict, i: int, closes, opens, vols, ema200, vol_sma,
            last_sig_bar) -> bool:
    """The global filters, with the indicator's defaults.

    The trend filter applies to a BOUNCE only. That is not a simplification —
    `breakUpSig` in the .pine carries no useTrend term, on the reasoning that a
    clean break through a strong level is the trend turning rather than a trade
    against it.
    """
    if SIG_COOLDOWN and last_sig_bar is not None \
            and i - last_sig_bar < SIG_COOLDOWN:
        return False
    if USE_VOLUME:
        vs = vol_sma[i]
        if vs is None or vols[i] <= vs:
            return False
    if USE_CANDLE:
        if f["side"] == "long" and not closes[i] > opens[i]:
            return False
        if f["side"] == "short" and not closes[i] < opens[i]:
            return False
    if USE_TREND and f["kind"] == "bounce":
        e = ema200[i]
        # No EMA200 yet is not "the trend agrees". Warm-up declines.
        if e is None:
            return False
        if f["side"] == "long" and not closes[i] > e:
            return False
        if f["side"] == "short" and not closes[i] < e:
            return False
    return True


def replay(ohlcv: list, upto: int = None, collect: bool = False) -> dict:
    """Walk the bars the way the indicator walks them; report bar `upto`.

    The zone list is STATE, not a snapshot. A zone remembers every swing that
    merged into it, every test it held and every break it took — which is the
    whole of what the indicator scores on, and exactly what the old build()
    could not express, because it re-derived zones from scratch at every bar.

    {zones, events, atr, ema200, vol_sma, close}; `events` is what fired ON
    that bar, after the filters.

    `collect` adds `all_events` — every bar's signals from one pass, for the
    backtest. It exists so the backtest cannot quietly become a second
    implementation of this loop: calling replay() once per bar is O(n²), and
    the cheap way out of that is to rewrite the engine inside the harness,
    which is how a measured number stops describing the live detector.
    """
    n = len(ohlcv)
    end = (n - 1) if upto is None else int(upto)
    blank = {"zones": [], "events": [], "atr": None, "ema200": None,
             "vol_sma": None, "close": None}
    if n == 0 or end < 1 or end >= n:
        return blank

    highs = [float(c[2]) for c in ohlcv]
    lows = [float(c[3]) for c in ohlcv]
    closes = [float(c[4]) for c in ohlcv]
    opens = [float(c[1]) for c in ohlcv]
    vols = [float(c[5]) for c in ohlcv]
    atr = _atr(ohlcv, ATR_LEN)
    ema200 = _ema(closes, EMA_TREND)
    vol_sma = _sma(vols, VOL_SMA_LEN)
    ph = _pivots(highs, SR_LEN, True)
    pl = _pivots(lows, SR_LEN, False)

    zs, last_sig_bar, all_events = [], None, []
    for i in range(end + 1):
        a = atr[i]
        if a is None or a <= 0:
            # No ATR is no zone height and no merge distance. The indicator
            # draws nothing here either, and a fallback width would spawn
            # zones out of the warm-up that the chart never had.
            continue

        # Births and merges FIRST, in the indicator's order — a merge on this
        # bar moves the anchor that the test below reads.
        for src, table in ((highs, ph), (lows, pl)):
            p = table.get(i)
            if p is not None:
                _vol = vols[p] or 1.0
                if not _absorb(zs, src[p], _vol, a, i):
                    _spawn(zs, src[p], _vol, a, i)

        fired, zi = [], 0
        while zi < len(zs):
            z = zs[zi]
            s0 = strength(z)              # strength BEFORE this bar's event
            z_top = z["anchor"] + z["half_h"]
            z_bot = z["anchor"] - z["half_h"]
            prev_side = 1 if closes[i - 1] > z["anchor"] else -1
            curr_side = 1 if closes[i] > z["anchor"] else -1
            outside = closes[i] > z_top or closes[i] < z_bot
            role = "support" if curr_side == 1 else "resistance"

            if curr_side != prev_side and outside:
                # Clean break: the close crossed the anchor AND cleared the far
                # edge. A close INSIDE the zone is neither a break nor a test —
                # the level has not resolved yet.
                z["breaks"] += 1
                z["last_active"] = i
                if s0 >= SIG_MIN_STR:
                    fired.append({"kind": "break", "role": role,
                                  "side": "long" if curr_side == 1 else "short",
                                  "strength": s0, "top": z_top, "bottom": z_bot,
                                  "anchor": z["anchor"], "touches": z["touches"],
                                  "pivots": z["pivots"], "breaks": z["breaks"]})
            elif (highs[i] >= z_bot and lows[i] <= z_top
                    and curr_side == prev_side and outside):
                # A test the zone HELD: the bar pierced it and closed back on
                # the side it came from. This is the opposite of what the old
                # code fired on, which was a close INSIDE the zone.
                z["touches"] += 1
                z["last_active"] = i
                if s0 >= SIG_MIN_STR:
                    fired.append({"kind": "bounce", "role": role,
                                  "side": "long" if curr_side == 1 else "short",
                                  "strength": s0, "top": z_top, "bottom": z_bot,
                                  "anchor": z["anchor"], "touches": z["touches"],
                                  "pivots": z["pivots"], "breaks": z["breaks"]})

            if z["breaks"] >= SR_MAX_BREAKS or i - z["last_active"] > SR_DECAY_BARS:
                zs.pop(zi)                # spent or stale — no zi bump
            else:
                zi += 1

        passed = [f for f in fired
                  if _passes(f, i, closes, opens, vols, ema200, vol_sma,
                             last_sig_bar)]
        # Strongest first: when several zones resolve on one bar the indicator
        # draws them all, and a caller taking one wants the best-earned level
        # rather than whichever happens to sit first in the list.
        passed.sort(key=lambda f: -f["strength"])
        if collect and passed:
            all_events.append((i, passed))
        if i == end:
            out = {"zones": zs, "events": passed, "atr": a,
                   "ema200": ema200[i], "vol_sma": vol_sma[i],
                   "close": closes[i]}
            if collect:
                out["all_events"] = all_events
            return out
        if passed:
            # The cooldown has to know about signals we are not returning: one
            # three bars ago still blocks this one.
            last_sig_bar = i
    return {**blank, "all_events": all_events} if collect else blank


def zones_at(ohlcv: list, at: int = None) -> list:
    """The live zone list as of bar `at`, strongest first — what the chart
    would be showing."""
    zs = replay(ohlcv, at)["zones"]
    return sorted(({**z, "strength": strength(z),
                    "top": z["anchor"] + z["half_h"],
                    "bottom": z["anchor"] - z["half_h"]} for z in zs),
                  key=lambda z: -z["strength"])


def signal(ohlcv: list, at: int = None) -> dict:
    """{} unless a signal fired on bar `at`.

    Otherwise {side, kind, role, zone, trend, price, at} — `kind` is 'bounce'
    or 'break', which the indicator distinguishes and the old version of this
    file had no concept of.
    """
    res = replay(ohlcv, at)
    if not res["events"]:
        return {}
    end = (len(ohlcv) - 1) if at is None else int(at)
    f = res["events"][0]
    return {"side": f["side"], "kind": f["kind"], "role": f["role"],
            "strength": f["strength"],
            "zone": {"top": f["top"], "bottom": f["bottom"],
                     "mid": f["anchor"], "touches": f["touches"],
                     "pivots": f["pivots"], "breaks": f["breaks"],
                     "strength": f["strength"]},
            "trend": trend(ohlcv, end), "price": res["close"], "at": end}


def at_zone(ohlcv: list, side: str, at: int = None) -> bool:
    """Is the bar INTERACTING with a strong zone whose role agrees with `side`?

    Deliberately looser than signal(). A 5m bar rarely resolves a level on the
    same close as the 15m one, and demanding that would reject almost
    everything for a reason about candle alignment rather than about the
    market. The confirming timeframe is asked the weaker, honest question: do
    you also think we are at a level that matters?
    """
    if not ohlcv:
        return False
    end = (len(ohlcv) - 1) if at is None else int(at)
    if end < 1 or end >= len(ohlcv):
        return False
    hi, lo = float(ohlcv[end][2]), float(ohlcv[end][3])
    close = float(ohlcv[end][4])
    want = "support" if side == "long" else "resistance"
    for z in zones_at(ohlcv, end):
        if z["strength"] < SIG_MIN_STR:
            continue
        role = "support" if close > z["anchor"] else "resistance"
        if role == want and hi >= z["bottom"] and lo <= z["top"]:
            return True
    return False


def trend(ohlcv: list, at: int = None, bars: int = TREND_BARS) -> dict:
    """Slope through recent swing highs and lows, in % per bar.

    {'res_slope': float|None, 'sup_slope': float|None} — None when there are
    too few pivots to fit a line, which is NOT the same as flat and must not
    be reported as zero.
    """
    if not ohlcv:
        return {"res_slope": None, "sup_slope": None}
    end = (len(ohlcv) - 1) if at is None else int(at)
    start = max(0, end - bars)
    highs = [float(c[2]) for c in ohlcv[:end + 1]]
    lows = [float(c[3]) for c in ohlcv[:end + 1]]
    price = float(ohlcv[end][4]) or 1.0

    def slope(pivots):
        pts = [(i, v) for i, v in pivots if i >= start]
        if len(pts) < 2:
            return None
        (x1, y1), (x2, y2) = pts[0], pts[-1]
        if x2 == x1:
            return None
        return (y2 - y1) / (x2 - x1) / price * 100

    return {"res_slope": slope(B.swing_highs(highs, PIVOT_LEFT, PIVOT_RIGHT, known_by=end)),
            "sup_slope": slope(_pivot_lows(lows, known_by=end))}


# ── the Vegas tunnel ─────────────────────────────────────────────────────────
# The .pine DRAWS this (section ③, EMA 144/169) but never gates on it — so the
# lengths are the indicator's and the rule below is this repo's, which is why
# it sits here and not among the mirrored settings.
TUNNEL_FAST = 144
TUNNEL_SLOW = 169


def tunnel_side(ohlcv: list, at: int = None) -> str:
    """Where the close sits relative to the EMA144/169 band.

    'above' | 'inside' | 'below', or None while the EMAs are still warming up.
    None is not 'below': a reading that does not exist yet must not be filed
    as one that does.
    """
    if not ohlcv:
        return None
    end = (len(ohlcv) - 1) if at is None else int(at)
    if end < 1 or end >= len(ohlcv):
        return None
    closes = [float(c[4]) for c in ohlcv]
    f = _ema(closes, TUNNEL_FAST)[end]
    sl = _ema(closes, TUNNEL_SLOW)[end]
    if f is None or sl is None:
        return None
    hi, lo = max(f, sl), min(f, sl)
    c = closes[end]
    return "above" if c > hi else "below" if c < lo else "inside"


# ── the trading layer ────────────────────────────────────────────────────────
# NOT part of the indicator. The .pine draws a triangle; it says nothing about
# where the stop goes, how big the target is, or how often one symbol may fire.
# These are this repo's, and they are listed apart from the mirrored settings
# above so nobody later "syncs" them to a .pine that never had them.
COOLDOWN_SEC = float(os.getenv("ZONE_COOLDOWN_SEC", str(6 * 3600)))
STOP_BUFFER = float(os.getenv("ZONE_STOP_BUFFER_PCT", "0.15")) / 100
TP_R = float(os.getenv("ZONE_TP_R", "2"))
MIN_STOP_PCT = float(os.getenv("ZONE_MIN_STOP_PCT", "0.5")) / 100
MAX_STOP_PCT = float(os.getenv("ZONE_MAX_STOP_PCT", "6")) / 100


# ── 波段: exits at the NEXT structure, not at a fixed multiple ───────────────
# Asked for 2026-08-24. The live rule puts the stop just past the zone that
# fired and the target a flat 2R away, which is why the median stop is ~1% and
# the cost model eats a third of an R. This reads BOTH exits off the map
# instead: the stop sits under the next support, the target at the next
# resistance, and whatever R:R that produces is what the structure is offering
# rather than a number chosen in advance.
#
# It is DRY-RUN ONLY and scored beside the live bracket on the same trades, so
# the comparison is "would wider structural exits have done better on these
# very signals" rather than a separate strategy with its own entries.
# TWO constants, not one. SWING_MIN_RR is a FILTER — "do not take a setup
# offering less than this" — and SWING_OPEN_RR is the multiple used when there
# is measured blue sky and no level to name. One constant doing both jobs
# meant lowering the filter to measure the distribution also collapsed the
# blue-sky target onto the entry price, which scored 147 trades as instant
# targets at 0R and read as a 0% win rate.
SWING_MIN_RR = float(os.getenv("ZONE_SWING_MIN_RR", "2.0"))
SWING_OPEN_RR = float(os.getenv("ZONE_SWING_OPEN_RR", "2.0"))
SWING_MAX_STOP_PCT = float(os.getenv("ZONE_SWING_MAX_STOP_PCT", "12")) / 100


def swing_plan(entry: float, side: str, zone_list: list) -> dict:
    """Stop under the next support; target the first structure worth reaching.

    {} when the structure does not offer a trade. `target_from` records WHERE
    the target came from and the two are scored apart, because they are
    different claims:

      "resistance"  a real band above, and the FIRST one that clears
                    SWING_MIN_RR rather than the nearest. Aiming at the
                    nearest is what makes this rule fire on nothing — the
                    closest resistance is close by definition, so the R:R it
                    offers is small. A swing aims past it.
      "open"        MEASURED blue sky: no band above at all. There is no level
                    to name, so the target is SWING_MIN_RR of risk and says
                    so. That is a multiple, and it is only allowed because
                    "nothing overhead" is a reading rather than a gap — an
                    ABSENT zone list still returns {}.

    The target is the NEAR edge of the band and the stop the FAR edge of the
    support: price rarely reaches the middle of a band that is turning it.
    """
    if not entry or entry <= 0 or not zone_list:
        return {}
    long_ = side == "long"
    bands = []
    for z in zone_list:
        top = z.get("top", z.get("anchor", 0) + z.get("half_h", 0))
        bot = z.get("bottom", z.get("anchor", 0) - z.get("half_h", 0))
        bands.append((bot, top))
    behind = ([b for b in bands if b[1] < entry] if long_
              else [b for b in bands if b[0] > entry])
    if not behind:
        return {}                       # nothing to lean the stop on
    if long_:
        sup = max(behind, key=lambda b: b[1])
        sl = sup[0] * (1 - STOP_BUFFER)
        risk = entry - sl
    else:
        sup = min(behind, key=lambda b: b[0])
        sl = sup[1] * (1 + STOP_BUFFER)
        risk = sl - entry
    if risk <= 0:
        return {}
    stop_pct = risk / entry
    if stop_pct > SWING_MAX_STOP_PCT:
        return {}

    ahead = sorted([b for b in bands if b[0] > entry], key=lambda b: b[0]) \
        if long_ else sorted([b for b in bands if b[1] < entry],
                             key=lambda b: -b[1])
    tp, src = None, None
    for b in ahead:
        cand = b[0] * (1 - STOP_BUFFER) if long_ else b[1] * (1 + STOP_BUFFER)
        reward = (cand - entry) if long_ else (entry - cand)
        if reward / risk >= SWING_MIN_RR:
            tp, src = cand, "resistance"
            break
    if tp is None:
        if ahead:
            # There IS structure ahead and none of it pays enough. Aiming past
            # it with a multiple would be aiming THROUGH a wall the map says
            # is there.
            return {}
        tp = (entry + SWING_OPEN_RR * risk) if long_ \
            else (entry - SWING_OPEN_RR * risk)
        src = "open"
    reward = (tp - entry) if long_ else (entry - tp)
    return {"entry": entry, "sl": sl, "tp": tp,
            "rr": round(reward / risk, 2),
            "stop_pct": round(stop_pct * 100, 2),
            "target_from": src}


def plan(entry: float, zone: dict, side: str) -> dict:
    """Stop beyond the far side of the zone that produced the signal — the
    same principle as S4: the level IS the stop, so an invalid level means no
    trade rather than an invented stop distance."""
    if not entry or entry <= 0:
        return {}
    sl = zone["top"] * (1 + STOP_BUFFER) if side == "short" \
        else zone["bottom"] * (1 - STOP_BUFFER)
    risk = (sl - entry) if side == "short" else (entry - sl)
    if risk <= 0:
        return {}
    stop_pct = risk / entry
    if not (MIN_STOP_PCT <= stop_pct <= MAX_STOP_PCT):
        return {}
    tp = entry - risk * TP_R if side == "short" else entry + risk * TP_R
    return {"entry": entry, "sl": sl, "tp": tp, "rr": TP_R,
            "stop_pct": round(stop_pct * 100, 2)}


# The confirming timeframe. Not in the .pine — the owner's 賽克斯 setup is read
# on 5m AND 15m, so a 15m entry the 5m does not also place at a level is a
# different thing wearing the same label.
CONFIRM_TF = os.getenv("ZONE_CONFIRM_TF", "5m")
CONFIRM_CANDLES = int(os.getenv("ZONE_CONFIRM_CANDLES", "400"))
# Off by default: the agreement is RECORDED on every signal so the forward
# book can price it, and the board sorts confirmed ones first.
REQUIRE_CONFIRM = os.getenv("ZONE_REQUIRE_CONFIRM", "false").strip().lower() in ("1", "true", "yes")


def consider(sym: str, ohlcv: list, state: dict, now: float,
             fetch_tf=None) -> dict:
    """One symbol, on candles the caller already has. {} unless it fired.

    The FORMING candle is dropped — strategy2_scanner patches a live price onto
    the last row, so a zone entry 'confirmed' on it can un-confirm itself two
    minutes later.
    """
    closed = ohlcv[:-1] if ohlcv else []
    # MIN_CANDLES, not a literal. A threshold raised here and a fetch literal
    # left behind elsewhere is how S2 fired zero signals for three days while
    # looking exactly like a quiet market.
    if len(closed) < MIN_CANDLES:
        return {}
    last = (state.get("last") or {}).get(sym)
    if last and now - last < COOLDOWN_SEC:
        return {}
    sig = signal(closed)
    if not sig:
        return {}
    pl = plan(sig["price"], sig["zone"], sig["side"])
    if not pl:
        return {}
    t = sig["trend"]
    with_trend = (t["res_slope"] is not None and
                  ((t["res_slope"] < 0) if sig["side"] == "short" else (t["res_slope"] > 0)))
    # 5m confirmation, asked ONLY now — after a 15m entry has already passed
    # every free check. Fires a handful of times a sweep instead of 300, which
    # is the same cheapest-gate-first order S4 uses.
    tf5 = "unknown"
    if fetch_tf is not None:
        try:
            rows = fetch_tf(sym, CONFIRM_TF, CONFIRM_CANDLES)
            if rows and len(rows) > 260:
                tf5 = "agree" if at_zone(rows[:-1], sig["side"]) else "no"
        except Exception as exc:  # noqa: BLE001 — confirmation must not cost the signal
            print(f"[zone] {sym} {CONFIRM_TF} check failed: {exc}")
    if REQUIRE_CONFIRM and tf5 != "agree":
        return {}

    state.setdefault("last", {})[sym] = now
    z = sig["zone"]
    return {"symbol": sym, "base": sym.split("/")[0], "side": sig["side"],
            "tf": "15m", "confirm_tf": CONFIRM_TF, "tf5": tf5,
            # 'bounce' (the level held) or 'break' (the close cleared it).
            # The indicator draws these as different shapes and they are
            # different trades; recording which is which is what lets the
            # forward book price them apart instead of averaging them.
            # Where price sits vs the EMA144/169 band. RECORDED on every
            # signal, gated on separately, because measuring it needs it
            # present on the trades the rule would have declined too.
            "tunnel": tunnel_side(closed),
            "signal_kind": sig["kind"], "role": sig["role"],
            "strength": sig["strength"], "anchor": z["mid"],
            "kind": sig["role"], "zone_top": z["top"],
            "zone_bottom": z["bottom"],
            "touches": z["touches"], "with_trend": with_trend,
            "res_slope": t["res_slope"], "sup_slope": t["sup_slope"],
            "price": sig["price"], "ts": int(closed[-1][0]), "plan": pl,
            # flip_outcomes.record() keys the book on these two, and this
            # was a hardcoded False — "there IS resistance above" asserted for
            # 199 live trades on a reading nobody had taken, which filed every
            # zone signal in the ceiling bucket.
            #
            # Measured now, on the same pivot settings and the same window the
            # zone engine walks, so the two cannot disagree about what exists.
            #
            # A short is None, not False. Clear air ABOVE is what a long needs;
            # for a short the analogous question is about air below, and
            # answering the wrong one is how the fabricated value got here.
            **_overhead(closed, sig)}


def _overhead(closed: list, sig: dict) -> dict:
    """{blue_sky, room_pct} for a long; both None for a short."""
    if sig["side"] != "long":
        return {"blue_sky": None, "room_pct": None}
    highs = [float(c[2]) for c in closed]
    room = B.overhead_room(highs, float(sig["price"]), len(closed) - 1,
                           left=PIVOT_LEFT, right=PIVOT_RIGHT, since=0)
    return {"blue_sky": room["blue_sky"], "room_pct": room["room_pct"]}
