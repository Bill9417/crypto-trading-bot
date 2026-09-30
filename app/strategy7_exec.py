"""
💰 S7 大幣波段 → Bybit stock perps. The only S7 module that can lose money.

LIMIT ORDERS OR NOTHING. This is the rule's binding constraint, not a
preference. Measured gross is +0.353% a trade; Bybit stock-perp fees are
maker 0.010% / taker 0.060%, and the books are thinner than BTC's:

    maker in, maker out   cost 0.060%   ->  +0.293%
    maker in, taker out   cost 0.150%   ->  +0.203%
    taker both ways       cost 0.240%   ->  +0.113%
    taker + 0.15%/side    cost 0.420%   ->  -0.067%   the edge is GONE

So the entry rests as post-only and a bid that would cross is REJECTED rather
than chased. A trade that cannot be had at the price is not this trade.

PAPER UNTIL ASKED. S7_LIVE defaults false: this is new code on a new venue
pairing (US closes driving a crypto perp), and the strategy evidence being
strong is a separate question from this module being correct.
"""
import atomic_io
import os
import time

import config
import strategy3_exec as X
import strategy7 as S7

STATE_FILE = os.path.join(os.path.dirname(__file__), "s7_positions.json")

LIVE = os.getenv("S7_LIVE", "false").strip().lower() in ("1", "true", "yes")
ORDER_USDT = float(os.getenv("S7_ORDER_USDT", "50"))
# 2x, and at 2x this is NOT free of liquidation risk. Re-measured 2026-09-06
# on the 20-day exit that actually runs, walking real daily lows over 282
# trades: the worst single trade is -65.0% and the worst adverse excursion
# -80.0% (2025-10-10, the liquidation cascade — a real wick; every large cap
# printed one, and they close far higher). FIVE trades (1.8%) reach the -50%
# that wipes a 2x slot, and at 3x it would be 22 trades (7.8%). Large caps
# fall together, so leverage compounds correlated risk exactly as for S6.
LEVERAGE = int(os.getenv("S7_LEVERAGE", "2"))
MAX_OPEN = int(os.getenv("S7_MAX_OPEN", "4"))
# THE STOP IS LOAD-BEARING, which is a change. Under the old 10-day exit the
# worst trade was -19.6% and nothing ever breached -20%, so this genuinely sat
# outside everything measured. Under the 20-day exit 12.8% of trades touch
# -25%, so it is part of the rule now and it has a price: walked on the real
# path it costs about 0.70% per trade (+3.097% -> +2.394%), and it does not
# pay for itself even on the weaker coins. What it buys is the tail — worst
# trade -65.0% becomes -26.0%, and the five 2x liquidations do not happen.
#
# Do not tighten it. Every stop tested on this shape gets worse monotonically
# as it tightens (-15% scores +1.580%), which is the same result S5 found.
CATASTROPHE_STOP = float(os.getenv("S7_CATASTROPHE_STOP_PCT", "25")) / 100
REST_HOURS = float(os.getenv("S7_REST_HOURS", "6"))
MARGIN_BUFFER = 1.3


def enabled() -> bool:
    return bool(LIVE and config.LIVE_TRADING and X.keys_present())


def _load() -> dict:
    try:
        import json
        with open(STATE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save(state: dict) -> None:
    import json
    tmp = atomic_io.tmp_path(STATE_FILE)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def _tg(msg: str) -> None:
    try:
        import telegram_utils
        telegram_utils.send_message(f"🇺🇸 S7 大幣波段\n{msg}", channel="trades")
    except Exception as exc:  # noqa: BLE001
        print(f"[s6-exec] telegram failed: {exc}")


def _price(sym: str):
    try:
        t = X.client().fetch_ticker(sym)
        return float(t.get("last") or t.get("close") or 0) or None
    except Exception:  # noqa: BLE001
        return None


def consider(sig: dict, ticker: str, bybit_sym: str) -> dict:
    """One S7 signal → at most one resting bid. Never raises."""
    out = {"ok": False, "reason": ""}
    try:
        if not enabled():
            return {**out, "reason": "disarmed"}
        ref_close = float(sig.get("close") or 0)
        if not ref_close:
            return {**out, "reason": "no close"}
        if bybit_sym not in (X.client().markets or {}):
            return {**out, "reason": "not on bybit"}
        state = _load()
        if bybit_sym in state:
            return {**out, "reason": "already open"}
        if len(state) >= MAX_OPEN:
            return {**out, "reason": "at cap"}
        if X.get_position(bybit_sym):
            _tg(f"{ticker} 已有未追蹤的倉位，略過以保護它")
            return {**out, "reason": "untracked position"}

        px = _price(bybit_sym)
        if not px:
            return {**out, "reason": "no price"}
        # NO CROSS-VENUE CHECK NEEDED, unlike S7's US cousin: the signal is
        # computed on this exact instrument's own daily candles, so there is
        # no second venue to disagree with. The gap that can still open is
        # TIME — the daily close was up to a few minutes ago — and the
        # post-only entry below is what refuses to chase it.

        try:
            import daily_risk
            halt = daily_risk.entry_blocked()
        except Exception as exc:  # noqa: BLE001
            print(f"[s6-exec] daily-risk gate error ({exc}) — allowing")
            halt = ""
        if halt:
            return {**out, "reason": "daily risk"}

        margin = ORDER_USDT / LEVERAGE
        try:
            bal = X.client().fetch_balance()
            free = float((bal.get("USDT") or {}).get("free") or 0)
        except Exception:  # noqa: BLE001
            free = 0.0
        if free < margin * MARGIN_BUFFER:
            return {**out, "reason": "margin"}

        sl = px * (1 - CATASTROPHE_STOP)
        res = X.open_limit(bybit_sym, "long", px, sl, margin, LEVERAGE)
        if res.get("rejected_post_only"):
            print(f"[s6-exec] {ticker} post-only rejected — price moved through")
            return {**out, "reason": "post-only rejected"}
        if not res.get("ok"):
            _tg(f"⚠️ {ticker} 掛單失敗：{res.get('error')}")
            return {**out, "reason": f"open failed: {res.get('error')}"}
        if res.get("dry"):
            return {"ok": True, "reason": "dry"}

        state[bybit_sym] = {
            "status": "pending", "order_id": res.get("order_id"),
            "ticker": ticker, "key": sig.get("key"), "side": "long",
            "qty": float(res.get("qty") or 0), "entry": px, "sl": sl,
            "bar_ts": sig.get("ts"), "ts": time.time(),
            "expires_ts": time.time() + REST_HOURS * 3600,
            "held_days": 0}
        _save(state)
        try:
            import strategy_ledger
            strategy_ledger.record_open("S7", bybit_sym, "long")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6-exec] ledger failed: {exc}")
        _tg(f"⏳ 掛單 {ticker} 做多 {ORDER_USDT:g} USDT × {LEVERAGE}x @ "
            f"{px:.4g}\nRSI2 {sig.get('rsi')} · 站上 SMA{S7.SMA_TREND}\n"
            f"出場：收盤站上 {S7.SMA_EXIT} 日均（實測平均約 10 天）· 保命停損 "
            f"−{CATASTROPHE_STOP*100:g}%")
        return {"ok": True, "reason": "resting"}
    except Exception as exc:  # noqa: BLE001
        print(f"[s6-exec] error on {ticker}: {exc}")
        return {**out, "reason": f"error: {exc}"}


def _exit_due(row: dict, now_ts: float) -> bool:
    """Check the exit once per UTC day, not every sweep.

    The rule exits on a daily CLOSE above the 5-day SMA, so it can only be
    decided after the day closes. Checking intraday would read a bar that is
    still moving, and would spend a kline call per position every sweep.

    Crypto has no weekend: unlike its US cousin this runs all seven days.
    """
    import datetime as dt
    u = dt.datetime.fromtimestamp(now_ts, dt.timezone.utc)
    import strategy7_scan as S7S
    if u.hour == 0 and u.minute < S7S.AFTER_MIN_UTC:
        return False
    return row.get("last_check") != u.strftime("%Y-%m-%d")


def guardian_tick(now_ts: float = None) -> int:
    """Promote fills, clear dead orders, and RUN THE EXIT.

    Written WITH the module this time. S6 shipped without a guardian for a
    day: fills sat marked 'pending' forever, the 5-day-SMA exit — which IS the
    rule — never ran on a single trade, and dead orders held their slots. The
    only thing under a live position was its catastrophe stop.
    """
    if not enabled() or not X.is_live():
        return 0
    now_ts = now_ts if now_ts is not None else time.time()
    import strategy7 as _S7
    import strategy7_outcomes as S7O
    import strategy7_scan as S7S
    state = _load()
    if not state:
        return 0
    book = S7O.load()
    changed = 0
    for sym in list(state):
        row = state[sym]
        ticker = row.get("ticker") or sym.split("/")[0]
        try:
            if row.get("status") == "pending":
                oid = row.get("order_id")
                st = X.order_status(sym, oid)["state"] if oid else "gone"
                if st == "unknown":
                    continue                       # never guess about an order
                if st == "filled":
                    pos = X.get_position(sym)
                    fill = float((pos or {}).get("entry") or row["entry"])
                    row["status"] = "open"
                    row["entry"] = fill
                    row["opened_ts"] = now_ts
                    if row.get("key"):
                        S7O.open_at(book, row["key"], fill, now_ts)
                    changed += 1
                    _tg(f"🟢 {ticker} 掛單成交 @ {fill:.4g}\n"
                        f"出場：收盤站上 {_S7.SMA_EXIT} 日均（實測平均約 10 天）")
                    continue
                if st == "gone":
                    state.pop(sym, None)
                    changed += 1
                    continue
                if now_ts >= float(row.get("expires_ts") or 0):
                    if X.cancel(sym, oid):
                        continue                   # retry next tick
                    state.pop(sym, None)
                    changed += 1
                    _tg(f"❌ {ticker} 撤單 — {REST_HOURS:g} 小時沒成交")
                continue

            pos = X.get_position(sym)
            if not pos:
                # the catastrophe stop took it, or it was closed by hand
                state.pop(sym, None)
                changed += 1
                _tg(f"{ticker} 倉位已不在交易所，紀錄清除")
                continue
            if not _exit_due(row, now_ts):
                continue
            import datetime as _dt
            row["last_check"] = _dt.datetime.fromtimestamp(
                now_ts, _dt.timezone.utc).strftime("%Y-%m-%d")
            daily = S7S.closed_daily(X.client(), sym, now_ts)
            if not daily:
                _save(state)
                continue
            held = int((now_ts - float(row.get("opened_ts") or now_ts)) // 86400)
            reason = _S7.should_exit(daily, held)
            if not reason:
                _save(state)
                continue
            res = X.close_flip(sym, qty=row.get("qty"), side="long")
            if not res.get("ok"):
                _tg(f"⚠️ {ticker} 平倉失敗，下次再試：{res.get('error')}")
                continue
            px = float(daily[-1][4])
            if row.get("key"):
                S7O.close_at(book, row["key"], px, now_ts, reason, held)
            state.pop(sym, None)
            changed += 1
            _tg(f"⏹ {ticker} 平倉 — {reason}（持有 {held} 天）")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6-exec] guardian {sym}: {exc}")
    if changed:
        _save(state)
        S7O.save(book)
    return changed


def status_line() -> str:
    n = len(_load())
    if not enabled():
        return f"S7 大幣波段：紙上模擬（S7_LIVE 未開）· 追蹤 {n}"
    return f"S7 大幣波段：實盤 {ORDER_USDT:g} USDT × {LEVERAGE}x · 持倉 {n}/{MAX_OPEN}"
