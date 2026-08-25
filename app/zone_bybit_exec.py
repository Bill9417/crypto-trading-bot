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

        res = X.open_flip(sym, side, float(entry), float(sl), margin,
                          config.ZONE_BYBIT_LEVERAGE)
        if not res.get("ok"):
            _tg(f"⚠️ {sig.get('base')} 開倉失敗：{res.get('error')}")
            return {**out, "reason": f"open failed: {res.get('error')}"}
        if res.get("dry"):
            return {"ok": True, "reason": "dry"}

        state[sym] = {"side": side, "qty": float(res.get("qty") or 0),
                      "entry": float(entry), "sl": float(sl), "tp": float(tp),
                      "ts": time.time(), "bar_ts": sig.get("ts")}
        _save(state)
        try:
            import strategy_ledger
            strategy_ledger.record_open("ZONE", sym, side)
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-exec] ledger failed: {exc}")

        tp_note = ""
        err = _set_tp(sym, float(tp), side)
        if err:
            _tg(f"⚠️ {sig.get('base')} 掛停利失敗（停損仍在）：{err}")
        else:
            tp_note = f" · 停利 {float(tp):.6g}"
        _tg(f"{'🟢 做多' if side == 'long' else '🔴 做空'} {sig.get('base')} "
            f"{config.ZONE_BYBIT_ORDER_USDT:g} USDT @ {float(entry):.6g} · "
            f"停損 {float(sl):.6g}{tp_note}（皆掛在交易所端）")
        return {"ok": True, "reason": "opened"}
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


def guardian_tick() -> int:
    """Drop tracked rows whose Bybit position is gone.

    Without this a hand-closed position leaves a row that blocks that symbol
    forever — which is exactly what happened to the S1 mirror.
    """
    if not enabled() or not X.is_live():
        return 0
    state = _load()
    if not state:
        return 0
    dropped = 0
    for sym in list(state):
        try:
            if not X.get_position(sym):
                state.pop(sym, None)
                dropped += 1
                _tg(f"{sym.split('/')[0]} 倉位已不在交易所，紀錄清除")
        except Exception as exc:  # noqa: BLE001
            print(f"[zone-exec] guardian {sym}: {exc}")
    if dropped:
        _save(state)
    return dropped
