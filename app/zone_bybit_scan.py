"""📦🟣 供需區, measured on BYBIT — the venue the money would actually trade.

WHY THIS EXISTS, in one trade. On 2026-08-24 GRASS was recorded as a TARGET
(+1.74R) while the real Bybit position was stopped out for -4.17 USDT. Neither
number was wrong. Binance's low that bar was 0.353400 and the stop sat at
0.353385 — it MISSED BY 0.004% — so the Binance record saw no stop and waited
two hours for the target. Bybit's low reached the stop and closed the trade.

On a stop of about 1%, two exchanges disagree by more than enough to flip the
outcome. A record kept on Binance therefore cannot describe money traded on
Bybit, however careful the rest of the bookkeeping is — and the rest of it WAS
careful: 157 of 157 settled trades reconciled against Binance's own candles.
It reconciled perfectly against the wrong exchange.

So this sweep does the whole pipeline on one venue:

  · the universe is BYBIT's linear USDT perps — a coin Bybit does not list
    cannot be traded there, so it does not belong in the record either
  · the candles are BYBIT's, so the zones, the entry, the stop and the target
    are all read off the prices the account would have paid
  · rows are stamped venue="bybit" and trade_log settles them on Bybit candles

The detector itself is unchanged — zones.consider, the same function the
Binance sweep uses. Only the data underneath it moves.
"""
import os
import time

import config
import zones

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "zone_bybit_scan_state.json")

# Read through config, which is what loads .env — reading os.getenv here made
# the setting depend on whether config had been imported first, and it
# silently used the default when it had not.
MAX_SYMBOLS = config.ZONE_BYBIT_SCAN_SYMBOLS
# DERIVED from what the detector needs, never a hand-set number. A literal
# here survives a change to zones.MIN_CANDLES and then the sweep declines every
# symbol for want of warm-up — which looks exactly like a quiet market, and
# once cost three days of silent zero signals.
CANDLES = max(int(os.getenv("ZONE_BYBIT_SCAN_CANDLES", "750")),
              zones.MIN_CANDLES + 20)
INTERVAL_SEC = float(os.getenv("ZONE_BYBIT_SCAN_INTERVAL_SEC", "900"))
PACE_SEC = float(os.getenv("ZONE_BYBIT_SCAN_PACE_SEC", "0.05"))

_STATE: dict = {}
_UNIVERSE: dict = {"syms": [], "ts": 0.0}
UNIVERSE_TTL_SEC = 3600.0


def _client():
    import strategy3_exec as X
    return X.client()


def universe(now_ts: float = None) -> list:
    """Bybit's own liquid linear perps, busiest first. Cached — the market list
    does not move minute to minute and re-fetching it every sweep is a call
    spent on nothing."""
    now_ts = now_ts if now_ts is not None else time.time()
    if _UNIVERSE["syms"] and now_ts - _UNIVERSE["ts"] < UNIVERSE_TTL_SEC:
        return _UNIVERSE["syms"]
    c = _client()
    mk = c.markets or c.load_markets()
    syms = [s for s, m in mk.items()
            if m.get("swap") and m.get("quote") == "USDT"
            and m.get("active") and m.get("linear")]
    try:
        tk = c.fetch_tickers()
        syms.sort(key=lambda s: -(float((tk.get(s) or {}).get("quoteVolume") or 0)))
    except Exception as exc:  # noqa: BLE001 — order is a nicety, not a gate
        print(f"[zone-bybit] ticker sort failed: {exc}")
    _UNIVERSE.update({"syms": syms[:MAX_SYMBOLS], "ts": now_ts})
    return _UNIVERSE["syms"]


def is_due(now_ts: float = None, state: dict = None) -> bool:
    state = _STATE if state is None else state
    now_ts = now_ts if now_ts is not None else time.time()
    return now_ts - float(state.get("ran_ts") or 0) >= INTERVAL_SEC


def sweep(now_ts: float = None, state: dict = None, limit: int = None) -> dict:
    """One pass. Returns {scanned, fired, errors} and records what fired."""
    state = _STATE if state is None else state
    now_ts = now_ts if now_ts is not None else time.time()
    out = {"scanned": 0, "fired": 0, "errors": 0, "traded": 0}
    c = _client()
    syms = universe(now_ts)[:limit or MAX_SYMBOLS]
    for sym in syms:
        try:
            rows = c.fetch_ohlcv(sym, "15m", limit=CANDLES)
        except Exception:  # noqa: BLE001 — one dead symbol must not stop a sweep
            out["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        out["scanned"] += 1
        try:
            sig = zones.consider(sym, rows, state.setdefault("zones", {}),
                                 now_ts, fetch_tf=None)
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-bybit] {sym}: {exc}")
            out["errors"] += 1
            continue
        if not sig:
            continue
        # 📈 波段: the same signal with exits read off the MAP instead of a
        # fixed 2R — stop under the next support, target the first structure
        # worth reaching. Dry-run only and scored beside the live bracket on
        # the SAME trades, so the question is "would wider structural exits
        # have done better on these very signals" rather than a separate
        # strategy with its own entries.
        try:
            sig["swing"] = zones.swing_plan(
                sig.get("price"), sig.get("side"),
                zones.zones_at(rows[:-1])) or None
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-bybit] {sym} swing plan failed: {exc}")
        # 📊 幣種分析's own read, attached HERE rather than in the executor so
        # the LOG carries it too — a gate that is not recorded cannot be
        # measured, and this one was asked for after a long was taken on a
        # coin the analysis called 偏空.
        #
        # Only for signals that already pass the overhead rule: ~1 in 40, so
        # 0.7s each is nothing, where 250 a sweep would not be.
        #
        # IT READS BINANCE. coin_analysis talks to fapi.binance.com, so this
        # is a directional regime read from the other exchange — momentum,
        # funding, taker flow, OI, long/short ratio, RS vs BTC. That is far
        # less venue-sensitive than a price level (a 0.004% difference decided
        # GRASS), but it is not nothing, and 22 of the 250 swept Bybit perps
        # are not listed on Binance at all.
        try:
            import zone_bybit_exec as _ZX
            if _ZX.takes(sig):
                import coin_analysis as CA
                ca = CA.analyse(sig.get("base") or "")
                if ca.get("ok"):
                    sig["ca_lean"] = ca.get("lean")
                    sig["ca_long"] = ca.get("long_count")
                    sig["ca_short"] = ca.get("short_count")
        except Exception as exc:  # noqa: BLE001 — a missing read is not a pass
            print(f"[zone-bybit] {sym} coin-analysis failed: {exc}")
        # Stamped so trade_log settles it on BYBIT candles. Without this the
        # row would be measured on the exchange it did not come from, which is
        # the entire bug this module exists to fix.
        sig["venue"] = "bybit"
        recorded = False
        try:
            import trade_log
            recorded = trade_log.note(sig, "zone_bybit", now_ts)
            if recorded:
                out["fired"] += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-bybit] record failed {sym}: {exc}")
        # REAL money, and only from here. The signal, the candles, the entry,
        # the stop and the target are all Bybit's — the same prices the
        # account will pay. Recorded FIRST either way: the book must hold the
        # trade whether or not the account took it, or the thing being scored
        # stops being the thing being traded.
        try:
            import zone_bybit_exec
            res = zone_bybit_exec.consider(sig)
            if res.get("ok"):
                out["traded"] = out.get("traded", 0) + 1
                print(f"[zone-bybit] {sig.get('base')} {res.get('reason')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-bybit] exec error {sym}: {exc}")
    state["ran_ts"] = now_ts
    state["last"] = out
    return out


def tick(now_ts: float = None) -> dict:
    """Self-paced: a no-op until INTERVAL_SEC has passed."""
    now_ts = now_ts if now_ts is not None else time.time()
    if not is_due(now_ts):
        return {"skipped": True}
    return sweep(now_ts)
