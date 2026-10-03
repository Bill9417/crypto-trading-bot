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
import paths
import atomic_io
import json
import os
import time

import strategy6 as S6
import strategy6_outcomes as S6O
import us_stocks as US

STATE_FILE = paths.data("s6_scan_state.json")
# Yahoo history to pull. Derived from the detector, never a literal here.
RANGE = os.getenv("S6_RANGE", "2y")
PACE_SEC = float(os.getenv("S6_PACE_SEC", "0.3"))
MAX_NAMES = int(os.getenv("S6_MAX_NAMES", "60"))
# Hour (US Eastern) after which a session counts as closed. 16:00 is the bell;
# 17 gives Yahoo time to settle the daily bar.
AFTER_HOUR_ET = int(os.getenv("S6_AFTER_HOUR_ET", "17"))
# Give up waiting for today's bar at this ET hour and close the day out. A US
# holiday has no bar at all, and without a cutoff the sweep would retry every
# hour until midnight for nothing.
LATE_CUTOFF_ET = int(os.getenv("S6_LATE_CUTOFF_ET", "22"))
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
    out = {"scanned": 0, "fired": 0, "errors": 0, "held": len(held),
           "bar_day": None}
    readings = []
    uni = list(universe(client))
    in_uni = {t for t, _ in uni}
    # A HELD name keeps its reading — its exit price is the one number the 👑
    # card needs for it — even after it leaves today's universe (HOOD, COIN and
    # JNJ did, 2026-10-03, while the book still held them). It never re-fires:
    # one position per name.
    extra = [(t, None) for t in sorted(held) if t not in in_uni]
    for ticker, bybit_sym in uni + extra:
        try:
            daily = _closed_daily(ticker, now_ts)
        except Exception:  # noqa: BLE001 — one dead ticker must not stop a sweep
            out["errors"] += 1
            continue
        finally:
            time.sleep(PACE_SEC)
        out["scanned"] += 1
        # The newest session actually present in the data, so tick() can tell
        # "scanned today's close" from "scanned yesterday's close again".
        if daily:
            _d = _et_now(daily[-1][0]).strftime("%Y-%m-%d")
            if _d > (out.get("bar_day") or ""):
                out["bar_day"] = _d
        # KEEP WHERE EVERY NAME SITS, not only the ones that fire. S6.reading()
        # has existed since the rule shipped and nothing read it: the bars are
        # already pulled and both numbers already computed, so the universe's
        # position is free once a day. It is what lets 今日作戰室 say "AAPL is
        # at RSI(2) 8.4, needs <10" instead of showing an empty board that
        # cannot be told apart from a dead feed. Never breaks a sweep.
        try:
            r = S6.reading(daily)
            if r:
                r["ticker"] = ticker
                r["bybit_symbol"] = bybit_sym
                r["held"] = ticker in held
                readings.append(r)
        except Exception:  # noqa: BLE001
            pass
        if ticker in held:                 # one position per name
            continue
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
    # Handed back, not written here — tick() owns the single atomic write.
    out["readings"] = readings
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
    # ONLY mark the day done once the data for it exists.
    #
    # Yahoo publishes the settled daily bar well after the 16:00 bell — for
    # 2026-09-03 it was still absent at 17:04 ET and appeared some time before
    # 22:50. tick() used to stamp last_day unconditionally, and is_due()
    # refuses to run again that ET day, so a late publish meant S6 evaluated
    # YESTERDAY's close and then declined to look again. The rule is daily and
    # it would have been silently one session behind, with nothing in the log
    # to say so.
    #
    # LATE_CUTOFF_ET stops this spinning on a US holiday, when today's bar
    # never arrives: past that hour the day is closed out regardless, and the
    # reason is printed rather than swallowed.
    et = _et_now(now_ts)
    today = et.strftime("%Y-%m-%d")
    fresh = res.get("bar_day") == today
    if not fresh and et.hour < LATE_CUTOFF_ET:
        print(f"[s6] newest bar is {res.get('bar_day')}, not {today} — "
              f"will retry this hour rather than score a stale session")
        res.pop("readings", None)
        return {**res, "retry": True}
    if not fresh:
        print(f"[s6] no bar for {today} by {LATE_CUTOFF_ET}:00 ET "
              f"(holiday or feed outage) — closing the day out")
    state["last_day"] = today
    # Only a sweep that saw TODAY's close may replace the stored readings. On
    # a holiday the loop still runs and still returns a full set — computed
    # from yesterday's bar — and overwriting with those would date-stamp stale
    # numbers as current. `readings_ts` is what the desk ages them by.
    readings = res.pop("readings", None)
    if fresh and readings is not None:
        state["readings"] = readings
        state["readings_ts"] = now_ts
    res["readings"] = len(readings or ())
    tmp = atomic_io.tmp_path(STATE_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)
    return res
