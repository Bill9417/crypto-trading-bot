"""
🔎 S6 美股回檔 sweep — signal from real US closes, money on the Bybit perp.

ONE PER DAY, after the US close. This is a DAILY rule: a session that has not
finished has no close to read, and scanning intraday would evaluate a bar that
does not exist yet.

THE UNIVERSE IS THE INTERSECTION. A name is only scanned if Bybit lists it as
a perp AND Yahoo has enough history to compute a 200-day SMA. Signals on names
that cannot be traded are noise, and a perp with no underlying history cannot
be measured.
"""
import json
import os
import time

import strategy6 as S6
import strategy6_outcomes as S6O
import us_stocks as US

STATE_FILE = os.path.join(os.path.dirname(__file__), "s6_scan_state.json")
# Yahoo history to pull. Derived from the detector, never a literal here.
RANGE = os.getenv("S6_RANGE", "2y")
PACE_SEC = float(os.getenv("S6_PACE_SEC", "0.3"))
MAX_NAMES = int(os.getenv("S6_MAX_NAMES", "60"))
# Hour (US Eastern) after which a session counts as closed. 16:00 is the bell;
# 17 gives Yahoo time to settle the daily bar.
AFTER_HOUR_ET = int(os.getenv("S6_AFTER_HOUR_ET", "17"))
# How far the Bybit perp may sit from the US close before the two are assumed
# to be different assets. Perps carry basis, so this is loose on purpose —
# it is catching SAMSUNG-vs-SAMSUNG, not pricing the basis.
MAX_DIVERGENCE = float(os.getenv("S6_MAX_DIVERGENCE_PCT", "5")) / 100
_UNIVERSE = {"ts": 0.0, "names": []}


def _et_now(now_ts: float):
    from zoneinfo import ZoneInfo
    import datetime as dt
    return dt.datetime.fromtimestamp(now_ts, ZoneInfo("America/New_York"))


def universe(client=None) -> list:
    """[(ticker, bybit_symbol)] — cached an hour. Bybit's stock/ETF perps
    intersected with what Yahoo can price."""
    now = time.time()
    if _UNIVERSE["names"] and now - _UNIVERSE["ts"] < 3600:
        return _UNIVERSE["names"]
    if client is None:
        import strategy3_exec as X
        client = X.client()
    mk = client.markets or client.load_markets()
    tk = client.fetch_tickers()
    out = []
    for sym, m in mk.items():
        info = m.get("info") or {}
        if not (m.get("swap") and m.get("active") and m.get("linear")):
            continue
        if info.get("symbolType") not in ("stock", "ETF"):
            continue          # commodities have no Yahoo-equivalent ticker here
        base = sym.split("/")[0].upper()
        vol = float((tk.get(sym) or {}).get("quoteVolume") or 0)
        out.append((vol, base, sym))
    out.sort(reverse=True)
    # 🚨 THE TICKER IS NOT AN ASSET ID. Bybit lists SKHYNIX, SAMSUNG, DRAM,
    # CRCL — Korean listings, thematic baskets and new issues whose "Yahoo
    # ticker" is either absent or a completely different company. Sizing off
    # the wrong one once asked for 344x the intended notional on ON/ON.
    #
    # So every name must PROVE the two venues are quoting the same thing: the
    # Bybit last price and the most recent US close have to agree. A name that
    # cannot be checked is dropped, not assumed.
    keep, dropped = [], []
    for _v, base, sym in out:
        if len(keep) >= MAX_NAMES:
            break
        try:
            daily = US._yahoo_daily(base, rng="5d")
        except Exception:  # noqa: BLE001
            dropped.append((base, "no Yahoo data"))
            continue
        if not daily:
            dropped.append((base, "no Yahoo data"))
            continue
        px = float((tk.get(sym) or {}).get("last") or 0)
        ref = float(daily[-1][4])
        if not px or not ref:
            dropped.append((base, "no price"))
            continue
        div = abs(px - ref) / ref
        if div > MAX_DIVERGENCE:
            dropped.append((base, f"{div*100:.0f}% apart from the US close"))
            continue
        keep.append((base, sym))
        time.sleep(PACE_SEC)
    if dropped:
        print(f"[s6] dropped {len(dropped)}: " +
              ", ".join(f"{b}({why})" for b, why in dropped[:6]))
    _UNIVERSE["names"] = keep
    _UNIVERSE["ts"] = now
    return _UNIVERSE["names"]


def _closed_daily(ticker: str, now_ts: float) -> list:
    """Completed sessions only. Yahoo's last row is TODAY while the market is
    open, and reading it would evaluate a bar that has not closed."""
    rows = US._yahoo_daily(ticker, rng=RANGE)
    if not rows:
        return []
    et = _et_now(now_ts)
    last = _et_now(rows[-1][0])
    same_day = (last.date() == et.date())
    if same_day and et.hour < AFTER_HOUR_ET:
        return rows[:-1]
    return rows


def is_due(state: dict, now_ts: float) -> bool:
    """Once per US trading day, after the close."""
    et = _et_now(now_ts)
    if et.weekday() >= 5 or et.hour < AFTER_HOUR_ET:
        return False
    return state.get("last_day") != et.strftime("%Y-%m-%d")


def sweep(client=None, now_ts: float = None) -> dict:
    now_ts = now_ts if now_ts is not None else time.time()
    store = S6O.load()
    held = {r["ticker"] for r in store["rows"] if r.get("exit_price") is None}
    out = {"scanned": 0, "fired": 0, "errors": 0, "held": len(held)}
    for ticker, bybit_sym in universe(client):
        if ticker in held:                 # one position per name
            continue
        try:
            daily = _closed_daily(ticker, now_ts)
        except Exception:  # noqa: BLE001 — one dead ticker must not stop a sweep
            out["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        out["scanned"] += 1
        try:
            sig = S6.signal(daily)
        except Exception as exc:  # noqa: BLE001
            print(f"[s6] {ticker}: {exc}")
            out["errors"] += 1
            continue
        if not sig:
            continue
        sig["bybit_symbol"] = bybit_sym
        if S6O.note(sig, ticker, store=store, now_ts=now_ts):
            out["fired"] += 1
            held.add(ticker)
            print(f"[s6] 美股回檔 {ticker} RSI2 {sig['rsi']} · "
                  f"{sig['above_pct']:+.1f}% above SMA{S6.SMA_TREND}")
            try:
                import strategy6_exec
                strategy6_exec.consider(sig, ticker, bybit_sym)
            except Exception as exc:  # noqa: BLE001
                print(f"[s6] exec error {ticker}: {exc}")
    if out["fired"]:
        S6O.save(store)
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
    state["last_day"] = _et_now(now_ts).strftime("%Y-%m-%d")
    tmp = f"{STATE_FILE}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)
    return res
