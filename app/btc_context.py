"""₿ What BTC was doing when a signal fired.

The forward book's only positive hour was the hour BTC rose 0.61%; the other
five were negative. A book that cannot answer "does this make money when BTC
is NOT going up" cannot tell an edge from beta, and with a few days of data it
will always look like whichever way the market happened to go.

So the hour's BTC move travels with every trade, and the board splits each
rule-set by it.

The series is CACHED TO DISK and refreshed by the scanner. Nothing here
fetches from inside a web request: the /trades page must not wait on an
exchange, and a page that silently fell back to "flat" when the fetch failed
would assert a market condition nobody observed.
"""
import json
import os
import time

STORE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "btc_hourly.json")
SYMBOL = os.getenv("BTC_CONTEXT_SYMBOL", "BTC/USDT:USDT")
HOURS = int(os.getenv("BTC_CONTEXT_HOURS", "720"))     # 30 days
REFRESH_SEC = float(os.getenv("BTC_CONTEXT_REFRESH_SEC", "1800"))

# A quiet hour is not a direction. The band is stated rather than fitted —
# anything inside it is called flat, so a 0.02% drift does not become "BTC
# was falling" and split the book on noise.
FLAT_PCT = float(os.getenv("BTC_CONTEXT_FLAT_PCT", "0.15"))

BUCKETS = ("down", "flat", "up")
LABELS = {"down": ("BTC 下跌", "BTC falling"),
          "flat": ("BTC 沒動", "BTC flat"),
          "up": ("BTC 上漲", "BTC rising")}


def load(path: str = None) -> dict:
    try:
        with open(path or STORE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"hours": {}, "ran_ts": 0}


def save(store: dict, path: str = None) -> None:
    with open(path or STORE_FILE, "w", encoding="utf-8") as f:
        json.dump(store, f)


def is_due(store: dict = None, now_ts: float = None) -> bool:
    """Whether the series is stale enough to refetch.

    ⚠️ A STAMP FROM THE FUTURE IS NOT A REAL ONE. `now_ts - ran_ts` goes
    negative when ran_ts is ahead of the clock, which reads as "refreshed very
    recently" and parks the refresh until real time catches up. That is not
    hypothetical: on 2026-09-21 a one-off call forced past this gate with
    `now_ts=time.time() + 99999`, wrote that fake time here, and the live
    scanner stopped refreshing BTC context for the next 27 hours — silently,
    because a stopped clock and a quiet market look identical from the outside.
    A restored backup or a corrected system clock does the same thing.
    """
    store = load() if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    last = float(store.get("ran_ts") or 0)
    if last > now_ts:
        return True
    return now_ts - last >= REFRESH_SEC


def tick(client=None, now_ts: float = None, store: dict = None) -> dict:
    """Refresh the cached series. Called from the scanner, never from the web."""
    now_ts = now_ts if now_ts is not None else time.time()
    store = load() if store is None else store
    if client is None or not is_due(store, now_ts):
        return {"fetched": 0, "hours": len(store.get("hours") or {})}
    rows = client.call("fetch_ohlcv", SYMBOL, "1h", None, HOURS)
    hours = dict(store.get("hours") or {})
    # THE CLOSE, kept as well as the change. The candle already carries it and
    # it was being discarded — and without it there is no way to answer "what
    # did BTC do between 12:33 and now", which is the question every board
    # quoting a since-I-flagged-it percentage has to answer before its number
    # means anything. A per-hour CHANGE cannot be compounded across a partial
    # hour; a per-hour PRICE can be compared to a live one.
    closes = dict(store.get("closes") or {})
    for c in rows or []:
        o, close = float(c[1]), float(c[4])
        if o > 0:
            # Keyed by the hour it OPENS in, so a trade is matched to the
            # hour it fired IN rather than to the one that had just finished.
            #
            # FLOORED on both sides. Exchange 1h candles do open on the hour,
            # so `int(c[0]) // 1000` happens to work — until a venue, a
            # backfill or a fixture hands over one that does not, and then
            # every lookup silently misses and every trade reads "unknown".
            key = int(c[0]) // 1000 // 3600 * 3600
            hours[str(key)] = round((close / o - 1) * 100, 4)
            # The OPEN, not the close: an anchor at 12:33 sits inside the 12:00
            # candle, and that candle's open is the nearest price that is
            # certainly BEFORE the anchor. Using the close would measure BTC
            # from 13:00 while measuring the coin from 12:33 — two different
            # windows subtracted from each other.
            closes[str(key)] = round(o, 6)
    store["closes"] = _trim(closes, hours)
    store["hours"] = hours
    store["ran_ts"] = now_ts
    save(store)
    return {"fetched": len(rows or []), "hours": len(hours)}


def _trim(closes: dict, hours: dict) -> dict:
    """Keep the price map to the same hours the change map holds.

    Without this the file grows forever: `hours` is naturally bounded by what
    the fetch returns being merged into what is there, and a second map with
    no such bound would quietly become the largest state file on disk.
    """
    return {k: v for k, v in closes.items() if k in hours}


def price_at(ts: float, store: dict = None):
    """BTC's price at the START of the hour containing `ts`. None if absent.

    None, never a fallback to the nearest hour we happen to have: snapping an
    anchor to a different hour silently changes the window being measured, and
    the caller cannot tell that it happened.
    """
    if not ts:
        return None
    store = load() if store is None else store
    return (store.get("closes") or {}).get(str(int(ts) // 3600 * 3600))


def move_since(ts: float, now_px: float, store: dict = None):
    """BTC's % move from the hour containing `ts` to `now_px`. None if unknown.

    This is the benchmark a "since it was flagged" number has to be read
    against. Measured on this project's own follow-through ledger: at +24h the
    watchlist's rows average +2.74% as printed and +1.27% once BTC is taken
    out, with the median falling from +1.80% to -0.03% and the win rate from
    60.3% to 49.9%. Most of what the card was reporting was the market.
    """
    store = load() if store is None else store
    p = price_at(ts, store)
    try:
        if p and now_px and float(p) > 0:
            return (float(now_px) / float(p) - 1.0) * 100.0
    except (TypeError, ValueError):
        pass

    # ── FALLBACK: compound the per-hour CHANGES ────────────────────────────
    # `closes` is new; `hours` has been written for months. A scanner running
    # the older code keeps updating `hours` and cannot write `closes`, so
    # between shipping this and the next restart every anchor fell outside the
    # price map and the benchmark silently rendered as nothing at all — the
    # card was correct (it invented no number) and the feature was invisible.
    #
    # Compounding the hourly moves answers the same question from the series
    # that is definitely current. It is very slightly coarser: it covers whole
    # hours only, so the part of the CURRENT hour that has already elapsed is
    # not in it. For a row anchored hours ago that is a rounding difference;
    # for one anchored minutes ago there is nothing to report yet either way.
    try:
        t0 = int(ts) // 3600 * 3600
    except (TypeError, ValueError):
        return None
    hours = (store.get("hours") or {})
    if not hours:
        return None
    keys = sorted(int(k) for k in hours)
    span = [k for k in keys if k >= t0]
    if not span:
        return None
    mult = 1.0
    for k in span:
        try:
            mult *= (1.0 + float(hours[str(k)]) / 100.0)
        except (TypeError, ValueError, KeyError):
            continue
    return (mult - 1.0) * 100.0


def change_at(ts: float, store: dict = None):
    """BTC's % move over the hour containing `ts`. None when not cached.

    None, never 0.0 — a missing reading written as a neutral default asserts
    that BTC did not move, which is a claim about the market made by its
    absence.
    """
    if not ts:
        return None
    store = load() if store is None else store
    hours = store.get("hours") or {}
    return hours.get(str(int(ts) // 3600 * 3600))


def bucket(pct) -> str:
    """'down' | 'flat' | 'up' | 'unknown'."""
    if pct is None:
        return "unknown"
    if pct <= -FLAT_PCT:
        return "down"
    if pct >= FLAT_PCT:
        return "up"
    return "flat"
