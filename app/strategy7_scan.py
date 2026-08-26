"""
🔎 S7 大幣波段 sweep — Bybit's own daily candles, so there is no venue gap.

ONE PER DAY, after the UTC daily close. This is a DAILY rule: a bar that has
not closed has no close to read.

NO CROSS-VENUE TICKER PROBLEM, unlike S6. The signal and the money are the
same instrument on the same exchange, which removes the whole class of bug
that made S6 need a price-agreement check on every name.
"""
import json
import os
import time

import strategy7 as S7
import strategy7_outcomes as S7O

STATE_FILE = os.path.join(os.path.dirname(__file__), "s7_scan_state.json")
# Derived from the detector, never a literal here.
CANDLES = max(int(os.getenv("S7_CANDLES", "0")), S7.MIN_BARS + 40)
PACE_SEC = float(os.getenv("S7_PACE_SEC", "0.12"))
MAX_NAMES = int(os.getenv("S7_MAX_NAMES", "40"))
# Minutes past the 00:00 UTC daily close before the bar is trusted settled.
AFTER_MIN_UTC = int(os.getenv("S7_AFTER_MIN_UTC", "20"))
_UNIVERSE = {"ts": 0.0, "syms": []}


def universe(client=None) -> list:
    """Top linear USDT perps by turnover — 體量大. TradFi perps excluded: they
    are a different asset class and the rule was measured on crypto."""
    now = time.time()
    if _UNIVERSE["syms"] and now - _UNIVERSE["ts"] < 3600:
        return _UNIVERSE["syms"]
    if client is None:
        import strategy3_exec as X
        client = X.client()
    mk = client.markets or client.load_markets()
    tk = client.fetch_tickers()
    syms = [s for s, m in mk.items()
            if m.get("swap") and m.get("quote") == "USDT" and m.get("active")
            and m.get("linear") and not (m.get("info") or {}).get("symbolType")]
    syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
    _UNIVERSE["syms"] = syms[:MAX_NAMES]
    _UNIVERSE["ts"] = now
    return _UNIVERSE["syms"]


def closed_daily(client, sym: str, now_ts: float) -> list:
    """Completed days only. Bybit's last daily row is TODAY and still moving;
    reading it would evaluate a bar that has not closed."""
    rows = client.fetch_ohlcv(sym, S7.TIMEFRAME, limit=CANDLES)
    if not rows:
        return []
    day_ms = 86400000
    today = int(now_ts * 1000) // day_ms * day_ms
    return [r for r in rows if int(r[0]) < today]


def is_due(state: dict, now_ts: float) -> bool:
    """Once per UTC day, a little after midnight."""
    import datetime as dt
    u = dt.datetime.fromtimestamp(now_ts, dt.timezone.utc)
    if u.hour == 0 and u.minute < AFTER_MIN_UTC:
        return False
    return state.get("last_day") != u.strftime("%Y-%m-%d")


def sweep(client=None, now_ts: float = None) -> dict:
    if client is None:
        import strategy3_exec as X
        client = X.client()
    now_ts = now_ts if now_ts is not None else time.time()
    store = S7O.load()
    held = {r["ticker"] for r in store["rows"] if r.get("exit_price") is None}
    out = {"scanned": 0, "fired": 0, "errors": 0, "held": len(held)}
    for sym in universe(client):
        base = sym.split("/")[0]
        if base in held:                       # one position per coin
            continue
        try:
            daily = closed_daily(client, sym, now_ts)
        except Exception:  # noqa: BLE001 — one dead symbol must not stop a sweep
            out["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        out["scanned"] += 1
        try:
            sig = S7.signal(daily)
        except Exception as exc:  # noqa: BLE001
            print(f"[s7] {base}: {exc}")
            out["errors"] += 1
            continue
        if not sig:
            continue
        sig["symbol"] = sym
        if S7O.note(sig, base, store=store, now_ts=now_ts):
            out["fired"] += 1
            held.add(base)
            print(f"[s7] 大幣波段 {base} RSI2 {sig['rsi']} · "
                  f"{sig['above_pct']:+.1f}% above SMA{S7.SMA_TREND}")
            try:
                import strategy7_exec
                strategy7_exec.consider(sig, base, sym)
            except Exception as exc:  # noqa: BLE001
                print(f"[s7] exec error {base}: {exc}")
    if out["fired"]:
        S7O.save(store)
    return out


def tick(client=None, now_ts: float = None) -> dict:
    now_ts = now_ts if now_ts is not None else time.time()
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:  # noqa: BLE001
        state = {}
    if not is_due(state, now_ts):
        return {"skipped": True}
    res = sweep(client, now_ts)
    import datetime as dt
    state["last_day"] = dt.datetime.fromtimestamp(
        now_ts, dt.timezone.utc).strftime("%Y-%m-%d")
    tmp = f"{STATE_FILE}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)
    return res
