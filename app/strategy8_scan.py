"""
🔎 S8 三線動能 sweep — Bybit daily candles, PAPER ONLY.

ONE PER DAY, after the UTC daily close: this is a daily rule and a bar that
has not closed has no close to read.

NO EXECUTOR IS CALLED HERE, and there is no strategy8_exec to call. S7's sweep
ends by handing the signal to its executor; that line is deliberately absent
rather than guarded by a flag, because the rule measured negative
(labs/s8_lab.py) and the safest way to keep a losing rule off an account is
for the code that could place the order not to exist.
"""
import json
import os
import time

import strategy8 as S8
import strategy8_outcomes as S8O

STATE_FILE = os.path.join(os.path.dirname(__file__), "s8_scan_state.json")
# Derived from the detector, never a literal here.
CANDLES = max(int(os.getenv("S8_CANDLES", "0")), S8.MIN_BARS + 40)
PACE_SEC = float(os.getenv("S8_PACE_SEC", "0.12"))
MAX_NAMES = int(os.getenv("S8_MAX_NAMES", "40"))
# Minutes past the 00:00 UTC daily close before the bar is trusted settled.
AFTER_MIN_UTC = int(os.getenv("S8_AFTER_MIN_UTC", "20"))
_UNIVERSE = {"ts": 0.0, "syms": []}


def universe(client=None) -> list:
    """Top linear USDT perps by turnover — the SAME universe S7 sweeps, so the
    two books are comparable without adjusting for what each one could see.
    TradFi perps excluded: a different asset class, and the rule was measured
    on crypto."""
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
    rows = client.fetch_ohlcv(sym, S8.TIMEFRAME, limit=CANDLES)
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
    store = S8O.load()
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
            sig = S8.signal(daily)
        except Exception as exc:  # noqa: BLE001
            print(f"[s8] {base}: {exc}")
            out["errors"] += 1
            continue
        if not sig:
            continue
        sig["symbol"] = sym
        if S8O.note(sig, base, store=store, now_ts=now_ts):
            out["fired"] += 1
            held.add(base)
            print(f"[s8] 三線動能 {base} RSI {sig['rsi']} · K {sig['k']} · "
                  f"{sig['above_pct']:+.1f}% above SMA{S8.SMA_TREND}")
            # NOTHING IS PLACED HERE. This block was derived from S7's sweep,
            # which ends by calling strategy7_exec.consider() — carried over
            # verbatim it would have had S8's signals opening S7's positions on
            # a real Bybit account. A paper strategy must not be able to reach
            # an executor at all, so there is no call and no strategy8_exec.
    if out["fired"]:
        S8O.save(store)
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
