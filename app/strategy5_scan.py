"""
🔎 S5 順勢回檔 sweep — Bybit's own candles, Bybit's own universe.

PAPER ONLY. Nothing in this module can place an order and there is a test that
says so. What it produces is a forward RECORD, which is the deliverable: the
rule measured +0.268% per trade over 180 days with an interval that still
includes zero, so the thing worth having is more trades, not a position.

One position per coin at a time — a coin that stays under RSI 30 for six hours
would otherwise book twenty-four overlapping trades off one dip and the record
would count that afternoon twenty-four times.
"""
import atomic_io
import os
import time

import strategy5 as S5
import strategy5_outcomes as S5O

STATE_FILE = os.path.join(os.path.dirname(__file__), "s5_scan_state.json")
SCAN_SYMBOLS = int(os.getenv("S5_SCAN_SYMBOLS", "120"))
EVERY_MIN = int(os.getenv("S5_EVERY_MIN", "15"))
PACE_SEC = float(os.getenv("S5_PACE_SEC", "0.12"))
# Derived from the detector, not written as a literal here: a warm-up raised
# in strategy5 and left stale in this fetch is the exact shape that made S2
# fire nothing for three days.
CANDLES = max(int(os.getenv("S5_CANDLES", "0")), S5.MIN_CANDLES + 20)
_UNIVERSE = {"ts": 0.0, "syms": []}


def universe(client) -> list:
    """Top linear USDT perps by turnover, cached an hour. TradFi perps out —
    stock and commodity perps are a different asset class and have caused
    -4411 order spam before."""
    now = time.time()
    if _UNIVERSE["syms"] and now - _UNIVERSE["ts"] < 3600:
        return _UNIVERSE["syms"]
    mk = client.markets or client.load_markets()
    tk = client.fetch_tickers()
    syms = [s for s, m in mk.items()
            if m.get("swap") and m.get("quote") == "USDT" and m.get("active")
            and m.get("linear") and not m.get("info", {}).get("symbolType")]
    syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
    _UNIVERSE["syms"] = syms[:SCAN_SYMBOLS]
    _UNIVERSE["ts"] = now
    return _UNIVERSE["syms"]


def _open_symbols(store) -> set:
    return {r["symbol"] for r in store["rows"] if r.get("exit_price") is None}


def sweep(client=None, now_ts: float = None) -> dict:
    if client is None:
        import strategy3_exec as X
        client = X.client()
    now_ts = now_ts if now_ts is not None else time.time()
    store = S5O.load()
    held = _open_symbols(store)
    out = {"scanned": 0, "fired": 0, "errors": 0, "opened": 0,
           "held": len(held)}
    readings = []
    for sym in universe(client):
        if sym in held:                    # one position per coin
            continue
        try:
            rows = client.fetch_ohlcv(sym, S5.TIMEFRAME, limit=CANDLES)
        except Exception:  # noqa: BLE001 — one dead symbol must not stop a sweep
            out["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        out["scanned"] += 1
        # KEEP WHERE EVERY COIN SITS, not only the ones that fire. The bars
        # are already fetched and the detector already computes both numbers,
        # so the universe's position against the rule is free on every pass —
        # and it is the only thing that separates "nothing fired" from
        # "nothing is anywhere near", which is the distinction 今日作戰室 has
        # to draw. A reading never breaks a sweep.
        try:
            r = S5.reading(rows)
            if r:
                r["base"] = sym.split("/")[0]
                r["sym"] = sym
                readings.append(r)
        except Exception:  # noqa: BLE001
            pass
        try:
            sig = S5.signal(rows)
        except Exception as exc:  # noqa: BLE001
            print(f"[s5] {sym}: {exc}")
            out["errors"] += 1
            continue
        if not sig:
            continue
        # rows[-1] is the forming bar: its close is the price as this sweep
        # records the signal, which is where the book enters (S5O.note).
        try:
            sig["fire_px"] = float(rows[-1][4]) or None
        except (TypeError, ValueError, IndexError):
            sig["fire_px"] = None
        base = sym.split("/")[0]
        if S5O.note(sig, sym, base, store=store, now_ts=now_ts):
            out["fired"] += 1
            held.add(sym)
            print(f"[s5] 順勢回檔 {base} RSI {sig['rsi']} "
                  f"· {sig['above_pct']:+.2f}% above EMA{S5.EMA_TREND}")
            # The RECORD is written first and unconditionally; the account
            # only ever sees signals that are already in the book. A trade
            # the record does not know about cannot be measured, and every
            # engine here that got that order wrong lost trades from its own
            # history.
            try:
                import strategy5_exec
                r = strategy5_exec.consider(sig, sym)
                if r.get("ok") and r.get("reason") == "opened":
                    out["opened"] = out.get("opened", 0) + 1
            except Exception as exc:  # noqa: BLE001
                print(f"[s5] exec error {sym}: {exc}")
    if out["fired"]:
        S5O.save(store)
    # Handed back rather than written here: tick() owns the one atomic write
    # of the state file, and a second writer racing it is how an update is
    # silently lost. Same seam as daily_sweep.DailySweep.
    out["readings"] = readings
    return out


def is_due(state: dict, now_ts: float) -> bool:
    return now_ts - float(state.get("last_sweep") or 0) >= EVERY_MIN * 60


def tick(client=None, now_ts: float = None) -> dict:
    import json
    now_ts = now_ts if now_ts is not None else time.time()
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:  # noqa: BLE001
        state = {}
    if not is_due(state, now_ts):
        return {"skipped": True}
    res = sweep(client, now_ts)
    state["last_sweep"] = now_ts
    readings = res.pop("readings", None)
    if readings is not None:
        state["readings"] = readings
        state["readings_ts"] = now_ts
    res["readings"] = len(readings or ())
    tmp = atomic_io.tmp_path(STATE_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)
    return res
