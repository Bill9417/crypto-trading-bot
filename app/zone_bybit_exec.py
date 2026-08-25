"""📦→🟣 供需區 "跳過上方有壓" → the REAL Bybit account, at a fixed order value.

Asked for 2026-08-23. It is OFF unless ZONE_BYBIT_LIVE is set, and the reason
belongs at the top of the file rather than in a commit message:

    when this was written the rule showed +1.622R over 14 settled trades, ALL
    WINS. Every one of those 14 came from a single 4.2-hour stretch of one
    afternoon, and the rule had never traded a falling BTC hour. A 100% win
    rate over 14 trades is consistent with a true loss rate of 21%. The SAME
    rule, replayed over 493 trades and ten days of many regimes, measured
    -0.171R NET.

None of that stops the owner from trading it. It does mean this module must
not arm itself, must not size itself up, and must say what it is doing.

THE RULE IS NOT RE-IMPLEMENTED HERE. `trade_log.overhead()` decides, the same
function the card and the replay use, so what trades and what is scored cannot
drift apart. Re-stating "clear overhead" in this file would be a second
definition of the strategy living next to the money.

Every guard is borrowed from s1_bybit_mirror, which learned them the hard way:
  · TRACKED STATE — only ever close quantity this module opened. The account
    also runs S1, S3 and the owner's manual trades.
  · UNTRACKED POSITION — if the symbol already has one, skip. One-Way mode
    merges positions and the attached stop would then govern the merge.
  · SAME TICKER, DIFFERENT ASSET — Binance ON and Bybit ON are different
    tokens. A price divergence past MAX_PRICE_DIVERGENCE means the two venues
    are not quoting the same thing, and sizing off the wrong one once asked
    for 344x the intended notional.
  · MIN LOT, FREE MARGIN, DAILY LOSS BRAKE — checked before the order, with
    the numbers in the owner's DM rather than the group.
  · SL AND TP REST SERVER-SIDE, so the position closes itself if this process
    dies.

WHERE IT DIVERGES FROM THE CARD, and it must be said: the replay behind that
+1.622R holds UNLIMITED positions at once. A real account cannot. With a cap
of ZONE_BYBIT_MAX_OPEN the live result is a different subset of the same
signals — the card reports what the cap would have cost as "若同時只持有 N 筆".
"""
import json
import os
import time

import config
import strategy3_exec as X
import trade_log

STATE_FILE = os.path.join(os.path.dirname(__file__), "zone_bybit_positions.json")

MARGIN_BUFFER = 1.3
# How long a bid rests before it is pulled. 8h is the window the measurement
# used (32 bars of 15m); 91% of the fills that ever happened happened inside
# it, and an order older than that is bidding at a level the market has left.
REST_HOURS = float(os.getenv("ZONE_BYBIT_REST_HOURS", "8"))
# 🔄 反向做單 — take the signal and trade the OTHER way. Owner's call
# 2026-08-25, asked three times, so it ships armed.
#
# WHAT THE EVIDENCE SAYS, so the forward record has something to disagree with:
# inverting flips GROSS and never COST, so it pays only where gross is worse
# than -cost. Measured on 33,046 trades over 180 days, the most negative gross
# in ANY slice was -0.044R against a 0.310R cost — best possible inverted net
# -0.266R. On the live Bybit rows specifically, gross is -0.062R over 64
# trades, which inverts to about -0.25R.
#
# The live book briefly looked like it supported this (-0.312R gross) but that
# was 8.2 hours dominated by BINANCE-data rows that never trade; the Bybit
# rows inside it read -0.062R.
#
# It is armed anyway because it is the owner's money and the forward record is
# the only thing that will settle it. The stop and target swap with the side,
# so risk per trade is unchanged.
INVERT = os.getenv("ZONE_BYBIT_INVERT", "false").strip().lower() in ("1", "true", "yes")
MAX_PRICE_DIVERGENCE = float(
    os.getenv("ZONE_BYBIT_MAX_DIVERGENCE_PCT", "5")) / 100.0

_unlisted_warned: set = set()


def enabled() -> bool:
    """Three switches, all of which must be on: this module's own flag, the
    account-wide LIVE_TRADING master switch, and actual API keys."""
    return bool(config.ZONE_BYBIT_LIVE and X.keys_present())


def _sym(binance_symbol: str) -> str:
    base = str(binance_symbol or "").split("/")[0].upper()
    return f"{base}/USDT:USDT"


def _load() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)


def _tg(msg: str) -> None:
    """Owner DM only. Order value, leverage and quantity are account details
    and the group is joinable — executor.py published exactly those once."""
    try:
        import telegram_utils
        telegram_utils.send_message(f"📦 {msg}", channel="trades")
    except Exception as exc:  # noqa: BLE001 — a note must never break a trade
        print(f"[zone-exec] telegram failed: {exc}")


def takes(sig: dict) -> bool:
    """Does the live rule accept this signal?

    Delegates to trade_log.overhead() rather than restating it. If the card's
    rule changes, this changes with it; if this file had its own copy, the
    account would quietly trade a strategy the page no longer scores.
    """
    pl = sig.get("plan") or {}
    row = {"blue_sky": sig.get("blue_sky"), "room_pct": sig.get("room_pct"),
           "entry": pl.get("entry"), "tp": pl.get("tp")}
    if trade_log.overhead(row) != "clear":
        return False
    # 幣種分析 must lean the same way as the trade. Asked for 2026-08-24 after
    # a long was taken on a coin the analysis called 偏空. Same function the
    # card scores, for the same reason the overhead rule is: a second copy of
    # the rule next to the money is how the two drift.
    row["side"] = sig.get("side")
    row["ca_long"] = sig.get("ca_long")
    row["ca_short"] = sig.get("ca_short")
    return trade_log.analysis_agrees(row)


def worth_analysing(sig: dict) -> bool:
    """The CHEAP half of takes(), and the ONLY thing the sweep may gate the
    幣種分析 fetch on.

    This function exists because gating that fetch on takes() deadlocked the
    account for 14 hours. takes() grew a 幣種分析 requirement on 2026-08-24;
    the sweep still asked takes() whether to GO AND FETCH 幣種分析. So the
    field was never fetched, every signal read 'unmeasured', analysis_agrees()
    was False for all of them, and 284 signals in a row were declined by a
    gate whose input nobody had collected. No error, no alert — it looks
    exactly like a quiet market.

    So the rule is: a gate must never be asked to approve the fetch of its own
    input. Anything the sweep needs before fetching goes HERE, and takes() is
    this plus whatever the fetch produced.
    """
    if not isinstance(sig, dict):
        return False
    pl = sig.get("plan") or {}
    return trade_log.overhead({
        "blue_sky": sig.get("blue_sky"), "room_pct": sig.get("room_pct"),
        "entry": pl.get("entry"), "tp": pl.get("tp")}) == "clear"


def consider(sig: dict) -> dict:
    """One zone signal → at most one Bybit position. {ok, skipped, reason}.

    Never raises: a Bybit blip must not break the sweep that produced the
    signal, and must not stop the trade log recording it.
    """
    out = {"ok": False, "reason": ""}
    try:
        if not takes(sig):
            return {**out, "reason": "rule"}
        if not enabled():
            # Dry-run is the DEFAULT state, and it is logged rather than
            # silent so "it never fired" and "it is switched off" are
            # distinguishable in the log.
            print(f"[zone-exec] would take {sig.get('base')} "
                  f"{sig.get('side')} — ZONE_BYBIT_LIVE is off")
            return {**out, "reason": "disarmed"}

        sym = _sym(sig.get("symbol"))
        side = "long" if (sig.get("side") or "long") == "long" else "short"
        pl = sig.get("plan") or {}
        entry, sl, tp = pl.get("entry"), pl.get("sl"), pl.get("tp")
        if not entry or not sl or not tp:
            return {**out, "reason": "no plan"}
        if INVERT:
            # Mirror the bracket about the entry so the RISK is identical and
            # only the direction changes. Reusing the long's stop as the
            # short's would trade a different size of bet, and the comparison
            # this exists to make would be meaningless.
            side = "short" if side == "long" else "long"
            entry = float(entry)
            sl, tp = entry + (entry - float(sl)), entry + (entry - float(tp))

        try:
            import daily_risk
            halt = daily_risk.entry_blocked()
        except Exception as exc:  # noqa: BLE001 — the brake fails open
            print(f"[zone-exec] daily-risk gate error ({exc}) — allowing")
            halt = ""
        if halt:
            _tg(f"{sig.get('base')} 略過 — {halt}")
            return {**out, "reason": "daily risk"}

        if sym not in (X.client().markets or {}):
            if sym not in _unlisted_warned:
                _unlisted_warned.add(sym)
                _tg(f"{sig.get('base')} Bybit 沒有這個幣，略過（本次啟動只提醒一次）")
            return {**out, "reason": "not on bybit"}

        state = _load()
        if sym in state:
            return {**out, "reason": "already open"}
        if len(state) >= config.ZONE_BYBIT_MAX_OPEN:
            _tg(f"{sig.get('base')} 略過 — 同時持有已達上限 "
                f"{config.ZONE_BYBIT_MAX_OPEN} 筆")
            return {**out, "reason": "at cap"}
        if X.get_position(sym):
            _tg(f"{sig.get('base')} 已有未追蹤的 Bybit 倉位（手動／S1／S3），"
                f"略過以保護它")
            return {**out, "reason": "untracked position"}

        margin = config.ZONE_BYBIT_ORDER_USDT / config.ZONE_BYBIT_LEVERAGE
        if X.is_live():
            bybit_px = _bybit_price(sym)
            if bybit_px:
                div = abs(bybit_px - float(entry)) / float(entry)
                if div > MAX_PRICE_DIVERGENCE:
                    _tg(f"⚠️ {sig.get('base')} 略過 — 訊號價 {entry:.6g} vs "
                        f"Bybit {bybit_px:.6g}（差 {div * 100:,.0f}%）。"
                        f"很可能是同代號不同幣。")
                    return {**out, "reason": "price divergence"}
            try:
                _step, min_qty, min_notional = X._market_limits(sym)
                need = max(min_qty * float(bybit_px or entry), min_notional or 0.0)
                if config.ZONE_BYBIT_ORDER_USDT < need:
                    _tg(f"{sig.get('base')} 最小下單額 ≈{need:.0f} USDT > "
                        f"設定 {config.ZONE_BYBIT_ORDER_USDT:g} USDT，略過")
                    return {**out, "reason": "below min lot"}
            except Exception:  # noqa: BLE001 — open_flip checks properly too
                pass
            avail = _available_usdt()
            if avail < margin * MARGIN_BUFFER:
                _tg(f"{sig.get('base')} 可用保證金不足（{avail:.1f} < "
                    f"{margin * MARGIN_BUFFER:.1f} USDT），略過")
                return {**out, "reason": "margin"}

        res = X.open_limit(sym, side, float(entry), float(sl), margin,
                           config.ZONE_BYBIT_LEVERAGE)
        if res.get("rejected_post_only"):
            # Price went through the level before the bid landed. The setup is
            # gone; this is a normal outcome, not a failure to alert on.
            print(f"[zone-exec] {sig.get('base')} post-only rejected — "
                  f"price already through {float(entry):.6g}")
            return {**out, "reason": "post-only rejected"}
        if not res.get("ok"):
            _tg(f"⚠️ {sig.get('base')} 掛單失敗：{res.get('error')}")
            return {**out, "reason": f"open failed: {res.get('error')}"}
        if res.get("dry"):
            return {"ok": True, "reason": "dry"}

        # PENDING, not open. The slot is taken so a second signal on the same
        # coin cannot stack, but nothing is owned yet — guardian_tick() is what
        # turns this into a position, cancels it, or lets it expire.
        state[sym] = {"status": "pending", "order_id": res.get("order_id"),
                      "side": side, "qty": float(res.get("qty") or 0),
                      "entry": float(entry), "sl": float(sl), "tp": float(tp),
                      "ts": time.time(), "bar_ts": sig.get("ts"),
                      "expires_ts": time.time() + REST_HOURS * 3600}
        _save(state)
        _tg(f"{'🔄 反向 · ' if INVERT else ''}⏳ 掛單 {sig.get('base')} "
            f"{'做多' if side == 'long' else '做空'} "
            f"{config.ZONE_BYBIT_ORDER_USDT:g} USDT @ {float(entry):.6g} · "
            f"停損 {float(sl):.6g} · 停利 {float(tp):.6g}\n"
            f"等回踩成交，{REST_HOURS:g} 小時內沒成交或跌破區域就撤單")
        return {"ok": True, "reason": "resting"}
    except Exception as exc:  # noqa: BLE001 — never break the sweep
        print(f"[zone-exec] error on {sig.get('base')}: {exc}")
        return {**out, "reason": f"error: {exc}"}


def _bybit_price(sym: str):
    try:
        t = X.client().fetch_ticker(sym)
        return float(t.get("last") or t.get("close") or 0) or None
    except Exception:  # noqa: BLE001
        return None


def _available_usdt() -> float:
    try:
        bal = X.client().fetch_balance()
        return float((bal.get("USDT") or {}).get("free") or 0)
    except Exception:  # noqa: BLE001
        return 0.0


def _set_tp(sym: str, tp_price: float, side: str) -> str:
    """Rest the target on the exchange. Reuses the mirror's implementation
    rather than writing a second one — it already handles hedge-mode's
    positionIdx, which follows the POSITION and not the order side."""
    try:
        import s1_bybit_mirror
        return s1_bybit_mirror._set_tp(sym, tp_price, side)
    except Exception as exc:  # noqa: BLE001
        return str(exc)


def _zone_broken(sym: str, sl: float) -> bool:
    """Has the level this bid leans on closed through?

    The last CLOSED 15m candle, not the ticker — that is the bar the
    measurement used, and an intrabar wick through a support is exactly the
    thing this trade is trying to buy. Unreadable means NOT broken: cancelling
    a live order on a failed fetch would throw away the setup on a network
    blip, and the order still has its own stop attached either way.
    """
    try:
        rows = X.client().fetch_ohlcv(sym, "15m", limit=3)
        closed = [r for r in (rows or [])][:-1]
        return bool(closed) and float(closed[-1][4]) <= sl
    except Exception as exc:  # noqa: BLE001
        print(f"[zone-exec] break-check {sym}: {exc}")
        return False


def _promote(sym: str, row: dict) -> None:
    """A resting bid became a position: rest the target, record the owner."""
    base = sym.split("/")[0]
    row["status"] = "open"
    row["filled_ts"] = time.time()
    try:
        import strategy_ledger
        strategy_ledger.record_open("ZONE", sym, row["side"])
    except Exception as exc:  # noqa: BLE001
        print(f"[zone-exec] ledger failed: {exc}")
    tp_note = ""
    err = _set_tp(sym, float(row["tp"]), row["side"])
    if err:
        _tg(f"⚠️ {base} 掛停利失敗（停損仍在）：{err}")
    else:
        tp_note = f" · 停利 {float(row['tp']):.6g}"
    _tg(f"{'🟢 做多' if row['side'] == 'long' else '🔴 做空'} {base} 掛單成交 "
        f"@ {float(row['entry']):.6g} · 停損 {float(row['sl']):.6g}{tp_note}"
        f"（皆掛在交易所端）")


def guardian_tick() -> int:
    """Move resting bids along, and drop rows whose position is gone.

    TWO KINDS OF ROW now, and conflating them is how this breaks: a `pending`
    row owns no position — checking it against get_position() would delete a
    live resting order on its first tick and leave it on the exchange with
    nothing tracking it. So pending rows are judged by their ORDER and open
    rows by their POSITION.
    """
    if not enabled() or not X.is_live():
        return 0
    state = _load()
    if not state:
        return 0
    changed = 0
    now = time.time()
    for sym in list(state):
        row = state[sym]
        # Rows written before resting entries existed have no status and are
        # positions. Defaulting to "open" keeps them behaving as they did.
        status = row.get("status", "open")
        base = sym.split("/")[0]
        try:
            if status == "pending":
                oid = row.get("order_id")
                st = X.order_status(sym, oid)["state"] if oid else "gone"
                if st == "unknown":
                    continue                      # never guess about an order
                if st == "filled":
                    _promote(sym, row)
                    changed += 1
                    continue
                if st == "gone":
                    state.pop(sym, None)
                    changed += 1
                    _tg(f"{base} 掛單已不在（取消或被拒），紀錄清除")
                    continue
                # still resting — pull it if the level broke or time is up
                why = ""
                if _zone_broken(sym, float(row["sl"])):
                    why = f"跌破區域（收盤 ≤ {float(row['sl']):.6g}）"
                elif now >= float(row.get("expires_ts") or 0):
                    why = f"{REST_HOURS:g} 小時沒等到"
                if why:
                    err = X.cancel(sym, oid)
                    if err:
                        # Leave the row: the order may still be live, and
                        # forgetting it is worse than retrying next tick.
                        print(f"[zone-exec] cancel {sym} failed: {err}")
                        continue
                    state.pop(sym, None)
                    changed += 1
                    _tg(f"❌ {base} 撤單 — {why}")
                continue
            if not X.get_position(sym):
                state.pop(sym, None)
                changed += 1
                _tg(f"{base} 倉位已不在交易所，紀錄清除")
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-exec] guardian {sym}: {exc}")
    if changed:
        _save(state)
    return changed
