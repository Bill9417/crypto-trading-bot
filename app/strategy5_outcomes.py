"""
📓 S5 順勢回檔 track record — the forward number, in the unit the claim is made in.

The claim on the card is a PERCENT PER TRADE over a fixed 24h hold, not an R,
because S5 ships no stop. Inventing one to reuse the R machinery would make
the book answer a question the card never asked — this repo has done that
before and the ⭐ tier went unmeasured for weeks as a result.

MEDIAN IS STORED BESIDE THE MEAN and both are printed. They disagree in sign
by design here: the backtest's mean is +0.268% while its median trade is
-0.03%, because a minority of large winners carries the whole thing. A book
that kept only the mean would confirm the flattering half of its own claim,
and a book that kept only the median would deny an edge that is real.

COST IS SUBTRACTED, NOT ANNOTATED. Every stored row carries gross and net, at
the same 0.31% taker round trip the backtest used, so the live number and the
measured one are directly comparable instead of nearly comparable.
"""
import atomic_io
import json
import os
import statistics
import time

import strategy5 as S5

STORE_FILE = os.path.join(os.path.dirname(__file__), "s5_outcomes.json")
# Same round trip the backtest charged. Imported rather than restated so the
# card, the book and the measurement can never drift apart.
import trade_costs as TC
COST_PCT = 2 * (TC.TAKER_FEE + TC.SLIPPAGE) * 100
MAX_SETTLE_PER_TICK = int(os.getenv("S5_MAX_SETTLE", "40"))


def load(path: str = None) -> dict:
    p = path or STORE_FILE
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d.setdefault("rows", [])
        return d
    except Exception:  # noqa: BLE001
        return {"rows": [], "since": None}


def save(store: dict, path: str = None) -> None:
    p = path or STORE_FILE
    tmp = atomic_io.tmp_path(p)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f)
    os.replace(tmp, p)


def key_of(sig: dict, symbol: str) -> str:
    return f"s5|{symbol}|{int(sig.get('ts') or 0)}"


def note(sig: dict, symbol: str, base: str = None, store: dict = None,
         now_ts: float = None, path: str = None) -> bool:
    """Record one signal. Returns False if this bar is already booked."""
    store = load(path) if store is None else store
    now_ts = now_ts if now_ts is not None else time.time()
    entry, bar_ts = sig.get("entry"), int(sig.get("ts") or 0)
    if not entry or not bar_ts:
        return False
    # THE PRICE WHEN THE SIGNAL WAS RECORDED, when the sweep supplied it. The
    # rule reads a closed 15m bar and the sweep reaches it a median 6 min later
    # (measured on this book, 2026-09-28); booking the bar's close credited
    # that gap to a trade nobody could yet have taken. `signal_close` keeps
    # the bar's close; entry_basis None = recorded before this existed.
    fire_px = sig.get("fire_px")
    signal_close = float(entry)
    basis = None
    if isinstance(fire_px, (int, float)) and fire_px > 0:
        entry, basis = float(fire_px), "fire_px"
    k = key_of(sig, symbol)
    if any(r.get("key") == k for r in store["rows"]):
        return False
    hold = int(sig.get("hold_bars") or S5.HOLD_BARS)
    store["rows"].append({
        "key": k, "symbol": symbol, "base": base or symbol,
        "side": "long", "entry": float(entry),
        "signal_close": signal_close, "entry_basis": basis,
        "rsi": sig.get("rsi"), "above_pct": sig.get("above_pct"),
        "bar_ts": bar_ts, "fired_ts": now_ts,
        "hold_bars": hold,
        # WHEN this trade is due out, written down at entry. Derived at settle
        # time instead, it would silently follow a later change to HOLD_BARS
        # and re-date trades that were taken under the old rule.
        "due_ts": (bar_ts + hold * 15 * 60 * 1000) / 1000.0,
        "venue": "bybit",
        # settle() fills these; present as None so a row's shape never changes
        # and a missing reading is never mistaken for a flat trade.
        "exit_price": None, "exit_ts": None,
        "gross_pct": None, "net_pct": None, "cost_pct": COST_PCT,
    })
    if store.get("since") is None:
        store["since"] = now_ts
    _ledger("alert", store["rows"][-1], ("key", "symbol", "side", "entry",
                                         "signal_close", "entry_basis", "rsi",
                                         "bar_ts", "fired_ts", "due_ts"))
    return True


def _ledger(kind: str, row: dict, fields: tuple) -> None:
    """Onto the tamper-evident ledger (alert_ledger); never raises."""
    import alert_ledger
    alert_ledger.append(kind, book="s5", **{k: row.get(k) for k in fields})


def _exit_price(client, symbol: str, due_ts: float):
    """The close of the bar the hold ends on. None when it cannot be read —
    NEVER the last price, which would score a 24h trade at whatever the market
    happens to be doing now."""
    since = int(due_ts * 1000) - 15 * 60 * 1000 * 3
    rows = client.fetch_ohlcv(symbol, S5.TIMEFRAME, since=since, limit=6)
    want = int(due_ts * 1000)
    for r in rows or []:
        if int(r[0]) >= want:
            return float(r[4]), int(r[0]) / 1000.0
    return None


def settle(store: dict, client, now_ts: float = None) -> int:
    now_ts = now_ts if now_ts is not None else time.time()
    done = 0
    for row in store["rows"]:
        if row.get("exit_price") is not None or done >= MAX_SETTLE_PER_TICK:
            continue
        if now_ts < row["due_ts"]:
            continue
        try:
            got = _exit_price(client, row["symbol"], row["due_ts"])
        except Exception as exc:  # noqa: BLE001
            print(f"[s5] {row['symbol']} settle failed: {exc}")
            continue
        if not got:
            continue
        px, ts = got
        gross = (px - row["entry"]) / row["entry"] * 100
        row["exit_price"] = px
        row["exit_ts"] = ts
        row["gross_pct"] = round(gross, 4)
        row["net_pct"] = round(gross - row["cost_pct"], 4)
        _ledger("outcome", row, ("key", "exit_price", "exit_ts", "gross_pct",
                                 "net_pct"))
        done += 1
    return done


def tick(client=None, now_ts: float = None) -> dict:
    if client is None:
        import strategy3_exec as X
        client = X.client()
    store = load()
    n = settle(store, client, now_ts)
    if n:
        save(store)
    open_n = sum(1 for r in store["rows"] if r.get("exit_price") is None)
    return {"settled": n, "open": open_n, "rows": len(store["rows"])}


def stats(store: dict = None) -> dict:
    store = load() if store is None else store
    rows = store["rows"]
    done = [r for r in rows if r.get("net_pct") is not None]
    out = {"n": len(done), "open": len(rows) - len(done),
           "since": store.get("since"), "cost_pct": round(COST_PCT, 3),
           "mean": None, "median": None, "gross_mean": None,
           "wr": None, "best": None, "worst": None, "total": None}
    if not done:
        return out
    net = [r["net_pct"] for r in done]
    out["mean"] = round(statistics.fmean(net), 4)
    # Beside the mean, never instead of it — see the module docstring.
    out["median"] = round(statistics.median(net), 4)
    out["gross_mean"] = round(statistics.fmean([r["gross_pct"] for r in done]), 4)
    out["wr"] = round(sum(1 for x in net if x > 0) / len(net) * 100, 1)
    out["best"] = round(max(net), 3)
    out["worst"] = round(min(net), 3)
    out["total"] = round(sum(net), 3)
    return out


def web_view(limit: int = 40) -> dict:
    store = load()
    st = stats(store)
    rows = sorted(store["rows"], key=lambda r: -(r.get("fired_ts") or 0))[:limit]
    return {"stats": st, "rows": rows,
            "rule": {"rsi_max": S5.RSI_MAX, "ema": S5.EMA_TREND,
                     "hold_bars": S5.HOLD_BARS, "timeframe": S5.TIMEFRAME}}
