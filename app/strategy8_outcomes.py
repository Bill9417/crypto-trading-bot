"""
📓 S8 三線動能 track record — a rule that MEASURED NEGATIVE, recorded anyway.

This book exists to be evidence against its own strategy. labs/s8_lab.py found
the notebook's KD/RSI/MACD rules lose to a no-gate null on US equities
(-0.104% a trade vs doing nothing) and beat it on crypto only on a 35% win
rate with a -1.973% median in one bull regime. Neither is tradeable. Both are
hypotheses, and only a forward record can settle them.

PAPER ONLY, STRUCTURALLY. There is no strategy8_exec — not a flag that is
off, no executor module at all — so no configuration mistake can arm this. The
`skip_keys` machinery the other books need for a live executor is therefore
absent here on purpose rather than left switched off.

WHAT WOULD CHANGE THE VERDICT: a positive MEDIAN over a real sample. Two lucky
trades drag a mean positive; the median is what says whether the typical trade
paid. Reported side by side, always.
"""
import json
import os
import statistics
import time

import strategy8 as S8

STORE_FILE = os.path.join(os.path.dirname(__file__), "s8_outcomes.json")
# Bybit crypto-perp maker round trip, the same assumption S7's book records
# under, so the two are comparable without a conversion.
COST_PCT = float(os.getenv("S8_COST_PCT", "0.08"))
SETTLE_EVERY_SEC = float(os.getenv("S8_SETTLE_EVERY_SEC", "3600"))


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
    return f"s8|{ticker}|{int(sig.get('ts') or 0)}"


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
        # K and the histogram are stored because they ARE the rule. A record
        # that keeps only the outcome cannot later answer "did it lose on the
        # trades where KD was already high?" — which is the first question the
        # notebook provokes, and the reason to keep a record at all.
        "k": sig.get("k"), "hist": sig.get("hist"),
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


def settle(store: dict, client=None, now_ts: float = None) -> int:
    """Price entries and exits from Bybit's own daily closes. See paper_settle.

    The book stores the BASE ("BTC") while the feed is keyed by ccxt symbol
    ("BTC/USDT:USDT"), so the map comes from the live universe rather than from
    string-building — a base name is not an asset ID, and this project already
    paid for assuming otherwise when the S1 mirror matched a Binance ticker to
    a different Bybit coin and sized a trade 344x over.
    """
    import paper_settle
    import strategy8_scan as S8S
    now_ts = now_ts if now_ts is not None else time.time()
    if client is None:
        import strategy3_exec as X
        client = X.client()
    try:
        smap = {s.split("/")[0]: s for s in S8S.universe(client)}
    except Exception:  # noqa: BLE001
        smap = {}

    def bars_for(ticker):
        sym = smap.get(ticker)
        if not sym:
            return []          # delisted, or dropped out of the universe
        return S8S.closed_daily(client, sym, now_ts)

    # No skip_keys: there is no S8 executor to own a row. If one is ever
    # added this MUST take its keys back, or the settler and the executor will
    # both price the same row and whichever runs second silently no-ops.
    return paper_settle.settle_daily(store, bars_for, S8.should_exit,
                                     now_ts=now_ts)


def tick(client=None, now_ts: float = None) -> dict:
    """Settle what can be settled, at most once an hour — the same gate S6 and
    S7 use, so the three books cannot drift apart."""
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
            "rule": {"rsi": S8.RSI_LEN, "rsi_floor": S8.RSI_FLOOR,
                     "sma": S8.SMA_TREND, "kd": S8.KD_LEN,
                     "dull_bars": S8.DULL_BARS, "shrink": S8.SHRINK_BARS,
                     "max_hold": S8.MAX_HOLD_DAYS, "cost": COST_PCT},
            # Carried in the payload so the page cannot show this book without
            # showing what the backtest said about it. A forward record of a
            # rule that measured negative is evidence; the same record with the
            # measurement left off is a recommendation.
            "measured": {
                "verdict": "backtest NEGATIVE — paper only, never traded",
                "us_edge_vs_null": -0.104, "us_n": 17570,
                "crypto_edge_vs_null": 1.864, "crypto_n": 761,
                "crypto_median": -1.973, "crypto_wr": 35,
                "lab": "labs/s8_lab.py"}}
