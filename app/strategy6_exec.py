"""
💰 S6 美股回檔 → Bybit stock perps. The only S6 module that can lose money.

LIMIT ORDERS OR NOTHING. This is the rule's binding constraint, not a
preference. Measured gross is +0.353% a trade; Bybit stock-perp fees are
maker 0.010% / taker 0.060%, and the books are thinner than BTC's:

    maker in, maker out   cost 0.060%   ->  +0.293%
    maker in, taker out   cost 0.150%   ->  +0.203%
    taker both ways       cost 0.240%   ->  +0.113%
    taker + 0.15%/side    cost 0.420%   ->  -0.067%   the edge is GONE

So the entry rests as post-only and a bid that would cross is REJECTED rather
than chased. A trade that cannot be had at the price is not this trade.

PAPER UNTIL ASKED. S6_LIVE defaults false: this is new code on a new venue
pairing (US closes driving a crypto perp), and the strategy evidence being
strong is a separate question from this module being correct.
"""
import atomic_io
import os
import time

import config
import strategy3_exec as X
import strategy6 as S6

STATE_FILE = os.path.join(os.path.dirname(__file__), "s6_positions.json")

LIVE = os.getenv("S6_LIVE", "false").strip().lower() in ("1", "true", "yes")
ORDER_USDT = float(os.getenv("S6_ORDER_USDT", "50"))
LEVERAGE = int(os.getenv("S6_LEVERAGE", "2"))
MAX_OPEN = int(os.getenv("S6_MAX_OPEN", "5"))
# A survival stop only. The rule's exit is the 5-day SMA, typically 3 days
# out; this is what stands behind it if the scanner is down. Wide on purpose:
# tight stops are what broke the crypto version of this shape.
CATASTROPHE_STOP = float(os.getenv("S6_CATASTROPHE_STOP_PCT", "12")) / 100
REST_HOURS = float(os.getenv("S6_REST_HOURS", "6"))
MAX_DIVERGENCE = float(os.getenv("S6_MAX_DIVERGENCE_PCT", "5")) / 100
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
        telegram_utils.send_message(f"🇺🇸 S6 美股回檔\n{msg}", channel="trades")
    except Exception as exc:  # noqa: BLE001
        print(f"[s6-exec] telegram failed: {exc}")


def _price(sym: str):
    try:
        t = X.client().fetch_ticker(sym)
        return float(t.get("last") or t.get("close") or 0) or None
    except Exception:  # noqa: BLE001
        return None


def consider(sig: dict, ticker: str, bybit_sym: str) -> dict:
    """One S6 signal → at most one resting bid. Never raises."""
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
        # The signal was computed on a US close; the perp may have moved since,
        # and a wide gap means the two are not quoting the same thing.
        div = abs(px - ref_close) / ref_close
        if div > MAX_DIVERGENCE:
            _tg(f"⚠️ {ticker} 略過 — 美股收盤 {ref_close:.4g} vs Bybit "
                f"{px:.4g}（差 {div*100:.1f}%）")
            return {**out, "reason": "price divergence"}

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
            strategy_ledger.record_open("S6", bybit_sym, "long")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6-exec] ledger failed: {exc}")
        _tg(f"⏳ 掛單 {ticker} 做多 {ORDER_USDT:g} USDT × {LEVERAGE}x @ "
            f"{px:.4g}\nRSI2 {sig.get('rsi')} · 站上 SMA{S6.SMA_TREND}\n"
            f"出場：收盤站上 {S6.SMA_EXIT} 日均（約 3 天）· 保命停損 "
            f"−{CATASTROPHE_STOP*100:g}%")
        return {"ok": True, "reason": "resting"}
    except Exception as exc:  # noqa: BLE001
        print(f"[s6-exec] error on {ticker}: {exc}")
        return {**out, "reason": f"error: {exc}"}


def _exit_due(row: dict, now_ts: float) -> bool:
    """Check the exit once per US session, not every sweep.

    The rule exits on a CLOSE above the 5-day SMA, so it can only be decided
    after a session finishes. Checking intraday would read a bar that has not
    closed — and would also spend a Yahoo call every 15 minutes per position.
    """
    import strategy6_scan as S6S
    et = S6S._et_now(now_ts)
    if et.weekday() >= 5 or et.hour < S6S.AFTER_HOUR_ET:
        return False
    return row.get("last_check") != et.strftime("%Y-%m-%d")


def guardian_tick(now_ts: float = None) -> int:
    """Promote fills, clear dead orders, and RUN THE EXIT.

    S6 shipped without this for one day. consider() opened positions and
    nothing ever closed them: filled orders sat marked 'pending' forever, the
    5-day-SMA exit — which IS the rule — never ran, and dead orders held their
    slots. The only thing under a position was the -12% catastrophe stop.
    Same class as the zone executor's stuck rows; the lesson did not transfer
    because S6 was written as a new module rather than by copying one.
    """
    if not enabled() or not X.is_live():
        return 0
    now_ts = now_ts if now_ts is not None else time.time()
    import strategy6 as _S6
    import strategy6_outcomes as S6O
    import strategy6_scan as S6S
    state = _load()
    if not state:
        return 0
    book = S6O.load()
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
                        S6O.open_at(book, row["key"], fill, now_ts)
                    changed += 1
                    _tg(f"🟢 {ticker} 掛單成交 @ {fill:.4g}\n"
                        f"出場：收盤站上 {_S6.SMA_EXIT} 日均（約 3 天）")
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
            row["last_check"] = S6S._et_now(now_ts).strftime("%Y-%m-%d")
            daily = S6S._closed_daily(ticker, now_ts)
            if not daily:
                _save(state)
                continue
            held = int((now_ts - float(row.get("opened_ts") or now_ts)) // 86400)
            reason = _S6.should_exit(daily, held)
            if not reason:
                _save(state)
                continue
            res = X.close_flip(sym, qty=row.get("qty"), side="long")
            if not res.get("ok"):
                _tg(f"⚠️ {ticker} 平倉失敗，下次再試：{res.get('error')}")
                continue
            px = float(daily[-1][4])
            if row.get("key"):
                S6O.close_at(book, row["key"], px, now_ts, reason, held)
            state.pop(sym, None)
            changed += 1
            _tg(f"⏹ {ticker} 平倉 — {reason}（持有 {held} 天）")
        except Exception as exc:  # noqa: BLE001
            print(f"[s6-exec] guardian {sym}: {exc}")
    if changed:
        _save(state)
        S6O.save(book)
    return changed


def status_line() -> str:
    n = len(_load())
    if not enabled():
        return f"S6 美股回檔：紙上模擬（S6_LIVE 未開）· 追蹤 {n}"
    return f"S6 美股回檔：實盤 {ORDER_USDT:g} USDT × {LEVERAGE}x · 持倉 {n}/{MAX_OPEN}"
