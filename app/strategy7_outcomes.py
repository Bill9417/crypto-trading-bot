"""
📓 S7 大幣波段 track record — percent per trade, the unit the claim is in.

MEDIAN MATTERS MORE HERE THAN ANYWHERE ELSE in this project, and it is why
this rule was picked: its median trade is +2.395%, not negative like almost
everything else measured. A book that reported only the mean could not tell
the two apart, and they are completely different things to hold.

The card says +0.413% a trade over a ~3 day hold, so that is what is recorded.
Borrowing the R machinery would mean inventing a stop this rule does not have,
and the live book would answer a question the card never asked.

MEDIAN BESIDE THE MEAN, always. This rule wins 67% of the time with small
wins and occasional larger losses, so the two disagree in character and either
alone tells half the story.
"""
import json
import os
import statistics
import time

import strategy7 as S7
import trade_costs as TC

STORE_FILE = os.path.join(os.path.dirname(__file__), "s7_outcomes.json")
# Bybit stock-perp maker is 0.010%; a maker round trip plus modest slippage is
# what the cost study said the rule needs to survive. Imported from the shared
# module where possible so the card, the book and the measurement cannot drift.
# Bybit crypto-perp maker round trip. The rule survives taker too
# (+2.090% vs +2.320%), so this is not load-bearing the way S6's is.
COST_PCT = float(os.getenv("S7_COST_PCT", "0.08"))
# How often the paper book may re-price itself. See tick().
SETTLE_EVERY_SEC = float(os.getenv("S7_SETTLE_EVERY_SEC", "3600"))
MAX_SETTLE_PER_TICK = int(os.getenv("S7_MAX_SETTLE", "40"))


def load(path: str = None) -> dict:
    try:
        with open(path or STORE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        d.setdefault("rows", [])
        return d
    except Exception:  # noqa: BLE001
        return {"rows": [], "since": None}


def save(store: dict, path: str = None) -> None:
    p = path or STORE_FILE
    tmp = f"{p}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f)
    os.replace(tmp, p)


def key_of(sig: dict, ticker: str) -> str:
    """s7|, not s6| — this was a copy-paste from S6 and it is a real hazard,
    not a cosmetic one. The shared settler skips rows whose key belongs to a
    LIVE executor (paper_settle skip_keys); S6 and S7 emitting the same key for
    the same ticker on the same bar would make one book skip a row the other
    owns. Safe to change: the S7 book had no rows when this was found."""
    return f"s7|{ticker}|{int(sig.get('ts') or 0)}"


def note(sig: dict, ticker: str, store: dict = None, now_ts: float = None,
         path: str = None) -> bool:
    store = load(path) if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    if not sig.get("close") or not sig.get("ts"):
        return False
    k = key_of(sig, ticker)
    if any(r.get("key") == k for r in store["rows"]):
        return False
    store["rows"].append({
        "key": k, "ticker": ticker, "side": "long",
        "signal_close": float(sig["close"]), "rsi": sig.get("rsi"),
        "above_pct": sig.get("above_pct"),
        "bar_ts": int(sig["ts"]), "fired_ts": now_ts,
        # Filled in when the trade actually opens — the rule enters at the
        # NEXT session's close, so the signal price is not the entry price and
        # storing one as the other would flatter every trade by a day's move.
        "entry": None, "entry_ts": None,
        "exit_price": None, "exit_ts": None, "held_days": None,
        "exit_reason": None, "gross_pct": None, "net_pct": None,
        "cost_pct": COST_PCT,
    })
    if store.get("since") is None:
        store["since"] = now_ts
    return True


def open_at(store: dict, key: str, price: float, ts: float) -> bool:
    for r in store["rows"]:
        if r.get("key") == key and r.get("entry") is None:
            r["entry"], r["entry_ts"] = float(price), float(ts)
            return True
    return False


def close_at(store: dict, key: str, price: float, ts: float, reason: str,
             held: int) -> bool:
    for r in store["rows"]:
        if r.get("key") == key and r.get("entry") and r.get("exit_price") is None:
            g = (float(price) - r["entry"]) / r["entry"] * 100
            r.update(exit_price=float(price), exit_ts=float(ts),
                     exit_reason=reason, held_days=int(held),
                     gross_pct=round(g, 4),
                     net_pct=round(g - r["cost_pct"], 4))
            return True
    return False


def _live_keys() -> set:
    """Row keys the live executor is managing. Empty in dry-run, which is when
    this whole path matters — see paper_settle.settle_daily."""
    try:
        import strategy7_exec as X7
        if not X7.enabled():
            return set()
        return {r.get("key") for r in X7._load().values() if r.get("key")}
    except Exception:  # noqa: BLE001 — never let this stop a settle
        return set()


def settle(store: dict, client=None, now_ts: float = None) -> int:
    """Price entries and exits from Bybit's own daily closes. See paper_settle.

    The book stores the BASE ("BTC") while the feed is keyed by ccxt symbol
    ("BTC/USDT:USDT"), so the map comes from the live universe rather than from
    string-building — a base name is not an asset ID, and this project has
    already paid for assuming otherwise once, when the S1 mirror matched a
    Binance ticker to a different Bybit coin and sized a trade 344x over.
    """
    import paper_settle
    import strategy7_scan as S7S
    now_ts = now_ts if now_ts is not None else time.time()
    if client is None:
        import strategy3_exec as X
        client = X.client()
    try:
        smap = {s.split("/")[0]: s for s in S7S.universe(client)}
    except Exception:  # noqa: BLE001
        smap = {}

    def bars_for(ticker):
        sym = smap.get(ticker)
        if not sym:
            return []          # delisted, or dropped out of the universe
        return S7S.closed_daily(client, sym, now_ts)

    return paper_settle.settle_daily(store, bars_for, S7.should_exit,
                                     skip_keys=_live_keys(), now_ts=now_ts)


def tick(client=None, now_ts: float = None) -> dict:
    """Settle what can be settled, at most once an hour — same reasoning as
    S6's, and the same gate, so the two books cannot drift apart."""
    now_ts = now_ts if now_ts is not None else time.time()
    store = load()
    waiting = [r for r in store["rows"] if r.get("exit_price") is None]
    if not waiting:
        return {"settled": 0, "open": 0, "rows": len(store["rows"])}
    if now_ts - float(store.get("settled_ts") or 0) < SETTLE_EVERY_SEC:
        return {"settled": 0, "open": len(waiting), "rows": len(store["rows"])}
    n = settle(store, client, now_ts)
    store["settled_ts"] = now_ts
    save(store)
    open_n = sum(1 for r in store["rows"] if r.get("exit_price") is None)
    return {"settled": n, "open": open_n, "rows": len(store["rows"])}


def stats(store: dict = None) -> dict:
    store = load() if store is None else store
    rows = store["rows"]
    done = [r for r in rows if r.get("net_pct") is not None]
    waiting = [r for r in rows if r.get("entry") is None]
    out = {"n": len(done), "open": len(rows) - len(done) - len(waiting),
           "waiting": len(waiting), "since": store.get("since"),
           "cost_pct": COST_PCT, "mean": None, "median": None,
           "gross_mean": None, "wr": None, "hold": None, "total": None}
    if not done:
        return out
    net = [r["net_pct"] for r in done]
    out["mean"] = round(statistics.fmean(net), 4)
    out["median"] = round(statistics.median(net), 4)
    out["gross_mean"] = round(statistics.fmean([r["gross_pct"] for r in done]), 4)
    out["wr"] = round(sum(1 for x in net if x > 0) / len(net) * 100, 1)
    out["hold"] = round(statistics.fmean([r["held_days"] or 0 for r in done]), 1)
    out["total"] = round(sum(net), 3)
    return out


def web_view(limit: int = 40) -> dict:
    store = load()
    return {"stats": stats(store),
            "rows": sorted(store["rows"], key=lambda r: -(r.get("fired_ts") or 0))[:limit],
            "rule": {"rsi": S7.RSI_LEN, "rsi_max": S7.RSI_MAX,
                     "sma": S7.SMA_TREND, "exit_sma": S7.SMA_EXIT,
                     "max_hold": S7.MAX_HOLD_DAYS, "cost": COST_PCT,
                     "taker_ref": round(2 * TC.TAKER_FEE * 100, 3)}}
