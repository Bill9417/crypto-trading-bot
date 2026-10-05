"""
🎯 每日觀察清單 v2 — how far each large cap is from firing S7, in its own price.

WHY THE OLD LIST WAS REPLACED (2026-09-26). The first watchlist ranked coins
by how many engines had named them today — S2, 壓力翻支撐, 供需區, OI 異常. Every
one of those had been measured on its own as negative or indistinguishable from
zero, and counting losers does not add up to a winner. Its own forward record
said so: 801 crossings in the follow-through ledger, and at +24h the list did
1.48% WORSE than a random coin over the same hours. The owner's read — "the
signal is terrible, the problem is the strategy" — was exactly right.

WHAT REPLACES IT. The one rule in this project whose backtest has a positive
MEDIAN trade: S7 大幣波段 (daily close above SMA200, RSI(2) < 5; +3.097% per
trade, 75% win, n=282, CI clear of zero — see strategy7.py for every control).
S7 fires ~44 times a year, so on most days nothing fires, and a list of fires
alone would be empty. What a WATCHLIST can honestly say is where each coin sits
against that rule's trigger:

    fire band   the next daily close must land in (floor, fire_below)
                — solved exactly from Wilder's averages (strategy7.trigger),
                  verified against rsi() on 1.2M brute-force closes
    distance    live price → fire_below, in % AND in the coin's own typical
                daily moves (vol20), because −4% on BTC and −4% on a meme
                coin are different distances

NO NEW EDGE IS CLAIMED. A coin being close to the band is not a signal and is
never scored as one; the only claim on this board is S7's own, and S7's own
record (backtest and forward book) sits beside it. "Near" means "watch this
close", nothing more.

⚠️ ONE VENUE. S7's bands are computed from BYBIT daily closes, so the live
price they are compared with is BYBIT's too. Reading a Binance ticker against a
Bybit band is the cross-exchange collision this repo has already paid for (a
ticker is not an asset ID across venues; 1000PEPE is not PEPE).
"""
import paths
import json
import math
import time

import strategy7 as S7

STATE = paths.data("s7_scan_state.json")

ODDS_FILE = paths.data("s7_watch_odds.json")

# Tiers are cut on the MEASURED odds table (labs/s7_watch_odds.py), not on a
# feel for "close": below 1.5 typical days a coin fired the next day 7.6–34% of
# the time; beyond it, 0.3–3%.
NEAR_Z1 = 1.5
# ...and from 3 on, a single close can still do it but only as an outsized
# red day (fired next day 0.3% of the time) — "one bar away" would be true
# and misleading, so it is its own tier.
FAR_Z1 = 3.0

_px_cache = {"ts": 0.0, "px": {}}
PX_TTL = 30.0


def _load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — no state = the sweep has not run yet
        return {}


def bybit_prices(symbols: list) -> dict:
    """{ccxt symbol: last} from Bybit, cached PX_TTL seconds.

    Cached because three uncoordinated Bybit clients once burned the account's
    rate limit (10006); a dashboard refreshing every minute must cost one call
    per half-minute at most, however many tabs are open."""
    now = time.time()
    if now - _px_cache["ts"] < PX_TTL and _px_cache["px"]:
        return _px_cache["px"]
    try:
        import strategy3_exec as X
        tk = X.client().fetch_tickers(symbols) if symbols else {}
        px = {s: (t or {}).get("last") for s, t in tk.items()}
        _px_cache.update(ts=now, px=px)
        return px
    except Exception as exc:  # noqa: BLE001 — a board without live prices still renders
        print(f"[setups] bybit prices unavailable: {exc}")
        return _px_cache["px"]


def _odds() -> dict:
    try:
        with open(ODDS_FILE, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001 — no table = no odds shown, never guessed ones
        return {}


def _bucket(kind: str, v: float, edges: list) -> str:
    for lo, hi in zip(edges, edges[1:], strict=False):
        if lo <= v < hi:
            return f"{kind}:{lo}"
    return f"{kind}:{edges[-2]}"


def _row(r: dict, live, odds: dict) -> dict:
    """One coin against the rule. `live` may be None — then `live` stays None
    and the row is placed by its LAST DAILY CLOSE instead, saying so in
    `basis` ("live" | "close"). It was every field None: on 2026-10-05 the
    Bybit key expired, every price call failed, and the board drew an empty
    chart and 0 / 0 / 0 with the explanation at the very bottom — it looked
    broken rather than labelled."""
    close = r.get("close")
    fb, fl = r.get("fire_below"), r.get("floor")
    vol = r.get("vol20")
    out = {
        "base": r.get("base"), "sym": r.get("sym"),
        "close": close, "rsi": r.get("rsi"), "above_pct": r.get("above_pct"),
        "fire_below": fb, "floor": fl, "reachable": bool(r.get("reachable")),
        "exit_above": r.get("exit_above"), "vol20": vol,
        "live": live, "live_rsi": None, "live_above": None,
        "need_pct": None, "z1": None, "z": None, "in_band": False,
        "floor_pct": None, "path": [], "odds": None,
        "trend": bool(close and r.get("sma") and close > r["sma"]),
        "basis": "live" if live else "close",
    }
    if not (close and fb and fl and vol and r.get("au") is not None):
        return out
    px = live or close
    if live:
        out["live_rsi"] = round(S7.live_rsi(close, r["au"], r["ad"], px), 1)
        # the SMA200 as it would stand if today closed here — it includes px
        sma_now = (fl * (S7.SMA_TREND - 1) + px) / S7.SMA_TREND
        out["live_above"] = round((px - sma_now) / sma_now * 100.0, 2)
        out["trend"] = px > sma_now
    else:
        # the reading's OWN numbers at that close — not a live estimate
        out["live_rsi"] = r.get("rsi")
        out["live_above"] = r.get("above_pct")
    out["floor_pct"] = round((fl - px) / px * 100.0, 2)
    if out["reachable"]:
        out["in_band"] = fl < px < fb
        need = 0.0 if px < fb else (fb - px) / px * 100.0
        out["need_pct"] = round(need, 2)
        out["z1"] = round(abs(need) / vol, 2)
    # The even-slide ladder, re-based from the last close onto the live price.
    for p in r.get("path") or []:
        k = p["days"]
        tot = ((1 + p["total_pct"] / 100.0) * close / px - 1) * 100.0
        if k == 1 and out["need_pct"] is not None:
            tot = out["need_pct"]
        out["path"].append({"days": k, "total_pct": round(tot, 2),
                            "daily_pct": round(((1 + tot / 100.0) ** (1 / k) - 1) * 100, 2)})
    zs = [abs(p["total_pct"]) / (vol * math.sqrt(p["days"])) for p in out["path"]
          if p["total_pct"] <= 0]
    out["z"] = round(min(zs), 2) if zs else None
    # Odds only where the table measured them: trend-days that had NOT fired.
    # A coin inside the band now is a different state (will it hold until the
    # close?) that the table never saw, and a coin below its trend was never
    # in the sample — printing a bucket's rate beside either would be a number
    # borrowed from a population the row is not in.
    if odds.get("buckets") and out["trend"] and not out["in_band"]:
        e = odds.get("edges") or [0, 99]
        key = (_bucket("1d", out["z1"], e) if out["z1"] is not None else
               _bucket("nd", out["z"], e) if out["z"] is not None else "none")
        b = odds["buckets"].get(key)
        if b:
            out["odds"] = {"key": key, "f1": b["f1"], "f4": b["f4"], "n": b["n"]}
    return out


def _tier(row: dict) -> str:
    if not row["trend"]:
        return "broken"        # below its own 200-day average — S7 does not buy it
    if row["in_band"]:
        return "fire"          # if today closed at this price, S7 fires
    if row["z1"] is not None:
        return ("near" if row["z1"] < NEAR_Z1 else
                "watch" if row["z1"] < FAR_Z1 else "far")
    if row["z"] is not None:
        return "slide"         # no single close can do it; a red streak can
    return "out"


def _held(prices: dict, readings: dict) -> list:
    """Open S7 paper positions, with the close that ends each one."""
    try:
        import strategy7_outcomes as O
        rows = [r for r in (O.load() or {}).get("rows") or []
                if r.get("exit_price") is None]
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in rows:
        base = r.get("ticker")
        rd = readings.get(base) or {}
        live = prices.get(rd.get("sym")) if rd else None
        entry = r.get("entry")
        px = live or rd.get("close")             # last daily close when there is no live price
        out.append({
            "base": base, "entry": entry, "fired_ts": r.get("fired_ts"),
            "entry_ts": r.get("entry_ts"), "waiting": entry is None,
            "live": live, "pnl_basis": "live" if live else "close",
            "pnl_pct": (round((px - entry) / entry * 100.0, 2)
                        if (px and entry) else None),
            "exit_above": rd.get("exit_above"),
            "days": (round((time.time() - r["entry_ts"]) / 86400.0, 1)
                     if r.get("entry_ts") else None),
            "max_days": S7.MAX_HOLD_DAYS,
        })
    return out


def _record() -> dict:
    """S7's two numbers — the measured one and the forward one — side by side,
    plus the verdict on the list this board replaced. Nothing here is invented:
    the backtest figures are strategy7.py's published measurement, the forward
    figures are the paper book's own, and the retired list's figure is read
    live from the follow-through ledger."""
    out = {"backtest": {"per_trade": 3.097, "median": 4.769, "wr": 75,
                        "n": 282, "ci": [0.800, 5.038], "hold_days": 9.8,
                        "measured": "2026-09-06"},
           # ⚠️ THE SAME RULE, POINT-IN-TIME (labs/search_20260927_pit.py).
           # The figure above was measured on TODAY's large caps — coins that
           # are big now because they went up. Picking each day's universe as
           # the live sweep does (top 40 by trailing turnover, as of that day)
           # keeps the positive median but loses most of the mean, and a
           # 5-slot book on it lost money. Shown beside the headline, never
           # instead of it, so the card cannot quote the flattering one alone.
           "pit": {"per_trade": 1.269, "median": 4.333, "wr": 65, "n": 544,
                   "ci": [-0.579, 3.117], "measured": "2026-09-27"}}
    try:
        import forward_record as FR
        import strategy7_outcomes as O
        fw = FR._pct_engine(O)
        fw["verdict"] = FR._verdict(fw.get("per_trade"), fw.get("ci"), fw.get("n") or 0)
        out["forward"] = fw
    except Exception as exc:  # noqa: BLE001
        out["forward"] = {"error": str(exc)[:120]}
    try:
        import followthrough as F
        store = F.load()
        st = F.stats("watch", hours=24, store=store)
        if st.get("n_alerts"):
            out["retired"] = {"n": st.get("n_alerts"), "mean": st.get("mean"),
                              "null": st.get("null_mean"), "edge": st.get("edge"),
                              "win": st.get("win"), "hours": 24}
    except Exception:  # noqa: BLE001 — the retired list's verdict is optional
        pass
    return out


S9_STATE = paths.data("s9_scan_state.json")


def board_prices(readings: list = None) -> dict:
    """The ONE symbol list behind the cached ticker call: every S7 coin plus
    S9's two. bybit_prices caches the whole dict whatever was asked, so a card
    asking for fewer symbols would empty the others' prices for PX_TTL — the
    👑 card asks through here for that reason."""
    if readings is None:
        readings = [r for r in (_load_state().get("readings") or []) if r.get("base")]
    syms = [r["sym"] for r in readings if r.get("sym")]
    for extra in ("BTC/USDT:USDT", "ETH/USDT:USDT"):     # S9's two ride the same call
        if extra not in syms:
            syms.append(extra)
    return bybit_prices(syms)


def s9_block(prices: dict) -> dict:
    """📈 S9 趨勢突破 — where the rule stands on BTC and ETH, live.

    The rule's STATE comes from the sweep's own replay of the daily bars
    (strategy9.replay) — what the backtest would hold today — and the paper
    book beside it holds only the trades recorded since S9 existed. Both are
    shown, labelled, so "the rule is long" is never read as "the book made
    this"."""
    try:
        import strategy9 as S9
        import strategy9_outcomes as S9O
        with open(S9_STATE, encoding="utf-8") as f:
            st = json.load(f) or {}
    except Exception:  # noqa: BLE001 — no sweep yet is a state, not an error
        st = {}
    coins = []
    for r in st.get("readings") or []:
        live = prices.get(r.get("sym"))
        state = r.get("state") or {}
        row = {"base": r.get("base"), "sym": r.get("sym"), "close": r.get("close"),
               "live": live, "long": bool(state.get("long")),
               "since_ts": state.get("since_ts"), "signal_close": state.get("signal_close"),
               "high_in": r.get("high_in"), "low_out": r.get("low_out"),
               "size": r.get("size"), "vol": r.get("vol"),
               "pnl_pct": None, "to_exit_pct": None, "to_entry_pct": None}
        px = live or r.get("close")
        row["px_live"] = bool(live)
        if px:
            if row["long"] and row["signal_close"]:
                row["pnl_pct"] = round((px / row["signal_close"] - 1) * 100, 2)
            if row["long"] and row["low_out"]:
                row["to_exit_pct"] = round((row["low_out"] / px - 1) * 100, 2)
            if not row["long"] and row["high_in"]:
                row["to_entry_pct"] = round((row["high_in"] / px - 1) * 100, 2)
        coins.append(row)
    try:
        book = S9O.web_view(limit=5)
    except Exception:  # noqa: BLE001
        book = {}
    return {"coins": coins, "readings_ts": st.get("readings_ts"),
            "book": book.get("stats") or {}, "measured": book.get("measured") or {},
            "rule": {"n_in": S9.N_IN, "n_out": S9.N_OUT, "vol_target": S9.VOL_TARGET,
                     "max_lev": S9.MAX_LEV} if coins or book else {}}


def recent_trades(prices: dict, limit: int = 6) -> list:
    """📒 What S7 and S9 actually did — their paper books' newest rows.

    Settled rows carry their own net result; an open row is marked to the
    live price (Bybit, the same venue its entry came from) and says so; a row
    still waiting for its entry close says that instead of inventing one."""
    out = []
    for eng, zh, en, mod in (("s9", "S9 趨勢突破", "S9 breakout", "strategy9_outcomes"),
                             ("s7", "S7 大幣波段", "S7 dip", "strategy7_outcomes")):
        try:
            import importlib
            rows = importlib.import_module(mod).load().get("rows") or []
        except Exception:  # noqa: BLE001
            continue
        for r in rows:
            st = ("closed" if r.get("exit_price") is not None else
                  "open" if r.get("entry") else "waiting")
            live = prices.get(r.get("symbol")) if st == "open" else None
            out.append({
                "engine": eng, "zh": zh, "en": en, "ticker": r.get("ticker"),
                "fired_ts": r.get("fired_ts"), "entry": r.get("entry"),
                "exit": r.get("exit_price"), "held": r.get("held_days"),
                "net_pct": r.get("net_pct"), "status": st,
                "live_pct": (round((live / r["entry"] - 1) * 100, 2)
                             if live and r.get("entry") else None),
                "reason": r.get("exit_reason")})
    out.sort(key=lambda x: -(x.get("fired_ts") or 0))
    return out[:limit]


def odds_table(odds: dict) -> list:
    """The measured calibration behind every "4 天內觸發" on the card, in the
    order a reader scans it: nearest first, then the multi-day cases."""
    b = (odds or {}).get("buckets") or {}
    edges = (odds or {}).get("edges") or []
    rows = []
    for lo, hi in zip(edges, edges[1:], strict=False):
        x = b.get(f"1d:{lo}")
        if x:
            rows.append({"kind": "1d", "lo": lo, "hi": hi if hi < 99 else None,
                         "f1": x["f1"], "f4": x["f4"], "n": x["n"]})
    nd = [v for k, v in b.items() if k.startswith("nd:")]
    if nd:
        n = sum(v["n"] for v in nd)
        rows.append({"kind": "nd", "f1": 0.0,
                     "f4": round(sum(v["f4"] * v["n"] for v in nd) / n, 1), "n": n})
    if b.get("none"):
        rows.append({"kind": "none", "f1": b["none"]["f1"], "f4": b["none"]["f4"],
                     "n": b["none"]["n"]})
    return rows


def board(prices: dict = None) -> dict:
    st = _load_state()
    readings = [r for r in (st.get("readings") or []) if r.get("base")]
    by_base = {r["base"]: r for r in readings}
    if prices is None:
        prices = board_prices(readings)
    odds = _odds()
    rows = []
    for r in readings:
        row = _row(r, prices.get(r.get("sym")), odds)
        row["tier"] = _tier(row)
        rows.append(row)
    order = {"fire": 0, "near": 1, "watch": 2, "far": 3, "slide": 4, "out": 5,
             "broken": 6}

    def rank(x):
        o = x.get("odds") or {}
        return (order[x["tier"]], -(o.get("f4") or 0),
                x["z1"] if x["z1"] is not None else (x["z"] if x["z"] is not None else 99),
                x["base"])
    rows.sort(key=rank)
    counts = {k: sum(1 for x in rows if x["tier"] == k) for k in order}
    # The next daily close is 00:00 UTC — 08:00 台北.
    now = time.time()
    next_close = (int(now) // 86400 + 1) * 86400
    return {
        "rows": rows, "counts": counts, "universe": len(rows),
        "held": _held(prices, by_base),
        "readings_ts": st.get("readings_ts"),
        "next_close": next_close, "now": now,
        "rule": {"rsi_len": S7.RSI_LEN, "rsi_max": S7.RSI_MAX,
                 "sma_trend": S7.SMA_TREND, "sma_exit": S7.SMA_EXIT,
                 "max_hold": S7.MAX_HOLD_DAYS,
                 "near_z1": NEAR_Z1, "far_z1": FAR_Z1},
        "odds": {k: odds.get(k) for k in ("measured", "trend_days", "base_f1", "base_f4")},
        "record": _record(),
        "px_live": bool(prices),
        "s9": s9_block(prices),
        "recent": recent_trades(prices),
        "odds_table": odds_table(odds),
    }
