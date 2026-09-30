"""
💰 S5 順勢回檔 → REAL Bybit. The only S5 module that can lose money.

Armed on the owner's instruction 2026-08-25 after being shown that S5's own
interval still includes zero. Everything here is sized so that being wrong
about the edge is survivable, because that is the part I can control.

THREE THINGS DIFFER FROM THE PAPER RULE, all measured, all deliberate:

  LEVERAGE 3x, not 10x. Leverage is not a multiplier on this strategy: a
    liquidation is a stop, and stops make it worse. Simulated on 758 trades
    with an 8-slot book over 180 days:

        lev   worst day   worst week   180d total
         1x       -4.3%        -6.8%       +18.1%
         3x      -13.0%       -20.5%       +36.8%
        10x      -28.4%       -62.5%      +119.0%

    10x earns most IF the edge is real. Its interval includes zero, so the
    -62.5% week is the certain half of that bet and the +119% is not.

  A CATASTROPHE STOP at -20%, which the paper rule does not have. It costs
    0.072% of a 0.269% edge — about a quarter — and it is not here for the
    trade. It is here because an unstopped leveraged position outlives the
    process that opened it. At 3x it also fires before liquidation (-33%)
    ever could, so the account cannot be taken by one coin.

    It is NOT the stops that were measured to hurt. Those were -1% to -8%,
    inside the dip-and-recover this rule lives on. 1.3% of trades reach -20%.

  MAX 4 CONCURRENT at 60 USDT notional = 80 USDT of margin at full stretch,
    against a 127 USDT account. S5 fires on pullbacks, so it fires on many
    coins at once when the whole market pulls back; the cap is what stops one
    bad afternoon being the whole account.

THE EXIT IS THE STRATEGY. A position is closed at market 24h after its signal
bar, by guardian_tick(). If that does not run, the -20% stop is all there is.
"""
import atomic_io
import os
import time

import config
import strategy3_exec as X
import strategy5 as S5

STATE_FILE = os.path.join(os.path.dirname(__file__), "s5_positions.json")

LIVE = os.getenv("S5_LIVE", "false").strip().lower() in ("1", "true", "yes")
ORDER_USDT = float(os.getenv("S5_ORDER_USDT", "60"))
LEVERAGE = int(os.getenv("S5_LEVERAGE", "3"))
MAX_OPEN = int(os.getenv("S5_MAX_OPEN", "4"))
# Distance, as a fraction of entry. See the module docstring: this is a
# survival device, not part of the measured rule.
# A REAL bracket, both legs resting on the exchange. Measured on 758 signals,
# walked bar by bar with the stop checked first so a bar touching both loses:
#
#     no TP, no SL        +0.269%   OOS +0.203%
#     TP +5% / SL -8%     +0.275%   OOS +0.264%   <- shipped
#     TP +5% / SL -15%    +0.315%   OOS +0.287%
#
# The earlier finding that "stops make this worse" was about TIGHT stops with
# no target — -1% to -8% inside the dip-and-recover this rule lives on, and
# nothing to bank the winners with. Once a target is banking them, a -8% stop
# costs nothing and does BETTER out of sample. -15% earns marginally more and
# risks 45% of margin a trade against 24%; that is not a trade worth making.
TAKE_PROFIT = float(os.getenv("S5_TP_PCT", "5")) / 100
STOP_LOSS = float(os.getenv("S5_SL_PCT", "8")) / 100
CATASTROPHE_STOP = float(os.getenv("S5_CATASTROPHE_STOP_PCT", "20")) / 100
# The exit is a RESTING offer first, market only if it does not fill.
# Measured over 758 trades: a taker exit costs 0.155% of notional, a maker one
# about 0.04%, and that difference is +0.115% on a +0.269% edge — a fifth of
# the whole thing. The wait is bounded because the alternative to selling is
# staying long, and this rule's edge is in the 24h, not after it.
EXIT_WAIT_MIN = float(os.getenv("S5_EXIT_WAIT_MIN", "30"))
MARGIN_BUFFER = 1.3
MAX_PRICE_DIVERGENCE = float(os.getenv("S5_MAX_DIVERGENCE_PCT", "5")) / 100

_unlisted_warned: set = set()


def enabled() -> bool:
    """S5's own flag, the account-wide master switch, and real keys."""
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
    """Owner DM. channel='trades' — never the joinable group: these carry
    size, leverage and margin."""
    try:
        import telegram_utils
        telegram_utils.send_message(f"📉📈 S5 順勢回檔\n{msg}", channel="trades")
    except Exception as exc:  # noqa: BLE001
        print(f"[s5-exec] telegram failed: {exc}")


def _price(sym: str):
    try:
        t = X.client().fetch_ticker(sym)
        return float(t.get("last") or t.get("close") or 0) or None
    except Exception:  # noqa: BLE001
        return None


def _set_tp(sym: str, tp_price: float, side: str) -> str:
    """Rest the target on the exchange. Reuses the mirror's implementation
    rather than writing a second one — it already handles hedge-mode's
    positionIdx, which follows the POSITION and not the order side."""
    try:
        import s1_bybit_mirror
        return s1_bybit_mirror._set_tp(sym, tp_price, side)
    except Exception as exc:  # noqa: BLE001
        return str(exc)


def consider(sig: dict, symbol: str) -> dict:
    """One S5 signal → at most one Bybit position. {ok, reason}.

    Never raises: an exchange blip must not break the sweep, and must not stop
    the forward record being written.
    """
    out = {"ok": False, "reason": ""}
    try:
        if not enabled():
            return {**out, "reason": "disarmed"}
        entry = sig.get("entry")
        if not entry:
            return {**out, "reason": "no entry"}
        if symbol not in (X.client().markets or {}):
            if symbol not in _unlisted_warned:
                _unlisted_warned.add(symbol)
            return {**out, "reason": "not on bybit"}

        state = _load()
        if symbol in state:
            return {**out, "reason": "already open"}
        if len(state) >= MAX_OPEN:
            return {**out, "reason": "at cap"}
        # Never touch a position this module did not open — S1, S3, the zone
        # rule and the owner's own hands all share this account.
        if X.get_position(symbol):
            _tg(f"{symbol.split('/')[0]} 已有未追蹤的倉位，略過以保護它")
            return {**out, "reason": "untracked position"}

        try:
            import daily_risk
            halt = daily_risk.entry_blocked()
        except Exception as exc:  # noqa: BLE001 — the brake fails open
            print(f"[s5-exec] daily-risk gate error ({exc}) — allowing")
            halt = ""
        if halt:
            return {**out, "reason": "daily risk"}

        margin = ORDER_USDT / LEVERAGE
        if X.is_live():
            px = _price(symbol)
            if px:
                div = abs(px - float(entry)) / float(entry)
                if div > MAX_PRICE_DIVERGENCE:
                    _tg(f"⚠️ {symbol.split('/')[0]} 略過 — 訊號價 {entry:.6g} "
                        f"vs Bybit {px:.6g}（差 {div*100:,.0f}%）")
                    return {**out, "reason": "price divergence"}
            try:
                _step, min_qty, min_notional = X._market_limits(symbol)
                need = max(min_qty * float(px or entry), min_notional or 0.0)
                if ORDER_USDT < need:
                    return {**out, "reason": "below min lot"}
            except Exception:  # noqa: BLE001
                pass
            try:
                bal = X.client().fetch_balance()
                free = float((bal.get("USDT") or {}).get("free") or 0)
            except Exception:  # noqa: BLE001
                free = 0.0
            if free < margin * MARGIN_BUFFER:
                return {**out, "reason": "margin"}

        ref = float(_price(symbol) or entry)
        sl = ref * (1 - STOP_LOSS)
        tp = ref * (1 + TAKE_PROFIT)
        res = X.open_flip(symbol, "long", ref, sl, margin, LEVERAGE)
        if not res.get("ok"):
            _tg(f"⚠️ {symbol.split('/')[0]} 開倉失敗：{res.get('error')}")
            return {**out, "reason": f"open failed: {res.get('error')}"}
        if res.get("dry"):
            return {"ok": True, "reason": "dry"}

        hold = int(sig.get("hold_bars") or S5.HOLD_BARS)
        # Due time is written from the SIGNAL BAR, not from now: the 24h that
        # was measured starts at the bar, and deriving it later would let a
        # slow sweep quietly lengthen every hold.
        due = (int(sig.get("ts") or 0) + hold * 15 * 60 * 1000) / 1000.0
        state[symbol] = {"side": "long", "qty": float(res.get("qty") or 0),
                         "entry": ref, "sl": sl, "tp": tp,
                         "bar_ts": sig.get("ts"),
                         "opened_ts": time.time(), "due_ts": due,
                         "rsi": sig.get("rsi")}
        _save(state)
        # The target rests on the exchange too, so the position closes itself
        # whichever way it goes even if this process is not running.
        tp_err = _set_tp(symbol, tp, "long")
        if tp_err:
            _tg(f"⚠️ {symbol.split('/')[0]} 掛停利失敗（停損仍在）：{tp_err}")
        try:
            import strategy_ledger
            strategy_ledger.record_open("S5", symbol, "long")
        except Exception as exc:  # noqa: BLE001
            print(f"[s5-exec] ledger failed: {exc}")
        left = max(0.0, (due - time.time()) / 3600.0)
        _tg(f"🟢 做多 {symbol.split('/')[0]} {ORDER_USDT:g} USDT × {LEVERAGE}x "
            f"@ {ref:.6g}\nRSI {sig.get('rsi')} · 站上 EMA{S5.EMA_TREND}\n"
            f"停利 {tp:.6g}（+{TAKE_PROFIT*100:g}%）· 停損 {sl:.6g}"
            f"（−{STOP_LOSS*100:g}%）· 兩邊都掛在交易所\n"
            f"{left:.1f} 小時內沒碰到就平倉")
        return {"ok": True, "reason": "opened"}
    except Exception as exc:  # noqa: BLE001 — never break the sweep
        print(f"[s5-exec] error on {symbol}: {exc}")
        return {**out, "reason": f"error: {exc}"}


def guardian_tick(now_ts: float = None) -> int:
    """Close what is due, and forget what is already gone.

    THIS IS THE EXIT. S5 has no target — the whole rule is "hold 24h, then
    leave" — so a tick that does not run is a position with only the -20%
    catastrophe stop under it.
    """
    if not enabled() or not X.is_live():
        return 0
    now_ts = now_ts if now_ts is not None else time.time()
    state = _load()
    if not state:
        return 0
    changed = 0
    for sym in list(state):
        row = state[sym]
        base = sym.split("/")[0]
        try:
            pos = X.get_position(sym)
            if not pos:
                # stopped out, or closed by hand: the record is settled from
                # the exchange either way, so just release the slot.
                state.pop(sym, None)
                changed += 1
                _tg(f"{base} 倉位已不在交易所（停損或手動平倉），紀錄清除")
                continue
            if now_ts < float(row.get("due_ts") or 0):
                continue

            # ── the exit, in two stages ──────────────────────────────────
            # Stage 1: rest the offer and let a buyer come to us (maker).
            # Stage 2: if nobody does inside EXIT_WAIT_MIN, take the market.
            # Never open-ended: the alternative to selling is staying long,
            # and this rule's edge lives in the 24h, not after it.
            oid = row.get("exit_order_id")
            if oid:
                st = X.order_status(sym, oid)["state"]
                if st == "unknown":
                    continue                     # never guess about an order
                if st == "filled":
                    state.pop(sym, None)
                    changed += 1
                    held = (now_ts - float(row.get("opened_ts") or now_ts)) / 3600.0
                    _tg(f"⏹ {base} 滿 {held:.1f} 小時，掛單成交平倉（省手續費）")
                    continue
                if now_ts < float(row.get("exit_deadline") or 0):
                    continue                     # still resting, still in time
                err = X.cancel(sym, oid)
                if err:
                    # An order we could not cancel may still fill. Closing at
                    # market on top of it would sell a position twice.
                    print(f"[s5-exec] cancel exit {sym} failed: {err}")
                    continue
                row["exit_order_id"] = None
            elif EXIT_WAIT_MIN > 0:
                px = _price(sym)
                r = X.close_limit(sym, row.get("qty"), px, side="long") if px else {}
                if r.get("ok") and r.get("order_id"):
                    row["exit_order_id"] = r["order_id"]
                    row["exit_deadline"] = now_ts + EXIT_WAIT_MIN * 60
                    _save(state)
                    continue
                # post-only rejected or no price: fall straight through to
                # the market close below rather than leaving it open.

            res = X.close_flip(sym, qty=row.get("qty"), side="long")
            if not res.get("ok"):
                # Leave the row: a close that failed must be retried, and
                # forgetting it would leave the position with no exit at all.
                _tg(f"⚠️ {base} 到期平倉失敗，下次再試：{res.get('error')}")
                continue
            state.pop(sym, None)
            changed += 1
            held = (now_ts - float(row.get("opened_ts") or now_ts)) / 3600.0
            _tg(f"⏹ {base} 滿 {held:.1f} 小時，市價平倉")
        except Exception as exc:  # noqa: BLE001
            print(f"[s5-exec] guardian {sym}: {exc}")
    if changed:
        _save(state)
    return changed


def status_line() -> str:
    n = len(_load())
    if not enabled():
        return f"S5 順勢回檔：紙上模擬（S5_LIVE 未開）· 持倉 {n}"
    return (f"S5 順勢回檔：實盤 {ORDER_USDT:g} USDT × {LEVERAGE}x · "
            f"持倉 {n}/{MAX_OPEN}")
