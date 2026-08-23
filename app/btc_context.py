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
    store = load() if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    return now_ts - float(store.get("ran_ts") or 0) >= REFRESH_SEC


def tick(client=None, now_ts: float = None, store: dict = None) -> dict:
    """Refresh the cached series. Called from the scanner, never from the web."""
    now_ts = now_ts if now_ts is not None else time.time()
    store = load() if store is None else store
    if client is None or not is_due(store, now_ts):
        return {"fetched": 0, "hours": len(store.get("hours") or {})}
    rows = client.call("fetch_ohlcv", SYMBOL, "1h", None, HOURS)
    hours = dict(store.get("hours") or {})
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
    store["hours"] = hours
    store["ran_ts"] = now_ts
    save(store)
    return {"fetched": len(rows or []), "hours": len(hours)}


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
